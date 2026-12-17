import datetime
import numpy as np
import pandas as pd
import pyotp
import pytz
import requests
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
    div[data-testid="stMetricValue"] { font-size: 1.35rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- PIN LOGIN ---
APP_PIN = "6631"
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


@st.cache_data(ttl=21600)
def load_option_master():
  url = "https://angelbroking.com"
  try:
    df = pd.DataFrame(requests.get(url, timeout=25).json())
    df = df[
        df["instrumenttype"].isin(["OPTIDX"])
        & df["name"].isin(["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"])
    ].copy()
    df["strike_num"] = pd.to_numeric(df["strike"], errors="coerce") / 100.0
    df["exp_dt"] = pd.to_datetime(
        df["expiry"], format="%d%b%Y", errors="coerce"
    )
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    df = df[df["exp_dt"] >= today]
    return df
  except Exception:
    return pd.DataFrame()


angel_obj, conn_status = get_angel_session()
opt_df = load_option_master()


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


def analyze_index_score(exchange, token):
  if not angel_obj:
    return 0, "NEUTRAL", 50.0, 0.0
  try:
    from_dt = (now_ist - datetime.timedelta(days=4)).strftime("%Y-%m-%d 09:15")
    to_dt = now_ist.strftime("%Y-%m-%d %H:%M")
    params = {
        "exchange": exchange,
        "symboltoken": token,
        "interval": "FIVE_MINUTE",
        "fromdate": from_dt,
        "todate": to_dt,
    }
    hist = angel_obj.getCandleData(params)
    if not hist or not hist.get("status") or not hist.get("data"):
      return 0, "NEUTRAL", 50.0, 0.0

    df = pd.DataFrame(
        hist["data"], columns=["time", "open", "high", "low", "close", "volume"]
    )
    for col in ["open", "high", "low", "close"]:
      df[col] = pd.to_numeric(df[col])

    if len(df) < 22:
      return 0, "NEUTRAL", 50.0, 0.0

    df["ema9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema21"] = df["close"].ewm(span=21, adjust=False).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))
    df["sma20"] = df["close"].rolling(20).mean()

    last = df.iloc[-1]
    prev = df.iloc[-2]
    rsi_val = float(last["rsi"]) if not np.isnan(last["rsi"]) else 50.0
    ema21_val = float(last["ema21"])

    bull_score = 0
    bear_score = 0

    if last["ema9"] > last["ema21"]:
      bull_score += 1
    else:
      bear_score += 1

    if last["close"] > last["sma20"]:
      bull_score += 1
    else:
      bear_score += 1

    if rsi_val >= 55:
      bull_score += 1
    elif rsi_val <= 45:
      bear_score += 1

    if last["close"] > prev["high"] or last["close"] > last["open"]:
      bull_score += 1
    if last["close"] < prev["low"] or last["close"] < prev["open"]:
      bear_score += 1

    if bull_score >= bear_score:
      return bull_score, "CE", rsi_val, ema21_val
    else:
      return bear_score, "PE", rsi_val, ema21_val
  except Exception:
    return 0, "NEUTRAL", 50.0, 0.0


def get_atm_options(index_name, spot_price, step):
  if opt_df.empty:
    return None, None
  atm_strike = round(spot_price / step) * step
  sub = opt_df[
      (opt_df["name"] == index_name) & (opt_df["strike_num"] == atm_strike)
  ]
  if sub.empty:
    return None, None
  nearest_exp = sub["exp_dt"].min()
  sub = sub[sub["exp_dt"] == nearest_exp]
  ce_row = sub[sub["symbol"].str.endswith("CE")]
  pe_row = sub[sub["symbol"].str.endswith("PE")]
  ce_info = ce_row.iloc[0].to_dict() if not ce_row.empty else None
  pe_info = pe_row.iloc[0].to_dict() if not pe_row.empty else None
  return ce_info, pe_info


# --- HEADER ---
st.subheader(
    f"📈 iPro Trader 4/4 Option Radar ({now_ist.strftime('%H:%M:%S')})"
)
if conn_status == "Connected":
  st.caption("🟢 Angel One Live Index & CE/PE Signal Engine Active")
else:
  st.error(f"🔴 Angel One Error: {conn_status}")
  if st.button("🔄 Reconnect Angel One"):
    st.cache_resource.clear()
    st.rerun()

# --- 2 MAIN SECTIONS ---
tab1, tab2 = st.tabs(
    ["🎯 Index 4/4 Score & CE/PE Levels", "🚀 F&O Stocks & 3:15 BTST"]
)

# ================= TAB 1: INDEX 4/4 SCORE & CE/PE LEVELS =================
with tab1:
  indices = [
      ("NIFTY", "NIFTY 50", "NSE", "Nifty 50", "99926000", 50),
      ("BANKNIFTY", "BANK NIFTY", "NSE", "Nifty Bank", "99926009", 100),
      ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000", 100),
      ("FINNIFTY", "FINNIFTY", "NSE", "Nifty Fin Service", "99926037", 50),
  ]

  cols = st.columns(2)
  for idx, (opt_key, title, exch, sym, tok, step) in enumerate(indices):
    data = fetch_ltp(exch, sym, tok)
    score, side, rsi_val, ema21_val = analyze_index_score(exch, tok)

    with cols[idx % 2]:
      if data:
        ltp = float(data["ltp"])
        close = float(data["close"])
        chg = ltp - close
        pct = (chg / close * 100) if close else 0

        st.metric(
            f"{title}  |  Score: {score}/4",
            f"{ltp:,.2f}",
            f"{chg:+.2f} ({pct:+.2f}%)",
        )

        if side == "CE":
          idx_levels = (
              f"**Index Upside Levels:** T1: `{ltp*1.0025:,.1f}` | T2:"
              f" `{ltp*1.005:,.1f}` | T3: `{ltp*1.008:,.1f}` | T4:"
              f" `{ltp*1.012:,.1f}` | SL: `{ltp*0.9965:,.1f}`"
          )
        else:
          idx_levels = (
              f"**Index Downside Levels:** T1: `{ltp*0.9975:,.1f}` | T2:"
              f" `{ltp*0.995:,.1f}` | T3: `{ltp*0.992:,.1f}` | T4:"
              f" `{ltp*0.988:,.1f}` | SL: `{ltp*1.0035:,.1f}`"
          )

        ce_info, pe_info = get_atm_options(opt_key, ltp, step)
        if ce_info and pe_info:
          ce_data = fetch_ltp(
              ce_info["exch_seg"], ce_info["symbol"], ce_info["token"]
          )
          pe_data = fetch_ltp(
              pe_info["exch_seg"], pe_info["symbol"], pe_info["token"]
          )

          ce_ltp = float(ce_data["ltp"]) if ce_data else 0.0
          pe_ltp = float(pe_data["ltp"]) if pe_data else 0.0

          if side == "CE" and ce_ltp > 0:
            strength = (
                "🔥 STRONG CALL (4/4)"
                if score == 4
                else (
                    "⚡ CALL READY (3/4)"
                    if score == 3
                    else f"⏳ CALL WATCH ({score}/4)"
                )
            )
            box_fn = st.success if score >= 3 else st.info
            box_fn(
                f"**{strength} ➔ `{ce_info['symbol']}`**\n"
                f"- 💰 **Option LTP:** ₹{ce_ltp:.2f} (RSI: {rsi_val:.1f})\n"
                f"- 🎯 **Option Levels:** T1 (7%): **₹{ce_ltp*1.07:.2f}** | T2"
                f" (12%): **₹{ce_ltp*1.12:.2f}** | T3 (18%):"
                f" **₹{ce_ltp*1.18:.2f}** | T4 (25%): **₹{ce_ltp*1.25:.2f}**\n"
                f"- 🛑 **Option SL:** ₹{ce_ltp*0.92:.2f}\n"
                f"- 📊 {idx_levels}"
            )
          elif side == "PE" and pe_ltp > 0:
            strength = (
                "🔥 STRONG PUT (4/4)"
                if score == 4
                else (
                    "⚡ PUT READY (3/4)"
                    if score == 3
                    else f"⏳ PUT WATCH ({score}/4)"
                )
            )
            box_fn = st.error if score >= 3 else st.warning
            box_fn(
                f"**{strength} ➔ `{pe_info['symbol']}`**\n"
                f"- 💰 **Option LTP:** ₹{pe_ltp:.2f} (RSI: {rsi_val:.1f})\n"
                f"- 🎯 **Option Levels:** T1 (7%): **₹{pe_ltp*1.07:.2f}** | T2"
                f" (12%): **₹{pe_ltp*1.12:.2f}** | T3 (18%):"
                f" **₹{pe_ltp*1.18:.2f}** | T4 (25%): **₹{pe_ltp*1.25:.2f}**\n"
                f"- 🛑 **Option SL:** ₹{pe_ltp*0.92:.2f}\n"
                f"- 📊 {idx_levels}"
            )
          else:
            st.info(
                f"⚖️ **Score {score}/4 | ATM CE:** `{ce_info['symbol']}`"
                f" (₹{ce_ltp:.2f}) | **ATM PE:** `{pe_info['symbol']}`"
                f" (₹{pe_ltp:.2f})\n- 📊 {idx_levels}"
            )
        else:
          st.info(f"📊 **Score {score}/4** | {idx_levels}")
