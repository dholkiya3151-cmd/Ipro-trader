import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import datetime
import pytz
from streamlit_autorefresh import st_autorefresh

# --- PAGE CONFIG ---
st.set_page_config(page_title="iPro Trader", page_icon="📈", layout="wide")

# --- CUSTOM STYLING ---
st.markdown("""
    <style>
    .block-container { padding-top: 1rem; padding-bottom: 1rem; }
    .stAlert { padding: 0.75rem; border-radius: 10px; }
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

# --- AUTO REFRESH (દર 15 સેકન્ડે ઓટોમેટિક રિફ્રેશ) ---
st_autorefresh(interval=15000, key="auto_refresh_timer")

# --- TIMEZONE & HEADER ---
ist = pytz.timezone('Asia/Kolkata')
now_ist = datetime.datetime.now(ist)
st.title("📱 iPro Trader - Pro Dashboard")
st.caption(f"🕒 Live IST: {now_ist.strftime('%d %b %Y, %I:%M:%S %p')} (Auto-Refresh: 15s ON)")

if st.button("🔄 Refresh Live Data", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

# --- HELPER FUNCTIONS ---
@st.cache_data(ttl=10)
def get_stock_data(ticker, interval="15m", period="5d"):
    try:
        df = yf.download(ticker, interval=interval, period=period, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except Exception:
        return pd.DataFrame()

def calculate_indicators(df):
    if df.empty or len(df) < 25:
        return None
    df['EMA9'] = df['Close'].ewm(span=9, adjust=False).mean()
    df['EMA21'] = df['Close'].ewm(span=21, adjust=False).mean()
    
    # RSI 14
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    
    # Bollinger Bands (20, 2) & Squeeze Width
    df['BB_Mid'] = df['Close'].rolling(window=20).mean()
    df['BB_Std'] = df['Close'].rolling(window=20).std()
    df['BB_Upper'] = df['BB_Mid'] + (2 * df['BB_Std'])
    df['BB_Lower'] = df['BB_Mid'] - (2 * df['BB_Std'])
    df['BB_Width'] = (df['BB_Upper'] - df['BB_Lower']) / df['BB_Mid']
    return df

def get_option_strike(price, step):
    return int(round(price / step) * step)

def estimate_option_price(spot, strike, opt_type="CE", is_index=False):
    base = spot * (0.0065 if is_index else 0.022)
    diff = abs(spot - strike)
    premium = max(base - (diff * 0.35), spot * 0.002)
    return round(premium, 1)

# --- 1. TOP MARKET PULSE (LIVE INDICES) ---
st.subheader("🌍 Market Pulse & Live Indices")
indices = {
    "NIFTY 50": "^NSEI",
    "BANK NIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS"
}

cols = st.columns(4)
for idx, (name, sym) in enumerate(indices.items()):
    df_idx = get_stock_data(sym, interval="5m", period="2d")
    with cols[idx]:
        if not df_idx.empty and len(df_idx) >= 2:
            curr = float(df_idx['Close'].iloc[-1])
            prev = float(df_idx['Close'].iloc[0])
            chg = curr - prev
            pct = (chg / prev) * 100
            st.metric(name, f"{curr:,.1f}", f"{chg:+.1f} ({pct:+.2f}%)")
        else:
            st.metric(name, "Loading...", "0.0%")

# --- 3:15 EXPIRY & BTST ALERT ---
if now_ist.hour == 15 and now_ist.minute >= 10:
    st.warning("⏰ **3:15 PM BTST & Expiry Alert:** આવતીકાલ માટે BTST સેટઅપ અને ઝીરો-હીરો લેવલ ચેક કરો!")

st.divider()

# --- 2. INDEX PRE-MOVEMENT RADAR (મુવમેન્ટ આવતા પહેલાં તરત બતાવશે) ---
st.subheader("⚡ Index Pre-Movement Alert (મુવમેન્ટ આવવાની તૈયારી)")

radar_indices = {
    "NIFTY 50": ("^NSEI", 50),
    "BANK NIFTY": ("^NSEBANK", 100),
    "SENSEX": ("^BSESN", 100),
    "FINNIFTY": ("NIFTY_FIN_SERVICE.NS", 50),
    "MIDCPNIFTY": ("^NSEMDCP50", 25)
}

pre_move_alerts = []
for idx_name, (sym, step) in radar_indices.items():
    # 5m ટાઈમફ્રેમ પર મુવમેન્ટ આવતા પહેલાંની તૈયારી (Pre-Breakout / Squeeze) પકડશે
    df_r = calculate_indicators(get_stock_data(sym, interval="5m", period="2d"))
    if df_r is not None and len(df_r) >= 25:
        last = df_r.iloc[-1]
        spot = float(last['Close'])
        ema9 = float(last['EMA9'])
        ema21 = float(last['EMA21'])
        rsi = float(last['RSI'])
        bb_w = float(last['BB_Width'])
        avg_bb_w = float(df_r['BB_Width'].tail(20).mean())
        
        is_squeeze = bb_w < (avg_bb_w * 0.90) # બોલિંગર બેન્ડ સાંકડો (ધડાકાની તૈયારી)
        atm = get_option_strike(spot, step)
        
        # CALL (CE) આવવાની તૈયારી
        if spot > ema9 and (is_squeeze or (52 <= rsi <= 66)):
            rate = estimate_option_price(spot, atm, "CE", True)
            reason = "BB Squeeze + ઉપર બ્રેકઆઉટ તૈયારી" if is_squeeze else "EMA9 ઉપર મજબૂત તૈયારી"
            pre_move_alerts.append((idx_name, spot, "CALL", f"{atm} CE", rsi, rate, reason))
            
        # PUT (PE) આવવાની તૈયારી
        elif spot < ema9 and (is_squeeze or (34 <= rsi <= 48)):
            rate = estimate_option_price(spot, atm, "PE", True)
            reason = "BB Squeeze + નીચે બ્રેકડાઉન તૈયારી" if is_squeeze else "EMA9 નીચે મજબૂત તૈયારી"
            pre_move_alerts.append((idx_name, spot, "PUT", f"{atm} PE", rsi, rate, reason))

if pre_move_alerts:
    p_cols = st.columns(2)
    for i, (idx_name, spot, side, opt_str, rsi, rate, reason) in enumerate(pre_move_alerts):
        t1 = round(rate * 1.25, 1)
        t2 = round(rate * 1.50, 1)
        sl = round(rate * 0.85, 1)
        with p_cols[i % 2]:
            if side == "CALL":
                st.success(f"""
                ⚡ **{idx_name} ({spot:,.1f}) | CALL મુવમેન્ટ તૈયારી**  
                🔍 સેટઅપ: {reason} (RSI: {rsi:.1f})  
                🚀 **{opt_str}** | Rate: ~₹{rate} | 🎯 **Big Tgt: ₹{t1} / ₹{t2}** | 🛑 SL: ₹{sl}
                """)
            else:
                st.error(f"""
                ⚡ **{idx_name} ({spot:,.1f}) | PUT મુવમેન્ટ તૈયારી**  
                🔍 સેટઅપ: {reason} (RSI: {rsi:.1f})  
                🔻 **{opt_str}** | Rate: ~₹{rate} | 🎯 **Big Tgt: ₹{t1} / ₹{t2}** | 🛑 SL: ₹{sl}
                """)
else:
    st.info("⏳ અત્યારે કોઈ ઇન્ડેક્સમાં નવી મુવમેન્ટની તૈયારી બની રહી નથી.")

st.divider()

# --- 3. NIFTY 50 STOCK PRE-MOVEMENT (મોટી મુવમેન્ટ માટે તૈયાર શેર - BIG TARGETS) ---
st.subheader("📊 Nifty 50 Stock Pre-Movement (મોટી મુવમેન્ટ માટે તૈયાર શેર)")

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
    "BAJFINANCE": ("BAJFINANCE.NS", 100),
    "MARUTI": ("MARUTI.NS", 100),
    "SUNPHARMA": ("SUNPHARMA.NS", 20),
    "TITAN": ("TITAN.NS", 50),
    "ADANIENT": ("ADANIENT.NS", 50),
    "HCLTECH": ("HCLTECH.NS", 20),
    "LICI": ("LICI.NS", 10),
    "M&M": ("M&M.NS", 50)
}

ready_stocks = []
for name, (sym, step) in nifty_stocks.items():
    df_s = calculate_indicators(get_stock_data(sym, interval="15m", period="5d"))
    if df_s is not None:
        last = df_s.iloc[-1]
        close = float(last['Close'])
        ema9 = float(last['EMA9'])
        ema21 = float(last['EMA21'])
        rsi = float(last['RSI'])
        
        if close > ema9 and ema9 > ema21 and 55 <= rsi <= 72:
            strike = get_option_strike(close, step)
            rate = estimate_option_price(close, strike, "CE", False)
            ready_stocks.append((name, close, "CALL", f"{strike} CE", rsi, rate))
        elif close < ema9 and ema9 < ema21 and 28 <= rsi <= 45:
            strike = get_option_strike(close, step)
            rate = estimate_option_price(close, strike, "PE", False)
            ready_stocks.append((name, close, "PUT", f"{strike} PE", rsi, rate))

if ready_stocks:
    st_cols = st.columns(2)
    for i, (name, price, side, opt_name, rsi, opt_rate) in enumerate(ready_stocks[:6]):
        tgt1 = round(opt_rate * 1.25, 1)
        tgt2 = round(opt_rate * 1.45, 1)
        tgt3 = round(opt_rate * 1.70, 1)
        sl = round(opt_rate * 0.85, 1)
        
        with st_cols[i % 2]:
            if side == "CALL":
                st.success(f"""
                **{name} (₹{price:,.1f}) | CALL તૈયારી**  
                📈 **{opt_name}** | RSI: {rsi:.1f}  
                💰 Rate: ~₹{opt_rate} | 🎯 **Big Tgt: ₹{tgt1} / ₹{tgt2} / ₹{tgt3}** | 🛑 SL: ₹{sl}
                """)
            else:
                st.error(f"""
                **{name} (₹{price:,.1f}) | PUT તૈયારી**  
                📉 **{opt_name}** | RSI: {rsi:.1f}  
                💰 Rate: ~₹{opt_rate} | 🎯 **Big Tgt: ₹{tgt1} / ₹{tgt2} / ₹{tgt3}** | 🛑 SL: ₹{sl}
                """)
else:
    st.info("⏳ અત્યારે કોઈ શેરમાં મોટી મુવમેન્ટનો સેટઅપ બની રહ્યો નથી.")

st.divider()

# --- 4. LIVE INDEX SIGNAL (CE & PE બંનેના સ્કોર એકસાથે) ---
st.subheader("📈 Live Index Signal (CE & PE સ્કોર)")

c1, c2 = st.columns(2)
with c1:
    sel_index = st.selectbox("Index પસંદ કરો:", ["NIFTY 50", "BANK NIFTY", "SENSEX", "FINNIFTY", "MIDCPNIFTY"])
with c2:
    sel_tf = st.selectbox("Timeframe:", ["15m", "5m", "30m", "1h"])

idx_map = {
    "NIFTY 50": ("^NSEI", 50),
    "BANK NIFTY": ("^NSEBANK", 100),
    "SENSEX": ("^BSESN", 100),
    "FINNIFTY": ("NIFTY_FIN_SERVICE.NS", 50),
    "MIDCPNIFTY": ("^NSEMDCP50", 25)
}

sym, step = idx_map[sel_index]
df_main = calculate_indicators(get_stock_data(sym, interval=sel_tf, period="5d"))

if df_main is not None:
    last = df_main.iloc[-1]
    prev = df_main.iloc[-2]
    spot = float(last['Close'])
    chg = spot - float(prev['Close'])
    ema9 = float(last['EMA9'])
    ema21 = float(last['EMA21'])
    rsi = float(last['RSI'])

    # CE (CALL) સ્કોર ગણતરી (4 માંથી)
    ce_score = 0
    if spot > ema9: ce_score += 1
    if ema9 > ema21: ce_score += 1
    if rsi > 52: ce_score += 1
    if spot > float(last['BB_Mid']): ce_score += 1

    # PE (PUT) સ્કોર ગણતરી (4 માંથી)
    pe_score = 0
    if spot < ema9: pe_score += 1
    if ema9 < ema21: pe_score += 1
    if rsi < 48: pe_score += 1
    if spot < float(last['BB_Mid']): pe_score += 1

    atm_strike = get_option_strike(spot, step)
    ce_rate = estimate_option_price(spot, atm_strike, "CE", True)
    pe_rate = estimate_option_price(spot, atm_strike, "PE", True)

    st.markdown(f"**{sel_index} Live:** `{spot:,.1f}` ({chg:+.1f}) | **RSI:** `{rsi:.1f}` | **EMA9:** `{ema9:,.1f}` | **EMA21:** `{ema21:,.1f}`")

    col_ce, col_pe = st.columns(2)
    with col_ce:
        st.info(f"🟢 **CALL (CE) સ્કોર: {ce_score}/4**")
        st.write(f"🚀 **{atm_strike} CE** | Rate: ~₹{ce_rate}")
        st.write(f"🎯 **Big Tgt:** ₹{round(ce_rate*1.25,1)} / ₹{round(ce_rate*1.50,1)} | 🛑 **SL:** ₹{round(ce_rate*0.85,1)}")

    with col_pe:
        st.warning(f"🔴 **PUT (PE) સ્કોર: {pe_score}/4**")
        st.write(f"🔻 **{atm_strike} PE** | Rate: ~₹{pe_rate}")
        st.write(f"🎯 **Big Tgt:** ₹{round(pe_rate*1.25,1)} / ₹{round(pe_rate*1.50,1)} | 🛑 **SL:** ₹{round(pe_rate*0.85,1)}")
