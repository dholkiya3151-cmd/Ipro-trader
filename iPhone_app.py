import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from datetime import datetime, time, timedelta
import pytz
from streamlit_autorefresh import st_autorefresh

# પેજ સેટિંગ્સ (કોમ્પ્યુટર અને iPhone બંને માટે Wide Pro Layout)
st.set_page_config(page_title="Private Pro Trader", page_icon="⚡", layout="wide")

# દર 30 સેકન્ડે ઓટો-રિફ્રેશ
st_autorefresh(interval=30000, key="datarefresh")

# કસ્ટમ Pro Dashboard CSS
st.markdown("""
<style>
.stApp { background-color: #0D1117; color: #E6EDF3; }
.header-box {
    background: linear-gradient(90deg, #161B22 0%, #1F2937 100%);
    padding: 15px 20px;
    border-radius: 12px;
    border: 1px solid #30363D;
    margin-bottom: 15px;
}
.card-intraday {
    background-color: #0F2922;
    border-left: 6px solid #00E676;
    border-top: 1px solid #1E463A;
    border-right: 1px solid #1E463A;
    border-bottom: 1px solid #1E463A;
    padding: 18px;
    border-radius: 12px;
    height: 100%;
}
.card-expiry {
    background-color: #2B1A0E;
    border-left: 6px solid #FF9100;
    border-top: 1px solid #4D3019;
    border-right: 1px solid #4D3019;
    border-bottom: 1px solid #4D3019;
    padding: 18px;
    border-radius: 12px;
    height: 100%;
}
.card-btst {
    background-color: #161B22;
    border-left: 6px solid #38BDF8;
    border: 1px solid #30363D;
    padding: 18px;
    border-radius: 12px;
    height: 100%;
}
.strike-green { font-size: 26px; font-weight: 800; color: #00E676; margin: 5px 0; }
.strike-orange { font-size: 26px; font-weight: 800; color: #FFAB40; margin: 5px 0; }
.target-pill {
    display: inline-block;
    background-color: #1C252E;
    border: 1px solid #30363D;
    padding: 8px 12px;
    border-radius: 8px;
    margin: 4px 4px 4px 0;
    font-weight: bold;
}
.sl-pill {
    background-color: #3B1219;
    border: 1px solid #FF5252;
    color: #FF8A80;
    padding: 8px 14px;
    border-radius: 8px;
    font-weight: bold;
    display: inline-block;
    margin-top: 8px;
}
.pivot-bar {
    background-color: #161B22;
    border: 1px solid #30363D;
    padding: 12px 18px;
    border-radius: 10px;
    margin: 15px 0;
    text-align: center;
}
</style>
""", unsafe_allow_html=True)

# લાઈવ ડેટા ફેચ ફંક્શન
@st.cache_data(ttl=25)
def get_index_data(symbol):
    try:
        df = yf.download(symbol, period="5d", interval="15m", progress=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except:
        return pd.DataFrame()

def calculate_rsi(series, period=14):
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

# ઇન્ડેક્સ પસંદગી અને લાઈવ ડેટા
ist = pytz.timezone('Asia/Kolkata')
now_ist = datetime.now(ist)

top_c1, top_c2, top_c3 = st.columns([2, 1, 1])
with top_c1:
    st.markdown("## ⚡ Private Pro Trader Dashboard")
with top_c2:
    selected_idx = st.selectbox("ઇન્ડેક્સ પસંદ કરો:", ["NIFTY 50", "BANKNIFTY", "SENSEX"], label_visibility="collapsed")
with top_c3:
    st.markdown(f"<div style='text-align:right; padding-top:8px; color:#8B949E;'>🕒 {now_ist.strftime('%I:%M:%S %p')} IST</div>", unsafe_allow_html=True)

symbol_map = {"NIFTY 50": "^NSEI", "BANKNIFTY": "^NSEBANK", "SENSEX": "^BSESN"}
step_map = {"NIFTY 50": 50, "BANKNIFTY": 100, "SENSEX": 100}

df = get_index_data(symbol_map[selected_idx])

if not df.empty and len(df) > 20:
    spot = float(df['Close'].iloc[-1])
    prev_close = float(df['Close'].iloc[-2])
    chg = spot - prev_close
    chg_pct = (chg / prev_close) * 100
    
    rsi_series = calculate_rsi(df['Close'])
    rsi_val = float(rsi_series.iloc[-1]) if not pd.isna(rsi_series.iloc[-1]) else 50.0
    
    # Pivot Levels ગણતરી
    prev_day = df.iloc[-26:-1] if len(df) >= 26 else df
    high_p = float(prev_day['High'].max())
    low_p = float(prev_day['Low'].min())
    pivot = (high_p + low_p + spot) / 3
    r1 = (2 * pivot) - low_p
    s1 = (2 * pivot) - high_p
    r2 = pivot + (high_p - low_p)
    s2 = pivot - (high_p - low_p)

    # ટ્રેન્ડ અને સ્ટ્રાઈક ગણતરી
    step = step_map[selected_idx]
    atm_strike = round(spot / step) * step
    
    if rsi_val >= 52 or chg > 0:
        trend_type = "CE"
        ce_power, pe_power = min(85, int(rsi_val + 15)), max(15, int(100 - rsi_val - 15))
        opt_name = f"{selected_idx.split()[0]} {atm_strike} CE (કોલ)"
        exp_opt = f"{selected_idx.split()[0]} {atm_strike + step} CE (કોલ)"
        break_lvl = round(spot + (step * 0.2), 1)
        condition_txt = f"જ્યારે {selected_idx.split()[0]} <b>{break_lvl}</b> ની ઉપર (Breakout) નીકળે, ત્યારે ખરીદવો."
    else:
        trend_type = "PE"
        pe_power, ce_power = min(85, int(100 - rsi_val + 10)), max(15, int(rsi_val - 10))
        opt_name = f"{selected_idx.split()[0]} {atm_strike} PE (પુટ)"
        exp_opt = f"{selected_idx.split()[0]} {atm_strike - step} PE (પુટ)"
        break_lvl = round(spot - (step * 0.2), 1)
        condition_txt = f"જ્યારે {selected_idx.split()[0]} <b>{break_lvl}</b> ની નીચે (Breakdown) નીકળે, ત્યારે ખરીદવો."

    est_prem = round(spot * 0.0052, 1)
    t1, t2, t3 = round(est_prem * 1.08, 1), round(est_prem * 1.16, 1), round(est_prem * 1.28, 1)
    sl_prem = round(est_prem * 0.85, 1)

    exp_prem = round(est_prem * 0.22, 1)
    et1, et2, et3 = round(exp_prem * 1.25, 1), round(exp_prem * 1.60, 1), round(exp_prem * 2.15, 1)
    esl = round(exp_prem * 0.70, 1)

    # હેડર સ્પોટ & તાકાત મીટર
    h1, h2, h3 = st.columns([2, 2, 1])
    with h1:
        color_c = "#00E676" if chg >= 0 else "#FF5252"
        st.markdown(f"<div class='header-box'><span style='color:#8B949E;'>{selected_idx} લાઈવ સ્પોટ</span><br><span style='font-size:28px; font-weight:bold; color:{color_c};'>{spot:,.2f}</span> <span style='color:{color_c};'>({chg:+.2f} / {chg_pct:+.2f}%)</span></div>", unsafe_allow_html=True)
    with h2:
        st.markdown(f"<div class='header-box'><span style='color:#8B949E;'>⚡ તાકાત મીટર</span><br><span style='font-size:20px; font-weight:bold; color:#00E676;'>🟢 Call (CE): {ce_power}%</span> &nbsp;|&nbsp; <span style='font-size:20px; font-weight:bold; color:#FF5252;'>🔴 Put (PE): {pe_power}%</span></div>", unsafe_allow_html=True)
    with h3:
        st.markdown(f"<div class='header-box'><span style='color:#8B949E;'>📊 RSI (14)</span><br><span style='font-size:24px; font-weight:bold; color:#38BDF8;'>{rsi_val:.1f}</span></div>", unsafe_allow_html=True)

    # 1. ઉપરની હરોળ: બાજુ-બાજુમાં 2 મુખ્ય કાર્ડ
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"""
        <div class="card-intraday">
            <h4>📊 લાઈવ ઈન્ટ્રાડે ઓપ્શન સેટઅપ (આખો દિવસ)</h4>
            <div style="color:#8B949E; font-size:13px;">બેસ્ટ ઓપ્શન:</div>
            <div class="strike-green">{opt_name}</div>
            <p style="margin-top:8px;">⚡ <b>કયા રેટ પર લેવા મૂકવો:</b><br>{condition_txt}</p>
            <div style="margin-top:12px; color:#8B949E; font-size:13px;">🎯 ઈન્ટ્રાડે ટાર્ગેટ (અંદાજિત પ્રીમિયમ ₹{est_prem} પર):</div>
            <div>
                <span class="target-pill" style="color:#00E676;">T1 (+8%): ₹{t1}</span>
                <span class="target-pill" style="color:#00E676;">T2 (+16%): ₹{t2}</span>
                <span class="target-pill" style="color:#00E676;">T3 (+28%): ₹{t3}</span>
            </div>
            <div class="sl-pill">🛑 સ્ટોપ-લોસ (SL): ₹{sl_prem}</div>
            <p style="margin-top:10px; font-size:12px; color:#A3E635;">💡 અગાઉથી સંકેત: 7% થી 10% સ્કેલ્પિંગ સંભાવના (વેઈટ ફોર બ્રેકઆઉટ)</p>
        </div>
        """, unsafe_allow_html=True)

    with col2:
        st.markdown(f"""
        <div class="card-expiry">
            <h4>🔥 3:15 PM ખાસ એક્સપાયરી બ્લાસ્ટ રડાર</h4>
            <div style="color:#8B949E; font-size:13px;">🎯 3:15 એક્સપાયરી જેકપોટ સ્કેનર (2:30 થી 3:25 PM):</div>
            <div class="strike-orange">{exp_opt}</div>
            <p style="margin-top:8px;">⚡ <b>ક્યારે લેવા મૂકવો:</b><br>2:45 પછી <b>{break_lvl}</b> તોડે ત્યારે <b>₹{exp_prem}</b> ની ઉપર ખરીદવો.</p>
            <div style="margin-top:12px; color:#8B949E; font-size:13px;">🎯 એક્સપાયરી બ્લાસ્ટ ટાર્ગેટ:</div>
            <div>
                <span class="target-pill" style="color:#FFAB40;">₹{et1} (+25%)</span> ➔
                <span class="target-pill" style="color:#FFAB40;">₹{et2} (+60%)</span> ➔
                <span class="target-pill" style="color:#FFAB40;">₹{et3}+ (ડબલ+)</span>
            </div>
            <div class="sl-pill">🛑 સ્ટોપ-લોસ (SL): ₹{esl}</div>
            <p style="margin-top:10px; font-size:12px; color:#FDBA74;">⏰ ટાઈમિંગ: માત્ર 2:45 PM થી 3:25 PM દરમિયાન જ એક્ટિવ</p>
        </div>
        """, unsafe_allow_html=True)

    # 2. વચ્ચેની પટ્ટી: સપોર્ટ & રેઝિસ્ટન્સ (Pivot Levels)
    st.markdown(f"""
    <div class="pivot-bar">
        <b>📐 {selected_idx} સપોર્ટ & રેઝિસ્ટન્સ (Pivot Levels):</b> &nbsp;&nbsp;&nbsp;
        <span class="target-pill" style="color:#00E676;">S2: {s2:,.1f}</span>
        <span class="target-pill" style="color:#00E676;">S1: {s1:,.1f}</span>
        <span class="target-pill" style="color:#E6EDF3;">Pivot: {pivot:,.1f}</span>
        <span class="target-pill" style="color:#FF5252;">R1: {r1:,.1f}</span>
        <span class="target-pill" style="color:#FF5252;">R2: {r2:,.1f}</span>
    </div>
    """, unsafe_allow_html=True)

    # 3. નીચેની હરોળ: ચાર્ટ + મોમેન્ટમ સ્ટોક્સ + BTST એલર્ટ
    b1, b2, b3 = st.columns([1.3, 1.1, 1])
    
    with b1:
        st.markdown(f"#### 📈 {selected_idx} લાઈવ ચાર્ટ (15m)")
        chart_df = df.tail(35)
        fig = go.Figure(data=[go.Candlestick(
            x=chart_df.index,
            open=chart_df['Open'], high=chart_df['High'],
            low=chart_df['Low'], close=chart_df['Close'],
            increasing_line_color='#00E676', decreasing_line_color='#FF5252'
        )])
        fig.add_hline(y=r1, line_dash="dot", line_color="#FF5252", annotation_text="R1")
        fig.add_hline(y=s1, line_dash="dot", line_color="#00E676", annotation_text="S1")
        fig.update_layout(
            height=330, margin=dict(l=10, r=10, t=10, b=10),
            paper_bgcolor="#161B22", plot_bgcolor="#161B22",
            font=dict(color="#E6EDF3"), xaxis_rangeslider_visible=False
        )
        st.plotly_chart(fig, use_container_width=True)

    with b2:
        st.markdown("#### 🚀 NIFTY 50 મોમેન્ટમ સ્ટોક્સ")
        stocks = ["RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS", "TATAMOTORS.NS"]
        rows = []
        for s in stocks:
            try:
                sdf = yf.download(s, period="2d", interval="1d", progress=False)
                if isinstance(sdf.columns, pd.MultiIndex):
                    sdf.columns = sdf.columns.get_level_values(0)
                if len(sdf) >= 2:
                    c_p = float(sdf['Close'].iloc[-1])
                    p_p = float(sdf['Close'].iloc[-2])
                    p_c = ((c_p - p_p) / p_p) * 100
                    sig = "🔥 બ્રેકઆઉટ" if p_c > 1 else ("📈 બુલિશ" if p_c > 0 else "🔻 નબળો")
                    rows.append({"સ્ટોક": s.replace(".NS", ""), "ભાવ (₹)": f"₹{c_p:,.1f}", "બદલાવ": f"{p_c:+.2f}%", "સંકેત": sig})
            except:
                pass
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    with b3:
        st.markdown(f"""
        <div class="card-btst">
            <h4>🌙 BTST ખાસ એલર્ટ (આવતીકાલ માટે)</h4>
            <p style="color:#8B949E; font-size:13px;">આજની ખરીદી, આવતીકાલની કમાણી (3:15 PM પછી)</p>
            <div style="background:#0D1117; padding:10px; border-radius:8px; margin:8px 0;">
                <b>ખાસ પિક:</b> <span style="color:#38BDF8; font-weight:bold;">{opt_name}</span>
            </div>
            <p>🎯 <b>ટાર્ગેટ 1:</b> ₹{round(est_prem * 1.15, 1)} (+15%)<br>
            🎯 <b>ટાર્ગેટ 2:</b> ₹{round(est_prem * 1.30, 1)} (+30%)</p>
            <div class="sl-pill">🛑 સ્ટોપ-લોસ (SL): ₹{round(est_prem * 0.80, 1)}</div>
            <p style="margin-top:10px; font-size:12px; color:#94A3B8;">⚠️ નોંધ: માત્ર 1 રાત માટે (3:15 થી 3:28 PM વચ્ચે જ લેવું).</p>
        </div>
        """, unsafe_allow_html=True)
else:
    st.warning("⏳ લાઈવ માર્કેટ ડેટા લોડ થઈ રહ્યો છે... થોડી સેકન્ડ રાહ જુઓ.")
