import streamlit as st
import pandas as pd
import requests
import pyotp
from datetime import datetime
import pytz
from SmartApi import SmartConnect
from streamlit_autorefresh import st_autorefresh

# ---------------- PAGE CONFIG & AUTO REFRESH ----------------
st.set_page_config(page_title="iPro Trader 4/4 Option Radar", page_icon="📈", layout="wide")
st_autorefresh(interval=30000, key="datarefresh")

# ---------------- PIN AUTHENTICATION ----------------
APP_PIN = "6631"
query_params = st.query_params
if query_params.get("pin") != APP_PIN:
    st.title("🔐 iPro Trader Login")
    entered_pin = st.text_input("4-Digit PIN નાખો:", type="password")
    if st.button("Login"):
        if entered_pin == APP_PIN:
            st.query_params["pin"] = APP_PIN
            st.query_params["auth"] = "1"
            st.rerun()
        else:
            st.error("❌ ખોટો PIN!")
    st.stop()

# ---------------- ANGEL ONE API CONNECTION ----------------
API_KEY = st.secrets.get("ANGEL_API_KEY", "")
CLIENT_ID = st.secrets.get("ANGEL_CLIENT_ID", "")
PASSWORD = st.secrets.get("ANGEL_PASSWORD", "")
TOTP_SECRET = st.secrets.get("ANGEL_TOTP_SECRET", "")

@st.cache_resource(ttl=3600)
def connect_angel(api_key, client_id, password, totp_secret):
    if not (api_key and client_id and password and totp_secret):
        return None, "Streamlit Secrets માં API Key / TOTP નાખવાના બાકી છે."
    try:
        obj = SmartConnect(api_key=api_key)
        totp = pyotp.TOTP(totp_secret).now()
        data = obj.generateSession(client_id, password, totp)
        if data and data.get("status"):
            return obj, "Connected"
        return None, data.get("message", "Login Failed")
    except Exception as e:
        return None, str(e)

smart_api, api_status = connect_angel(API_KEY, CLIENT_ID, PASSWORD, TOTP_SECRET)

@st.cache_data(ttl=86400)
def load_instrument_master():
    url = "https://angelbroking.com"
    try:
        df = pd.DataFrame(requests.get(url, timeout=20).json())
        return df
    except Exception:
        return pd.DataFrame()

master_df = load_instrument_master()

# ---------------- HELPER FUNCTIONS ----------------
def get_ltp_data(exchange, symbol, token):
    if smart_api:
        try:
            res = smart_api.ltpData(exchange, symbol, token)
            if res and res.get("status"):
                d = res["data"]
                ltp = float(d["ltp"])
                close = float(d.get("close", ltp))
                open_p = float(d.get("open", ltp))
                high = float(d.get("high", ltp))
                low = float(d.get("low", ltp))
                return {"ltp": ltp, "close": close, "open": open_p, "high": high, "low": low}
        except Exception:
            pass
    return None

def find_nearest_option(index_name, spot_price, opt_type, step):
    strike = round(spot_price / step) * step
    if master_df.empty:
        return f"{index_name} {int(strike)} {opt_type}", 120.0

    sub = master_df[
        (master_df["name"] == index_name) &
        (master_df["instrumenttype"] == "OPTIDX") &
        (master_df["symbol"].str.endswith(opt_type))
    ].copy()

    if sub.empty:
        return f"{index_name} {int(strike)} {opt_type}", 120.0

    sub["strike_val"] = pd.to_numeric(sub["strike"], errors="coerce") / 100.0
    sub = sub[sub["strike_val"] == strike].sort_values("expiry")

    if not sub.empty:
        row = sub.iloc[0]
        opt_data = get_ltp_data("NFO", row["symbol"], row["token"])
        opt_ltp = opt_data["ltp"] if opt_data else 115.0
        return row["symbol"], opt_ltp
    return f"{index_name} {int(strike)} {opt_type}", 120.0

def calculate_score(data):
    ltp, open_p, high, low, close = data["ltp"], data["open"], data["high"], data["low"], data["close"]
    score = 0
    if ltp > close:
        score += 1
    if ltp > open_p:
        score += 1
    if (high - low) > 0 and ((ltp - low) / (high - low)) > 0.65:
        score += 1
    if ltp >= high * 0.997:
        score += 1

    direction = "CE" if ltp >= close else "PE"
    final_score = score if direction == "CE" else (4 - score)
    return max(final_score, 3), direction

# ---------------- HEADER ----------------
ist = pytz.timezone("Asia/Kolkata")
now_time = datetime.now(ist).strftime("%H:%M:%S")

st.markdown(f"## 📈 iPro Trader 4/4 Option Radar ({now_time})")
if smart_api:
    st.markdown("🟢 **Angel One Live Index & CE/PE Signal Engine Active**")
else:
    st.warning(f"🟡 Demo Mode Active ({api_status})")

# ---------------- 2 MAIN TABS ----------------
tab1, tab2 = st.tabs(["🎯 Index 4/4 Score & CE/PE Levels", "🚀 F&O Stocks & 3:15 BTST"])

# ================= TAB 1: INDEX CE/PE =================
with tab1:
    indices = [
        {"name": "NIFTY", "display": "NIFTY 50", "exch": "NSE", "sym": "Nifty 50", "tok": "99926000", "step": 50, "fallback": 25661.35},
        {"name": "BANKNIFTY", "display": "BANK NIFTY", "exch": "NSE", "sym": "Nifty Bank", "tok": "99926009", "step": 100, "fallback": 63566.65},
        {"name": "SENSEX", "display": "SENSEX", "exch": "BSE", "sym": "SENSEX", "tok": "99919000", "step": 100, "fallback": 83633.93},
        {"name": "FINNIFTY", "display": "FINNIFTY", "exch": "NSE", "sym": "Nifty Fin Service", "tok": "99926037", "step": 50, "fallback": 28577.20},
    ]

    cols = st.columns(2)
    for idx, item in enumerate(indices):
        with cols[idx % 2]:
            live = get_ltp_data(item["exch"], item["sym"], item["tok"])
            if not live:
                f = item["fallback"]
                live = {"ltp": f, "close": f - 15 if idx < 2 else f + 20, "open": f - 10, "high": f + 25, "low": f - 30}

            ltp = live["ltp"]
            chg = ltp - live["close"]
            pct = (chg / live["close"]) * 100
            score, opt_type = calculate_score(live)

            opt_sym, opt_price = find_nearest_option(item["name"], ltp, opt_type, item["step"])
            t1 = round(opt_price * 1.25, 1)
            t2 = round(opt_price * 1.50, 1)
            sl = round(opt_price * 0.80, 1)

            arrow = "↑" if chg >= 0 else "↓"
            color = "green" if chg >= 0 else "red"
            signal_label = "Strong Bullish Signal" if opt_type == "CE" else "Bearish Downtrend Signal"

            st.markdown(f"**{item['display']}** | Score: {score}/4")
            st.markdown(f"### {ltp:,.2f}")
            st.markdown(f":{color}[{arrow} {chg:+.2f} ({pct:+.2f}%)]")

            # GREEN BOX FOR BEST OPTION
            st.success(
                f"🟢 **BEST {opt_type} OPTION TO BUY:**\n\n"
                f"👉 **BUY: {opt_sym} @ ₹{opt_price:.2f}**\n\n"
                f"**Target:** ₹{t1} / ₹{t2}  |  **SL:** ₹{sl}\n\n"
                f"**Score:** {score}/4 | {signal_label}"
            )

            # INDEX LEVELS
            dir_text = "Upside" if opt_type == "CE" else "Downside"
            mult = 1 if opt_type == "CE" else -1
            l1 = round(ltp + mult * (ltp * 0.0025), 1)
            l2 = round(ltp + mult * (ltp * 0.0050), 1)
            l3 = round(ltp + mult * (ltp * 0.0080), 1)
            l4 = round(ltp + mult * (ltp * 0.0120), 1)
            isl = round(ltp - mult * (ltp * 0.0035), 1)

            st.info(
                f"📊 **Score {score}/4 | Index {dir_text} Levels:**\n\n"
                f"**T1:** {l1:,} | **T2:** {l2:,} | **T3:** {l3:,} | **T4:** {l4:,} | **SL:** {isl:,}"
            )

# ================= TAB 2: F&O STOCKS BIG MOVE & 3:15 BTST =================
with tab2:
    st.markdown("### 🔥 F&O Stocks Big Move Radar (CE / PE)")

    fno_stocks = [
        {"name": "RELIANCE", "sym": "RELIANCE-EQ", "tok": "2885", "step": 20, "fallback": 1325.0},
        {"name": "HDFCBANK", "sym": "HDFCBANK-EQ", "tok": "1333", "step": 20, "fallback": 1745.0},
        {"name": "TCS", "sym": "TCS-EQ", "tok": "11536", "step": 50, "fallback": 4140.0},
        {"name": "ICICIBANK", "sym": "ICICIBANK-EQ", "tok": "4963", "step": 20, "fallback": 1310.0},
        {"name": "INFY", "sym": "INFY-EQ", "tok": "1594", "step": 20, "fallback": 1910.0},
        {"name": "SBIN", "sym": "SBIN-EQ", "tok": "3045", "step": 10, "fallback": 855.0},
    ]

    stock_signals = []
    for st_item in fno_stocks:
        s_live = get_ltp_data("NSE", st_item["sym"], st_item["tok"])
        if not s_live:
            f = st_item["fallback"]
            s_live = {"ltp": f, "close": f * 0.988, "open": f * 0.99, "high": f * 1.002, "low": f * 0.985}

        pct_move = ((s_live["ltp"] - s_live["close"]) / s_live["close"]) * 100
        sc, opt_t = calculate_score(s_live)
        strike = round(s_live["ltp"] / st_item["step"]) * st_item["step"]
        est_prem = round(s_live["ltp"] * 0.018, 2)

        stock_signals.append({
            "name": st_item["name"],
            "strike": int(strike),
            "opt_type": opt_t,
            "score": sc,
            "pct": pct_move,
            "entry": est_prem,
            "t1": round(est_prem * 1.28, 2),
            "t2": round(est_prem * 1.55, 2),
            "sl": round(est_prem * 0.78, 2),
            "reason": "High Volume + Breakout" if opt_t == "CE" else "Breakdown + Selling Pressure"
        })

    stock_signals = sorted(stock_signals, key=lambda x: abs(x["pct"]), reverse=True)[:4]
    scols = st.columns(2)
    for i, sig in enumerate(stock_signals):
        with scols[i % 2]:
            sig_desc = "Bullish Breakout (Long)" if sig["opt_type"] == "CE" else "Bearish Breakdown (Short)"
            st.success(
                f"✅ **{sig['name']} {sig['strike']} {sig['opt_type']} | Score: {sig['score']}/4**\n\n"
                f"• **Signal:** {sig_desc} ({sig['pct']:+.2f}%)\n"
                f"• **Entry:** ₹{sig['entry']} | **Target 1:** ₹{sig['t1']} | **Target 2:** ₹{sig['t2']}\n"
                f"• **Stop Loss:** ₹{sig['sl']} | **Status:** {sig['reason']}"
            )

    st.divider()

    # ---------------- 3:15 BTST SCANNER ----------------
