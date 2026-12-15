import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from streamlit_autorefresh import st_autorefresh

# પેજ સેટિંગ્સ
st.set_page_config(page_title="iPro Trader Live", layout="wide", initial_sidebar_state="collapsed")

# 20 સેકન્ડ ઓટો રિફ્રેશ (પેજ લોક કર્યા વગર ફક્ત ડેટા રિફ્રેશ થશે)
st_autorefresh(interval=20000, key="datarefresh")

# PIN સુરક્ષા (1234 અને 6631 બંને ચાલશે)
if "unlocked" not in st.session_state:
    st.session_state["unlocked"] = False

if st.query_params.get("pin") in ["1234", "6631"]:
    st.session_state["unlocked"] = True

if not st.session_state["unlocked"]:
    st.subheader("🔐 iPro Trader Security")
    pin = st.text_input("4-Digit PIN નાખો:", type="password")
    if st.button("🔓 Login (એપ ખોલો)", use_container_width=True):
        if pin in ["1234", "6631"]:
            st.session_state["unlocked"] = True
            st.query_params["pin"] = pin
            st.rerun()
        else:
            st.error("❌ ખોટો PIN!")
    st.stop()

st.title("📱 iPro Trader - Pre-Movement Radar")
st.markdown("🌍 **GIFT Nifty Live:** [Zerodha GIFT Nifty](https://zerodha.com) | [NiftyTrader Live](https://niftytrader.in)")

# બધા 6 મુખ્ય ઈન્ડેક્સ
indices = {
    "NIFTY 50": ("^NSEI", 50),
    "BANK NIFTY": ("^NSEBANK", 100),
    "SENSEX": ("^BSESN", 100),
    "FINNIFTY": ("NIFTY_FIN_SERVICE.NS", 50),
    "MIDCAP NIFTY": ("NIFTY_MID_SELECT.NS", 25),
    "BANKEX (BSE)": ("BSE-BANK.BO", 100)
}

# ==========================================
# 1. ALL INDEX OPTION PRE-MOVEMENT SCANNER
# ==========================================
@st.cache_data(ttl=15)
def scan_all_indices_pre_movement():
    idx_alerts = []
    for name, (sym, step) in indices.items():
        try:
            df_i = yf.download(sym, period="2d", interval="5m", progress=False)
            if isinstance(df_i.columns, pd.MultiIndex):
                df_i.columns = df_i.columns.get_level_values(0)
            df_i = df_i.dropna()
            if len(df_i) < 22:
                continue

            close = df_i['Close']
            high = df_i['High']
            low = df_i['Low']

            ema9 = close.ewm(span=9, adjust=False).mean().iloc[-1]
            ema21 = close.ewm(span=21, adjust=False).mean().iloc[-1]

            delta = close.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean().iloc[-1]
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean().iloc[-1]
            rs = gain / loss if loss != 0 else 0
            rsi = 100 - (100 / (1 + rs))

            sma20 = close.rolling(window=20).mean()
            std20 = close.rolling(window=20).std()
            bb_width = ((sma20 + 2 * std20) - (sma20 - 2 * std20)) / sma20
            is_squeeze = bb_width.iloc[-1] < bb_width.rolling(window=15).mean().iloc[-1]

            curr_p = float(close.iloc[-1])
            recent_high = float(high.iloc[-6:-1].max())
            recent_low = float(low.iloc[-6:-1].min())
            atm = round(curr_p / step) * step

            if curr_p > ema9 >= ema21 and (54 <= rsi <= 68) and (curr_p >= recent_high * 0.9992):
                reason = "BB Squeeze + Breakout Ready" if is_squeeze else "Momentum Build-up"
                idx_alerts.append({
                    "Index": name,
                    "Option": f"{atm} CE",
                    "Spot": round(curr_p, 2),
                    "RSI": round(rsi, 1),
                    "Reason": reason,
                    "Type": "CE"
                })
            elif curr_p < ema9 <= ema21 and (32 <= rsi <= 46) and (curr_p <= recent_low * 1.0008):
                reason = "BB Squeeze + Breakdown Ready" if is_squeeze else "Bearish Build-up"
                idx_alerts.append({
                    "Index": name,
                    "Option": f"{atm} PE",
                    "Spot": round(curr_p, 2),
                    "RSI": round(rsi, 1),
                    "Reason": reason,
                    "Type": "PE"
                })
        except Exception:
            continue
    return idx_alerts

st.subheader("⚡ Index Option Pre-Movement Alert (CE / PE તૈયાર)")
idx_ready = scan_all_indices_pre_movement()

if idx_ready:
    cols_idx = st.columns(min(len(idx_ready), 3))
    for i, item in enumerate(idx_ready):
        with cols_idx[i % 3]:
            if item["Type"] == "CE":
                st.success(f"🚀 **{item['Index']} -> {item['Option']}**\n\nSpot: {item['Spot']} | RSI: {item['RSI']}\n\n📌 {item['Reason']}")
            else:
                st.error(f"🔻 **{item['Index']} -> {item['Option']}**\n\nSpot: {item['Spot']} | RSI: {item['RSI']}\n\n📌 {item['Reason']}")
else:
    st.info("⏳ બધા 6 ઈન્ડેક્સ સ્કેન ચાલુ છે... જેવો કોઈ ઈન્ડેક્સમાં CE કે PE નો બ્રેકઆઉટ તૈયાર થશે કે તરત અહીં સામે આવી જશે!")

st.markdown("---")

# ==========================================
# 2. NIFTY 50 PRE-MOVEMENT STOCK SCANNER
# ==========================================
nifty50_stocks = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS",
    "BHARTIARTL.NS", "SBIN.NS", "LICI.NS", "ITC.NS", "HINDUNILVR.NS",
    "LT.NS", "BAJFINANCE.NS", "HCLTECH.NS", "MARUTI.NS", "SUNPHARMA.NS",
    "ADANIENT.NS", "KOTAKBANK.NS", "TITAN.NS", "ONGC.NS", "TATAMOTORS.NS",
    "NTPC.NS", "AXISBANK.NS", "ADANIPORTS.NS", "ULTRACEMCO.NS", "M&M.NS",
    "BAJAJFINSV.NS", "POWERGRID.NS", "COALINDIA.NS", "WIPRO.NS", "JSWSTEEL.NS",
    "TATASTEEL.NS", "ASIANPAINT.NS", "SIEMENS.NS", "GRASIM.NS", "SBILIFE.NS",
    "TECHM.NS", "HINDALCO.NS", "BEL.NS", "EICHERMOT.NS", "INDUSINDBK.NS",
    "DRREDDY.NS", "CIPLA.NS", "TATACONSUM.NS", "BRITANNIA.NS", "APOLLOHOSP.NS",
    "HEROMOTOCO.NS", "DIVISLAB.NS", "BPCL.NS", "TRENT.NS", "SHRIRAMFIN.NS"
]

@st.cache_data(ttl=18)
def scan_nifty50_pre_movement():
    data = yf.download(nifty50_stocks, period="2d", interval="5m", group_by='ticker', progress=False)
    alerts = []
    for symbol in nifty50_stocks:
        try:
            df_s = data[symbol].dropna()
            if len(df_s) < 22:
                continue
            close = df_s['Close']
            vol = df_s['Volume']
            ema9 = close.ewm(span=9, adjust=False).mean().iloc[-1]
            ema21 = close.ewm(span=21, adjust=False).mean().iloc[-1]
            
            delta = close.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean().iloc[-1]
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean().iloc[-1]
            rs = gain / loss if loss != 0 else 0
            rsi = 100 - (100 / (1 + rs))
            
            curr_p = float(close.iloc[-1])
            prev_p = float(close.iloc[-2])
            avg_vol = vol.rolling(window=10).mean().iloc[-2]
            curr_vol = float(vol.iloc[-1])
            name = symbol.replace(".NS", "")
            
            if curr_p > ema9 > ema21 and (56 <= rsi <= 68) and curr_vol > (avg_vol * 1.2) and curr_p > prev_p:
                alerts.append({"Stock": name, "Side": "CALL તૈયારી 🚀", "Price": round(curr_p, 2), "RSI": round(rsi, 1), "Type": "BULL"})
            elif curr_p < ema9 < ema21 and (32 <= rsi <= 44) and curr_vol > (avg_vol * 1.2) and curr_p < prev_p:
                alerts.append({"Stock": name, "Side": "PUT તૈયારી 🔻", "Price": round(curr_p, 2), "RSI": round(rsi, 1), "Type": "BEAR"})
        except Exception:
            continue
    return alerts

st.subheader("🚨 Nifty 50 Stock Pre-Movement (શેર એલર્ટ)")
stock_alerts = scan_nifty50_pre_movement()

if stock_alerts:
    cols = st.columns(min(len(stock_alerts), 3))
    for idx, item in enumerate(stock_alerts[:6]):
        with cols[idx % 3]:
            if item["Type"] == "BULL":
                st.success(f"**{item['Stock']}** (₹{item['Price']}) | {item['Side']} | RSI: {item['RSI']}")
            else:
                st.error(f"**{item['Stock']}** (₹{item['Price']}) | {item['Side']} | RSI: {item['RSI']}")
else:
    st.info("⏳ અત્યારે કોઈ શેરમાં મોટા બ્રેકઆઉટ પહેલાનું સેટઅપ બન્યું નથી.")

st.markdown("---")

# ==========================================
# 3. INDIVIDUAL INDEX CHART & 4-POINT SCORE
# ==========================================
col_sel1, col_sel2 = st.columns(2)
with col_sel1:
    selected_name = st.selectbox("વિગતવાર ચાર્ટ માટે ઈન્ડેક્સ:", list(indices.keys()))
with col_sel2:
    timeframe = st.selectbox("ટાઈમફ્રેમ:", ["5m", "15m", "3m", "1m", "30m"], index=0)

ticker, step = indices[selected_name]

@st.cache_data(ttl=15)
def get_data(symbol, interval):
    df = yf.download(symbol, period="5d", interval=interval, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df

df = get_data(ticker, timeframe)

if not df.empty and len(df) > 25:
    df['EMA9'] = df['Close'].ewm(span=9, adjust=False).mean()
    df['EMA21'] = df['Close'].ewm(span=21, adjust=False).mean()
    
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    
    df['TP'] = (df['High'] + df['Low'] + df['Close']) / 3
    df['VWAP'] = df['TP'].rolling(window=20).mean()

    last = df.iloc[-1]
    prev = df.iloc[-2]
    current_price = float(last['Close'])
    
    bull_score = 0
    bear_score = 0
    
    if last['EMA9'] > last['EMA21']: bull_score += 1
    else: bear_score += 1
    
    if current_price > last['VWAP']: bull_score += 1
    else: bear_score += 1
    
    if last['RSI'] > 55: bull_score += 1
    elif last['RSI'] < 45: bear_score += 1
    
    if current_price > prev['High']: bull_score += 1
    elif current_price < prev['Low']: bear_score += 1

    atm_strike = round(current_price / step) * step

    c1, c2 = st.columns(2)
    c1.metric(f"{selected_name}", f"₹{current_price:,.2f}", f"{current_price - float(prev['Close']):.2f}")
    c2.metric("RSI (14)", f"{last['RSI']:.1f}")

    sc1, sc2 = st.columns(2)
    sc1.info(f"🟢 **CALL સ્કોર: {bull_score}/4**")
    sc2.error(f"🔴 **PUT સ્કોર: {bear_score}/4**")

    if bull_score >= 3:
        st.success(f"🚀 **STRONG CALL (તેજી) | સ્કોર: {bull_score}/4**\n\n🎯 Strike: **{atm_strike} CE**")
    elif bear_score >= 3:
        st.error(f"🔻 **STRONG PUT (મંદી) | સ્કોર: {bear_score}/4**\n\n🎯 Strike: **{atm_strike} PE**")
    else:
        st.warning(f"⏸️ **SIDEWAYS / WAIT**\n\nનજર રાખવાની Strike: **{atm_strike} CE** અથવા **{atm_strike} PE**")

    fig = go.Figure(data=[go.Candlestick(
        x=df.index[-40:],
        open=df['Open'][-40:],
        high=df['High'][-40:],
        low=df['Low'][-40:],
        close=df['Close'][-40:],
        name="Price"
    )])
    fig.add_trace(go.Scatter(x=df.index[-40:], y=df['EMA9'][-40:], line=dict(color='orange', width=1.5), name='EMA 9'))
    fig.add_trace(go.Scatter(x=df.index[-40:], y=df['EMA21'][-40:], line=dict(color='blue', width=1.5), name='EMA 21'))
    fig.update_layout(height=380, xaxis_rangeslider_visible=False, margin=dict(l=10, r=10, t=20, b=10))
    st.plotly_chart(fig, use_container_width=True)
else:
    st.error("⚠️ ડેટા લોડ થઈ રહ્યો છે અથવા માર્કેટ બંધ છે.")
