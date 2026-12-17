import datetime
import numpy as np
import pandas as pd
import pyotp
import pytz
from SmartApi import SmartConnect
import streamlit as st
from streamlit_autorefresh import st_autorefresh

st.set_page_config(
    page_title="iPro Trader", layout="wide", initial_sidebar_state="collapsed"
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 0.8rem; padding-bottom: 1rem; }
    .stAlert { padding: 0.75rem; border-radius: 10px; }
    div[data-testid="stMetricValue"] { font-size: 1.4rem; }
    </style>
""",
    unsafe_allow_html=True,
)

# --- PIN LOGIN ---
APP_PIN = "1234"
if "authenticated" not in st.session_state:
  st.session_state.authenticated = st.query_params.get("auth") == "1"

if not st.session_state.authenticated:
  st.title("🔒 iPro Trader Security")
  pin_input = st.text_input("4-અંકનો PIN નાખો:", type="password", max_chars=4)
  if st.button("Login", use_container_width=True):
    if pin_input == APP_PIN:
      st.session_state.authenticated = True
      st.query_params["auth"] = "1"
      st.rerun()
    else:
      st.error("ખોટો PIN! ફરી પ્રયત્ન કરો.")
  st.stop()

# 30 સેકન્ડ ઓટો-રિફ્રેશ
st_autorefresh(interval=30000, key="datarefresh")

ist = pytz.timezone("Asia/Kolkata")
now_ist = datetime.datetime.now(ist)


# --- ANGEL ONE SMARTAPI CONNECTION ---
@st.cache_resource(ttl=14400)
def get_angel_session():
  try:
    api_key = st.secrets["API_KEY"]
    client_id = st.secrets["CLIENT_ID"]
    pin = st.secrets["ANGEL_PIN"]
    totp_secret = st.secrets["TOTP_SECRET"]

    obj = SmartConnect(api_key=api_key)
    totp = pyotp.TOTP(totp_secret).now()
    data = obj.generateSession(client_id, pin, totp)
    if data.get("status"):
      return obj, "Connected"
    return None, data.get("message", "Login Failed")
  except Exception as e:
    return None, str(e)


angel_obj, conn_status = get_angel_session()


def fetch_ltp(exchange, symbol, token):
  if not angel_obj:
    return None
  try:
    res = angel_obj.ltpData(exchange, symbol, token)
    if res and res.get("status") and res.get("data"):
      return res["data"]
  except Exception:
    pass
  return None


# --- HEADER ---
st.subheader(f"📈 iPro Trader Live ({now_ist.strftime('%H:%M:%S')})")
if conn_status == "Connected":
  st.caption("🟢 Angel One Live Data Active")
else:
  st.error(f"🔴 Angel One Error: {conn_status}")
  if st.button("🔄 Reconnect Angel One"):
    st.cache_resource.clear()
    st.rerun()

# --- 2 MAIN SECTIONS ---
tab1, tab2 = st.tabs(
    ["📊 Index & Big Move (4 Targets)", "🚀 F&O Stocks & 3:15 BTST"]
)

# ================= TAB 1: INDEX & BIG MOVE =================
with tab1:
  indices = [
      ("NIFTY 50", "NSE", "Nifty 50", "99926000"),
      ("BANK NIFTY", "NSE", "Nifty Bank", "99926009"),
      ("SENSEX", "BSE", "SENSEX", "99919000"),
      ("FINNIFTY", "NSE", "Nifty Fin Service", "99926037"),
  ]

  cols = st.columns(2)
  for idx, (name, exch, sym, tok) in enumerate(indices):
    data = fetch_ltp(exch, sym, tok)
    with cols[idx % 2]:
      if data:
        ltp = float(data["ltp"])
        close = float(data["close"])
        chg = ltp - close
        pct = (chg / close * 100) if close else 0
        st.metric(name, f"{ltp:,.2f}", f"{chg:+.2f} ({pct:+.2f}%)")

        # 4 Targets & Stoploss
        st.info(
            f"**{name} Levels:**\n"
            f"- 🟢 **T1:** {ltp*1.003:,.1f} | **T2:** {ltp*1.006:,.1f}\n"
            f"- 🎯 **T3:** {ltp*1.010:,.1f} | **T4:** {ltp*1.015:,.1f}\n"
            f"- 🛑 **SL:** {ltp*0.996:,.1f}"
        )
      else:
        st.warning(f"{name}: ડેટા લોડ થાય છે...")

# ================= TAB 2: F&O STOCKS & 3:15 BTST =================
with tab2:
  st.markdown("### 🔥 ટોપ F&O મોમેન્ટમ સ્ટોક્સ")
  stocks = [
      ("RELIANCE", "NSE", "RELIANCE-EQ", "2885"),
      ("HDFCBANK", "NSE", "HDFCBANK-EQ", "1333"),
      ("ICICIBANK", "NSE", "ICICIBANK-EQ", "4963"),
      ("INFY", "NSE", "INFY-EQ", "1594"),
      ("TCS", "NSE", "TCS-EQ", "11536"),
      ("SBIN", "NSE", "SBIN-EQ", "3045"),
  ]

  rows = []
  for name, exch, sym, tok in stocks:
    data = fetch_ltp(exch, sym, tok)
    if data:
      ltp = float(data["ltp"])
      close = float(data["close"])
      pct = ((ltp - close) / close * 100) if close else 0
      signal = (
          "🚀 Strong Buy"
          if pct >= 1.5
          else ("📉 Strong Sell" if pct <= -1.5 else "⏳ Watch")
      )
      rows.append({
          "Stock": name,
          "LTP (₹)": round(ltp, 2),
          "Change %": round(pct, 2),
          "Target": round(ltp * (1.015 if pct >= 0 else 0.985), 2),
          "SL": round(ltp * (0.992 if pct >= 0 else 1.008), 2),
          "Signal": signal,
      })

  if rows:
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)

  st.markdown("---")
  st.markdown("### ⏰ 3:15 Expiry & BTST સ્કેનર")
  if now_ist.hour >= 15:
    st.success(
        "🔔 **3:00 - 3:30 BTST વિન્ડો ચાલુ છે!** ઉપરના જે સ્ટોકમાં +1.5% કે તેથી વધુ"
        " મોમેન્ટમ હોય તેમાં BTST ચેક કરો."
    )
  else:
    st.info(
        "🕒 3:00 PM પછી અહીં 3:15 Expiry અને BTST એલર્ટ ઓટોમેટિક એક્ટિવ થશે."
    )
