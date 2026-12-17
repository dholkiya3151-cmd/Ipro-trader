import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import datetime
import pytz
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="iPro Trader", page_icon="📈", layout="wide")

st.markdown("""
    <style>
    .block-container { padding-top: 0.8rem; padding-bottom: 1.5rem; padding-left: 0.8rem; padding-right: 0.8rem; }
    .stAlert { padding: 0.75rem; border-radius: 10px; margin-bottom: 0.6rem; }
    div[data-testid="stMetricValue"] { font-size: 1.25rem; }
    </style>
""", unsafe_allow_html=True)

# --- PIN LOGIN ---
SECRET_PIN = "6631"
if "authenticated" not in st.session_state:
    st.session_state.authenticated = (st.query_params.get("pin", "") == SECRET_PIN)

if not st.session_state.authenticated:
    st.title("🔐 iPro Trader Security")
    pin = st.text_input("4-અંકનો PIN નાખો:", type="password", max_chars=4)
    if st.button("Login", use_container_width=True):
        if pin == SECRET_PIN:
            st.session_state.authenticated = True
            st.query_params["pin"] = SECRET_PIN
            st.rerun()
        else:
            st.error("❌ ખોટો PIN છે!")
    st.stop()

st_autorefresh(interval=30000, key="auto_refresh_timer")

ist = pytz.timezone('Asia/Kolkata')
now_ist = datetime.datetime.now(ist)

st.title("📱 iPro Trader")
st.caption(f"🕒 Live IST: {now_ist.strftime('%d %b %Y, %I:%M:%S %p')} | Auto-Refresh: 30s")

if st.button("🔄 Refresh Live Data", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

@st.cache_data(ttl=25)
def get_stock_data(ticker, interval="15m", period="5d"):
    try:
        df = yf.download(ticker, interval=interval, period=period, progress=False)
        if df is None or df.empty:
            return pd.DataFrame()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df.dropna(subset=['Close'])
    except Exception:
        return pd.DataFrame()

def calculate_indicators(df):
    if df is None or df.empty or len(df) < 25:
        return None
    df = df.copy()
    df['EMA9'] = df['Close'].ewm(span=9, adjust=False).mean()
    df['EMA21'] = df['Close'].ewm(span=21, adjust=False).mean()
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    df['RSI'] = (100 - (100 / (1 + (gain / loss.replace(0, np.nan))))).fillna(50)
    df['BB_Mid'] = df['Close'].rolling(window=20).mean()
    return df

def get_option_strike(price, step):
    return int(round(price / step) * step)

def estimate_option_price(spot, strike, is_index=False):
    base = spot * (0.0065 if is_index else 0.022)
    return round(max(base - (abs(spot - strike) * 0.35), spot * 0.002), 1)

def get_4_targets(opt_price):
    step = round(opt_price * 0.20, 1)
    return round(opt_price * 0.85, 1), round(opt_price + step, 1), round(opt_price + step * 2, 1), round(opt_price + step * 3, 1), round(opt_price + step * 4, 1)

# --- TOP MARKET PULSE ---
indices = {"NIFTY 50": "^NSEI", "BANK NIFTY": "^NSEBANK", "SENSEX": "^BSESN", "FINNIFTY": "NIFTY_FIN_SERVICE.NS"}
cols = st.columns(2)
for idx, (name, sym) in enumerate(indices.items()):
    df_idx = get_stock_data(sym, interval="1d", period="5d")
    with cols[idx % 2]:
        if not df_idx.empty and len(df_idx) >= 2:
            curr, prev = float(df_idx['Close'].iloc[-1]), float(df_idx['Close'].iloc[-2])
            chg = curr - prev
            st.metric(name, f"{curr:,.1f}", f"{chg:+.1f} ({(chg / prev) * 100:+.2f}%)")
        else:
            st.metric(name, "Loading...", "0.0%")

st.divider()

# --- 2 MAIN PARTS NAVIGATION ---
selected_part = st.radio("વિભાગ:", ["1️⃣ Index & Big Move (4 Targets)", "2️⃣ F&O Stocks & 3:15 BTST"], horizontal=True, label_visibility="collapsed")
st.divider()

# ==============================================================================
# PART 1: INDEX & BIG MOVE (4 TARGETS) + LIVE CHART
# ==============================================================================
if selected_part == "1️⃣ Index & Big Move (4 Targets)":
    st.subheader("📊 Index & Big Move (4 Targets)")
    c1, c2 = st.columns(2)
    with c1:
        sel_index = st.selectbox("Index:", ["NIFTY 50", "BANK NIFTY", "SENSEX", "FINNIFTY", "MIDCPNIFTY", "BANKEX"])
    with c2:
        sel_tf = st.selectbox("Timeframe:", ["15m", "5m", "30m", "1h"])

    idx_map = {
        "NIFTY 50": ("^NSEI", 50, "NSE:NIFTY"),
        "BANK NIFTY": ("^NSEBANK", 100, "NSE:BANKNIFTY"),
        "SENSEX": ("^BSESN", 100, "BSE:SENSEX"),
        "FINNIFTY": ("NIFTY_FIN_SERVICE.NS", 50, "NSE:CNXFINANCE"),
        "MIDCPNIFTY": ("NIFTY_MID_SELECT.NS", 25, "NSE:NIFTY_MID_SELECT"),
        "BANKEX": ("^BSEBANKEX", 100, "BSE:BANKEX")
    }

    sym, step, tv_sym = idx_map[sel_index]
    df_main = calculate_indicators(get_stock_data(sym, interval=sel_tf, period="5d"))

    if df_main is not None:
        last, prev = df_main.iloc[-1], df_main.iloc[-2]
        spot, chg = float(last['Close']), float(last['Close']) - float(prev['Close'])
        ema9, ema21, rsi, bb_mid = float(last['EMA9']), float(last['EMA21']), float(last['RSI']), float(last['BB_Mid'])

        ce_score = sum([spot > ema9, ema9 > ema21, rsi > 52, spot > bb_mid])
        pe_score = sum([spot < ema9, ema9 < ema21, rsi < 48, spot < bb_mid])
        atm = get_option_strike(spot, step)
        rate = estimate_option_price(spot, atm, True)
        sl, t1, t2, t3, t4 = get_4_targets(rate)

        st.markdown(f"**{sel_index}:** `{spot:,.1f}` ({chg:+.1f}) | **RSI:** `{rsi:.1f}` | **EMA9:** `{ema9:,.1f}`")

        if ce_score >= 3:
            st.success(f"**🚀 ADVANCE CALL ({ce_score}/4) — {atm} CE**\n\n💰 Rate: ~₹{rate} | 🛑 SL: ₹{sl}\n\n🎯 **T1:** ₹{t1} | **T2:** ₹{t2} | **T3:** ₹{t3} | **T4:** ₹{t4}")
        elif pe_score >= 3:
            st.error(f"**🔻 ADVANCE PUT ({pe_score}/4) — {atm} PE**\n\n💰 Rate: ~₹{rate} | 🛑 SL: ₹{sl}\n\n🎯 **T1:** ₹{t1} | **T2:** ₹{t2} | **T3:** ₹{t3} | **T4:** ₹{t4}")
        else:
            st.warning(f"⚖️ **Sideways Mode:** CE ({ce_score}/4) vs PE ({pe_score}/4) — બ્રેકઆઉટની રાહ જુઓ.")

        col_ce, col_pe = st.columns(2)
        with col_ce:
            st.info(f"🟢 **CALL ({atm} CE) | {ce_score}/4**\n\nRate: ~₹{rate} | SL: ₹{sl}\n\n🎯 T1: ₹{t1} | T2: ₹{t2}\n\n🎯 T3: ₹{t3} | T4: ₹{t4}")
        with col_pe:
            st.warning(f"🔴 **PUT ({atm} PE) | {pe_score}/4**\n\nRate: ~₹{rate} | SL: ₹{sl}\n\n🎯 T1: ₹{t1} | T2: ₹{t2}\n\n🎯 T3: ₹{t3} | T4: ₹{t4}")
    else:
        st.error("⚠️ ડેટા લોડ થઈ રહ્યો નથી. Refresh દબાવો.")

    tv_interval = sel_tf.replace("m", "").replace("h", "60")
    components.html(f"""
    <div id="tv_chart"></div>
    <script src="https://tradingview.com"></script>
    <script>
    new TradingView.widget({{"width": "100%", "height": 420, "symbol": "{tv_sym}", "interval": "{tv_interval}", "timezone": "Asia/Kolkata", "theme": "light", "style": "1", "locale": "en", "hide_side_toolbar": true, "allow_symbol_change": true, "studies": ["MASimple@tv-basicstudies", "BB@tv-basicstudies", "RSI@tv-basicstudies"], "container_id": "tv_chart"}});
    </script>
    """, height=430)

# ==============================================================================
# PART 2: F&O STOCKS, 3:15 BTST & 7%+ BIG MOVE
# ==============================================================================
elif selected_part == "2️⃣ F&O Stocks & 3:15 BTST":
    st.subheader("🔥 F&O Stocks Big Move & 3:15 BTST")
    if now_ist.hour == 15 and now_ist.minute >= 10:
        st.warning("⏰ **3:15 PM BTST & Expiry Sniper Active!**")

    stocks = {
        "RELIANCE": ("RELIANCE.NS", 20), "HDFCBANK": ("HDFCBANK.NS", 20), "ICICIBANK": ("ICICIBANK.NS", 20),
        "INFY": ("INFY.NS", 20), "TCS": ("TCS.NS", 50), "BHARTIARTL": ("BHARTIARTL.NS", 20),
        "LT": ("LT.NS", 50), "SBIN": ("SBIN.NS", 10), "AXISBANK": ("AXISBANK.NS", 20),
        "TATAMOTORS": ("TATAMOTORS.NS", 10), "BAJFINANCE": ("BAJFINANCE.NS", 100), "MARUTI": ("MARUTI.NS", 100),
        "SUNPHARMA": ("SUNPHARMA.NS", 20), "TITAN": ("TITAN.NS", 50), "ADANIENT": ("ADANIENT.NS", 50),
        "HCLTECH": ("HCLTECH.NS", 20), "M&M": ("M&M.NS", 50)
    }

    ready, btst, big_moves = [], [], []
    for name, (sym, step) in stocks.items():
        df_s = calculate_indicators(get_stock_data(sym, interval="15m", period="5d"))
        if df_s is not None:
            last = df_s.iloc[-1]
            c, h, l = float(last['Close']), float(last['High']), float(last['Low'])
            e9, e21, rsi = float(last['EMA9']), float(last['EMA21']), float(last['RSI'])
            strike = get_option_strike(c, step)
            rate = estimate_option_price(c, strike, False)

            if c > e9 and e9 > e21 and 55 <= rsi <= 74:
                ready.append((name, c, "CALL", f"{strike} CE", rsi, rate))
            elif c < e9 and e9 < e21 and 26 <= rsi <= 45:
                ready.append((name, c, "PUT", f"{strike} PE", rsi, rate))

            if c > e9 and rsi >= 60 and c >= (h * 0.996):
                btst.append((name, c, "BTST CALL", f"{strike} CE", rsi, rate))
            elif c < e9 and rsi <= 40 and c <= (l * 1.004):
                btst.append((name, c, "BTST PUT", f"{strike} PE", rsi, rate))

            day_open = float(df_s['Open'].iloc[-25])
            pct = ((c - day_open) / day_open) * 100
            if abs(pct) >= 3.0:
                big_moves.append((name, c, pct))

    st.markdown("### ⚡ 1. મોટી મુવમેન્ટ માટે તૈયાર F&O શેર્સ (4 Targets)")
    for name, price, side, opt, rsi, r in ready[:8]:
        sl, t1, t2, t3, t4 = get_4_targets(r)
        box = st.success if side == "CALL" else st.error
        box(f"**{'🚀' if side=='CALL' else '🔻'} {name} (₹{price:,.1f}) | {opt}** (RSI: {rsi:.1f})\n\n💰 Rate: ~₹{r} | 🛑 SL: ₹{sl} | 🎯 **T1:** ₹{t1} | **T2:** ₹{t2} | **T3:** ₹{t3} | **T4:** ₹{t4}")
    if not ready:st.info("⏳ અત્યારે કોઈ શેરમાં ઈન્ટ્રાડે બ્રેકઆઉટ સેટઅપ નથી.")

    st.divider()
    st.markdown("### 🌙 2. 3:15 PM BTST સ્કેનર")
    for name, price, side, opt, rsi, r in btst[:6]:
        sl, t1, t2, _, _ = get_4_targets(r)
        box = st.success if "CALL" in side else st.error
        box(f"**🌙 {name} (₹{price:,.1f}) | {side}: {opt}** (RSI: {rsi:.1f})\n\n💰 Rate: ~₹{r} | 🎯 **Next Day Tgt:** ₹{t1} / ₹{t2} | 🛑 SL: ₹{sl}")
    if not btst:
        st.info("⏳ અત્યારે કોઈ મજબૂત 3:15 BTST સેટઅપ બન્યો નથી.")

    st.divider()
    st.markdown("### 🚨 3. 3%+ / 7%+ મોટી મુવમેન્ટ એલર્ટ")
    for name, price, pct in big_moves:
        box = st.success if pct > 0 else st.error
        box(f"🔥 **{name} (₹{price:,.1f})** માં **{pct:+.2f}%** ની મોટી મુવમેન્ટ છે!")
    if not big_moves:
        st.info("📊 અત્યારે કોઈ F&O શેરમાં અચાનક મોટી ઉથલપાથલ નથી.")
