import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime, time
import pytz
from streamlit_autorefresh import st_autorefresh

# પેજ સેટિંગ્સ (iPhone મોબાઈલ માટે ઓપ્ટિમાઈઝ)
st.set_page_config(page_title="iPro Trader", page_icon="📈", layout="centered")

# 30 સેકન્ડ ઓટો રિફ્રેશ
st_autorefresh(interval=30000, key="datarefresh")

# કસ્ટમ CSS મોબાઈલ લુક માટે
st.markdown("""
    <style>
    .block-container {padding-top: 1rem; padding-bottom: 2rem; padding-left: 0.8rem; padding-right: 0.8rem;}
    .blast-card {
        background: linear-gradient(135deg, #1a1c24 0%, #2d1b2e 100%);
        border: 2px solid #ff4b4b;
        border-radius: 12px;
        padding: 15px;
        margin-bottom: 15px;
        color: white;
    }
    .prob-card {
        background-color: #161b22;
        border-left: 5px solid #00c853;
        border-radius: 8px;
        padding: 12px;
        margin-bottom: 10px;
        color: white;
    }
    .stMetric {background-color: #1e2129; padding: 10px; border-radius: 8px;}
    </style>
""", unsafe_allow_html=True)

# 1. PIN સુરક્ષા (રિફ્રેશ પર વારંવાર PIN નહીં માંગે)
CORRECT_PIN = "1234"
query_params = st.query_params
if "auth" not in st.session_state:
    st.session_state.auth = (query_params.get("auth") == CORRECT_PIN)

if not st.session_state.auth:
    st.title("🔐 iPro Trader Login")
    pin_input = st.text_input("4-ડિજિટ PIN દાખલ કરો:", type="password", max_chars=4)
    if st.button("લોગિન કરો", use_container_width=True):
        if pin_input == CORRECT_PIN:
            st.session_state.auth = True
            st.query_params["auth"] = CORRECT_PIN
            st.rerun()
        else:
            st.error("❌ ખોટો PIN! ફરી પ્રયત્ન કરો.")
    st.stop()

# ભારતીય સમય (IST)
ist = pytz.timezone('Asia/Kolkata')
now = datetime.now(ist)
weekday = now.weekday() # 0=Mon, 1=Tue, 2=Wed, 3=Thu, 4=Fri

# 2. આજની એક્સપાયરી ઓળખ (SEBI નવો નિયમ: Nifty=મંગળવાર, Sensex=ગુરુવાર)
def get_expiry_info(dt):
    day = dt.weekday()
    # મહિનાનો છેલ્લો મંગળવાર કે ગુરુવાર ચેક કરવું
    next_week = dt + pd.Timedelta(days=7)
    is_last_week = (next_week.month != dt.month)
    
    if day == 1: # મંગળવાર
        if is_last_week:
            return "NIFTY", "^NSEI", 50, "🔥 આજે NIFTY + BANKNIFTY + FINNIFTY + MIDCAP ની Monthly Expiry છે!"
        return "NIFTY", "^NSEI", 50, "🔥 આજે NIFTY ની Weekly Expiry છે! (મંગળવાર)"
    elif day == 3: # ગુરુવાર
        if is_last_week:
            return "SENSEX", "^BSESN", 100, "🔥 આજે SENSEX + BANKEX ની Monthly Expiry છે!"
        return "SENSEX", "^BSESN", 100, "🔥 આજે SENSEX ની Weekly Expiry છે! (ગુરુવાર)"
    elif day == 0: # સોમવાર
        return "NIFTY", "^NSEI", 50, "⏳ આવતીકાલે (મંગળવારે) NIFTY ની Weekly Expiry છે!"
    elif day == 2: # બુધવાર
        return "SENSEX", "^BSESN", 100, "⏳ આવતીકાલે (ગુરુવારે) SENSEX ની Weekly Expiry છે!"
    else:
        return "NIFTY", "^NSEI", 50, "📅 આગામી Weekly Expiry: મંગળવારે NIFTY અને ગુરુવારે SENSEX"

exp_name, exp_ticker, strike_step, exp_banner = get_expiry_info(now)

st.title("📱 iPro Trader (Option Radar)")
st.caption(f"🕒 લાઈવ સમય: {now.strftime('%d-%b-%Y | %I:%M:%S %p')}")
st.info(exp_banner)

# ડેટા લાવવાનું ફંક્શન
@st.cache_data(ttl=25)
def fetch_data(ticker, period="2d", interval="5m"):
    try:
        df = yf.download(ticker, period=period, interval=interval, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except Exception:
        return pd.DataFrame()

# 3. મુખ્ય ઇન્ડેક્સ લાઈવ ભાવ
indices = {
    "NIFTY 50": "^NSEI",
    "SENSEX": "^BSESN",
    "BANK NIFTY": "^NSEBANK",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
    "MIDCAP": "^NSEMDCP50"
}

cols = st.columns(3)
idx_prices = {}
for i, (name, sym) in enumerate(indices.items()):
    df_i = fetch_data(sym, period="2d", interval="5m")
    if not df_i.empty and len(df_i) >= 2:
        curr = float(df_i['Close'].iloc[-1])
        prev = float(df_i['Close'].iloc[-2])
        chg = ((curr - prev) / prev) * 100
        idx_prices[name] = curr
        with cols[i % 3]:
            st.metric(name, f"{curr:,.1f}", f"{chg:+.2f}%")

st.divider()

# 4. 3:15 PM ઓપ્શન બ્લાસ્ટ સ્કેનર (કયો ઓપ્શન, કયો રેટ, કેટલો ટાર્ગેટ?)
st.subheader(f"🚀 {exp_name} ઓપ્શન બ્લાસ્ટ & 7%-15% અલર્ટ")

df_exp = fetch_data(exp_ticker, period="2d", interval="5m")

if not df_exp.empty and len(df_exp) > 20:
    close = df_exp['Close']
    high = df_exp['High']
    low = df_exp['Low']
    
    # ટેકનિકલ ગણતરી (EMA 9, EMA 21, RSI, Bollinger Squeeze)
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()
    
    delta = close.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    
    sma20 = close.rolling(window=20).mean()
    std20 = close.rolling(window=20).std()
    bb_width = ((sma20 + 2*std20) - (sma20 - 2*std20)) / sma20 * 100
    
    spot = float(close.iloc[-1])
    curr_ema9 = float(ema9.iloc[-1])
    curr_ema21 = float(ema21.iloc[-1])
    curr_rsi = float(rsi.iloc[-1])
    curr_bb = float(bb_width.iloc[-1])
    avg_bb = float(bb_width.tail(20).mean())
    
    # છેલ્લી 3 કેન્ડલની રેન્જ
    recent_high = float(high.tail(3).max())
    recent_low = float(low.tail(3).min())
    
    # ATM સ્ટ્રાઈક પ્રાઈસ
    atm_strike = round(spot / strike_step) * strike_step
    
    # દિશા અને બ્લાસ્ટ સંભાવના નક્કી કરવી
    is_expiry_day = (weekday in [1, 3])
    is_315_window = (time(14, 30) <= now.time() <= time(15, 25))
    
    # બુલિશ (CE) કે બેરિશ (PE) સ્કોર
    bull_score = 0
    if spot > curr_ema9: bull_score += 1
    if curr_ema9 > curr_ema21: bull_score += 1
    if curr_rsi > 55: bull_score += 1
    if spot >= recent_high * 0.9995: bull_score += 1
    
    bear_score = 0
    if spot < curr_ema9: bear_score += 1
    if curr_ema9 < curr_ema21: bear_score += 1
    if curr_rsi < 45: bear_score += 1
    if spot <= recent_low * 1.0005: bear_score += 1

    # ઓપ્શન પ્રીમિયમ અંદાજ (એક્સપાયરી vs નોર્મલ દિવસ)
    base_prem = 32.0 if is_expiry_day else (115.0 if exp_name == "NIFTY" else 280.0)
    
    if bull_score >= bear_score:
        opt_type = "CE (કોલ)"
        strike = atm_strike if not is_expiry_day else atm_strike + strike_step
        points_needed = max(recent_high - spot, strike_step * 0.15)
        entry_prem = round(base_prem + (points_needed * 0.35), 1)
        trigger_spot = round(recent_high, 1)
        direction_txt = "ઉપર (Breakout)"
    else:
        opt_type = "PE (પુટ)"
        strike = atm_strike if not is_expiry_day else atm_strike - strike_step
        points_needed = max(spot - recent_low, strike_step * 0.15)
        entry_prem = round(base_prem + (points_needed * 0.35), 1)
        trigger_spot = round(recent_low, 1)
        direction_txt = "નીચે (Breakdown)"

    # ટાર્ગેટ અને SL ગણતરી
    t_7 = round(entry_prem * 1.08, 1)
    t_15 = round(entry_prem * 1.15, 1)
    t_blast = round(entry_prem * (1.85 if is_expiry_day else 1.35), 1)
    sl_prem = round(entry_prem * 0.78, 1)

    # સંભાવના ટકાવારી
    max_score = max(bull_score, bear_score)
    squeeze_active = curr_bb < avg_bb
    
    if max_score == 4 and squeeze_active:
        prob_label = "🔥 15%+ જેકપોટ બ્લાસ્ટ સંભાવના (High Alert)"
    elif max_score >= 3:
        prob_label = "🟡 10% થી 15% ઝડપી મુવમેન્ટ સંભાવના"
    else:
        prob_label = "🟢 7% થી 10% સ્કેલ્પિંગ સંભાવના (વેઈટ ફોર બ્રેકઆઉટ)"

    # 3:15 એક્સપાયરી બ્લાસ્ટ કાર્ડ
    st.markdown(f"""
    <div class="blast-card">
        <h4 style="margin:0; color:#ffeb3b;">🎯 3:15 & લાઈવ ઓપ્શન બ્લાસ્ટ રડાર</h4>
        <p style="font-size:1.1rem; margin:6px 0;"><b>સંભવિત ઓપ્શન:</b> <span style="color:#00e676; font-size:1.25rem;"><b>{exp_name} {strike} {opt_type}</b></span></p>
        <p style="margin:4px 0;">📌 <b>ક્યારે લેવા મૂકવો:</b> જ્યારે {exp_name} <b>{trigger_spot}</b> ની {direction_txt} નીકળે, ત્યારે ઓપ્શન <b>₹{entry_prem}</b> ની ઉપર ખરીદવો.</p>
        <p style="margin:4px 0;">📈 <b>કેટલો ઉપર જઈ શકે:</b><br>
        • ટાર્ગેટ 1 (7-10%): <b>₹{t_7}</b><br>
        • ટાર્ગેટ 2 (15%): <b>₹{t_15}</b><br>
        • 🚀 3:15 બ્લાસ્ટ ટાર્ગેટ: <b>₹{t_blast}+</b></p>
        <p style="margin:4px 0; color:#ff8a80;">🛡️ <b>સ્ટોપ-લોસ (SL):</b> ₹{sl_prem}</p>
        <hr style="border-color:#444; margin:8px 0;">
        <p style="margin:0; font-size:0.9rem; color:#80d8ff;"><b>અગાઉથી સંકેત:</b> {prob_label} | RSI: {curr_rsi:.1f}</p>
    </div>
    """, unsafe_allow_html=True)

    if is_315_window and is_expiry_day:
        st.warning("⏰ અત્યારે 3:15 એક્સપાયરી બ્લાસ્ટ વિન્ડો ચાલુ છે! બ્રેકઆઉટ વગર એન્ટ્રી ન લેવી.")

    # 5. લાઈવ 5-મિનિટ કૅન્ડલસ્ટિક ચાર્ટ
    st.subheader(f"📊 {exp_name} લાઈવ 5-મિનિટ ચાર્ટ")
    df_today = df_exp.tail(45)
    fig = go.Figure(data=[go.Candlestick(
        x=df_today.index,
        open=df_today['Open'],
        high=df_today['High'],
        low=df_today['Low'],
        close=df_today['Close'],
        name=exp_name
    )])
    fig.add_trace(go.Scatter(x=df_today.index, y=ema9.tail(45), line=dict(color='cyan', width=1.5), name='EMA 9'))
    fig.add_trace(go.Scatter(x=df_today.index, y=ema21.tail(45), line=dict(color='orange', width=1.5), name='EMA 21'))
    fig.update_layout(height=320, margin=dict(l=0, r=0, t=10, b=0), xaxis_rangeslider_visible=False, template="plotly_dark")
    st.plotly_chart(fig, use_container_width=True)

st.divider()

# 6. 3:30 PM BTST અલર્ટ
st.subheader("🌙 3:30 PM BTST (કાલ માટે) અલર્ટ")
if not df_exp.empty:
    day_open = float(df_exp['Open'].iloc[-15]) if len(df_exp) >= 15 else float(df_exp['Open'].iloc[0])
    if spot > day_open and curr_rsi > 58:
        st.success(f"🟢 **BTST CALL (CE) સંકેત:** {exp_name} મજબૂત બંધ થઈ રહ્યું છે. કાલે ગેપ-અપની સંભાવના.")
    elif spot < day_open and curr_rsi < 42:
        st.error(f"🔴 **BTST PUT (PE) સંકેત:** {exp_name} નબળું બંધ થઈ રહ્યું છે. કાલે ગેપ-ડાઉનની સંભાવના.")
    else:
        st.info("⚪ **BTST ટાળવું:** માર્કેટ સાઈડવેઝ રેન્જમાં છે, ઓવરનાઈટ રિસ્ક ન લેવું.")

st.caption("⚠️ નોંધ: આ એપ માત્ર શૈક્ષણિક અને ચાર્ટ વિશ્લેષણ માટે છે. ટ્રેડ લેતા પહેલા તમારા બ્રોકર ચાર્ટ પર પ્રીમિયમ રેટ જરૂર ચકાસવો.")
