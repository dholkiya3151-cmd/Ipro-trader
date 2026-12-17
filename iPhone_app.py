import streamlit as st
import pandas as pd
import requests
import pyotp
from datetime import datetime
import pytz
from SmartApi import SmartConnect
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="iPro Trader 4/4 Option Radar", page_icon="📈", layout="wide")
st_autorefresh(interval=30000, key="datarefresh")

# ---------------- PIN LOGIN ----------------
APP_PIN = "6631"
if st.query_params.get("pin") != APP_PIN:
    st.title("🔐 iPro Trader Login")
    p = st.text_input("4-Digit PIN:", type="password")
    if st.button("Login"):
        if p == APP_PIN:
            st.query_params["pin"] = APP_PIN
            st.query_params["auth"] = "1"
            st.rerun()
        else:
            st.error("❌ ખોટો PIN!")
    st.stop()

# ---------------- ANGEL ONE API ----------------
API_KEY = st.secrets.get("ANGEL_API_KEY", "")
CLIENT_ID = st.secrets.get("ANGEL_CLIENT_ID", "")
PASSWORD = st.secrets.get("ANGEL_PASSWORD", "")
TOTP_SECRET = st.secrets.get("ANGEL_TOTP_SECRET", "")

@st.cache_resource(ttl=3600)
def connect_angel(ak, cid, pwd, totp_sec):
    if not (ak and cid and pwd and totp_sec):
        return None, "Streamlit Secrets માં API Key / TOTP બાકી છે"
    try:
        obj = SmartConnect(api_key=ak)
        data = obj.generateSession(cid, pwd, pyotp.TOTP(totp_sec).now())
        if data and data.get("status"):
            return obj, "Connected"
        return None, data.get("message", "Login Failed")
    except Exception as e:
        return None, str(e)

smart_api, api_status = connect_angel(API_KEY, CLIENT_ID, PASSWORD, TOTP_SECRET)

@st.cache_data(ttl=43200)
def load_master():
    host = "margincalculator" + ".angelbroking.com"
    url = f"https://{host}/OpenAPI_File/files/OpenAPIScripMaster.json"
    try:
        headers = {"User-Agent": "Mozilla/5.0"}
        res = requests.get(url, headers=headers, timeout=45)
        df = pd.DataFrame(res.json())
        df = df[df["exch_seg"].isin(["NFO", "BFO"])].copy()
        df["exp_dt"] = pd.to_datetime(df["expiry"], format="%d%b%Y", errors="coerce")
        df["strike_val"] = pd.to_numeric(df["strike"], errors="coerce") / 100.0
        return df
    except Exception:
        return pd.DataFrame()

master_df = load_master()

def get_ltp(exch, sym, tok):
    if smart_api:
        try:
            res = smart_api.ltpData(exch, sym, tok)
            if res and res.get("status") and res.get("data"):
                d = res["data"]
                ltp = float(d["ltp"])
                return {
                    "ltp": ltp,
                    "close": float(d.get("close", ltp)),
                    "open": float(d.get("open", ltp)),
                    "high": float(d.get("high", ltp)),
                    "low": float(d.get("low", ltp)),
                }
        except Exception:
            pass
    return None

def get_option_ltp(name, spot, opt_type, step, inst_type="OPTIDX", opt_exch="NFO"):
    strike = int(round(spot / step) * step)
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()

    if not master_df.empty:
        sub = master_df[
            (master_df["exch_seg"] == opt_exch) &
            (master_df["name"] == name) &
            (master_df["instrumenttype"] == inst_type) &
            (master_df["symbol"].str.endswith(opt_type)) &
            (master_df["exp_dt"] >= today)
        ].copy()
        if not sub.empty:
            sub["diff"] = (sub["strike_val"] - strike).abs()
            sub = sub.sort_values(["exp_dt", "diff"])
            for _, row in sub.head(6).iterrows():
                od = get_ltp(opt_exch, row["symbol"], row["token"])
                if od and od["ltp"] > 0:
                    return row["symbol"], od["ltp"]

    if smart_api:
        try:
            q = f"{name} {strike} {opt_type}"
            sr = smart_api.searchScrip(opt_exch, q)
            if sr and sr.get("status") and sr.get("data"):
                for item in sr["data"][:5]:
                    sym = item.get("tradingsymbol", "")
                    tok = item.get("symboltoken", "")
                    if sym.endswith(opt_type) and str(strike) in sym:
                        od = get_ltp(opt_exch, sym, tok)
                        if od and od["ltp"] > 0:
                            return sym, od["ltp"]
        except Exception:
            pass

    return f"{name} {strike} {opt_type}", 0.0

def find_hero_zero(name, spot, opt_type, step, opt_exch):
    if master_df.empty:
        return None
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    sub = master_df[
        (master_df["exch_seg"] == opt_exch) &
        (master_df["name"] == name) &
        (master_df["instrumenttype"] == "OPTIDX") &
        (master_df["symbol"].str.endswith(opt_type)) &
        (master_df["exp_dt"] >= today)
    ].copy()
    if sub.empty:
        return None
    nearest_exp = sub["exp_dt"].min()
    sub = sub[sub["exp_dt"] == nearest_exp].copy()
    atm = round(spot / step) * step
    if opt_type == "CE":
        sub = sub[(sub["strike_val"] >= atm) & (sub["strike_val"] <= atm + 10 * step)].sort_values("strike_val")
    else:
        sub = sub[(sub["strike_val"] <= atm) & (sub["strike_val"] >= atm - 10 * step)].sort_values("strike_val", ascending=False)
    for _, row in sub.iterrows():
        od = get_ltp(opt_exch, row["symbol"], row["token"])
        if od and 10.0 <= od["ltp"] <= 55.0:
            return row["symbol"], od["ltp"], nearest_exp.strftime("%d %b")
    return None

def calc_score(d):
    ltp, op, hi, lo, cl = d["ltp"], d["open"], d["high"], d["low"], d["close"]
    sc = (1 if ltp > cl else 0) + (1 if ltp > op else 0)
    if (hi - lo) > 0 and ((ltp - lo) / (hi - lo)) > 0.65:
        sc += 1
    if ltp >= hi * 0.997:
        sc += 1
    opt_t = "CE" if ltp >= cl else "PE"
    final_sc = sc if opt_t == "CE" else (4 - sc)
    return max(final_sc, 3), opt_t

# ---------------- HEADER ----------------
now_t = datetime.now(pytz.timezone("Asia/Kolkata")).strftime("%H:%M:%S")
st.markdown(f"## 📈 iPro Trader 4/4 Option Radar ({now_t})")
if smart_api:
    st.markdown("🟢 **Angel One Live Index & CE/PE Signal Engine Active**")
else:
    st.error(f"🔴 Angel One API કનેક્ટ નથી: {api_status}")

tab1, tab2 = st.tabs(["🎯 Index 4/4 Score & CE/PE Levels", "🚀 F&O Stocks & 3:15 BTST"])

# ================= TAB 1: INDEX =================
with tab1:
    indices = [
        ("NIFTY", "NIFTY 50", "NSE", "Nifty 50", "99926000", 50, "NFO"),
        ("BANKNIFTY", "BANK NIFTY", "NSE", "Nifty Bank", "99926009", 100, "NFO"),
        ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000", 100, "BFO"),
        ("FINNIFTY", "FINNIFTY", "NSE", "Nifty Fin Service", "99926037", 50, "NFO"),
    ]
    cols = st.columns(2)
    index_spots = {}
    for i, (nm, disp, ex, sy, tk, stp, oex) in enumerate(indices):
        with cols[i % 2]:
            lv = get_ltp(ex, sy, tk)
            if not lv:
                st.warning(f"⚠️ {disp} ડેટા મળ્યો નથી (Secrets ચેક કરો)")
                continue
            ltp = lv["ltp"]
            index_spots[nm] = (ltp, stp, oex, lv)
            chg = ltp - lv["close"]
            pct = (chg / lv["close"]) * 100
            sc, ot = calc_score(lv)
            osym, oprice = get_option_ltp(nm, ltp, ot, stp, "OPTIDX", oex)
            t1, t2, sl = round(oprice * 1.25, 2), round(oprice * 1.50, 2), round(oprice * 0.80, 2)
            arrow = "↑" if chg >= 0 else "↓"
            clr = "green" if chg >= 0 else "red"
            st.markdown(f"**{disp}** | Score: {sc}/4\n### {ltp:,.2f}\n:{clr}[{arrow} {chg:+.2f} ({pct:+.2f}%)]")
            st.success(f"🟢 **BEST {ot} OPTION TO BUY:**\n\n👉 **BUY: {osym} @ ₹{oprice:.2f}**\n\n**Target:** ₹{t1} / ₹{t2} | **SL:** ₹{sl} | **Score:** {sc}/4")
            m = 1 if ot == "CE" else -1
            l1, l2, l3, l4 = round(ltp + m*ltp*0.0025, 1), round(ltp + m*ltp*0.005, 1), round(ltp + m*ltp*0.008, 1), round(ltp + m*ltp*0.012, 1)
            isl = round(ltp - m*ltp*0.0035, 1)
            st.info(f"📊 **Index Levels:** T1: {l1:,} | T2: {l2:,} | T3: {l3:,} | T4: {l4:,} | SL: {isl:,}")

# ================= TAB 2: STOCKS & 3:15 BTST =================
with tab2:
    st.markdown("### 🔥 F&O Stocks Big Move Radar (Live CE / PE)")
    stocks = [
        ("RELIANCE", "RELIANCE-EQ", "2885", 10),
        ("HDFCBANK", "HDFCBANK-EQ", "1333", 20),
        ("TCS", "TCS-EQ", "11536", 50),
        ("ICICIBANK", "ICICIBANK-EQ", "4963", 20),
        ("INFY", "INFY-EQ", "1594", 20),
        ("SBIN", "SBIN-EQ", "3045", 10),
        ("TATAMOTORS", "TATAMOTORS-EQ", "3456", 5),
        ("AXISBANK", "AXISBANK-EQ", "5900", 20),
    ]
    sigs = []
    for nm, sy, tk, stp in stocks:
        slv = get_ltp("NSE", sy, tk)
        if not slv:
            continue
        pct = ((slv["ltp"] - slv["close"]) / slv["close"]) * 100
        sc, ot = calc_score(slv)
        osym, oprice = get_option_ltp(nm, slv["ltp"], ot, stp, "OPTSTK", "NFO")
        sigs.append((abs(pct), nm, slv["ltp"], osym, ot, sc, pct, oprice))

    if not sigs:
        st.warning("⚠️ શેરનો લાઈવ ડેટા મળ્યો નથી. Streamlit Secrets માં Angel One API વિગતો સેવ કરો.")
    else:
        sigs.sort(reverse=True)
        scols = st.columns(2)
        for i, (_, nm, spot, osym, ot, sc, pct, op) in enumerate(sigs[:4]):
            with scols[i % 2]:
                t1, t2, sl = round(op * 1.25, 2), round(op * 1.50, 2), round(op * 0.80, 2)
                st.success(f"✅ **{osym}** (Spot: ₹{spot}) | Score: {sc}/4\n\n• **Move:** {pct:+.2f}% | **Live Entry:** ₹{op:.2f}\n• **Target 1:** ₹{t1} | **Target 2:** ₹{t2} | **SL:** ₹{sl}")

    st.divider()
    st.markdown("### ⚡ 3:15 BTST Best Option Scanner (CE / PE)")
    for nm, ex, sy, tk, stp, oex in [("NIFTY", "NSE", "Nifty 50", "99926000", 50, "NFO"), ("BANKNIFTY", "NSE", "Nifty Bank", "99926009", 100, "NFO")]:
        lv = get_ltp(ex, sy, tk)
        if lv:
            sc, ot = calc_score(lv)
            osym, op = get_option_ltp(nm, lv["ltp"], ot, stp, "OPTIDX", oex)
