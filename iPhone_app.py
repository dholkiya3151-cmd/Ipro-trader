import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime
import pytz

# --- PAGE CONFIG (iPhone Friendly) ---
st.set_page_config(page_title="iPro Trader", page_icon="📱", layout="centered")

# --- CUSTOM CSS FOR MOBILE UI ---
st.markdown("""
    <style>
    .block-container {padding-top: 1rem; padding-bottom: 2rem; padding-left: 0.8rem; padding-right: 0.8rem;}
    div[data-testid="stMetricValue"] {font-size: 1.3rem !important;}
    .stTabs [data-baseweb="tab-list"] {gap: 4px;}
    .stTabs [data-baseweb="tab"] {padding: 6px 10px; font-size: 0.85rem;}
    </style>
""", unsafe_allow_html=True)

# --- 4-DIGIT PIN SECURITY ---
MY_PIN = "1234"  # <-- અહીં તમારો મનપસંદ 4-અંકનો PIN બદલી શકો છો

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.title("🔐 iPro Trader Login")
    st.write("તમારો ૪-અંકનો પર્સનલ PIN દાખલ કરો:")
    pin_input = st.text_input("4-Digit PIN", type="password", max_chars=4, placeholder="****")
    if st.button("Unlock App 🔓", use_container_width=True):
        if pin_input == MY_PIN:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("❌ ખોટો PIN! ફરી પ્રયત્ન કરો.")
    st.stop()

# --- TIME & MARKET STATUS (IST) ---
ist = pytz.timezone('Asia/Kolkata')
now_ist = datetime.now(ist)
current_time_str = now_ist.strftime("%I:%M %p")
current_hour = now_ist.hour
current_minute = now_ist.minute
weekday = now_ist.strftime("%A")

# --- SYMBOLS DICTIONARY ---
INDICES = {
    "NIFTY 50": "^NSEI",
    "BANK NIFTY": "^NSEBANK",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
    "MIDCPNIFTY": "NIFTY_MID_SELECT.NS",
    "SENSEX": "^BSESN",
    "BANKEX": "BSE-BANK.BO",
    "INDIA VIX": "^INDIAVIX",
    "GIFT NIFTY (Proxy/Spot)": "^NSEI"
}

NIFTY50_STOCKS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "BHARTIARTL.NS",
    "SBIN.NS", "INFY.NS", "LICI.NS", "ITC.NS", "HINDUNILVR.NS",
    "LT.NS", "BAJFINANCE.NS", "HCLTECH.NS", "MARUTI.NS", "SUNPHARMA.NS",
    "ADANIENT.NS", "KOTAKBANK.NS", "TITAN.NS", "ONGC.NS", "TATAMOTORS.NS",
    "NTPC.NS", "AXISBANK.NS", "ADANIPORTS.NS", "ULTRACEMCO.NS", "ASIANPAINT.NS",
    "COALINDIA.NS", "BAJAJFINSV.NS", "DMART.NS", "HAL.NS", "POWERGRID.NS",
    "WIPRO.NS", "M&M.NS", "IOC.NS", "JIOFIN.NS", "TRENT.NS",
    "BEL.NS", "VBL.NS", "ZOMATO.NS", "DLF.NS", "INDIGO.NS",
    "TATASTEEL.NS", "SIEMENS.NS", "PIDILITIND.NS", "GRASIM.NS", "SBILIFE.NS",
    "TECHM.NS", "HINDALCO.NS", "JSWSTEEL.NS", "CIPLA.NS", "DRREDDY.NS"
]

# --- HEADER & REFRESH ---
col_h1, col_h2 = st.columns([3, 1])
with col_h1:
    st.markdown(f"### 📱 iPro Trader | `{current_time_str}`")
with col_h2:
    if st.button("🔄 Refresh"):
        st.cache_data.clear()
        st.rerun()

# --- EXPIRY & BTST AUTO BANNER ---
if (current_hour == 15 and 0 <= current_minute <= 25):
    st.error("🚨 **3:00 - 3:15 EXPIRY & BTST SNIPER ACTIVE!** માર્કેટમાં મોટી મૂવમેન્ટનો સમય શરૂ થઈ ગયો છે.")

# --- DATA FETCHING FUNCTIONS ---
@st.cache_data(ttl=60)
def get_intraday_data(ticker, interval="5m"):
    try:
        df = yf.download(ticker, period="1d", interval=interval, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except Exception:
        return pd.DataFrame()

@st.cache_data(ttl=120)
def get_index_summary():
    summary = []
    for name, sym in INDICES.items():
        try:
            t = yf.Ticker(sym)
            hist = t.history(period="2d", interval="15m")
            if len(hist) >= 2:
                curr = hist['Close'].iloc[-1]
                prev_day = t.history(period="5d", interval="1d")['Close'].iloc[-2]
                chg = curr - prev_day
                pct = (chg / prev_day) * 100
                summary.append({"Name": name, "Price": round(curr, 2), "Chg": round(chg, 2), "Pct": round(pct, 2)})
        except Exception:
            pass
    return pd.DataFrame(summary)

def analyze_pre_movement(df):
    if len(df) < 20:
        return "ડેટા ઓછો છે", "Neutral", 0
    df['SMA20'] = df['Close'].rolling(20).mean()
    df['STD20'] = df['Close'].rolling(20).std()
    df['Upper'] = df['SMA20'] + (2 * df['STD20'])
    df['Lower'] = df['SMA20'] - (2 * df['STD20'])
    df['BB_Width'] = (df['Upper'] - df['Lower']) / df['SMA20']
    
    # RSI
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    
    curr_width = df['BB_Width'].iloc[-1]
    avg_width = df['BB_Width'].mean()
    curr_rsi = df['RSI'].iloc[-1]
    curr_close = df['Close'].iloc[-1]
    curr_vol = df['Volume'].iloc[-1]
    avg_vol = df['Volume'].mean()

    score = 0
    reasons = []
    
    # Squeeze Check (Pre-movement)
    if curr_width < avg_width * 0.85:
        score += 2
        reasons.append("🔥 Bollinger Squeeze (મોટી મૂવમેન્ટ તૈયાર)")
    
    # Volume Spike
    if curr_vol > avg_vol * 1.5 and avg_vol > 0:
        score += 2
        reasons.append("📊 અચાનક વોલ્યુમ વધ્યું")
        
    # Direction
    if curr_close > df['Upper'].iloc[-1] or curr_rsi > 62:
        direction = "BULLISH (CE તરફ) 🟢"
    elif curr_close < df['Lower'].iloc[-1] or curr_rsi < 38:
        direction = "BEARISH (PE તરફ) 🔴"
    else:
        direction = "SIDEWAYS / WAIT 🟡"
        
    return " | ".join(reasons) if reasons else "સામાન્ય ચાલ", direction, round(curr_rsi, 1)

# --- 5 TABS STRUCTURE ---
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Indices & Chart",
    "🚀 7%+ & Advance",
    "🏢 Nifty 50",
    "⚡ Expiry (3:00)",
    "🌙 BTST (3:15)"
])

# ==========================================
# TAB 1: LIVE INDICES & INTRADAY CANDLES
# ==========================================
with tab1:
    st.subheader("🌐 All Indices & GIFT Nifty")
    idx_df = get_index_summary()
    if not idx_df.empty:
        cols = st.columns(2)
        for i, row in idx_df.iterrows():
            with cols[i % 2]:
                st.metric(
                    label=row['Name'],
                    value=f"{row['Price']:,.2f}",
                    delta=f"{row['Chg']:+.2f} ({row['Pct']:+.2f}%)"
                )
    
    st.divider()
    st.subheader("🕯️ સવારથી અત્યાર સુધીનો કેન્ડલ ચાર્ટ")
    selected_asset = st.selectbox("ચાર્ટ જોવા માટે પસંદ કરો:", list(INDICES.keys()) + NIFTY50_STOCKS)
    tf = st.radio("ટાઇમફ્રેમ:", ["1m", "5m", "15m"], horizontal=True, index=1)
    
    ticker_to_plot = INDICES.get(selected_asset, selected_asset)
    df_chart = get_intraday_data(ticker_to_plot, interval=tf)
    
    if not df_chart.empty:
        fig = go.Figure(data=[go.Candlestick(
            x=df_chart.index,
            open=df_chart['Open'],
            high=df_chart['High'],
            low=df_chart['Low'],
            close=df_chart['Close'],
            name=selected_asset
        )])
        fig.update_layout(
            height=380,
            margin=dict(l=5, r=5, t=25, b=5),
            xaxis_rangeslider_visible=False,
            template="plotly_dark",
            title=f"{selected_asset} (9:15 AM થી અત્યાર સુધી)"
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("હાલ માર્કેટ બંધ છે અથવા ડેટા ઉપલબ્ધ નથી.")

# ==========================================
# TAB 2: ADVANCE 7%+ & LONG MOVEMENT RADAR
# ==========================================
with tab2:
    st.subheader("🚀 મૂવમેન્ટ પહેલાના એડવાન્સ સિગ્નલ")
    st.caption("Bollinger Squeeze + Volume Spike ના આધારે આવનારી મોટી લોંગ મૂવમેન્ટ:")
    
    for name in ["NIFTY 50", "BANK NIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"]:
        df_sig = get_intraday_data(INDICES[name], interval="5m")
        status, direction, rsi_val = analyze_pre_movement(df_sig)
        with st.container(border=True):
            st.markdown(f"**{name}** — {direction}")
            st.write(f"સંકેત: {status} | RSI: `{rsi_val}`")

# ==========================================
# TAB 3: NIFTY 50 MOMENTUM STOCKS
# ==========================================
with tab3:
    st.subheader("🏢 Nifty 50 મૂવમેન્ટ શેર્સ સ્કેનર")
    if st.button("🔍 Scan All 50 Stocks Now", use_container_width=True):
        with st.spinner("૫૦ શેર્સ સ્કેન થઈ રહ્યા છે... (૧૦-૧૫ સેકન્ડ લાગશે)"):
            data = yf.download(NIFTY50_STOCKS, period="2d", interval="1d", progress=False)['Close']
            movers = []
            for sym in NIFTY50_STOCKS:
                try:
                    prev = data[sym].iloc[-2]
                    curr = data[sym].iloc[-1]
                    pct = ((curr - prev) / prev) * 100
                    movers.append({"Stock": sym.replace(".NS", ""), "Price": round(curr, 2), "Change %": round(pct, 2)})
                except Exception:
                    pass
            df_movers = pd.DataFrame(movers).sort_values(by="Change %", ascending=False)
            
            st.success("🔥 Top Gainers (CE Option Focus)")
            st.dataframe(df_movers.head(10), use_container_width=True, hide_index=True)
            
            st.error("❄️ Top Losers (PE Option Focus)")
            st.dataframe(df_movers.tail(10).sort_values(by="Change %"), use_container_width=True, hide_index=True)
            
            big_moves = df_movers[df_movers["Change %"].abs() >= 5.0]
            if not big_moves.empty:
                st.warning("⚡ 5% થી 7%+ મોટી મૂવમેન્ટ વાળા શેર્સ:")
                st.dataframe(big_moves, use_container_width=True, hide_index=True)
    else:
        st.info("ઉપરનું બટન દબાવીને નિફ્ટી 50 ના તમામ શેર્સની લાઇવ મૂવમેન્ટ જુઓ.")

# ==========================================
# TAB 4: EXPIRY MOVEMENT LEVELS (3:00 - 3:15)
# ==========================================
with tab4:
    st.subheader("⚡ Expiry Special: 3:00 to 3:15 Sniper")
    st.info(f"આજનો દિવસ: **{weekday}**")
    
    expiry_map = {
        "Monday": "MIDCPNIFTY",
        "Tuesday": "FINNIFTY",
        "Wednesday": "BANKNIFTY",
        "Thursday": "NIFTY 50",
        "Friday": "SENSEX / BANKEX"
    }
    today_exp = expiry_map.get(weekday, "NIFTY 50")
    st.success(f"🎯 આજની મુખ્ય એક્સપાયરી: **{today_exp}**")
    
    exp_choice = st.selectbox("એક્સપાયરી લેવલ જોવા ઇન્ડેક્સ પસંદ કરો:", ["NIFTY 50", "BANK NIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX", "BANKEX"])
    df_exp = get_intraday_data(INDICES[exp_choice], interval="5m")
    
    if not df_exp.empty:
        day_high = df_exp['High'].max()
        day_low = df_exp['Low'].min()
        curr_p = df_exp['Close'].iloc[-1]
        step = 100 if "BANK" in exp_choice or "SENSEX" in exp_choice else 50
        atm_strike = round(curr_p / step) * step
        
        c1, c2, c3 = st.columns(3)
        c1.metric("Day High (Res)", f"{day_high:,.0f}")
        c2.metric("ATM Strike", f"{atm_strike}")
        c3.metric("Day Low (Sup)", f"{day_low:,.0f}")
        
        st.markdown("---")
        st.markdown("**📌 3:00 થી 3:15 એક્સપાયરી સ્ટ્રેટેજી:**")
        if curr_p >= day_high * 0.998:
            st.success(f"🚀 **{exp_choice} Day High તોડવાની તૈયારીમાં છે!** `{atm_strike} CE` માં મોટી મૂવમેન્ટ આવી શકે.")
        elif curr_p <= day_low * 1.002:
            st.error(f"🔻 **{exp_choice} Day Low તોડવાની તૈયારીમાં છે!** `{atm_strike} PE` માં મોટી મૂવમેન્ટ આવી શકે.")
        else:
            st.warning(f"⏳ ભાવ અત્યારે રેન્જની વચ્ચે છે. `{day_high:,.0f}` ઉપર જાય તો CE અને `{day_low:,.0f}` નીચે જાય તો PE પકડવો.")

# ==========================================
# TAB 5: 3:15 BTST SCANNER
# ==========================================
with tab5:
    st.subheader("🌙 3:15 BTST Scanner (Buy Today Sell Tomorrow)")
    st.caption("જે શેર કે ઇન્ડેક્સ દિવસના હાઈ (Day High) કે લો (Day Low) નજીક મજબૂત બંધ થઈ રહ્યા હોય:")
    
    if st.button("🔎 Find 3:15 BTST Setups", use_container_width=True):
        with st.spinner("BTST સેટઅપ શોધાઈ રહ્યા છે..."):
            btst_list = []
            check_list = ["^NSEI", "^NSEBANK"] + NIFTY50_STOCKS[:25]
            for sym in check_list:
                df_b = get_intraday_data(sym, interval="15m")
                if not df_b.empty:
                    d_high = df_b['High'].max()
                    d_low = df_b['Low'].min()
                    close_p = df_b['Close'].iloc[-1]
                    
                    if close_p >= d_high * 0.996:
                        btst_list.append({"Symbol": sym.replace(".NS", ""), "Signal": "BULLISH BTST (CE) 🟢", "Close": round(close_p, 2), "Day High": round(d_high, 2)})
                    elif close_p <= d_low * 1.004:
                        btst_list.append({"Symbol": sym.replace(".NS", ""), "Signal": "BEARISH BTST (PE) 🔴", "Close": round(close_p, 2), "Day Low": round(d_low, 2)})
            
            if btst_list:
                st.dataframe(pd.DataFrame(btst_list), use_container_width=True, hide_index=True)
            else:
                st.info("હાલ કોઈ સ્ટ્રોંગ BTST સેટઅપ મળ્યો નથી (બપોરે 3:10 થી 3:25 વચ્ચે ચેક કરવું શ્રેષ્ઠ રહેશે).")
