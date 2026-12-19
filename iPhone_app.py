import streamlit as st
import pandas as pd
import requests
import pyotp
import pytz
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from SmartApi import SmartConnect
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="iPro Trader 5/5", layout="wide")
st_autorefresh(interval=15000, key="datarefresh")

if st.query_params.get("pin") != "6631":
    st.title("🔐 iPro Trader Login")
    p = st.text_input("4-Digit PIN:", type="password")
    if st.button("Login") and p == "6631":
        st.query_params.update({"pin": "6631"})
        st.rerun()
    st.stop()

@st.cache_resource(ttl=3600)
def connect_angel():
    ak, cid = st.secrets.get("ANGEL_API_KEY", ""), st.secrets.get("ANGEL_CLIENT_ID", "")
    pwd, totp = st.secrets.get("ANGEL_PASSWORD", ""), st.secrets.get("ANGEL_TOTP_SECRET", "")
    try:
        obj = SmartConnect(api_key=ak)
        d = obj.generateSession(cid, pwd, pyotp.TOTP(totp).now())
        return (obj, "Connected") if (d and d.get("status")) else (None, "Login Failed")
    except Exception as e:
        return None, str(e)

smart_api, api_status = connect_angel()

@st.cache_data(ttl=120)
def get_live_news_alert(vix_pct=0.0):
    u = "https://google.com"
    neg_words = [
        "crash", "fall", "plunge", "war", "rate hike", "inflation", "crisis",
        "sell-off", "selloff", "slump", "tumble", "fear", "recession", "tariff",
        "conflict", "attack", "drop", "outflow", "fii sell"
    ]
    pos_words = [
        "rally", "surge", "jump", "rate cut", "boom", "record high", "fii buying",
        "soar", "gain", "bullish", "boost", "growth", "stimulus", "inflow"
    ]
    try:
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        root = ET.fromstring(r.content)
        titles = [item.find("title").text.split(" - ")[0].strip() for item in root.findall(".//item")[:6] if item.find("title") is not None]
        neg_hits = [t for t in titles if any(w in t.lower() for w in neg_words)]
        pos_hits = [t for t in titles if any(w in t.lower() for w in pos_words)]

        if vix_pct >= 5.0 or (len(neg_hits) > len(pos_hits) and len(neg_hits) >= 1):
            top_news = neg_hits[0] if neg_hits else (titles[0] if titles else "India VIX અચાનક વધ્યો છે")
            return "BEAR", f"🔴 સાવધાન (Big News Alert): નેગેટિવ ન્યૂઝ / VIX અસર — Put (PE) બાજુ મોટી મૂવમેન્ટ આવી શકે છે!\n📰 સમાચાર: {top_news}"
        elif len(pos_hits) > len(neg_hits) and len(pos_hits) >= 1:
            top_news = pos_hits[0]
            return "BULL", f"🟢 બ્રેકિંગ ન્યૂઝ એલર્ટ: પોઝિટિવ સમાચારની અસર — Call (CE) બાજુ મોટી તેજી આવી શકે છે!\n📰 સમાચાર: {top_news}"
        else:
            top_news = titles[0] if titles else "સામાન્ય બજાર સમાચાર"
            return "NEUTRAL", f"🟡 ન્યૂઝ રડાર: હાલ કોઈ મોટા બ્રેકિંગ ન્યૂઝની અસર નથી — 5/5 સ્કોર અને OI મુજબ ચાલો.\n📰 તાજા સમાચાર: {top_news}"
    except Exception:
        if vix_pct >= 5.0:
            return "BEAR", "🔴 સાવધાન: India VIX 5% થી વધુ ઉછળ્યો છે — Put (PE) બાજુ મોટી મૂવમેન્ટ આવી શકે છે!"
        return "NEUTRAL", "🟡 લાઈવ ન્યૂઝ સ્કેનર ચાલુ છે — ટેકનિકલ 5/5 સ્કોર મુજબ ચાલો."

@st.cache_data(ttl=43200)
def load_master():
    u = "https://angelbroking.com"
    try:
        df = pd.DataFrame(requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=15).json())
        nfo = df[df["exch_seg"].isin(["NFO", "BFO"])].copy()
        nfo["exp_dt"] = pd.to_datetime(nfo["expiry"], format="%d%b%Y", errors="coerce")
        nfo["strike_val"] = pd.to_numeric(nfo["strike"], errors="coerce") / 100.0
        fn = set(nfo[nfo["instrumenttype"] == "FUTSTK"]["name"].unique())
        eq = df[(df["exch_seg"] == "NSE") & (df["symbol"].str.endswith("-EQ")) & (df["name"].isin(fn))].copy()
        return nfo, eq[["name", "symbol", "token"]].drop_duplicates("name")
    except Exception:
        return pd.DataFrame(), pd.DataFrame()

master_df, fno_eq_df = load_master()

def get_ltp(exch, sym, tok):
    if smart_api:
        try:
            r = smart_api.ltpData(exch, sym, tok)
            if r and r.get("status") and r.get("data"):
                d = r["data"]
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

@st.cache_data(ttl=30)
def get_tf_data(exch, tok, tf_code="FIVE_MINUTE"):
    if not smart_api:
        return None
    try:
        now = datetime.now(pytz.timezone("Asia/Kolkata"))
        frm = (now - timedelta(days=6)).strftime("%Y-%m-%d %H:%M")
        to = now.strftime("%Y-%m-%d %H:%M")
        r = smart_api.getCandleData({
            "exchange": exch,
            "symboltoken": tok,
            "interval": tf_code,
            "fromdate": frm,
            "todate": to,
        })
        if r and r.get("status") and r.get("data"):
            cdf = pd.DataFrame(r["data"], columns=["ts", "o", "h", "l", "c", "v"])
            cdf["ema9"] = cdf["c"].ewm(span=9, adjust=False).mean()
            last, p1, p2 = cdf.iloc[-1], cdf.iloc[-2], cdf.iloc[-3]
            return {
                "o": float(last["o"]),
                "ema9": float(last["ema9"]),
                "p_h": max(float(p1["h"]), float(p2["h"])),
                "p_l": min(float(p1["l"]), float(p2["l"])),
            }
    except Exception:
        pass
    return None

def get_opt_full(name, spot, ot, step=None, itype="OPTIDX", oex="NFO"):
    today = pd.Timestamp.now(tz="Asia/Kolkata").normalize().tz_localize(None)
    if not master_df.empty:
        sub = master_df[
            (master_df["exch_seg"] == oex)
            & (master_df["name"] == name)
            & (master_df["instrumenttype"] == itype)
            & (master_df["symbol"].str.endswith(ot))
            & (master_df["exp_dt"] >= today)
        ].copy()
        if not sub.empty:
            sub["diff"] = (sub["strike_val"] - spot).abs()
            for _, row in sub.sort_values(["exp_dt", "diff"]).head(4).iterrows():
                tok, sym = str(row["token"]), row["symbol"]
                try:
                    md = smart_api.getMarketData("FULL", {oex: [tok]})
                    if md and md.get("status") and md["data"]["fetched"]:
                        it = md["data"]["fetched"][0]
                        pr = float(it.get("ltp", 0))
                        vol = int(it.get("tradeVolume", 0))
                        oi = int(it.get("opnInterest", 0))
                        if pr > 0:
                            return sym, pr, vol, oi
                except Exception:
                    pass
                od = get_ltp(oex, sym, tok)
                if od and od["ltp"] > 0:
                    return sym, od["ltp"], 0, 0
    return f"{name} {int(spot)} {ot}", 0.0, 0, 0

def get_opt(name, spot, ot, step=None, itype="OPTIDX", oex="NFO"):
    return get_opt_full(name, spot, ot, step, itype, oex)[:2]

def oi_guj_msg(ce_oi, pe_oi):
    if pe_oi > ce_oi and pe_oi > 0:
        return "🟢 માર્કેટમાં તેજીનો માહોલ (Bullish) — Call (CE) બાજુ મજબૂતી"
    elif ce_oi > pe_oi and ce_oi > 0:
        return "🔴 માર્કેટમાં મંદીનો માહોલ (Bearish) — Put (PE) બાજુ મજબૂતી"
    else:
        return "🟡 માર્કેટ સાઈડવેઝ (Sideways) — કોઈ એક તરફી સ્પષ્ટ સંકેત નથી"

def calc_both_scores(d, m5=None, ce_oi=0, pe_oi=0):
    ltp, op, hi, lo, cl = d["ltp"], d["open"], d["high"], d["low"], d["close"]
    if m5:
        ce = (ltp > m5["ema9"]) + (ltp > m5["p_h"]) + (ltp > cl) + (ltp > op)
        pe = (ltp < m5["ema9"]) + (ltp < m5["p_l"]) + (ltp < cl) + (ltp < op)
    else:
        rng = (hi - lo) if (hi - lo) > 0 else 1.0
        ce = (ltp > cl) + (ltp > op) + (((ltp - lo) / rng) >= 0.70) + (ltp >= (hi - rng * 0.15))
        pe = (ltp < cl) + (ltp < op) + (((hi - ltp) / rng) >= 0.70) + (ltp <= (lo + rng * 0.15))

    if pe_oi > ce_oi and pe_oi > 0:
        ce += 1
    if ce_oi > pe_oi and ce_oi > 0:
        pe += 1

    return max(int(ce), 1), max(int(pe), 1)

def calc_score(d, ce_oi=0, pe_oi=0):
    c, p = calc_both_scores(d, ce_oi=ce_oi, pe_oi=pe_oi)
    return (max(c, 3), "CE") if c >= p else (max(p, 3), "PE")

def find_hz(name, spot, ot, step, oex):
    if master_df.empty:
        return None
    today = pd.Timestamp.now(tz="Asia/Kolkata").normalize().tz_localize(None)
    sub = master_df[
        (master_df["exch_seg"] == oex)
        & (master_df["name"] == name)
        & (master_df["instrumenttype"] == "OPTIDX")
        & (master_df["symbol"].str.endswith(ot))
        & (master_df["exp_dt"] >= today)
    ].copy()
    if sub.empty:
        return None
    n_exp = sub["exp_dt"].min()
    sub = sub[sub["exp_dt"] == n_exp].copy()
    atm = round(spot / step) * step
    if ot == "CE":
        sub = sub[(sub["strike_val"] >= atm) & (sub["strike_val"] <= atm + 5 * step)].sort_values("strike_val")
    else:
        sub = sub[(sub["strike_val"] <= atm) & (sub["strike_val"] >= atm - 5 * step)].sort_values("strike_val", ascending=False)
    for _, row in sub.iterrows():
        od = get_ltp(oex, row["symbol"], row["token"])
        if od and 10.0 <= od["ltp"] <= 55.0:
            return (row["symbol"], od["ltp"], n_exp)
    return None

if "sig_log" not in st.session_state:
    st.session_state["sig_log"] = []
# --- 5/5 OI સ્કોર અને Auto Watchlist માટેના નવા ફંક્શન્સ ---
def get_oi_data(oex, name, spot, step):
    if master_df.empty:
        return 0, 0, "ડેટા ઉપલબ્ધ નથી"
    today = datetime.now().strftime("%Y-%m-%d")
    sub = master_df[
        (master_df["exch_seg"] == oex)
        & (master_df["name"] == name)
        & (master_df["instrumenttype"] == "OPTIDX")
        & (master_df["exp_dt"] >= today)
    ].copy()
    if sub.empty:
        return 0, 0, "એક્સપાયરી ડેટા નથી"
    
    n_exp = sub["exp_dt"].min()
    atm = round(spot / step) * step
    strikes = [atm - step, atm, atm + step]
    sub = sub[(sub["exp_dt"] == n_exp) & (sub["strike_val"].isin(strikes))]
    
    ce_oi, pe_oi = 0, 0
    for _, row in sub.iterrows():
        od = get_ltp(oex, row["symbol"], row["token"])
        if od:
            oi_val = float(od.get("opninterest", od.get("oi", 0)) or 0)
            if row["symbol"].endswith("CE"):
                ce_oi += oi_val
            elif row["symbol"].endswith("PE"):
                pe_oi += oi_val

    if pe_oi > ce_oi:
        msg = f"🟢 તેજીના સંકેત (Bullish): PE OI ({int(pe_oi):,}) > CE OI ({int(ce_oi):,}) — સપોર્ટ મજબૂત છે, CALL (CE) બાજુ જોવું."
    elif ce_oi > pe_oi:
        msg = f"🔴 મંદીના સંકેત (Bearish): CE OI ({int(ce_oi):,}) > PE OI ({int(pe_oi):,}) — રેઝિસ્ટન્સ મજબૂત છે, PUT (PE) બાજુ જોવું."
    else:
        msg = "⚪ માર્કેટ સાઈડવેઝ છે: CE અને PE OI લગભગ સરખા છે."
        
    return ce_oi, pe_oi, msg

def get_auto_watchlist():
    watch_stocks = [
        ("RELIANCE", "NSE", "2885"),
        ("HDFCBANK", "NSE", "1333"),
        ("ICICIBANK", "NSE", "4963"),
        ("INFY", "NSE", "1594"),
        ("TCS", "NSE", "11536"),
        ("SBIN", "NSE", "3045"),
        ("TATAMOTORS", "NSE", "3456"),
        ("AXISBANK", "NSE", "5900")
    ]
    strong_list = []
    for sym, exch, tok in watch_stocks:
        d = get_ltp(exch, f"{sym}-EQ", tok)
        if d and d.get("close", 0) > 0:
            ltp = d["ltp"]
            close = d["close"]
            chg_pct = ((ltp - close) / close) * 100
            if abs(chg_pct) >= 1.2:
                trend = "🟢 તેજી (Bullish)" if chg_pct > 0 else "🔴 મંદી (Bearish)"
                strong_list.append({
                    "સ્ટોક (Stock)": sym,
                    "ભાવ (LTP)": f"₹{ltp:.2f}",
                    "ફેરફાર (%)": f"{chg_pct:+.2f}%",
                    "ટ્રેન્ડ (Trend)": trend
                })

    return pd.DataFrame(strong_list)

ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
st.header(f"iPro Trader 5/5 Option Radar ({ist_now.strftime('%I:%M:%S %p')})")
vix_d = get_ltp("NSE", "INDIA VIX", "26017")
vix_pct = 0.0
if vix_d and vix_d["close"] > 0:
    vix_pct = ((vix_d["ltp"] - vix_d["close"]) / vix_d["close"]) * 100
vix_txt = f" | India VIX: {vix_d['ltp']:.2f} ({vix_pct:+.2f}%)" if vix_d else ""
st.caption(vix_txt)

# --- 5/5 OI સ્કોર અને ઇન્ડેક્સ સિગ્નલ સેક્શન ---
st.markdown("---")
st.subheader("📊 5/5 Index Option Radar & OI Score")

indices = [
    ("NIFTY", "NSE", "26000", "NFO", 50),
    ("BANKNIFTY", "NSE", "26009", "NFO", 100),
    ("FINNIFTY", "NSE", "26037", "NFO", 50),
    ("MIDCPNIFTY", "NSE", "26074", "NFO", 25)
]

cols = st.columns(2)
for idx, (name, exch, tok, oex, step) in enumerate(indices):
    d = get_ltp(exch, name, tok)
    if d and d.get("close", 0) > 0:
        spot = d["ltp"]
        close = d["close"]
        chg = ((spot - close) / close) * 100
        
        # 4 પોઈન્ટ ટેકનિકલ સ્કોર + 1 પોઈન્ટ OI સ્કોર = કુલ 5/5 સ્કોર
        score = 0
        if abs(chg) >= 0.25: score += 1
        if abs(chg) >= 0.50: score += 1
        if (chg > 0 and vix_pct <= 2.0) or (chg < 0 and vix_pct >= -2.0): score += 1
        if abs(spot - close) >= (step * 0.5): score += 1
        
        ce_oi, pe_oi, oi_msg = get_oi_data(oex, name, spot, step)
        
        # 5મો પોઈન્ટ (OI Confirmation)
        if chg >= 0 and pe_oi > ce_oi:
            score += 1
            sig = "🟢 CALL (CE)"
        elif chg < 0 and ce_oi > pe_oi:
            score += 1
            sig = "🔴 PUT (PE)"
        else:
            sig = "⚪ WAIT / SIDEWAYS"
            
        with cols[idx % 2]:
            st.markdown(f"**{name}**: ₹{spot:,.2f} ({chg:+.2f}%)")
            st.markdown(f"**સ્કોર: {score} / 5** | સિગ્નલ: **{sig}**")
            st.caption(oi_msg)
            st.markdown("---")

# --- Auto Watchlist (મંથલી એક્સપાયરી સ્ટ્રોંગ સ્ટોક્સ) ---
st.subheader("🔥 Auto Watchlist (મંથલી એક્સપાયરી સ્ટ્રોંગ સ્ટોક્સ)")
wl_df = get_auto_watchlist()
if not wl_df.empty:
    st.dataframe(wl_df, use_container_width=True, hide_index=True)
else:
    st.info("હાલમાં કોઈ સ્ટોકમાં 1.2% થી વધુ સ્ટ્રોંગ મુવમેન્ટ નથી.")
