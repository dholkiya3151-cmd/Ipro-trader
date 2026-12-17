import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import datetime
import pytz
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh

# --- PAGE CONFIG ---
st.set_page_config(page_title="iPro Trader", page_icon="📈", layout="wide")

# --- CUSTOM MOBILE STYLING ---
st.markdown("""
    <style>
    .block-container { padding-top: 0.8rem; padding-bottom: 1.5rem; padding-left: 0.8rem; padding-right: 0.8rem; }
    .stAlert { padding: 0.75rem; border-radius: 10px; margin-bottom: 0.6rem; }
    div[data-testid="stMetricValue"] { font-size: 1.25rem; }
    </style>
""", unsafe_allow_html=True)

# --- 4-DIGIT PIN LOGIN (URL ?pin=6631 સપોર્ટ સાથે) ---
SECRET_PIN = "6631"
url_pin = st.query_params.get("pin", "")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = (url_pin == SECRET_PIN)

if not st.session_state.authenticated:
    st.title("🔐 iPro Trader Security")
    pin = st.text_input("4-અંકનો PIN નાખો:", type="password", max_chars=4)
    if st.button("Login", use_container_width=True):
        if pin == SECRET_PIN:
            st.session_state.authenticated = True
            st.query_params["pin"] = SECRET_PIN
            st.rerun()
        else:
            st.error("❌ ખોટો PIN છે! ફરી પ્રયત્ન કરો.")
    st.stop()

# --- AUTO REFRESH (દર 30 સેકન્ડે) ---
st_autorefresh(interval=30000, key="auto_refresh_timer")

# --- TIMEZONE & HEADER ---
ist = pytz.timezone('Asia/Kolkata')
now_ist = datetime.datetime.now(ist)

st.title("📱 iPro Trader")
st.caption(f"🕒 Live IST: {now_ist.strftime('%d %b %Y, %I:%M:%S %p')} | Auto-Refresh: 30s")

if st.button("🔄 Refresh Live Data", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

# --- HELPER FUNCTIONS ---
@st.cache_data(ttl=25)
def get_stock_data(ticker, interval="15m", period="5d"):
    try:
        df = yf.download(ticker, interval=interval, period=period, progress=False)
        if df is None or df.empty:
            return pd.DataFrame()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna(subset=['Close'])
        return df
    except Exception:
        return pd.DataFrame()

def calculate_indicators(df):
    if df is None or df.empty or len(df) < 25:
        return None
    df = df.copy()
    df['EMA9'] = df['Close'].ewm(span=9, adjust=False).mean()
    df['EMA21'] = df['Close'].ewm(span=21, adjust=False).mean()
    
    # RSI 14
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = 100 - (100 / (1 + rs))
    df['RSI'] = df['RSI'].fillna(50)
    
    # Bollinger Bands (20, 2)
    df['BB_Mid'] = df['Close'].rolling(window=20).mean()
    df['BB_Std'] = df['Close'].rolling(window=20).std()
    df['BB_Upper'] = df['BB_Mid'] + (2 * df['BB_Std'])
    df['BB_Lower'] = df['BB_Mid'] - (2 * df['BB_Std'])
    return df

def get_option_strike(price, step):
    return int(round(price / step) * step)

def estimate_option_price(spot, strike, is_index=False):
    base = spot * (0.0065 if is_index else 0.022)
    diff = abs(spot - strike)
    premium = max(base - (diff * 0.35), spot * 0.002)
    return round(premium, 1)

def get_4_targets(opt_price):
    step_gain = round(opt_price * 0.20, 1)
    sl_price = round(opt_price * 0.85, 1)
    t1 = round(opt_price + step_gain, 1)
    t2 = round(opt_price + (step_gain * 2), 1)
    t3 = round(opt_price + (step_gain * 3), 1)
    t4 = round(opt_price + (step_gain * 4), 1)
    return sl_price, t1, t2, t3, t4

# --- TOP MARKET PULSE (બંને ભાગમાં ઉપર દેખાશે) ---
indices = {
    "NIFTY 50": "^NSEI",
    "BANK NIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS"
}

cols = st.columns(2)
for idx, (name, sym) in enumerate(indices.items()):
    df_idx = get_stock_data(sym, interval="1d", period="5d")
    with cols[idx % 2]:
        if not df_idx.empty and len(df_idx) >= 2:
            curr = float(df_idx['Close'].iloc[-1])
            prev = float(df_idx['Close'].iloc[-2])
            chg = curr - prev
            pct = (chg / prev) * 100
            st.metric(name, f"{curr:,.1f}", f"{chg:+.1f} ({pct:+.2f}%)")
        else:
            st.metric(name, "Loading...", "0.0%")

st.divider()

# --- 2 MAIN PARTS NAVIGATION (રિફ્રેશ વખતે પણ સિલેક્શન જળવાઈ રહેશે) ---
selected_part = st.radio(
    "વિભાગ પસંદ કરો:",
    ["1️⃣ Index & Big Move (4 Targets)", "2️⃣ F&O Stocks & 3:15 BTST"],
    horizontal=True,
    label_visibility="collapsed"
)

st.divider()

# ==============================================================================
# PART 1: INDEX & BIG MOVE (4 TARGETS) + LIVE CHART
# ==============================================================================
if selected_part == "1️⃣ Index & Big Move (4 Targets)":
    st.subheader("📊 Index & Big Move (4 Targets)")

    c1, c2 = st.columns(2)
    with c1:
        sel_index = st.selectbox("Index:", ["NIFTY 50", "BANK NIFTY", "SENSEX", "FINNIFTY"])
    with c2:
        sel_tf = st.selectbox("Timeframe:", ["15m", "5m", "30m", "1h"])

    idx_map = {
        "NIFTY 50": ("^NSEI", 50, "NSE:NIFTY"),
        "BANK NIFTY": ("^NSEBANK", 100, "NSE:BANKNIFTY"),
        "SENSEX": ("^BSESN", 100, "BSE:SENSEX"),
        "FINNIFTY": ("NIFTY_FIN_SERVICE.NS", 50, "NSE:CNXFINANCE")
    }

    sym, step, tv_sym = idx_map[sel_index]
    df_main = calculate_indicators(get_stock_data(sym, interval=sel_tf, period="5d"))

    if df_main is not None:
        last = df_main.iloc[-1]
        prev = df_main.iloc[-2]
        spot = float(last['Close'])
        chg = spot - float(prev['Close'])
        ema9 = float(last['EMA9'])
        ema21 = float(last['EMA21'])
        rsi = float(last['RSI'])
        bb_mid = float(last['BB_Mid'])

        # CE & PE Score (4 માંથી)
        ce_score = sum([spot > ema9, ema9 > ema21, rsi > 52, spot > bb_mid])
        pe_score = sum([spot < ema9, ema9 < ema21, rsi < 48, spot < bb_mid])

        atm_strike = get_option_strike(spot, step)
        ce_rate = estimate_option_price(spot, atm_strike, True)
        pe_rate = estimate_option_price(spot, atm_strike, True)

        st.markdown(f"**{sel_index}:** `{spot:,.1f}` ({chg:+.1f}) | **RSI:** `{rsi:.1f}` | **EMA9:** `{ema9:,.1f}` | **EMA21:** `{ema21:,.1f}`")

        # Advance Big Move Signal Box
        if ce_score >= 3:
            sl, t1, t2, t3, t4 = get_4_targets(ce_rate)
            st.success(f"""
            **🚀 ADVANCE CALL (CE) SIGNAL ({ce_score}/4) — {atm_strike} CE**  
            💰 **Entry Rate:** ~₹{ce_rate} | 🛑 **SL:** ₹{sl}  
            🎯 **4 Targets:** **T1:** ₹{t1} | **T2:** ₹{t2} | **T3:** ₹{t3} | **T4:** ₹{t4}
            """)
        elif pe_score >= 3:
            sl, t1, t2, t3, t4 = get_4_targets(pe_rate)
            st.error(f"""
            **🔻 ADVANCE PUT (PE) SIGNAL ({pe_score}/4) — {atm_strike} PE**  
            💰 **Entry Rate:** ~₹{pe_rate} | 🛑 **SL:** ₹{sl}  
            🎯 **4 Targets:** **T1:** ₹{t1} | **T2:** ₹{t2} | **T3:** ₹{t3} | **T4:** ₹{t4}
            """)
        else:
            st.warning(f"⚖️ **Sideways / Wait Mode:** CE Score ({ce_score}/4) vs PE Score ({pe_score}/4) — સ્પષ્ટ બ્રેકઆઉટની રાહ જુઓ.")

        # બંને સાઈડના 4 Targets ની સરખામણી
        col_ce, col_pe = st.columns(2)
        ce_sl, ce_t1, ce_t2, ce_t3, ce_t4 = get_4_targets(ce_rate)
        pe_sl, pe_t1, pe_t2, pe_t3, pe_t4 = get_4_targets(pe_rate)

        with col_ce:
            st.info(f"""
            🟢 **CALL ({atm_strike} CE) | Score: {ce_score}/4**  
            Rate: ~₹{ce_rate} | SL: ₹{ce_sl}  
            🎯 **T1:** ₹{ce_t1} | **T2:** ₹{ce_t2}  
            🎯 **T3:** ₹{ce_t3} | **T4:** ₹{ce_t4}
            """)

        with col_pe:
            st.warning(f"""
            🔴 **PUT ({atm_strike} PE) | Score: {pe_score}/4**  
            Rate: ~₹{pe_rate} | SL: ₹{pe_sl}  
            🎯 **T1:** ₹{pe_t1} | **T2:** ₹{pe_t2}  
            🎯 **T3:** ₹{pe_t3} | **T4:** ₹{pe_t4}
            """)
    else:
        st.error("⚠️ ડેટા લોડ થઈ રહ્યો નથી. થોડી વાર પછી Refresh દબાવો.")

    # TradingView Chart
    tv_interval = sel_tf.replace("m", "").replace("h", "60")
    tv_html = f"""
    <div class="tradingview-widget-container">
      <div id="tradingview_chart"></div>
      <script type="text/javascript" src="https://tradingview.com"></script>
      <script type="text/javascript">
      new TradingView.widget({{
        "width": "100%",
        "height": 420,
        "symbol": "{tv_sym}",
        "interval": "{tv_interval}",
        "timezone": "Asia/Kolkata",
        "theme": "light",
        "style": "1",
        "locale": "en",
        "enable_publishing": false,
        "hide_side_toolbar": true,
        "allow_symbol_change": true,
        "studies": ["MASimple@tv-basicstudies", "BB@tv-basicstudies", "RSI@tv-basicstudies"],
        "container_id": "tradingview_chart"
      }});
      </script>
    </div>
    """
    components.html(tv_html, height=430)

# ==============================================================================
# PART 2: F&O STOCKS PRE-MOVEMENT & 3:15 BTST SCANNER
# ==============================================================================
elif selected_part == "2️⃣ F&O Stocks & 3:15 BTST":
    st.subheader("🔥 F&O Stocks Big Move & 3:15 BTST")

    if now_ist.hour == 15 and now_ist.minute >= 10:
        st.warning("⏰ **3:15 PM BTST & Expiry Sniper Active:** નીચેના BTST સેટઅપ ખાસ ચેક કરો!")

    nifty_stocks = {
        "RELIANCE": ("RELIANCE.NS", 20),
        "HDFCBANK": ("HDFCBANK.NS", 20),
        "ICICIBANK": ("ICICIBANK.NS", 20),
        "INFY": ("INFY.NS", 20),
        "TCS": ("TCS.NS", 50),
        "BHARTIARTL": ("BHARTIARTL.NS", 20),
        "LT": ("LT.NS", 50),
        "SBIN": ("SBIN.NS", 10),
        "AXISBANK": ("AXISBANK.NS", 20),
        "TATAMOTORS": ("TATAMOTORS.NS", 10),
