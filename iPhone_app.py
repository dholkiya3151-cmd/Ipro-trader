import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import datetime
import calendar
import pytz
import requests
from streamlit_autorefresh import st_autorefresh

# --- PAGE CONFIG ---
st.set_page_config(page_title="iPro Trader Pro", page_icon="📈", layout="wide")

# --- CUSTOM STYLING ---
st.markdown("""
<style>
    .block-container { padding-top: 1rem; padding-bottom: 2rem; }
    .sideways-red {
        background-color: #3d0f0f;
        color: #ff4b4b;
        padding: 15px;
        border-radius: 10px;
        border: 2px solid #ff4b4b;
        text-align: center;
        font-weight: bold;
        font-size: 18px;
        margin: 10px 0;
    }
    .target-box {
        background-color: #112233;
        padding: 12px;
        border-radius: 8px;
        border-left: 5px solid #00cc66;
        margin: 8px 0;
    }
</style>
""", unsafe_allow_html=True)

# --- PIN LOGIN (NO RESET ON REFRESH) ---
CORRECT_PIN = "1234"
if "authenticated" not in st.session_state:
    st.session_state.authenticated = (st.query_params.get("auth") == "ok")

if not st.session_state.authenticated:
    st.title("🔐 iPro Trader Login")
    pin_input = st.text_input("4-અંકનો PIN દાખલ કરો:", type="password", max_chars=4)
    if st.button("Unlock App", use_container_width=True):
        if pin_input == CORRECT_PIN:
            st.session_state.authenticated = True
            st.query_params["auth"] = "ok"
            st.rerun()
        else:
            st.error("❌ ખોટો PIN! ફરી પ્રયાસ કરો.")
    st.stop()

# --- AUTO REFRESH (15 SECONDS) ---
st_autorefresh(interval=15000, key="datarefresh")

# --- TIME & HEADER ---
ist = pytz.timezone('Asia/Kolkata')
now_ist = datetime.datetime.now(ist)
st.title("📱 iPro Trader Pro (Live)")
st.caption(f"⏱️ છેલ્લું અપડેટ: {now_ist.strftime('%I:%M:%S %p')} | ઓટો-રિફ્રેશ: 15 સેકન્ડ")

# --- INDEX & TIMEFRAME CONFIG ---
INDEX_MAP = {
    "NIFTY 50": {"ticker": "^NSEI", "nse_sym": "NIFTY", "step": 50, "expiry_day": 3},
    "BANK NIFTY": {"ticker": "^NSEBANK", "nse_sym": "BANKNIFTY", "step": 100, "expiry_day": 2},
    "FINNIFTY": {"ticker": "NIFTY_FIN_SERVICE.NS", "nse_sym": "FINNIFTY", "step": 50, "expiry_day": 1},
    "MIDCAP NIFTY": {"ticker": "NIFTY_MID_SELECT.NS", "nse_sym": "MIDCPNIFTY", "step": 25, "expiry_day": 0},
    "SENSEX": {"ticker": "^BSESN", "nse_sym": "SENSEX", "step": 100, "expiry_day": 4},
    "BANKEX": {"ticker": "BSE-BANK.BO", "nse_sym": "BANKEX", "step": 100, "expiry_day": 0}
}

TF_MAP = {
    "1m": ("1m", "1d"),
    "3m": ("2m", "1d"),
    "5m": ("5m", "5d"),
    "10m": ("15m", "5d"),
    "15m": ("15m", "5d"),
    "30m": ("30m", "1mo"),
    "1h": ("60m", "1mo"),
    "1d": ("1d", "6mo")
}

# --- EXPIRY HELPER ---
def get_expiry_status(idx_name):
    today = now_ist.date()
    weekday = today.weekday()
    target_day = INDEX_MAP[idx_name]["expiry_day"]
    if weekday == target_day:
        return "🚨 TODAY IS EXPIRY! (Hero-Zero & 3:15 Big Move Alert)"
    days_left = (target_day - weekday) % 7
    return f"⏳ Expiry ને {days_left} દિવસ બાકી છે."

# --- LIVE OPTION & PCR HELPER ---
@st.cache_data(ttl=20)
def get_nse_option_and_pcr(nse_sym, strike, opt_type, spot_price):
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept-Language": "en-US,en;q=0.9"
        }
        session = requests.Session()
        session.get("https://nseindia.com", headers=headers, timeout=4)
        url = f"https://nseindia.com{nse_sym}"
        r = session.get(url, headers=headers, timeout=5)
        if r.status_code == 200:
            data = r.json()
            records = data["records"]["data"]
            tot_ce_oi = data["filtered"]["CE"]["totOI"]
            tot_pe_oi = data["filtered"]["PE"]["totOI"]
            pcr = round(tot_pe_oi / tot_ce_oi, 2) if tot_ce_oi > 0 else 1.0
            for item in records:
                if item.get("strikePrice") == strike and opt_type in item:
                    ltp = item[opt_type].get("lastPrice", 0)
                    if ltp and ltp > 0:
                        return round(ltp, 1), "Live NSE", pcr
    except Exception:
        pass
    est_price = round(max(15.0, spot_price * 0.0045), 1)
    return est_price, "Estimated", None

# --- INDIA VIX ---
@st.cache_data(ttl=60)
def get_india_vix():
    try:
        vix_df = yf.download("^INDIAVIX", period="2d", interval="1d", progress=False)
        if isinstance(vix_df.columns, pd.MultiIndex):
            vix_df.columns = vix_df.columns.get_level_values(0)
        if not vix_df.empty:
            return round(float(vix_df["Close"].iloc[-1]), 2)
    except Exception:
        pass
    return 14.50

# --- MOMENTUM & SIDEWAYS ANALYZER ---
@st.cache_data(ttl=15)
def analyze_momentum(ticker, tf_tuple):
    interval, period = tf_tuple
    try:
        df = yf.download(ticker, period=period, interval=interval, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if df.empty or len(df) < 25:
            return None

        close = df["Close"]
        high = df["High"]
        low = df["Low"]

        ema9 = close.ewm(span=9, adjust=False).mean()
        ema21 = close.ewm(span=21, adjust=False).mean()

        delta = close.diff()
        gain = delta.where(delta > 0, 0.0).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0.0)).rolling(14).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        cur_rsi = round(float(rsi.iloc[-1]), 1) if not np.isnan(rsi.iloc[-1]) else 50.0

        sma20 = close.rolling(20).mean()
        std20 = close.rolling(20).std()
        bb_width = ((sma20 + 2 * std20) - (sma20 - 2 * std20)) / sma20
        cur_bb = float(bb_width.iloc[-1])
        avg_bb = float(bb_width.tail(20).mean())
        is_squeeze = cur_bb < (avg_bb * 0.80)

        last_price = float(close.iloc[-1])
        prev_close = float(close.iloc[-2])
        pct_change = round(((last_price - prev_close) / prev_close) * 100, 2)

        recent_range = float(high.tail(10).max() - low.tail(10).min())
        range_pct = (recent_range / last_price) * 100

        sideways_score = 0
        if abs(float(ema9.iloc[-1]) - float(ema21.iloc[-1])) / last_price < 0.0012:
            sideways_score += 35
        if 44 <= cur_rsi <= 56:
            sideways_score += 35
        if range_pct < 0.35:
            sideways_score += 30

        is_sideways = sideways_score >= 65

        if is_sideways:
            signal = "WAIT (SIDEWAYS)"
        elif float(ema9.iloc[-1]) > float(ema21.iloc[-1]) and cur_rsi > 54:
            signal = "CE"
        elif float(ema9.iloc[-1]) < float(ema21.iloc[-1]) and cur_rsi < 46:
            signal = "PE"
        else:
            signal = "WAIT (SIDEWAYS)"

        strength = min(100, int(abs(cur_rsi - 50) * 2.5 + abs(pct_change) * 15))
        return {
            "price": round(last_price, 2),
            "prev_close": round(prev_close, 2),
            "pct_change": pct_change,
            "rsi": cur_rsi,
            "signal": signal,
            "sideways_score": sideways_score,
            "is_sideways": is_sideways,
            "is_squeeze": is_squeeze,
            "strength": strength
        }
    except Exception:
        return None

# --- TOP CONTROLS ---
c1, c2 = st.columns(2)
with c1:
    selected_index = st.selectbox("📊 Index પસંદ કરો:", list(INDEX_MAP.keys()))
with c2:
    selected_tf_label = st.selectbox("⏱️ Timeframe પસંદ કરો:", list(TF_MAP.keys()), index=2)

vix_val = get_india_vix()

# --- EXPIRY STATUS BANNER ---
expiry_msg = get_expiry_status(selected_index)
if "TODAY IS" in expiry_msg:
    st.error(f"**{selected_index}:** {expiry_msg}")
else:
    st.info(f"**{selected_index}:** {expiry_msg}")

# --- 2 CLEAN SECTIONS ---
mode = st.radio(
    "વિભાગ પસંદ કરો:",
    ["🔥 Index & Big Move (4 Targets)", "📈 F&O Stocks & 3:15 BTST"],
    horizontal=True
)

if mode == "🔥 Index & Big Move (4 Targets)":
    idx_info = INDEX_MAP[selected_index]
    yf_tf = TF_MAP[selected_tf_label]
    res = analyze_momentum(idx_info["ticker"], yf_tf)

    if res:
        step = idx_info["step"]
        atm_strike = round(res["price"] / step) * step
        opt_type = res["signal"] if res["signal"] in ["CE", "PE"] else "CE"
        is_exp = "TODAY IS" in expiry_msg

        opt_price, source_tag, live_pcr = get_nse_option_and_pcr(
            idx_info["nse_sym"], atm_strike, opt_type, res["price"]
        )

        display_pcr = live_pcr if live_pcr is not None else 1.0
        pcr_mood = "Bullish (CE)" if display_pcr >= 1.0 else "Bearish (PE)"
        vix_mood = "High Move 🔥" if vix_val >= 15 else "Normal"

        m1, m2, m3 = st.columns(3)
        diff = res["price"] - res["prev_close"]
        m1.metric(f"{selected_index}", f"{res['price']}", f"{diff:.2f} ({res['pct_change']}%)")
        m2.metric("India VIX", f"{vix_val:.2f}", vix_mood)
        m3.metric("PCR (Mood)", f"{display_pcr}", pcr_mood)

        st.write(f"**⏸️ Sideways Meter:** {res['sideways_score']}% (RSI: {res['rsi']})")
        st.progress(res["sideways_score"] / 100)

        if res["is_sideways"] or res["signal"] == "WAIT (SIDEWAYS)":
            st.markdown('<div class="sideways-red">🛑 માર્કેટ અત્યારે SIDEWAYS છે — નવો ટ્રેડ ટાળો (No Trade Zone)</div>', unsafe_allow_html=True)
        else:
            step_gain = round(opt_price * (0.15 if is_exp else 0.12), 1)
            sl_price = round(opt_price * 0.85, 1)
            t1 = round(opt_price + step_gain, 1)
            t2 = round(opt_price + (step_gain * 2), 1)
            t3 = round(opt_price + (step_gain * 3), 1)
            t4 = round(opt_price + (step_gain * 4), 1)

            if opt_type == "CE":
                st.success(f"**🚀 ADVANCE CALL (CE) SIGNAL — {selected_index} {atm_strike} CE**")
            else:
