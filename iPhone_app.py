def get_opt_rate_target(symbol, strike, opt_type, is_index=True):
    import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import requests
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
    st.subheader("🔒 iPro Trader Security")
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
st.markdown("🌐 **GIFT Nifty Live:** [Zerodha GIFT Nifty](https://zerodha.com) | [NiftyTrader Live](https://niftytrader.in)")

# બધા 6 મુખ્ય ઈન્ડેક્સ
indices = {
    "NIFTY 50": ("^NSEI", 50),
    "BANK NIFTY": ("^NSEBANK", 100),
    "SENSEX": ("^BSESN", 100),
    "FINNIFTY": ("NIFTY_FIN_SERVICE.NS", 50),
    "MIDCAP NIFTY": ("NIFTY_MID_SELECT.NS", 25),
    "BANKEX (BSE)": ("BSE-BANK.BO", 100)
}

# લાઈવ ઓપ્શન રેટ અને ટાર્ગેટ ફંક્શન
@st.cache_data(ttl=20)
def get_opt_rate_target(symbol, strike, opt_type, is_index=True):
    try:
        sym_map = {
            "NIFTY 50": "NIFTY",
            "BANK NIFTY": "BANKNIFTY",
            "FINNIFTY": "FINNIFTY",
            "MIDCAP NIFTY": "MIDCPNIFTY"
        }
        clean_sym = sym_map.get(symbol, symbol.replace(".NS", "").replace(" ", "").upper())
        if clean_sym in ["SENSEX", "BANKEX(BSE)"]:
            return "BSE Live N/A", "-", "-"
        api_type = "option-chain-indices" if is_index else "option-chain-equities"
        url = f"https://nseindia.com{api_type}?symbol={clean_sym}"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept-Language': 'en-US,en;q=0.9'
        }
        s = requests.Session()
        s.get("https://nseindia.com", headers=headers, timeout=3)
        data = s.get(url, headers=headers, timeout=4).json()
        for row in data['records']['data']:
            if row.get('strikePrice') == strike and opt_type in row:
                ltp = float(row[opt_type]['lastPrice'])
                if ltp > 0:
                    t1 = round(ltp * 1.12, 1)
                    t2 = round(ltp * 1.25, 1)
                    sl = round(ltp * 0.90, 1)
                    return f"₹{ltp}", f"₹{t1} / ₹{t2}", f"₹{sl}"
    except Exception:
        pass
    return "Fetching...", "-", "-"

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
            atm = int(round(curr_p / step) * step)

            if curr_p > ema9 >= ema21 and (54 <= rsi <= 68) and (curr_p >= recent_high * 0.9992):
                reason = "BB Squeeze + Breakout Ready" if is_squeeze else "Momentum Build-up"
                idx_alerts.append({
                    "Index": name,
                    "Strike": atm,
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
                    "Strike": atm,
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
            ltp, tgt, sl = get_opt_rate_target(item["Index"], item["Strike"], item["Type"], is_index=True)
            msg = (
                f"{'🚀' if item['Type']=='CE' else '🔻'} **{item['Index']} -> {item['Option']}**\n\n"
                f"Spot: {item['Spot']} | RSI: {item['RSI']}\n\n"
                f"📌 {item['Reason']}\n\n"
                f"<small>💰 Rate: {ltp} | 🎯 Tgt: {tgt} | 🛑 SL: {sl}</small>"
            )
            if item["Type"] == "CE":
                st.success(msg)
            else:
                st.error(msg)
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
    "NTPC.NS", "AXISBANK.NS", "ADANIPORTS.NS", "ULTRACEMCO.NS", "ASIANPAINT.NS",
    "COALINDIA.NS", "BAJAJFINSV.NS", "WIPRO.NS", "POWERGRID.NS", "M&M.NS",
    "NESTLEIND.NS", "JSWSTEEL.NS", "TATASTEEL.NS", "GRASIM.NS", "LTIM.NS",
    "TECHM.NS", "HINDALCO.NS", "SBILIFE.NS", "DRREDDY.NS", "CIPLA.NS",
    "BPCL.NS", "BRITANNIA.NS", "EICHERMOT.NS", "DIVISLAB.NS", "APOLLOHOSP.NS",
    "TATACONSUM.NS", "BAJAJ-AUTO.NS", "HEROMOTOCO.NS", "INDUSINDBK.NS", "SIEMENS.NS"
]

def get_stock_step(price):
    if price < 500: return 5
    elif price < 1000: return 10
    elif price < 2500: return 20
    elif price < 5000: return 50
    else: return 100

@st.cache_data(ttl=25)
def scan_nifty50_stocks():
    stock_alerts = []
    try:
        data = yf.download(nifty50_stocks, period="2d", interval="5m", group_by="ticker", progress=False)
        for sym in nifty50_stocks:
            try:
                df_s = data[sym].dropna()
                if len(df_s) < 22:
                    continue
                close = df_s['Close']
                high = df_s['High']
                low = df_s['Low']

                ema9 = close.ewm(span=9, adjust=False).mean().iloc[-1]
                ema21 = close.ewm(span=21, adjust=False).mean().iloc[-1]

                delta = close.diff()
                gain = (delta.where(delta > 0, 0)).rolling(window=14).mean().iloc[-1]
                loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean().iloc[-1]
                rs = gain / loss if loss != 0 else 0
                rsi = 100 - (100 / (1 + rs))

                curr_p = float(close.iloc[-1])
                recent_high = float(high.iloc[-6:-1].max())
                recent_low = float(low.iloc[-6:-1].min())
                step = get_stock_step(curr_p)
                atm = int(round(curr_p / step) * step)
                clean_name = sym.replace(".NS", "")

                if curr_p > ema9 >= ema21 and (56 <= rsi <= 70) and (curr_p >= recent_high * 0.9985):
                    stock_alerts.append({
                        "Stock": clean_name, "Price": round(curr_p, 1), "RSI": round(rsi, 1),
                        "Strike": atm, "Type": "CE", "Signal": "CALL તૈયારી"
                    })
                elif curr_p < ema9 <= ema21 and (30 <= rsi <= 44) and (curr_p <= recent_low * 1.0015):
                    stock_alerts.append({
                        "Stock": clean_name, "Price": round(curr_p, 1), "RSI": round(rsi, 1),
                        "Strike": atm, "Type": "PE", "Signal": "PUT તૈયારી"
                    })
            except Exception:
                continue
    except Exception:
        pass
    return stock_alerts[:6]

st.subheader("📊 Nifty 50 Stock Pre-Movement (મોટી મુવમેન્ટ માટે તૈયાર શેર)")
stk_ready = scan_nifty50_stocks()

if stk_ready:
    cols_s = st.columns(min(len(stk_ready), 3))
    for i, s_item in enumerate(stk_ready):
        with cols_s[i % 3]:
            ltp, tgt, sl = get_opt_rate_target(s_item["Stock"], s_item["Strike"], s_item["Type"], is_index=False)
            s_msg = (
                f"**{s_item['Stock']} (₹{s_item['Price']}) | {s_item['Signal']}**\n\n"
                f"{'🚀' if s_item['Type']=='CE' else '🔻'} {s_item['Strike']} {s_item['Type']} | RSI: {s_item['RSI']}\n\n"
                f"<small>💰 Rate: {ltp} | 🎯 Tgt: {tgt} | 🛑 SL: {sl}</small>"
            )
            if s_item["Type"] == "CE":
                st.success(s_msg)
            else:
                st.error(s_msg)
else:
    st.info("🔍 Nifty 50 ના શેરોમાં બ્રેકઆઉટ સ્કેન ચાલુ છે...")

st.markdown("---")

# ==========================================
# 3. LIVE CANDLESTICK CHART
# ==========================================
st.subheader("📈 Live Index Chart")
c1, c2 = st.columns(2)
with c1:
    sel_idx = st.selectbox("Index પસંદ કરો:", list(indices.keys()))
with c2:
    tf = st.selectbox("Timeframe:", ["5m", "15m", "3m", "1m", "30m", "1h"])

sym_c = indices[sel_idx][0]
df_c = yf.download(sym_c, period="2d", interval=tf, progress=False)
if isinstance(df_c.columns, pd.MultiIndex):
    df_c.columns = df_c.columns.get_level_values(0)
df_c = df_c.dropna().tail(60)

if not df_c.empty:
    fig = go.Figure(data=[go.Candlestick(
        x=df_c.index, open=df_c['Open'], high=df_c['High'],
        low=df_c['Low'], close=df_c['Close'], name=sel_idx
    )])
    fig.update_layout(height=400, margin=dict(l=10, r=10, t=20, b=10), xaxis_rangeslider_visible=False)
    st.plotly_chart(fig, use_container_width=True)equities"
        url = f"https://nseindia.com{api_type}?symbol={clean_sym}"
        headers = {'User-Agent': 'Mozilla/5.0'}
        s = requests.Session()
        s.get("https://nseindia.com", headers=headers, timeout=3)
        data = s.get(url, headers=headers, timeout=3).json()
        for row in data['records']['data']:
            if row.get('strikePrice') == strike and opt_type in row:
                ltp = row[opt_type]['lastPrice']
                t1 = round(ltp * 1.12, 1)
                t2 = round(ltp * 1.25, 1)
                return f"₹{ltp}", f"₹{t1} / ₹{t2}", f"₹{round(ltp * 0.90, 1)}"
    except:
        pass
    return "Fetching...", "-", "-"
