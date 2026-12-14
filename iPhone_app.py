import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime, time, timedelta
import pytz
import os
from streamlit_autorefresh import st_autorefresh

# પેજ સેટિંગ્સ (iPhone મોબાઈલ માટે ઓપ્ટિમાઈઝ)
st.set_page_config(page_title="iPro Trader Pro", page_icon="📈", layout="centered")

# 30 સેકન્ડ ઓટો રિફ્રેશ
st_autorefresh(interval=30000, key="datarefresh")

# કસ્ટમ CSS મોબાઈલ લુક માટે
st.markdown("""
    <style>
    .block-container {padding-top: 1rem; padding-bottom: 2rem; padding-left: 0.8rem; padding-right: 0.8rem;}
    .intraday-card {
        background: linear-gradient(135deg, #0f2027 0%, #203a43 50%, #2c5364 100%);
        border: 2px solid #00e676;
        border-radius: 12px;
        padding: 15px;
        margin-bottom: 15px;
        color: white;
    }
    .blast-card {
        background: linear-gradient(135deg, #1a1c24 0%, #2d1b2e 100%);
        border: 2px solid #ff4b4b;
        border-radius: 12px;
        padding: 15px;
        margin-bottom: 15px;
        color: white;
    }
    .stMetric {background-color: #1e2129; padding: 8px; border-radius: 8px;}
    </style>
""", unsafe_allow_html=True)

# 1. PIN મેનેજમેન્ટ (ડિફોલ્ટ 1234, એપની અંદરથી બદલી શકાય)
PIN_FILE = "user_pin.txt"
def get_saved_pin():
    if os.path.exists(PIN_FILE):
        with open(PIN_FILE, "r") as f:
            p = f.read().strip()
            if len(p) == 4 and p.isdigit():
                return p
    return "1234"

def save_new_pin(new_p):
    with open(PIN_FILE, "w") as f:
        f.write(new_p)

CORRECT_PIN = get_saved_pin()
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
today_date = now.date()

# 2. ઓટો એક્સપાયરી તારીખ કેલેન્ડર (SEBI નિયમ: Nifty=મંગળવાર, Sensex=ગુરુવાર + રજા એડજસ્ટમેન્ટ)
HOLIDAYS = {
    "2026-12-25", "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31",
    "2026-04-03", "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26",
    "2026-09-14", "2026-10-02", "2026-10-20", "2026-11-10", "2026-11-24"
}

def adjust_holiday(d):
    while d.strftime("%Y-%m-%d") in HOLIDAYS or d.weekday() >= 5:
        d -= timedelta(days=1)
    return d

def get_next_expiry_dates(ref_date):
    days_to_tue = (1 - ref_date.weekday()) % 7
    next_tue = adjust_holiday(ref_date + timedelta(days=days_to_tue))
    if next_tue < ref_date:
        next_tue = adjust_holiday(ref_date + timedelta(days=days_to_tue + 7))
        
    days_to_thu = (3 - ref_date.weekday()) % 7
    next_thu = adjust_holiday(ref_date + timedelta(days=days_to_thu))
    if next_thu < ref_date:
        next_thu = adjust_holiday(ref_date + timedelta(days=days_to_thu + 7))
        
    is_monthly_tue = ((next_tue + timedelta(days=7)).month != next_tue.month)
    is_monthly_thu = ((next_thu + timedelta(days=7)).month != next_thu.month)
    
    return next_tue, next_thu, is_monthly_tue, is_monthly_thu

nifty_exp, sensex_exp, is_m_tue, is_m_thu = get_next_expiry_dates(today_date)

st.title("📱 iPro Trader (All-in-One)")
st.caption(f"🕒 લાઈવ સમય: {now.strftime('%d-%b-%Y | %I:%M:%S %p')}")

if today_date == nifty_exp:
    exp_name, exp_ticker, strike_step = "NIFTY", "^NSEI", 50
    m_txt = " + BANKNIFTY + FINNIFTY + MIDCAP (Monthly)" if is_m_tue else " (Weekly)"
    st.error(f"🔥 **આજે NIFTY{m_txt} Expiry છે! તારીખ: {nifty_exp.strftime('%d-%b-%Y')}**")
elif today_date == sensex_exp:
    exp_name, exp_ticker, strike_step = "SENSEX", "^BSESN", 100
    m_txt = " + BANKEX (Monthly)" if is_m_thu else " (Weekly)"
    st.error(f"🔥 **આજે SENSEX{m_txt} Expiry છે! તારીખ: {sensex_exp.strftime('%d-%b-%Y')}**")
else:
    if nifty_exp <= sensex_exp:
        exp_name, exp_ticker, strike_step = "NIFTY", "^NSEI", 50
    else:
        exp_name, exp_ticker, strike_step = "SENSEX", "^BSESN", 100
    st.info(f"📅 **આગામી Expiry:** NIFTY: **{nifty_exp.strftime('%d-%b')}** | SENSEX: **{sensex_exp.strftime('%d-%b')}**")

@st.cache_data(ttl=25)
def fetch_data(ticker, period="5d", interval="5m"):
    try:
        df = yf.download(ticker, period=period, interval=interval, progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.dropna(subset=['Close'])
        return df
    except Exception:
        return pd.DataFrame()

# 3. તમામ 6 મુખ્ય ઇન્ડેક્સ + India VIX લાઈવ ભાવ
indices = {
    "NIFTY 50": "^NSEI",
    "SENSEX": "^BSESN",
    "BANK NIFTY": "^NSEBANK",
    "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
    "MIDCAP": "^NSEMDCP50",
    "BANKEX": "BSE-BANK.BO"
}

cols = st.columns(3)
long_alerts = []
for i, (name, sym) in enumerate(indices.items()):
    df_i = fetch_data(sym, period="5d", interval="5m")
    if not df_i.empty and len(df_i) >= 2:
        curr = float(df_i['Close'].iloc[-1])
        prev = float(df_i['Close'].iloc[-2])
        chg = ((curr - prev) / prev) * 100
        if abs(chg) >= 0.7:
            long_alerts.append(f"⚡ **{name}** માં ઝડપી મુવમેન્ટ ({chg:+.2f}%) આવી રહી છે!")
        with cols[i % 3]:
            st.metric(name, f"{curr:,.1f}", f"{chg:+.2f}%")

df_vix = fetch_data("^INDIAVIX", period="5d", interval="1d")
if not df_vix.empty and len(df_vix) >= 2:
    vix_curr = float(df_vix['Close'].iloc[-1])
    vix_prev = float(df_vix['Close'].iloc[-2])
    vix_chg = ((vix_curr - vix_prev) / vix_prev) * 100
    vix_note = "🔥 હાઈ વોલેટિલિટી (ઓપ્શન ઝડપથી ભાગશે)" if vix_curr > 15 else "❄️ લો વોલેટિલિટી (બ્રેકઆઉટ પર જ ટ્રેડ લેવો)"
    st.caption(f"📊 **India VIX:** {vix_curr:.2f} ({vix_chg:+.2f}%) — {vix_note}")

if long_alerts:
    for al in long_alerts:
        st.warning(al)

st.divider()

# ઓપ્શન એનાલિસિસ ફંક્શન (આખા દિવસ માટે અને એક્સપાયરી બંને માટે)
def analyze_option(df, idx_name, step, base_atm_prem):
    close = df['Close']
    high = df['High']
    low = df['Low']
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()
    delta = close.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rsi = 100 - (100 / (1 + (gain / loss)))
    
    sma20 = close.rolling(window=20).mean()
    std20 = close.rolling(window=20).std()
    bb_width = ((sma20 + 2*std20) - (sma20 - 2*std20)) / sma20 * 100
    
    spot = float(close.iloc[-1])
    c_ema9 = float(ema9.iloc[-1])
    c_ema21 = float(ema21.iloc[-1])
    c_rsi = float(rsi.iloc[-1])
    c_bb = float(bb_width.iloc[-1])
    avg_bb = float(bb_width.tail(20).mean())
    
    rec_high = float(high.tail(3).max())
    rec_low = float(low.tail(3).min())
    atm = round(spot / step) * step
    
    bull_pts = sum([spot > c_ema9, c_ema9 > c_ema21, c_rsi > 52, spot >= rec_high * 0.9995])
    bear_pts = sum([spot < c_ema9, c_ema9 < c_ema21, c_rsi < 48, spot <= rec_low * 1.0005])
    
    if bull_pts >= bear_pts:
        opt_dir = "CE (કોલ)"
        strike = atm
        pts = max(rec_high - spot, step * 0.12)
        entry = round(base_atm_prem + (pts * 0.45), 1)
        trig = round(rec_high, 1)
        dir_txt = "ઉપર (Breakout)"
    else:
        opt_dir = "PE (પુટ)"
        strike = atm
        pts = max(spot - rec_low, step * 0.12)
        entry = round(base_atm_prem + (pts * 0.45), 1)
        trig = round(rec_low, 1)
        dir_txt = "નીચે (Breakdown)"
        
    score = max(bull_pts, bear_pts)
    squeeze = c_bb < avg_bb
    return {
        "idx": idx_name, "spot": spot, "strike": strike, "dir": opt_dir,
        "entry": entry, "trig": trig, "dir_txt": dir_txt, "rsi": c_rsi,
        "score": score, "squeeze": squeeze, "bull": bull_pts, "bear": bear_pts,
        "rec_high": rec_high, "rec_low": rec_low, "high": high, "low": low
    }

# 4. આખા દિવસનું લાઈવ ઇન્ટ્રાડે ઓપ્શન રડાર (9:15 AM થી 3:00 PM - 7% / 15% / 25%)
st.subheader("⚡ આખા દિવસનું લાઈવ ઓપ્શન રડાર (7% • 15% • 25%)")
intraday_choice = st.selectbox("આખા દિવસના ટ્રેડ માટે ઇન્ડેક્સ પસંદ કરો:", ["NIFTY", "BANK NIFTY", "SENSEX"], index=0)
intra_map = {
    "NIFTY": ("^NSEI", 50, 120.0),
    "BANK NIFTY": ("^NSEBANK", 100, 260.0),
    "SENSEX": ("^BSESN", 100, 290.0)
}
i_tick, i_step, i_base = intra_map[intraday_choice]
df_intra = fetch_data(i_tick, period="5d", interval="5m")

if not df_intra.empty and len(df_intra) > 20:
    res = analyze_option(df_intra, intraday_choice, i_step, i_base)
    
    # સાઈડવેઝ માર્કેટ ચેક
    range_5 = (float(res['high'].tail(5).max()) - float(res['low'].tail(5).min())) / res['spot'] * 100
    if range_5 < 0.12 and (45 <= res['rsi'] <= 55):
        st.warning(f"⚠️ **સાઈડવેઝ માર્કેટ ({intraday_choice}):** રેન્જ નાની છે, બ્રેકઆઉટ વગર ઓપ્શન ન ખરીદવો.")
    else:
        st.success(f"✅ **ટ્રેન્ડિંગ માર્કેટ ({intraday_choice}):** મુવમેન્ટ એક્ટિવ છે, લેવલ તૂટતા એન્ટ્રી લઈ શકાય.")

    # CE vs PE તાકાત મીટર
    ce_str = int((res['bull'] / 4) * 100)
    pe_str = int((res['bear'] / 4) * 100)
    if ce_str == pe_str:
        ce_str, pe_str = (55, 45) if res['rsi'] >= 50 else (45, 55)
    st.write(f"⚡ **{intraday_choice} તાકાત મીટર:** 🟢 Call (CE): **{ce_str}%** | 🔴 Put (PE): **{pe_str}%**")
    st.progress(ce_str / 100)

    # 7%, 15%, 25% ટાર્ગેટ
    t7 = round(res['entry'] * 1.07, 1)
    t15 = round(res['entry'] * 1.15, 1)
    t25 = round(res['entry'] * 1.25, 1)
    sl_i = round(res['entry'] * 0.85, 1)
    
    if res['score'] == 4 and res['squeeze']:
        i_prob = "🔥 25% મોટી મુવમેન્ટની પ્રબળ સંભાવના (Strong Breakout)"
    elif res['score'] >= 3:
        i_prob = "🟡 15% ઝડપી મુવમેન્ટની સંભાવના (Momentum Active)"
    else:
        i_prob = "🟢 7% થી 10% સ્કેલ્પિંગ સંભાવના (વેઈટ ફોર બ્રેકઆઉટ)"

    st.markdown(f"""
    <div class="intraday-card">
        <h4 style="margin:0; color:#00e676;">📊 લાઈવ ઇન્ટ્રાડે ઓપ્શન સેટઅપ (આખો દિવસ)</h4>
        <p style="font-size:1.1rem; margin:6px 0;"><b>બેસ્ટ ઓપ્શન:</b> <span style="color:#ffeb3b; font-size:1.25rem;"><b>{res['idx']} {res['strike']} {res['dir']}</b></span></p>
        <p style="margin:4px 0;">📌 <b>કયા રેટ પર લેવા મૂકવો:</b> જ્યારે {res['idx']} <b>{res['trig']}</b> ની {res['dir_txt']} નીકળે, ત્યારે ઓપ્શન <b>₹{res['entry']}</b> ની ઉપર ખરીદવો.</p>
        <p style="margin:4px 0;">🎯 <b>ઇન્ટ્રાડે ટાર્ગેટ (નીચેથી ઉપર):</b><br>
        • ટાર્ગેટ 1 (<b>+7%</b>): <b>₹{t7}</b><br>
        • ટાર્ગેટ 2 (<b>+15%</b>): <b>₹{t15}</b><br>
        • 🚀 ટાર્ગેટ 3 (<b>+25%</b>): <b>₹{t25}</b></p>
        <p style="margin:4px 0; color:#ff8a80;">🛡️ <b>સ્ટોપ-લોસ (SL):</b> ₹{sl_i}</p>
        <hr style="border-color:#3a6073; margin:8px 0;">
        <p style="margin:0; font-size:0.9rem; color:#e0f7fa;"><b>અગાઉથી સંકેત:</b> {i_prob} | RSI: {res['rsi']:.1f}</p>
    </div>
    """, unsafe_allow_html=True)

st.divider()

# 5. 3:15 PM ખાસ એક્સપાયરી બ્લાસ્ટ રડાર (Zero-to-Hero)
st.subheader(f"🔥 3:15 PM ખાસ એક્સપાયરી બ્લાસ્ટ રડાર ({exp_name})")
df_exp = fetch_data(exp_ticker, period="5d", interval="5m")

if not df_exp.empty and len(df_exp) > 20:
    is_expiry_day = (today_date in [nifty_exp, sensex_exp])
    is_315_window = (time(14, 30) <= now.time() <= time(15, 25))
    
    exp_res = analyze_option(df_exp, exp_name, strike_step, 32.0 if is_expiry_day else 85.0)
    # OTM સ્ટ્રાઈક બ્લાસ્ટ માટે
    blast_strike = exp_res['strike'] + strike_step if "CE" in exp_res['dir'] else exp_res['strike'] - strike_step
    b_entry = round(exp_res['entry'] * 0.65, 1)
    b_t1 = round(b_entry * 1.25, 1)
    b_t2 = round(b_entry * 1.60, 1)
    b_jackpot = round(b_entry * 2.20, 1)
    b_sl = round(b_entry * 0.70, 1)

    st.markdown(f"""
    <div class="blast-card">
        <h4 style="margin:0; color:#ffeb3b;">💣 3:15 એક્સપાયરી જેકપોટ સ્કેનર (2:30 થી 3:25 PM)</h4>
        <p style="font-size:1.1rem; margin:6px 0;"><b>બ્લાસ્ટ ઓપ્શન:</b> <span style="color:#00e676; font-size:1.25rem;"><b>{exp_name} {blast_strike} {exp_res['dir']}</b></span></p>
        <p style="margin:4px 0;">📌 <b>ક્યારે લેવા મૂકવો:</b> 2:45 પછી {exp_name} <b>{exp_res['trig']}</b> તોડે ત્યારે <b>₹{b_entry}</b> ની ઉપર ખરીદવો.</p>
        <p style="margin:4px 0;">🚀 <b>એક્સપાયરી બ્લાસ્ટ ટાર્ગેટ:</b> <b>₹{b_t1}</b> (+25%) ➔ <b>₹{b_t2}</b> (+60%) ➔ <b>₹{b_jackpot}+</b> (ડબલ+)</p>
        <p style="margin:4px 0; color:#ff8a80;">🛡️ <b>સ્ટોપ-લોસ (SL):</b> ₹{b_sl}</p>
    </div>
    """, unsafe_allow_html=True)

    if is_315_window and is_expiry_day:
        st.warning("⏰ અત્યારે 3:15 એક્સપાયરી બ્લાસ્ટ વિન્ડો ચાલુ છે! બ્રેકઆઉટ વગર એન્ટ્રી ન લેવી.")

    # 6. આજના સપોર્ટ અને રેઝિસ્ટન્સ લેવલ (Pivot Points)
    df_daily = fetch_data(exp_ticker, period="5d", interval="1d")
    if not df_daily.empty and len(df_daily) >= 2:
        p_high = float(df_daily['High'].iloc[-2])
        p_low = float(df_daily['Low'].iloc[-2])
        p_close = float(df_daily['Close'].iloc[-2])
        pivot = (p_high + p_low + p_close) / 3
        r1 = (2 * pivot) - p_low
        s1 = (2 * pivot) - p_high
        r2 = pivot + (p_high - p_low)
        s2 = pivot - (p_high - p_low)
        
        st.subheader(f"📐 {exp_name} સપોર્ટ & રેઝિસ્ટન્સ (Pivot Levels)")
        p_cols = st.columns(5)
        p_cols[0].metric("S2", f"{s2:,.0f}")
        p_cols[1].metric("S1", f"{s1:,.0f}")
        p_cols[2].metric("Pivot", f"{pivot:,.0f}")
        p_cols[3].metric("R1", f"{r1:,.0f}")
        p_cols[4].metric("R2", f"{r2:,.0f}")

st.divider()

# 7. લાઈવ કૅન્ડલસ્ટિક ચાર્ટ
st.subheader("📊 લાઈવ કૅન્ડલસ્ટિક ચાર્ટ (માર્કેટ ઓપનથી)")
chart_choice = st.selectbox("ચાર્ટ જોવા માટે ઇન્ડેક્સ પસંદ કરો:", list(indices.keys()), index=0)
df_chart = fetch_data(indices[chart_choice], period="5d", interval="5m")

if not df_chart.empty:
    df_today = df_chart.tail(50)
    c_ema9 = df_chart['Close'].ewm(span=9, adjust=False).mean().tail(50)
    c_ema21 = df_chart['Close'].ewm(span=21, adjust=False).mean().tail(50)
    
    fig = go.Figure(data=[go.Candlestick(
        x=df_today.index,
        open=df_today['Open'],
        high=df_today['High'],
        low=df_today['Low'],
        close=df_today['Close'],
        name=chart_choice
    )])
    fig.add_trace(go.Scatter(x=df_today.index, y=c_ema9, line=dict(color='cyan', width=1.5), name='EMA 9'))
    fig.add_trace(go.Scatter(x=df_today.index, y=c_ema21, line=dict(color='orange', width=1.5), name='EMA 21'))
    fig.update_layout(height=320, margin=dict(l=0, r=0, t=10, b=0), xaxis_rangeslider_visible=False, template="plotly_dark")
    st.plotly_chart(fig, use_container_width=True)

st.divider()

# 8. Nifty 50 મોમેન્ટમ શેર્સ
st.subheader("🔥 Nifty 50 મોમેન્ટમ શેર્સ (લાઈવ મુવમેન્ટ)")
nifty_stocks = {
    "RELIANCE": "RELIANCE.NS",
    "HDFC BANK": "HDFCBANK.NS",
    "ICICI BANK": "ICICIBANK.NS",
    "INFOSYS": "INFY.NS",
    "TCS": "TCS.NS",
    "SBI": "SBIN.NS",
    "BHARTI AIRTEL": "BHARTIARTL.NS",
    "BAJAJ FINANCE": "BAJFINANCE.NS",
    "L&T": "LT.NS",
    "AXIS BANK": "AXISBANK.NS"
}

stock_rows = []
for s_name, s_tick in nifty_stocks.items():
    df_s = fetch_data(s_tick, period="5d", interval="1d")
    if not df_s.empty and len(df_s) >= 2:
        s_curr = float(df_s['Close'].iloc[-1])
        s_prev = float(df_s['Close'].iloc[-2])
        s_chg = ((s_curr - s_prev) / s_prev) * 100
        signal = "🚀 તેજી" if s_chg >= 1.5 else ("🔻 મંદી" if s_chg <= -1.5 else "➖ નોર્મલ")
        stock_rows.append({"શેર": s_name, "ભાવ (₹)": f"{s_curr:,.1f}", "ફેરફાર %": f"{s_chg:+.2f}%", "સંકેત": signal})

if stock_rows:
    st.dataframe(pd.DataFrame(stock_rows), use_container_width=True, hide_index=True)

st.divider()

# 9. 3:30 PM BTST અલર્ટ
st.subheader("🌙 3:30 PM BTST (કાલ માટે) અલર્ટ")
if not df_exp.empty:
    day_open = float(df_exp['Open'].iloc[-15]) if len(df_exp) >= 15 else float(df_exp['Open'].iloc[0])
    spot_last = float(df_exp['Close'].iloc[-1])
    if spot_last > day_open:
        st.success(f"🟢 **BTST CALL (CE) સંકેત:** {exp_name} મજબૂત બંધ થઈ રહ્યું છે. કાલે ગેપ-અપની સંભાવના.")
    elif spot_last < day_open:
        st.error(f"🔴 **BTST PUT (PE) સંકેત:** {exp_name} નબળું બંધ થઈ રહ્યું છે. કાલે ગેપ-ડાઉનની સંભાવના.")
    else:
        st.info("⚪ **BTST ટાળવું:** માર્કેટ સાઈડવેઝ રેન્જમાં છે, ઓવરનાઈટ રિસ્ક ન લેવું.")

st.divider()

# 10. PIN (પાસવર્ડ) બદલવાનું સેટિંગ
with st.expander("⚙️ સેટિંગ્સ: PIN (પાસવર્ડ) બદલો / લોગઆઉટ"):
    old_p = st.text_input("જૂનો PIN નાખો:", type="password", max_chars=4, key="old_pin")
    new_p = st.text_input("નવો 4-ડિજિટ PIN નાખો:", type="password", max_chars=4, key="new_pin")
    if st.button("નવો PIN સેવ કરો", use_container_width=True):
        if old_p != CORRECT_PIN:
            st.error("❌ જૂનો PIN ખોટો છે!")
        elif len(new_p) != 4 or not new_p.isdigit():
            st.error("❌ નવો PIN માત્ર 4 આંકડાનો (Numbers) હોવો જોઈએ!")
        else:
            save_new_pin(new_p)
            st.query_params["auth"] = new_p
            st.success(f"✅ પાસવર્ડ બદલાઈ ગયો! હવે તમારો નવો PIN **{new_p}** છે.")
    
    if st.button("🔒 એપ લોક (Logout) કરો", use_container_width=True):
        st.session_state.auth = False
        st.query_params.clear()
        st.rerun()

st.caption("⚠️ નોંધ: આ એપ માત્ર શૈક્ષણિક અને ચાર્ટ વિશ્લેષણ માટે છે. ટ્રેડ લેતા પહેલા બ્રોકર ચાર્ટ પર પ્રીમિયમ રેટ ચકાસવો.")
