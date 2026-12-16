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

# --- CUSTOM STYLING ---
st.markdown("""
<style>
    .block-container { padding-top: 1rem; padding-bottom: 2rem; }
    .stAlert { padding: 0.75rem; border-radius: 10px; }
</style>
""", unsafe_allow_html=True)

# --- 4-DIGIT PIN LOGIN ---
APP_PIN = "6631"

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if st.query_params.get("pin") == APP_PIN:
    st.session_state.authenticated = True

if not st.session_state.authenticated:
    st.title("🔒 iPro Trader Login")
    pin_input = st.text_input("4-Digit PIN નાખો:", type="password", max_chars=4)
    if st.button("Unlock App", use_container_width=True):
        if pin_input == APP_PIN:
            st.session_state.authenticated = True
            st.query_params["pin"] = APP_PIN
            st.rerun()
        else:
            st.error("❌ ખોટો PIN છે! ફરી પ્રયત્ન કરો.")
    st.stop()

# --- AUTO REFRESH (30 Seconds) ---
st_autorefresh(interval=30000, key="datarefresh")

# --- TIME & HEADER ---
ist = pytz.timezone('Asia/Kolkata')
now = datetime.datetime.now(ist)
st.title("📱 iPro Trader - Live Radar")
st.caption(f"Last Updated: {now.strftime('%d %b %Y, %I:%M:%S %p')} IST")

# --- INDICES DATA ---
indices = {
    "NIFTY 50": "^NSEI",
    "BANK NIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
    "FIN NIFTY": "NIFTY_FIN_SERVICE.NS",
    "MIDCAP NIFTY": "^NSEMDCP50"
}

cols = st.columns(len(indices))
for idx, (name, ticker) in enumerate(indices.items()):
    try:
        df = yf.download(ticker, period="2d", interval="15m", progress=False)
        if not df.empty and len(df) >= 2:
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            last_close = float(df['Close'].iloc[-1])
            prev_day = yf.download(ticker, period="5d", interval="1d", progress=False)
            if isinstance(prev_day.columns, pd.MultiIndex):
                prev_day.columns = prev_day.columns.get_level_values(0)
            prev_close = float(prev_day['Close'].iloc[-2]) if len(prev_day) >= 2 else last_close
            diff = last_close - prev_close
            pct = (diff / prev_close) * 100
            cols[idx].metric(name, f"{last_close:,.2f}", f"{diff:+.2f} ({pct:+.2f}%)")
        else:
            cols[idx].metric(name, "Loading...", "0.00%")
    except Exception:
        cols[idx].metric(name, "N/A", "0.00%")

st.divider()

# --- TABS ---
tab1, tab2, tab3, tab4 = st.tabs(["📊 Live Chart & Signals", "🚀 7%+ Momentum", "🎯 3:15 Expiry Radar", "🌙 3:30 BTST"])

# TAB 1: LIVE TRADINGVIEW CHART & SIGNALS
with tab1:
    st.subheader("Live Market Chart & Pro Indicators")
    chart_choice = st.selectbox("Select Index / Stock:", ["NSE:NIFTY", "NSE:BANKNIFTY", "BSE:SENSEX", "NSE:RELIANCE", "NSE:HDFCBANK", "NSE:INFY"])
    
    tv_html = f"""
    <div class="tradingview-widget-container">
      <div id="tradingview_chart" style="height:480px;"></div>
      <script type="text/javascript" src="https://tradingview.com"></script>
      <script type="text/javascript">
      new TradingView.widget({{
        "autosize": true,
        "symbol": "{chart_choice}",
        "interval": "5",
        "timezone": "Asia/Kolkata",
        "theme": "dark",
        "style": "1",
        "locale": "en",
        "enable_publishing": false,
        "hide_side_toolbar": false,
        "allow_symbol_change": true,
        "studies": [
          "VWAP@tv-basicstudies",
          "RSI@tv-basicstudies",
          "BB@tv-basicstudies"
        ],
        "container_id": "tradingview_chart"
      }});
      </script>
    </div>
    """
    components.html(tv_html, height=500)

    # Technical Signal Calculation
    st.subheader("⚡ Quick CE / PE Direction (NIFTY)")
    try:
        nifty_df = yf.download("^NSEI", period="2d", interval="5m", progress=False)
        if isinstance(nifty_df.columns, pd.MultiIndex):
            nifty_df.columns = nifty_df.columns.get_level_values(0)
        nifty_df['EMA9'] = nifty_df['Close'].ewm(span=9, adjust=False).mean()
        nifty_df['EMA21'] = nifty_df['Close'].ewm(span=21, adjust=False).mean()
        
        delta = nifty_df['Close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        nifty_df['RSI'] = 100 - (100 / (1 + rs))
        
        last_row = nifty_df.iloc[-1]
        c1, c2, c3 = st.columns(3)
        c1.metric("Spot Price", f"{last_row['Close']:,.2f}")
        c2.metric("RSI (14)", f"{last_row['RSI']:.1f}")
        
        if last_row['EMA9'] > last_row['EMA21'] and last_row['RSI'] > 55:
            c3.success("🟢 CALL (CE) Momentum")
        elif last_row['EMA9'] < last_row['EMA21'] and last_row['RSI'] < 45:
            c3.error("🔴 PUT (PE) Momentum")
        else:
            c3.warning("🟡 Sideways / Wait")
    except Exception:
        st.info("Signal data loading...")

# TAB 2: 7%+ MOMENTUM STOCKS
with tab2:
    st.subheader("🔥 Nifty Momentum Scanner (Big Movers)")
    stocks = ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS", "SBIN.NS", "BHARTIARTL.NS", "TATAMOTORS.NS", "LT.NS", "AXISBANK.NS", "BAJFINANCE.NS", "ADANIENT.NS"]
    movers = []
    for s in stocks:
        try:
            sdf = yf.download(s, period="2d", interval="1d", progress=False)
            if isinstance(sdf.columns, pd.MultiIndex):
                sdf.columns = sdf.columns.get_level_values(0)
            if len(sdf) >= 2:
                c_price = float(sdf['Close'].iloc[-1])
                p_price = float(sdf['Close'].iloc[-2])
                chg = ((c_price - p_price) / p_price) * 100
                movers.append({"Stock": s.replace(".NS", ""), "Price": round(c_price, 2), "Change %": round(chg, 2)})
        except Exception:
            pass
    if movers:
        mdf = pd.DataFrame(movers).sort_values(by="Change %", ascending=False)
        big_movers = mdf[mdf["Change %"].abs() >= 3.0]
        if not big_movers.empty:
            st.success("🚨 Strong Breakout Stocks (3%+ to 7%+ Move):")
            st.dataframe(big_movers, use_container_width=True, hide_index=True)
        st.write("All Tracked Momentum Stocks:")
        st.dataframe(mdf, use_container_width=True, hide_index=True)

# TAB 3: 3:15 EXPIRY RADAR
with tab3:
    st.subheader("🎯 3:00 - 3:15 PM Expiry Sniper Levels")
    st.info("3:00 PM પછી દિવસના High અને Low તૂટે ત્યારે ઝડપી Zero-to-Hero મુવ આવે છે.")
    try:
        exp_df = yf.download("^NSEI", period="1d", interval="5m", progress=False)
        if isinstance(exp_df.columns, pd.MultiIndex):
            exp_df.columns = exp_df.columns.get_level_values(0)
        day_high = float(exp_df['High'].max())
        day_low = float(exp_df['Low'].min())
        curr_p = float(exp_df['Close'].iloc[-1])
        
        ec1, ec2, ec3 = st.columns(3)
        ec1.metric("Day High (CE Breakout)", f"{day_high:,.2f}")
        ec2.metric("Current NIFTY", f"{curr_p:,.2f}")
        ec3.metric("Day Low (PE Breakdown)", f"{day_low:,.2f}")
        
        if curr_p >= day_high * 0.999:
            st.success("🚀 NIFTY Day High પાસે છે! CE Breakout પર નજર રાખો.")
        elif curr_p <= day_low * 1.001:
            st.error("🔻 NIFTY Day Low પાસે છે! PE Breakdown પર નજર રાખો.")
        else:
            st.warning("⏳ Range ની વચ્ચે છે. High અથવા Low તૂટવાની રાહ જુઓ.")
    except Exception:
        st.write("Data fetching...")

# TAB 4: 3:30 BTST SCANNER
with tab4:
    st.subheader("🌙 3:15 - 3:30 PM BTST Setup")
    st.write("જો માર્કેટ દિવસના Top 15% ની નજીક બંધ થાય તો Bullish BTST (CE) અને Bottom 15% ની નજીક બંધ થાય તો Bearish BTST (PE) બને છે.")
    try:
        btst_df = yf.download("^NSEI", period="1d", interval="15m", progress=False)
        if isinstance(btst_df.columns, pd.MultiIndex):
            btst_df.columns = btst_df.columns.get_level_values(0)
        h = float(btst_df['High'].max())
        l = float(btst_df['Low'].min())
        c = float(btst_df['Close'].iloc[-1])
        pos = ((c - l) / (h - l)) * 100 if (h - l) > 0 else 50
        
        st.metric("Closing Strength (0% = Low, 100% = High)", f"{pos:.1f}%")
        if pos >= 80:
            st.success("🟢 Strong Bullish Closing -> Next Day Gap-Up / CE BTST Setup")
        elif pos <= 20:
            st.error("🔴 Strong Bearish Closing -> Next Day Gap-Down / PE BTST Setup")
        else:
            st.info("⚪ Neutral Closing -> Avoid BTST")
    except Exception:
        st.write("Data fetching...")
