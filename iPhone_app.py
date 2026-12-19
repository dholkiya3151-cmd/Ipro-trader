import streamlit as st
import pandas as pd
import requests
import pyotp
import pytz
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

ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
st.header(f"iPro Trader 5/5 Option Radar ({ist_now.strftime('%I:%M:%S %p')})")
vix_d = get_ltp("NSE", "INDIA VIX", "26017")
vix_txt = f" | India VIX: {vix_d['ltp']:.2f}" if vix_d else ""
st.write(f"Angel One Live | {len(fno_eq_df)} F&O Stocks | {api_status}{vix_txt}")

tab1, tab2 = st.tabs(["Index 5/5 & Levels", "⭐ Auto Watchlist & F&O 5/5"])

st.markdown("""
    <style>
    .block-container {padding-top: 1rem !important; padding-bottom: 1rem !important;}
    h2 {font-size: 1.2rem !important; margin-bottom: 0.2rem !important;}
    h3 {font-size: 0.95rem !important; margin-top: 0.2rem !important; margin-bottom: 0.2rem !important;}
    div[data-testid="stAlert"] {padding: 0.35rem 0.6rem !important; margin-bottom: 0.3rem !important;}
    div[data-testid="stExpander"] summary {padding: 0.3rem 0.5rem !important; font-size: 0.85rem !important;}
    </style>
""", unsafe_allow_html=True)

@st.cache_data(ttl=60)
def get_fno_snapshot():
    if not smart_api or fno_eq_df.empty:
        return []
    tmap = dict(zip(fno_eq_df["token"].astype(str), fno_eq_df["name"]))
    toks = list(tmap.keys())
    res = []
    for k in range(0, len(toks), 50):
        try:
            r = smart_api.getMarketData("FULL", {"NSE": toks[k:k+50]})
            if r and r.get("status") and r.get("data"):
                for it in r["data"]["fetched"]:
                    nm = tmap.get(str(it.get("symbolToken")))
                    ltp, cl = float(it.get("ltp", 0)), float(it.get("close", 0))
                    op, hi, lo = float(it.get("open", ltp)), float(it.get("high", ltp)), float(it.get("low", ltp))
                    if nm and ltp > 0 and cl > 0:
                        res.append((nm, str(it.get("symbolToken")), ltp, cl, op, hi, lo))
        except Exception:
            continue
    return res

with tab1:
    tf_choice = st.radio("Timeframe:", ["5 Min", "15 Min"], horizontal=True)
    tf_map = {"5 Min": "FIVE_MINUTE", "15 Min": "FIFTEEN_MINUTE"}
    sel_tf = tf_map[tf_choice]
    spots = {}
    idx_list = [
        ("NIFTY", "NIFTY", "NSE", "Nifty 50", "99926000", 50, "NFO"),
        ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000", 100, "BFO"),
        ("BANKNIFTY", "BANKNIFTY", "NSE", "Nifty Bank", "99926009", 100, "NFO"),
        ("FINNIFTY", "FINNIFTY", "NSE", "Nifty Fin Service", "99926037", 50, "NFO"),
        ("MIDCPNIFTY", "MIDCPNIFTY", "NSE", "NIFTY MID SELECT", "99926074", 25, "NFO"),
    ]
    row1 = st.columns(3)
    row2 = st.columns(3)
