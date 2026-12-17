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
        nfo_bfo = df[df["exch_seg"].isin(["NFO", "BFO"])].copy()
        nfo_bfo["exp_dt"] = pd.to_datetime(nfo_bfo["expiry"], format="%d%b%Y", errors="coerce")
        nfo_bfo["strike_val"] = pd.to_numeric(nfo_bfo["strike"], errors="coerce") / 100.0
        fno_names = set(nfo_bfo[nfo_bfo["instrumenttype"] == "OPTSTK"]["name"].unique())
        nse_eq = df[(df["exch_seg"] == "NSE") & (df["symbol"].str.endswith("-EQ")) & (df["name"].isin(fno_names))].copy()
        return nfo_bfo, nse_eq[["name", "symbol", "token"]].drop_duplicates("name")
    except Exception:
        return pd.DataFrame(), pd.DataFrame()

master_df, fno_eq_df = load_master()

def get_ltp(exch, sym, tok):
    if smart_api:
        try:
            res = smart_api.ltpData(exch, sym, tok)
            if res and res.get("status") and res.get("data"):
                d = res["data"]
                ltp = float(d["ltp"])
                return {
                    "ltp": ltp, "close": float(d.get("close", ltp)),
                    "open": float(d.get("open", ltp)), "high": float(d.get("high", ltp)),
                    "low": float(d.get("low", ltp)),
                }
        except Exception:
            pass
    return None

def get_option_ltp(name, spot, opt_type, step=None, inst_type="OPTIDX", opt_exch="NFO"):
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    if not master_df.empty:
        sub = master_df[
            (master_df["exch_seg"] == opt_exch) & (master_df["name"] == name) &
            (master_df["instrumenttype"] == inst_type) & (master_df["symbol"].str.endswith(opt_type)) &
            (master_df["exp_dt"] >= today)
        ].copy()
        if not sub.empty:
            target_strike = round(spot / step) * step if step else spot
            sub["diff"] = (sub["strike_val"] - target_strike).abs()
            sub = sub.sort_values(["exp_dt", "diff"])
            for _, row in sub.head(6).iterrows():
                od = get_ltp(opt_exch, row["symbol"], row["token"])
                if od and od["ltp"] > 0:
                    return row["symbol"], od["ltp"]
    return f"{name} {int(spot)} {opt_type}", 0.0

def scan_all_fno_stocks():
    if not smart_api or fno_eq_df.empty:
        return [], []
    tok_to_name = dict(zip(fno_eq_df["token"].astype(str), fno_eq_df["name"]))
    tokens = list(tok_to_name.keys())
    movers, btst_list = [], []
    for i in range(0, len(tokens), 50):
        chunk = tokens[i:i+50]
        try:
            res = smart_api.getMarketData("FULL", {"NSE": chunk})
            if res and res.get("status") and res.get("data") and "fetched" in res["data"]:
                for item in res["data"]["fetched"]:
                    tok = str(item.get("symbolToken", ""))
                    nm = tok_to_name.get(tok)
                    ltp, cl = float(item.get("ltp", 0)), float(item.get("close", 0))
                    op, hi, lo = float(item.get("open", ltp)), float(item.get("high", ltp)), float(item.get("low", ltp))
                    if nm and ltp > 0 and cl > 0 and (hi - lo) > 0:
                        pct = ((ltp - cl) / cl) * 100
                        d = {"ltp": ltp, "open": op, "high": hi, "low": lo, "close": cl}
                        sc, ot = calc_score(d)
                        movers.append((abs(pct), nm, ltp, ot, sc, pct))
                        pos = (ltp - lo) / (hi - lo)
                        if (ot == "CE" and pos >= 0.85 and pct >= 1.2) or (ot == "PE" and pos <= 0.15 and pct <= -1.2):
                            btst_list.append((abs(pct), nm, ltp, ot, sc, pct))
        except Exception:
            continue
    movers.sort(reverse=True)
    btst_list.sort(reverse=True)
    top_res, btst_res = [], []
    for _, nm, spot, ot, sc, pct in movers[:6]:
        osym, oprice = get_option_ltp(nm, spot, ot, None, "OPTSTK", "NFO")
        if oprice > 0:
            top_res.append((nm, spot, osym, ot, sc, pct, oprice))
    for _, nm, spot, ot, sc, pct in btst_list[:4]:
        osym, oprice = get_option_ltp(nm, spot, ot, None, "OPTSTK", "NFO")
        if oprice > 0:
            btst_res.append((nm, spot, osym, ot, sc, pct, oprice))
    return top_res, btst_res

def find_hero_zero(name, spot, opt_type, step, opt_exch):
    if master_df.empty:
        return None
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    sub = master_df[
        (master_df["exch_seg"] == opt_exch) & (master_df["name"] == name) &
        (master_df["instrumenttype"] == "OPTIDX") & (master_df["symbol"].str.endswith(opt_type)) &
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
ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
now_t = ist_now.strftime("%H:%M:%S")
st.markdown(f"## 📈 iPro Trader 4/4 Option Radar ({now_t})")
if smart_api:
    st.markdown(f"🟢 **Angel One Live Engine Active | All {len(fno_eq_df)} F&O Stocks Auto-Radar**")
else:
    st.error(f"🔴 Angel One API કનેક્ટ નથી: {api_status}")

tab1, tab2 = st.tabs(["🎯 Index 4/4 Score & CE/PE Levels", "🚀 All F&O Stocks, 3:15 BTST & Hero-Zero"])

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
                st.warning(f"⚠️ {disp} ડેટા મળ્યો નથી")
                continue
            ltp = lv["ltp"]
            index_spots[nm] = (ltp, stp, oex, lv)
            chg = ltp - lv["close"]
            pct = (chg / lv["close"]) * 100
            sc, ot = calc_score(lv)
            osym, oprice = get_option_ltp(nm, ltp, ot, stp, "OPTIDX", oex)
            t1, t2, sl = round(oprice * 1.25, 2), round(oprice * 1.50, 2), round(oprice * 0.80, 2)
            arrow, clr = ("↑", "green") if chg >= 0 else ("↓", "red")
            st.markdown(f"**{disp}** | Score: {sc}/4\n### {ltp:,.2f}\n:{clr}[{arrow} {chg:+.2f} ({pct:+.2f}%)]")
            st.success(f"🟢 **BEST {ot} OPTION:** 👉 **{osym} @ ₹{oprice:.2f}**\n\n**Target:** ₹{t1} / ₹{t2} | **SL:** ₹{sl} | **Score:** {sc}/4")
            m = 1 if ot == "CE" else -1
            l1, l2 = round(ltp + m*ltp*0.0025, 1), round(ltp + m*ltp*0.005, 1)
            l3, l4, isl = round(ltp + m*ltp*0.008, 1), round(ltp + m*ltp*0.012, 1), round(ltp - m*ltp*0.0035, 1)
            st.info(f"📊 **Levels:** T1: {l1:,} | T2: {l2:,} | T3: {l3:,} | T4: {l4:,} | SL: {isl:,}")

with tab2:
    st.markdown(f"### 🔥 All {len(fno_eq_df)} F&O Stocks Big Move Radar (Top 6 Live CE / PE)")
    top_stocks, btst_stocks = scan_all_fno_stocks()
    if not top_stocks:
        st.warning("⚠️ શેરનો લાઈવ ડેટા લોડ થઈ રહ્યો છે.")
    else:
