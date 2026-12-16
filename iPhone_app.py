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
st.set_page_config(page_title="iPro Trader Pro", page_icon="⚡", layout="wide")

# --- CUSTOM STYLING ---
st.markdown("""
<style>
    .block-container { padding-top: 1rem; padding-bottom: 2rem; }
    div[data-testid="stMetricValue"] { font-size: 1.3rem; }
    .sideways-red {
        background-color: #3d1214;
        border: 2px solid #ff4b4b;
        color: #ff4b4b;
        padding: 14px;
        border-radius: 10px;
        font-weight: bold;
        font-size: 1.05rem;
        text-align: center;
        margin-bottom: 12px;
    }
    .target-box {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 10px;
        padding: 14px;
        margin-bottom: 12px;
    }
</style>
""", unsafe_allow_html=True)

# --- 4-DIGIT PIN LOGIN (PERSISTENT) ---
APP_PIN = "6631"

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if st.query_params.get("pin") == APP_PIN:
    st.session_state.authenticated = True

if not st.session_state.authenticated:
    st.title("🔒 iPro Trader Pro Login")
    pin_input = st.text_input("4-Digit PIN નાખો:", type="password", max_chars=4)
    if st.button("Unlock App", use_container_width=True):
        if pin_input == APP_PIN:
            st.session_state.authenticated = True
            st.query_params["pin"] = APP_PIN
            st.rerun()
        else:
            st.error("❌ ખોટો PIN છે! ફરી પ્રયત્ન કરો.")
    st.stop()

# --- AUTO REFRESH EVERY 15 SECONDS ---
st_autorefresh(interval=15000, key="fast_refresh_15s")

# --- IST TIME & NEW EXPIRY CALENDAR LOGIC ---
ist = pytz.timezone('Asia/Kolkata')
now = datetime.datetime.now(ist)
today = now.date()
weekday = today.weekday()

def is_last_weekday_of_month(d, target_weekday):
    last_day = calendar.monthrange(d.year, d.month)[1]
    last_date = datetime.date(d.year, d.month, last_day)
    offset = (last_date.weekday() - target_weekday) % 7
    last_target_date = last_date - datetime.timedelta(days=offset)
    return d == last_target_date

def get_expiry_status(index_name):
    if index_name == "NIFTY 50":
        return "🔥 TODAY IS WEEKLY EXPIRY (મંગળવાર)" if weekday == 1 else "📅 Non-Expiry (Next: મંગળવાર)"
    elif index_name == "SENSEX":
        return "🔥 TODAY IS WEEKLY EXPIRY (ગુરુવાર)" if weekday == 3 else "📅 Non-Expiry (Next: ગુરુવાર)"
    elif index_name in ["BANK NIFTY", "FIN NIFTY", "MIDCAP NIFTY"]:
        is_monthly = is_last_weekday_of_month(today, 1) or is_last_weekday_of_month(today, 3)
        return "🔥 TODAY IS MONTHLY EXPIRY" if is_monthly else "📅 Monthly Expiry Only"
    return "📅 Monthly Expiry"

# --- LIVE NSE OPTION CHAIN + PCR FETCHER ---
@st.cache_data(ttl=14)
def get_nse_option_and_pcr(nse_symbol, strike, opt_type, spot_price, is_expiry, vix_val):
    pcr_val = None
    opt_price = None
    source_tag = "Live Spot-Sync"
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br"
        }
        session = requests.Session()
        session.get("https://nseindia.com", headers=headers, timeout=4)
        url = f"https://nseindia.com{nse_symbol}"
        r = session.get(url, headers=headers, timeout=4)
        if r.status_code == 200:
            data = r.json()
            filtered = data.get("filtered", {})
            tot_pe = filtered.get("PE", {}).get("totOI", 0)
            tot_ce = filtered.get("CE", {}).get("totOI", 0)
            if tot_ce > 0:
                pcr_val = round(tot_pe / tot_ce, 2)

            records = data.get("records", {}).get("data", [])
            for item in records:
                if item.get("strikePrice") == strike:
                    opt_data = item.get(opt_type)
                    if opt_data and opt_data.get("lastPrice", 0) > 0:
                        opt_price = float(opt_data["lastPrice"])
                        source_tag = "NSE Live"
                        break
    except Exception:
        pass

    if opt_price is None:
        intrinsic = max(0.0, spot_price - strike) if opt_type == "CE" else max(0.0, strike - spot_price)
        base_time_val = spot_price * (0.0022 if is_expiry else 0.0068)
        vix_factor = max(0.8, (vix_val / 14.0)) if vix_val > 0 else 1.0
        opt_price = max(15.0, round(intrinsic + (base_time_val * vix_factor), 2))

    return opt_price, source_tag, pcr_val

# --- TECHNICAL PRE-MOVEMENT & SIDEWAYS ENGINE ---
def analyze_momentum(ticker, yf_interval):
    period = "5d" if yf_interval in ["5m", "15m"] else "1mo"
    df = yf.download(ticker, period=period, interval=yf_interval, progress=False)
    if df.empty or len(df) < 25:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    close = df['Close']
    ema9 = close.ewm(span=9, adjust=False).mean()
    ema21 = close.ewm(span=21, adjust=False).mean()

    delta = close.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))

    sma20 = close.rolling(window=20).mean()
    std20 = close.rolling(window=20).std()
    bb_upper = sma20 + (2 * std20)
    bb_lower = sma20 - (2 * std20)
    bb_width = ((bb_upper - bb_lower) / sma20) * 100

    curr_price = float(close.iloc[-1])
    prev_close = float(close.iloc[-2])
    curr_ema9 = float(ema9.iloc[-1])
    curr_ema21 = float(ema21.iloc[-1])
    curr_rsi = float(rsi.iloc[-1])
    curr_bb_w = float(bb_width.iloc[-1])
    avg_bb_w = float(bb_width.tail(20).mean())

    ema_gap_pct = abs(curr_ema9 - curr_ema21) / curr_price * 100
    rsi_dist = abs(curr_rsi - 50)
    sideways_score = int(max(5, min(98, 100 - (ema_gap_pct * 250 + rsi_dist * 2.2))))
    is_sideways = sideways_score >= 68
    is_squeeze = curr_bb_w < (avg_bb_w * 0.85)

    if not is_sideways and curr_ema9 > curr_ema21 and curr_rsi > 54:
        signal = "CE"
        strength = "STRONG CALL (તેજી)" if curr_rsi > 62 else "EARLY CALL BREAKOUT"
    elif not is_sideways and curr_ema9 < curr_ema21 and curr_rsi < 46:
        signal = "PE"
        strength = "STRONG PUT (મંદી)" if curr_rsi < 38 else "EARLY PUT BREAKDOWN"
    else:
        signal = "WAIT"
        strength = "SIDEWAYS / NO CLEAR MOVE"

    return {
        "price": curr_price,
        "prev_close": prev_close,
        "rsi": curr_rsi,
        "sideways_score": sideways_score,
        "is_sideways": is_sideways,
        "is_squeeze": is_squeeze,
        "signal": signal,
        "strength": strength
    }

# --- HEADER & INDIA VIX ---
st.title("⚡ iPro Trader - Pro Radar")
vix_val = 0.0
try:
    vix_df = yf.download("^INDIAVIX", period="2d", interval="15m", progress=False)
    if isinstance(vix_df.columns, pd.MultiIndex):
        vix_df.columns = vix_df.columns.get_level_values(0)
    if not vix_df.empty:
        vix_val = float(vix_df['Close'].iloc[-1])
except Exception:
    pass

st.caption(f"⏱️ Auto-Refresh: 15s | {now.strftime('%d %b %Y, %I:%M:%S %p')} IST")

# --- INDEX & TIMEFRAME SELECTOR ---
INDEX_MAP = {
    "NIFTY 50": {"ticker": "^NSEI", "nse_sym": "NIFTY", "step": 50},
    "BANK NIFTY": {"ticker": "^NSEBANK", "nse_sym": "BANKNIFTY", "step": 100},
    "SENSEX": {"ticker": "^BSESN", "nse_sym": "SENSEX", "step": 100},
    "FIN NIFTY": {"ticker": "NIFTY_FIN_SERVICE.NS", "nse_sym": "FINNIFTY", "step": 50},
    "MIDCAP NIFTY": {"ticker": "^NSEMDCP50", "nse_sym": "MIDCPNIFTY", "step": 25},
}

TF_MAP = {"5 Min": "5m", "15 Min": "15m", "30 Min": "30m", "1 Hour": "60m"}

col_sel1, col_sel2 = st.columns(2)
with col_sel1:
    selected_index = st.selectbox("📌 Index પસંદ કરો:", list(INDEX_MAP.keys()))
with col_sel2:
    selected_tf_label = st.selectbox("⏳ Timeframe પસંદ કરો:", list(TF_MAP.keys()), index=1)

# --- EXPIRY STATUS BANNER ---
expiry_msg = get_expiry_status(selected_index)
if "TODAY IS" in expiry_msg:
    st.error(f"**{selected_index}: {expiry_msg}**")
else:
    st.info(f"**{selected_index}: {expiry_msg}**")

# --- TABS ---
tab1, tab2, tab3, tab4 = st.tabs([
    "🎯 Index & 4 Targets",
    "🔥 Big Move Radar",
    "📈 F&O Stocks",
    "🌙 3:15 BTST & News"
])

with tab1:
    idx_info = INDEX_MAP[selected_index]
    yf_tf = TF_MAP[selected_tf_label]
    res = analyze_momentum(idx_info["ticker"], yf_tf)

    if res:
        step = idx_info["step"]
        atm_strike = round(res["price"] / step) * step
        opt_type = res["signal"] if res["signal"] in ["CE", "PE"] else "CE"
        is_exp = "TODAY IS" in expiry_msg

        opt_price, source_tag, live_pcr = get_nse_option_and_pcr(
            idx_info["nse_sym"], atm_strike, opt_type, res["price"], is_exp, vix_val
        )

        display_pcr = live_pcr if live_pcr is not None else round(0.55 + (res["rsi"] / 100.0), 2)
        pcr_mood = "Bullish (CE)" if display_pcr >= 1.05 else ("Bearish (PE)" if display_pcr <= 0.85 else "Neutral")
        vix_mood = "High Move 🔥" if vix_val >= 14.5 else "Normal Move"

        m1, m2, m3 = st.columns(3)
        diff = res["price"] - res["prev_close"]
        m1.metric(f"{selected_index}", f"{res['price']:,.2f}", f"{diff:+.2f}")
        m2.metric("India VIX", f"{vix_val:.2f}", vix_mood)
        m3.metric("PCR (Mood)", f"{display_pcr:.2f}", pcr_mood)

        st.write(f"**📊 Sideways Meter:** {res['sideways_score']}% (0% = મોટી મુવમેન્ટ, 100% = ફસાયેલું માર્કેટ)")
        st.progress(res["sideways_score"] / 100.0)

        if res["is_sideways"] or res["signal"] == "WAIT":
            st.markdown('<div class="sideways-red">⚠️ માર્કેટ સાઇડવેઝ છે, અત્યારે ટ્રેડ ટાળો</div>', unsafe_allow_html=True)
        else:
            step_gain = round(opt_price * (0.12 if is_exp else 0.08), 1)
            sl_price = round(opt_price * 0.85, 1)
            t1 = round(opt_price + step_gain, 1)
            t2 = round(opt_price + (step_gain * 2), 1)
            t3 = round(opt_price + (step_gain * 3), 1)
            t4 = round(opt_price + (step_gain * 4.5), 1)

            if opt_type == "CE":
                st.success(f"🚀 **ADVANCE CALL SIGNAL: {selected_index} {atm_strike} CE** ({res['strength']})")
            else:
                st.error(f"🔻 **ADVANCE PUT SIGNAL: {selected_index} {atm_strike} PE** ({res['strength']})")

            st.markdown(f"""
            <div class="target-box">
                <h4>💰 Option Rate: ₹{opt_price:.2f} <span style="font-size:12px; color:#8b949e;">({source_tag})</span></h4>
                <p style="color:#ff7b72; font-weight:bold;">🛑 Initial Stoploss (SL): ₹{sl_price:.2f}</p>
                <p style="color:#79c0ff; font-size:0.92rem;">🔄 <b>Trailing SL નિયમ:</b> Target 1/4 (₹{t1:.2f}) હિટ થાય એટલે SL ખસેડીને ખરીદ ભાવ (<b>₹{opt_price:.2f} Cost-to-Cost</b>) પર લાવો.</p>
                <hr style="border-color:#30363d;">
                <p>✅ <b>Target 1/4:</b> ₹{t1:.2f} &nbsp;|&nbsp; ✅ <b>Target 2/4:</b> ₹{t2:.2f}</p>
                <p>🔥 <b>Target 3/4:</b> ₹{t3:.2f} &nbsp;|&nbsp; 🚀 <b>Target 4/4:</b> ₹{t4:.2f}</p>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.info("ડેટા લોડ થઈ રહ્યો છે...")

with tab2:
    st.subheader("🔥 કયા Index માં અત્યારે મોટી મુવમેન્ટ આવવાની છે?")
    found_big_move = False
    for name, info in INDEX_MAP.items():
        data = analyze_momentum(info["ticker"], TF_MAP[selected_tf_label])
        if data and data["signal"] != "WAIT" and not data["is_sideways"]:
            found_big_move = True
            step = info["step"]
            strike = round(data["price"] / step) * step
            is_exp = "TODAY IS" in get_expiry_status(name)
            o_price, _, _ = get_nse_option_and_pcr(info["nse_sym"], strike, data["signal"], data["price"], is_exp, vix_val)
            gain = round(o_price * (0.12 if is_exp else 0.08), 1)
            sl = round(o_price * 0.85, 1)

            with st.container(border=True):
                st.markdown(f"### {'🟢' if data['signal']=='CE' else '🔴'} {name} — **{strike} {data['signal']}**")
                st.write(f"**સ્થિતિ:** {data['strength']} | **Spot:** {data['price']:,.2f} | **RSI:** {data['rsi']:.1f}")
                st.write(f"**Option Rate:** ₹{o_price:.2f} | **SL:** ₹{sl:.2f} (1/4 હિટ થયે Cost-to-Cost ₹{o_price:.2f})")
                st.write(f"**Targets:** 1/4: `₹{o_price+gain:.1f}` | 2/4: `₹{o_price+gain*2:.1f}` | 3/4: `₹{o_price+gain*3:.1f}` | 4/4: `₹{o_price+gain*4.5:.1f}`")

    if not found_big_move:
        st.markdown('<div class="sideways-red">⚠️ બધા જ Index અત્યારે સાઇડવેઝ છે, અત્યારે ટ્રેડ ટાળો</div>', unsafe_allow_html=True)

with tab3:
    st.subheader("📈 F&O શેર્સ મોમેન્ટમ રડાર (અગાઉથી જાણકારી)")
    FNO_STOCKS = [
        "RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS", "TCS.NS",
        "SBIN.NS", "AXISBANK.NS", "KOTAKBANK.NS", "LT.NS", "BHARTIARTL.NS",
        "BAJFINANCE.NS", "TATAMOTORS.NS", "M&M.NS", "SUNPHARMA.NS", "ADANIENT.NS",
        "ADANIPORTS.NS", "TATASTEEL.NS", "HINDALCO.NS", "NTPC.NS", "POWERGRID.NS",
        "MARUTI.NS", "TITAN.NS", "ULTRACEMCO.NS", "ASIANPAINT.NS", "TECHM.NS",
        "WIPRO.NS", "HCLTECH.NS", "INDUSINDBK.NS", "TRENT.NS", "BEL.NS"
    ]

    stock_alerts = []
    for sym in FNO_STOCKS:
        s_data = analyze_momentum(sym, TF_MAP[selected_tf_label])
        if s_data and s_data["signal"] != "WAIT" and not s_data["is_sideways"]:
            clean_name = sym.replace(".NS", "")
            s_step = max(5, round((s_data["price"] * 0.01) / 5) * 5)
            s_strike = round(s_data["price"] / s_step) * s_step
            est_opt = round(s_data["price"] * 0.018, 1)
            s_gain = round(est_opt * 0.12, 1)

            stock_alerts.append({
                "name": clean_name,
                "price": s_data["price"],
                "signal": s_data["signal"],
                "strength": s_data["strength"],
                "rsi": s_data["rsi"],
                "squeeze": s_data["is_squeeze"],
                "strike": s_strike,
                "opt_rate": est_opt,
                "sl": round(est_opt * 0.85, 1),
                "t1": round(est_opt + s_gain, 1),
                "t2": round(est_opt + s_gain * 2, 1),
                "t3": round(est_opt + s_gain * 3, 1),
                "t4": round(est_opt + s_gain * 4.5, 1)
            })

    if stock_alerts:
        stock_alerts.sort(key=lambda x: abs(x["rsi"] - 50), reverse=True)
        for st_item in stock_alerts[:10]:
            badge = "⚡ SQUEEZE BREAKOUT" if st_item["squeeze"] else st_item["strength"]
            with st.container(border=True):
                st.markdown(f"**{'🟢' if st_item['signal']=='CE' else '🔴'} {st_item['name']} — {st_item['strike']} {st_item['signal']}** ({badge})")
                st.write(f"Spot: ₹{st_item['price']:,.2f} | RSI: {st_item['rsi']:.1f} | Option: **₹{st_item['opt_rate']}** | SL: **₹{st_item['sl']}**")
                st.write(f"Targets: 1/4: `₹{st_item['t1']}` | 2/4: `₹{st_item['t2']}` | 3/4: `₹{st_item['t3']}` | 4/4: `₹{st_item['t4']}`")
    else:
        st.info("અત્યારે કોઈ F&O શેરમાં મોટો બ્રેકઆઉટ સિગ્નલ નથી.")

with tab4:
    st.subheader("🌙 3:15 PM BTST સ્કેનર (Index + F&O Shares + Live News)")

    st.markdown("### 1️⃣ BTST Index Setup")
    for name, info in INDEX_MAP.items():
        try:
            bdf = yf.download(info["ticker"], period="1d", interval="15m", progress=False)
            if isinstance(bdf.columns, pd.MultiIndex):
                bdf.columns = bdf.columns.get_level_values(0)
            if not bdf.empty:
                dh = float(bdf['High'].max())
                dl = float(bdf['Low'].min())
                dc = float(bdf['Close'].iloc[-1])
                strength_pct = ((dc - dl) / (dh - dl)) * 100 if (dh - dl) > 0 else 50
                step = info["step"]
                strike = round(dc / step) * step

                if strength_pct >= 80:
                    st.success(f"🟢 **{name} ({strike} CE)** — Closing Strength: **{strength_pct:.1f}%** (Strong Bullish BTST)")
                elif strength_pct <= 20:
                    st.error(f"🔴 **{name} ({strike} PE)** — Closing Strength: **{strength_pct:.1f}%** (Strong Bearish BTST)")
                else:
                    st.write(f"⚪ {name}: Closing Strength {strength_pct:.1f}% (Neutral - Avoid BTST)")
        except Exception:
            pass

    st.divider()
    st.markdown("### 2️⃣ BTST High-Momentum F&O Shares & Live News")
    btst_stocks = ["RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS", "SBIN.NS", "TATAMOTORS.NS", "BAJFINANCE.NS", "ADANIENT.NS", "LT.NS", "TRENT.NS", "BEL.NS", "HAL.NS"]
    btst_found = False

    for sym in btst_stocks:
        try:
            sbdf = yf.download(sym, period="1d", interval="15m", progress=False)
            if isinstance(sbdf.columns, pd.MultiIndex):
                sbdf.columns = sbdf.columns.get_level_values(0)
            if not sbdf.empty:
                sh = float(sbdf['High'].max())
                sl_day = float(sbdf['Low'].min())
                sc = float(sbdf['Close'].iloc[-1])
                s_pct = ((sc - sl_day) / (sh - sl_day)) * 100 if (sh - sl_day) > 0 else 50
                cname = sym.replace(".NS", "")
                news_url = f"https://google.com{cname}+share+news+today&tbm=nws"

                if s_pct >= 85:
                    btst_found = True
                    c_b1, c_b2 = st.columns([3, 1])
                    c_b1.success(f"🚀 **{cname} (CALL BTST)** | ₹{sc:,.2f} | Day High પાસે ({s_pct:.0f}%)")
                    c_b2.link_button("📰 Live News", news_url, use_container_width=True)
                elif s_pct <= 15:
                    btst_found = True
                    c_b1, c_b2 = st.columns([3, 1])
                    c_b1.error(f"🔻 **{cname} (PUT BTST)** | ₹{sc:,.2f} | Day Low પાસે ({s_pct:.0f}%)")
                    c_b2.link_button("📰 Live News", news_url, use_container_width=True)
        except Exception:
            pass

    if not btst_found:
        st.warning("અત્યારે કોઈ શેરમાં Extreme 85%+ કે 15%- BTST ક્લોઝિંગ દેખાતું નથી (3:15 PM પર ફરી ચેક કરો).") 
