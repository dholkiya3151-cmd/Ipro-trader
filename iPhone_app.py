import streamlit as st
import pandas as pd
import requests
import pyotp
import pytz
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from SmartApi import SmartConnect
from streamlit_autorefresh import st_autorefresh
import time
import yfinance as yf
st.set_page_config(page_title="iPro Trader 5/5", page_icon="📈", layout="wide")
st_autorefresh(interval=45000, key="datarefresh")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if "pin" in st.query_params or "auth" in st.query_params:
    st.query_params.clear()

if not st.session_state.authenticated:
    st.title("🔐 iPro Trader Login")
    p = st.text_input("4-Digit PIN:", type="password", max_chars=4)
    if st.button("Login"):
        if p == "6631":
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("ખોટો PIN!")
    st.stop()

@st.cache_resource(ttl=3600)
def connect_angel():
    ak, cid = st.secrets.get("ANGEL_API_KEY", ""), st.secrets.get("ANGEL_CLIENT_ID", "")
    pwd, totp = st.secrets.get("ANGEL_PASSWORD", ""), st.secrets.get("ANGEL_TOTP_SECRET", "")
    try:
        obj = SmartConnect(api_key=ak)
        d = obj.generateSession(cid, pwd, pyotp.TOTP(totp).now())
        return (obj, "Connected") if (d and d.get("status")) else (None, "Login Failed")
    except Exception as e:
        return None, str(e)

smart_api, api_status = connect_angel()

@st.cache_data(ttl=43200)
def load_master():
    u = "https://" + "margincalculator" + ".angelbroking" + ".com/OpenAPI_File/files/OpenAPIScripMaster.json"
    try:
        df = pd.DataFrame(requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=45).json())
        nfo = df[df["exch_seg"].isin(["NFO", "BFO"])].copy()
        nfo["exp_dt"] = pd.to_datetime(nfo["expiry"], format="%d%b%Y", errors="coerce")
        nfo["strike_val"] = pd.to_numeric(nfo["strike"], errors="coerce") / 100.0
        fn = set(nfo[nfo["instrumenttype"] == "OPTSTK"]["name"].unique())
        eq = df[(df["exch_seg"] == "NSE") & (df["symbol"].str.endswith("-EQ")) & (df["name"].isin(fn))].copy()
        return nfo, eq[["name", "symbol", "token"]].drop_duplicates("name")
    except Exception:
        return pd.DataFrame(), pd.DataFrame()

master_df, fno_eq_df = load_master()

def get_ltp(exch, sym, tok):
    if smart_api:
        try:
            r = smart_api.ltpData(exch, sym, tok)
            if r and r.get("status") and r.get("data"):
                d = r["data"]; ltp = float(d["ltp"])
                return {
                    "ltp": ltp,
                    "close": float(d.get("close", ltp)),
                    "open": float(d.get("open", ltp)),
                    "high": float(d.get("high", ltp)),
                    "low": float(d.get("low", ltp))
                }
        except Exception:
            pass
    return None

@st.cache_data(ttl=30)
def get_tf_data(exch, tok, tf_code="FIVE_MINUTE"):
    if not smart_api:
        return None
    try:
        now = datetime.now(pytz.timezone("Asia/Kolkata"))
        frm = (now - timedelta(days=6)).strftime("%Y-%m-%d 09:15")
        to = now.strftime("%Y-%m-%d %H:%M")
        r = smart_api.getCandleData({
            "exchange": exch,
            "symboltoken": tok,
            "interval": tf_code,
            "fromdate": frm,
            "todate": to,
        })
        if r and r.get("status") and r.get("data") and len(r["data"]) >= 10:
            cdf = pd.DataFrame(r["data"], columns=["ts", "o", "h", "l", "c", "v"])
            cdf["ema9"] = cdf["c"].ewm(span=9, adjust=False).mean()
            cdf["ema20"] = cdf["c"].ewm(span=20, adjust=False).mean()
            last, p1, p2 = cdf.iloc[-1], cdf.iloc[-2], cdf.iloc[-3]
            return {
                "o": float(last["o"]),
                "ema20": float(last["ema20"]),
                "ema9": float(last["ema9"]),
                "p_h": max(float(p1["h"]), float(p2["h"])),
                "p_l": min(float(p1["l"]), float(p2["l"])),
            }
    except Exception:
        pass
    return None
    # RSI + EMA Helper Function
def get_angel_rsi_ema(exch, tok, tf_code):
    df = None
    # ૧. પહેલા Angel One લાઈવ API થી ડેટા લેવાનો પ્રયાસ
    if smart_api:
        try:
            now = datetime.now(pytz.timezone("Asia/Kolkata"))
            frm = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M")
            to = now.strftime("%Y-%m-%d %H:%M")
            r = smart_api.getCandleData({
                "exchange": exch, "symboltoken": tok,
                "interval": tf_code, "fromdate": frm, "todate": to
            })
            if r and r.get("status") and r.get("data"):
                df = pd.DataFrame(r["data"], columns=["ts", "o", "h", "l", "c", "v"])
        except Exception:
            df = None

    # ૨. જો Angel One સર્વર ટાઈમઆઉટ થાય અથવા રજા હોય, તો Yahoo Finance બેકઅપ ડેટા લેવો
    if df is None or df.empty:
        yf_map = {
            "99926000": "^NSEI",
            "99919000": "^BSESN",
            "99926009": "^NSEBANK",
            "99926037": "NIFTY_FIN_SERVICE.NS",
            "99926074": "^NSEMDCP50"
        }
        yf_sym = yf_map.get(str(tok))
        yf_int = "15m" if tf_code == "FIFTEEN_MINUTE" else "30m"
        if yf_sym:
            try:
                ydf = yf.download(yf_sym, period="10d", interval=yf_int, progress=False)
                if ydf is not None and not ydf.empty:
                    if isinstance(ydf.columns, pd.MultiIndex):
                        ydf.columns = ydf.columns.get_level_values(0)
                    df = pd.DataFrame({
                        "ts": ydf.index,
                        "o": ydf["Open"].values,
                        "h": ydf["High"].values,
                        "l": ydf["Low"].values,
                        "c": ydf["Close"].values,
                        "v": ydf["Volume"].values
                    })
            except Exception:
                pass

    if df is None or df.empty:
        return None

    try:
        for col in ["o", "h", "l", "c", "v"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=["c"])
        
        cdf = df.iloc[:-1].copy() if len(df) > 25 else df.copy()
        cdf["e9"] = cdf["c"].ewm(span=9, adjust=False).mean()
        cdf["e20"] = cdf["c"].ewm(span=20, adjust=False).mean()
        cdf["e100"] = cdf["c"].ewm(span=100, adjust=False).mean()
        
        delta = cdf["c"].diff()
        gain = delta.clip(lower=0)
        loss = -1 * delta.clip(upper=0)
        avg_gain = gain.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
        cdf["rsi"] = 100 - (100 / (1 + (avg_gain / avg_loss)))
        
        last = cdf.iloc[-1]
        recent = cdf.tail(30)
        p = float(last["c"])
        e9, e20, e100 = float(last["e9"]), float(last["e20"]), float(last["e100"])
        rsi = float(last["rsi"]) if pd.notna(last["rsi"]) else 50.0
        
        if recent["v"].sum() > 0:
            inst = recent[recent["v"] > (recent["v"].mean() * 1.4)]
        else:
            rng = recent["h"] - recent["l"]
            inst = recent[rng > (rng.mean() * 1.3)]

        # RESISTANCE BOX
        if p >= e20 * 0.998 and rsi < 52:
            res_low = min(e9, e20)
            res_high = max(e20 * 1.001, float(recent["h"].tail(5).max()))
        else:
            sell_b = inst[(inst["c"] < inst["o"]) & (inst["h"] >= p)]
            if not sell_b.empty:
                res_low = float(sell_b.iloc[-1]["c"])
                res_high = float(sell_b.iloc[-1]["h"])
            else:
                idx_h = recent["h"].idxmax()
                res_low = float(max(recent.loc[idx_h, "o"], recent.loc[idx_h, "c"]))
                res_high = float(recent.loc[idx_h, "h"])

        # SUPPORT BOX
        if p > e20 and rsi >= 55:
            sup_high = max(e9, e20)
            sup_low = min(e20 * 0.999, float(recent["l"].tail(5).min()))
        else:
            buy_b = inst[(inst["c"] > inst["o"]) & (inst["l"] <= p)]
            if not buy_b.empty:
                sup_low = float(buy_b.iloc[-1]["l"])
                sup_high = float(buy_b.iloc[-1]["o"])
            else:
                idx_l = recent["l"].idxmin()
                sup_low = float(recent.loc[idx_l, "l"])
                sup_high = float(min(recent.loc[idx_l, "o"], recent.loc[idx_l, "c"]))
                if e100 < p and e100 > sup_low:
                    sup_low, sup_high = e100 * 0.999, e100 * 1.001

        if res_high - res_low < (p * 0.0005): res_high = res_low + (p * 0.0005)
        if sup_high - sup_low < (p * 0.0005): sup_low = sup_high - (p * 0.0005)

        return {
            "c": float(df.iloc[-1]["c"]), "e9": e9, "e20": e20, "e100": e100,
            "rsi": rsi,
            "res_box": f"{res_low:.0f} - {res_high:.0f}",
            "sup_box": f"{sup_low:.0f} - {sup_high:.0f}"
        }
    except Exception:
        pass
    return None
    if not smart_api:
        return None
    try:
        now = datetime.now(pytz.timezone("Asia/Kolkata"))
        frm = (now - timedelta(days=10)).strftime("%Y-%m-%d 09:15")
        to = now.strftime("%Y-%m-%d %H:%M")
        r = smart_api.getCandleData({
            "exchange": exch, "symboltoken": tok, "interval": tf_code,
            "fromdate": frm, "todate": to
        })
        if r and r.get("status") and r.get("data") and len(r["data"]) >= 20:
            df = pd.DataFrame(r["data"], columns=["ts", "o", "h", "l", "c", "v"])
            df["e9"] = df["c"].ewm(span=9, adjust=False).mean()
            df["e20"] = df["c"].ewm(span=20, adjust=False).mean()
            df["e100"] = df["c"].ewm(span=100, adjust=False).mean()
            delta = df["c"].diff()
            gain = delta.where(delta > 0, 0).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
            df["rsi"] = 100 - (100 / (1 + (gain / loss)))
            last = df.iloc[-1]
            return {
                "c": float(last["c"]), "e9": float(last["e9"]),
                "e20": float(last["e20"]), "e100": float(last["e100"]),
                "rsi": float(last["rsi"]) if pd.notna(last["rsi"]) else 50.0
            }
    except Exception:
        pass
    return None

@st.cache_data(ttl=300)
def get_market_news_signal():
    bull_words = ["surge", "rally", "jump", "gain", "bull", "soar", "high", "buy", "inflow", "rate cut", "positive", "record", "up"]
    bear_words = ["crash", "fall", "drop", "plunge", "bear", "slump", "low", "sell", "outflow", "rate hike", "war", "inflation", "down", "weak"]
    urls = [
        "https://google.com",
        "https://google.com"
    ]
    headlines = []
    b_sc, s_sc = 0, 0
    for u in urls:
        try:
            resp = requests.get(u, timeout=6)
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for item in root.findall(".//item")[:4]:
                    title = item.find("title").text
                    if title:
                        headlines.append(title.split(" - ")[0])
                        tl = title.lower()
                        b_sc += sum(1 for w in bull_words if w in tl)
                        s_sc += sum(1 for w in bear_words if w in tl)
        except Exception:
            pass
    return headlines[:5], b_sc, s_sc

def get_opt_full(name, spot, ot, step=None, itype="OPTIDX", oex="NFO"):
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    if datetime.now(pytz.timezone("Asia/Kolkata")).hour >= 14: today += pd.Timedelta(days=1)
    if not master_df.empty:
        sub = master_df[
            (master_df["exch_seg"] == oex) &
            (master_df["name"] == name) &
            (master_df["instrumenttype"] == itype) &
            (master_df["symbol"].str.endswith(ot)) &
            (master_df["exp_dt"] >= today)
        ].copy()
        if not sub.empty:
            sub["diff"] = (sub["strike_val"] - (round(spot / step) * step if step else spot)).abs()
            for _, row in sub.sort_values(["exp_dt", "diff"]).head(6).iterrows():
                tok, sym = str(row["token"]), row["symbol"]
                try:
                    md = smart_api.getMarketData("FULL", {oex: [tok]}) if smart_api else None
                    if md and md.get("status") and md.get("data") and md["data"].get("fetched"):
                        it = md["data"]["fetched"][0]; pr = float(it.get("ltp", 0))
                        if pr > 0:
                            return sym, pr, int(it.get("tradeVolume", 0)), int(it.get("opnInterest", 0))
                except Exception:
                    pass
                od = get_ltp(oex, sym, tok)
                if od and od["ltp"] > 0:
                    return sym, od["ltp"], 0, 0
    return f"{name} {int(spot)} {ot}", 0.0, 0, 0

def get_opt(name, spot, ot, step=None, itype="OPTIDX", oex="NFO"):
    return get_opt_full(name, spot, ot, step, itype, oex)[:2]

def calc_both_scores_5(d, m5=None, ce_oi=0, pe_oi=0, ce_vol=0, pe_vol=0):
    ltp, op, hi, lo, cl = d["ltp"], d["open"], d["high"], d["low"], d["close"]
    ce, pe = 1, 1
    if m5:
        ema9 = m5.get("ema9", op)
        ema20 = m5.get("ema20", op)
        if ltp > ema9: ce += 1
        if ltp > ema20: ce += 1
        if ltp < ema9: pe += 1
        if ltp < ema20: pe += 1
    else:
        if ltp > cl: ce += 1
        if ltp < cl: pe += 1

    # ઝડપી પ્રાઈસ એક્શન અને શોર્ટ-કવરિંગ બૂસ્ટ
    if ltp > op and ltp > cl:
        ce += 1
    elif ltp < op and ltp < cl:
        pe += 1

    # OI અને Volume સપોર્ટ (શોર્ટ કવરિંગમાં પોઈન્ટ નહીં કપાય)
    if pe_oi > ce_oi or ce_vol > pe_vol * 1.15:
        ce += 1
    if ce_oi > pe_oi or pe_vol > ce_vol * 1.15:
        pe += 1

    return max(min(int(ce), 5), 1), max(min(int(pe), 5), 1)

def get_gujarati_oi_msg(ce_oi, pe_oi):
    diff_l = (pe_oi - ce_oi) / 100000
    pcr = (pe_oi / ce_oi) if ce_oi > 0 else 1.0
    if abs(diff_l) < 0.5 or (0.85 <= pcr <= 1.18):
        return f"🟡 OI બંને બાજુ સરખું ({diff_l:+.1f}L | PCR {pcr:.2f}) — સાઈડવેઝ બજાર, ટ્રેપથી બચવું", "NEUTRAL"
    elif pe_oi > ce_oi and pcr > 1.18:
        return f"🟢 PE OI +{diff_l:.1f}L વધારે (PCR {pcr:.2f}) — મજબૂત સપોર્ટ (15m/30m BULL હોય તો જ CE)", "BULL"
    elif ce_oi > pe_oi and pcr < 0.85:
        return f"🔴 CE OI +{abs(diff_l):.1f}L વધારે (PCR {pcr:.2f}) — મજબૂત રેઝિસ્ટન્સ (15m/30m BEAR હોય તો જ PE)", "BEAR"
    return f"🟡 સામાન્ય OI (PCR {pcr:.2f}) — ટ્રેન્ડ મુજબ આગળ વધો", "NEUTRAL"

def calc_score(d):
    c, p = calc_both_scores_5(d)
    return (max(c, 3), "CE") if c >= p else (max(p, 3), "PE")

def find_hz(name, spot, ot, step, oex):
    if master_df.empty:
        return None
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    sub = master_df[
        (master_df["exch_seg"] == oex) &
        (master_df["name"] == name) &
        (master_df["instrumenttype"] == "OPTIDX") &
        (master_df["symbol"].str.endswith(ot)) &
        (master_df["exp_dt"] >= today)
    ].copy()
    if sub.empty:
        return None
    n_exp = sub["exp_dt"].min()
    sub = sub[sub["exp_dt"] == n_exp].copy()
    atm = round(spot / step) * step
    if ot == "CE":
        sub = sub[(sub["strike_val"] >= atm) & (sub["strike_val"] <= atm + 10 * step)].sort_values("strike_val")
    else:
        sub = sub[(sub["strike_val"] <= atm) & (sub["strike_val"] >= atm - 10 * step)].sort_values("strike_val", ascending=False)
    for _, row in sub.iterrows():
        od = get_ltp(oex, row["symbol"], row["token"])
        if od and 10.0 <= od["ltp"] <= 55.0:
            return row["symbol"], od["ltp"], n_exp.strftime("%d %b"), n_exp
    return None
    # Live India & World Market RSS URLs Override
@st.cache_data(ttl=300)
def get_live_news_radar():
    bull_words = ["surge", "rally", "jump", "gain", "bull", "soar", "high", "buy", "inflow", "rate cut", "positive", "record", "up", "green", "તેજી", "ઉછાળો", "વધારો", "મજબૂત", "ખરીદી", "રેકોર્ડ"]
    bear_words = ["crash", "fall", "drop", "plunge", "bear", "slump", "low", "sell", "outflow", "rate hike", "war", "inflation", "down", "weak", "red", "મંદી", "ઘટાડો", "કડાકો", "વેચવાલી", "નબળું", "તુટ્યું"]
    urls = [
        "https://" + "news." + "google." + "com/rss/search?q=%E0%AA%B6%E0%AB%87%E0%AA%B0%E0%AA%AC%E0%AA%9C%E0%AA%BE%E0%AA%B0+%E0%AA%A8%E0%AA%BF%E0%AA%AB%E0%AB%8D%E0%AA%9F%E0%AB%80+%E0%AA%B8%E0%AB%87%E0%AA%A8%E0%AB%8D%E0%AA%B8%E0%AB%87%E0%AA%95%E0%AB%8D%E0%AA%B8&hl=gu&gl=IN&ceid=IN:gu",
        "https://" + "news." + "google." + "com/rss/headlines/section/topic/BUSINESS?hl=gu&gl=IN&ceid=IN:gu"
    ]
    headlines = []
    b_sc, s_sc = 0, 0
    for u in urls:
        try:
            resp = requests.get(u, timeout=6)
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for item in root.findall(".//item")[:4]:
                    title = item.find("title").text
                    if title:
                        headlines.append(title.split(" - ")[0])
                        tl = title.lower()
                        b_sc += sum(1 for w in bull_words if w in tl)
                        s_sc += sum(1 for w in bear_words if w in tl)
        except Exception:
            pass
    return headlines[:5], b_sc, s_sc
def get_reversal_msg(d, m5, ce_oi, pe_oi):
    ltp, hi, lo = d["ltp"], d["high"], d["low"]
    rng = (hi - lo) if (hi - lo) > 0 else 1.0
    pos = (ltp - lo) / rng
    ema = m5["ema9"] if m5 else ltp
    if pos <= 0.25 and ltp > ema and pe_oi >= ce_oi:
        return "🟢 U-ટર્ન તેજી! મંદી પૂરી, હવે CE બાજુ રિવર્સલની શક્યતા", "GREEN"
    elif pos >= 0.75 and ltp < ema and ce_oi >= pe_oi:
        return "🔴 U-ટર્ન મંદી! તેજી અટકી, હવે PE બાજુ પાછું પડી શકે", "RED"
    elif pos <= 0.20 and ltp <= ema:
        return "🟡 મંદી અટકવાની તૈયારી — બજાર અહીં ઊભું (Sideways) રહી શકે", "YELLOW"
    elif pos >= 0.80 and ltp >= ema:
        return "🟡 તેજી ટોચ પર — બજાર અહીં ઊભું (Sideways) રહી શકે", "YELLOW"
    return "🔵 સામાન્ય ચાલ — ટ્રેન્ડ અને OI મુજબ આગળ વધો", "BLUE"
if "sig_log" not in st.session_state:
    st.session_state["sig_log"] = []

ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
st.header(f"iPro Trader 5/5 Option Radar ({ist_now.strftime('%H:%M:%S')})")
vix_d = get_ltp("NSE", "INDIA VIX", "26017")
vix_txt = f" | India VIX: {vix_d['ltp']:.2f} ({vix_d['ltp']-vix_d['close']:+.2f})" if vix_d else ""
if smart_api:
    st.success(f"🟢 Angel One Live | {len(fno_eq_df)} F&O Stocks Radar{vix_txt}")
else:
    st.warning("⚠️ Angel One Offline (Backup Mode Active)")
if vix_d:
    _vix_chg = vix_d["ltp"] - vix_d["close"]
    _n50 = get_ltp("NSE", "Nifty 50", "99926000")
    _n50_m15 = get_tf_data("NSE", "99926000", "FIFTEEN_MINUTE")
    if _n50 and _n50_m15:
        _n_ltp = _n50["ltp"]
        _n_ema20 = _n50_m15.get("ema20", _n_ltp)
        if _vix_chg < 0 and _n_ltp < _n_ema20:
            st.warning(f"🌡️ **VIX Mood Alert:** VIX માઈનસ ({_vix_chg:+.2f}) છે પણ NIFTY 15m EMA20 નીચે છે — બજાર ધીમે-ધીમે નીચે (Slow Drift Down) સરકી રહ્યું છે. CE ટાળો, માત્ર PE માં નાના ટાર્ગેટ (7-8%) રાખો.")
        elif _vix_chg < 0 and _n_ltp >= _n_ema20:
            st.success(f"🌡️ **VIX Mood Alert:** VIX માઈનસ ({_vix_chg:+.2f}) અને NIFTY EMA20 ઉપર છે — બજારમાં શાંત તેજી (Steady Uptrend) છે.")
        elif _vix_chg >= 0.5:
            st.error(f"🌡️ **VIX Mood Alert:** VIX વધી રહ્યો છે ({_vix_chg:+.2f}) — બજારમાં ઉથલપાથલ કે કડાકો આવી શકે, SL ચુસ્ત રાખો.")

st.markdown("""
<style>
.block-container {padding-top: 1rem !important; padding-bottom: 1rem !important; padding-left: 1rem !important; padding-right: 1rem !important;}
h2 {font-size: 1.2rem !important; margin-bottom: 0.2rem !important;}
h3 {font-size: 0.95rem !important; margin-top: 0 !important; margin-bottom: 0.2rem !important;}
div[data-testid="stAlert"] {padding: 0.35rem 0.5rem !important; font-size: 0.78rem !important; line-height: 1.25 !important;}
div[data-testid="stExpander"] summary {padding: 0.25rem 0.5rem !important; font-size: 0.75rem !important;}
</style>
""", unsafe_allow_html=True)
# === 🎯 15m & 30m RSI + EMA + S/R BOX (સૌથી ઉપર) ===
st.subheader("🎯 Live Support & Resistance Box (EMA + RSI)")
top_idx_list = [
    ("NIFTY", "Nifty 50", "NSE", "Nifty 50", "99926000"),
    ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000"),
    ("BANKNIFTY", "Bank Nifty", "NSE", "Nifty Bank", "99926009"),
    ("FINNIFTY", "Fin Nifty", "NSE", "Nifty Fin Service", "99926037"),
    ("MIDCPNIFTY", "Midcap Nifty", "NSE", "NIFTY MID SELECT", "99926074")
]
# === 🔊 VOICE ALERT (કંઈ પણ ડિલીટ કર્યા વગર ઉમેરો) ===
import streamlit.components.v1 as components

if "last_voice" not in st.session_state:
    st.session_state["last_voice"] = ""

voice_on = st.toggle("🔊 Voice Alert (iPhone Audio)", value=True)

def speak_alert(msg_text):
    if voice_on and st.session_state["last_voice"] != msg_text:
        st.session_state["last_voice"] = msg_text
        components.html(f"""
        <script>
        var u = new SpeechSynthesisUtterance("{msg_text}");
        u.lang = "hi-IN";
        u.rate = 1.0;
        window.speechSynthesis.speak(u);
        </script>
        """, height=0)
r_cols = st.columns(3)
for idx_r, (nm, disp, ex, sy, tk) in enumerate(top_idx_list):
    d15_r = get_angel_rsi_ema(ex, tk, "FIFTEEN_MINUTE")
    d30_r = get_angel_rsi_ema(ex, tk, "THIRTY_MINUTE")
    if d15_r and d30_r:
        p, e9, e20, e100, r15 = d15_r["c"], d15_r["e9"], d15_r["e20"], d15_r["e100"], d15_r["rsi"]
        r30 = d30_r["rsi"]
        with r_cols[idx_r % 3]:
            with st.container(border=True):
                st.markdown(f"**{disp}** (`{p:.1f}` | RSI: `{r15:.1f}`)")
                st.error(f"🔴 **RES:** {d15_r['res_box']}")
                st.success(f"🟢 **SUP:** {d15_r['sup_box']}")
                if r15 > 60 and p > e9 and p > e20:
                    st.caption(f"🚀 STRONG CE | 30m: {r30:.0f}")
                    speak_alert(f"{disp} Strong Call Breakout")
                elif r15 < 40 and p < e9 and p < e20:
                    st.caption(f"🔻 STRONG PE | 30m: {r30:.0f}")
                    speak_alert(f"{disp} Strong Put Breakdown")
                elif 40 <= r15 <= 60:
                    st.caption(f"⚠️ SIDEWAYS | 30m: {r30:.0f}")
                else:
                    st.caption(f"⏳ WAIT | 30m: {r30:.0f}")
st.divider()
# === 🚀 DYNAMIC FULL-MOVE SWING RADAR (600 થી 2600+ PTS પૂરી મૂવમેન્ટ) ===
try:
    s_df = yf.download("^NSEI", period="1y", interval="1d", progress=False)
    if not s_df.empty:
        if isinstance(s_df.columns, pd.MultiIndex):
            s_df.columns = s_df.columns.get_level_values(0)
        
        c_df = s_df.iloc[:-1].copy()
        c_df["EMA9"] = c_df["Close"].ewm(span=9, adjust=False).mean()
        c_df["EMA20"] = c_df["Close"].ewm(span=20, adjust=False).mean()
        c_df["EMA100"] = c_df["Close"].ewm(span=100, adjust=False).mean()
        
        # Wilder's Daily RSI
        d_delta = c_df["Close"].diff()
        d_gain = d_delta.clip(lower=0).ewm(alpha=1/14, min_periods=14, adjust=False).mean()
        d_loss = (-1 * d_delta.clip(upper=0)).ewm(alpha=1/14, min_periods=14, adjust=False).mean()
        c_df["RSI"] = 100 - (100 / (1 + (d_gain / d_loss)))
        
        cur_p = float(c_df["Close"].iloc[-1])
        e9, e20, e100 = float(c_df["EMA9"].iloc[-1]), float(c_df["EMA20"].iloc[-1]), float(c_df["EMA100"].iloc[-1])
        rsi_d = float(c_df["RSI"].iloc[-1])
        
        # Monthly Pivot Points (R1, R2, R3 અને S1, S2, S3)
        m_high = float(c_df["High"].tail(22).max())
        m_low = float(c_df["Low"].tail(22).min())
        m_close = float(c_df["Close"].iloc[-1])
        pp = (m_high + m_low + m_close) / 3
        r1, r2, r3 = (2 * pp) - m_low, pp + (m_high - m_low), m_high + 2 * (pp - m_low)
        s1, s2, s3 = (2 * pp) - m_high, pp - (m_high - m_low), m_low - 2 * (m_high - pp)
        
        # 1 વર્ષનો મોટો Swing High અને Swing Low (2000-2600+ પોઈન્ટની પૂરી રેન્જ માટે)
        yr_high = float(c_df["High"].max())
        yr_low = float(c_df["Low"].min())

        with st.container(border=True):
            st.subheader("🚀 Dynamic Full-Move Swing Radar (પૂરી મૂવમેન્ટ)")
            if cur_p > e20 and cur_p > e100 and rsi_d > 55:
                full_upside = max(r3, yr_high) - cur_p
                st.success(
                    f"📈 **FULL BULLISH TREND (20 & 100 EMA ઉપર | Daily RSI: {rsi_d:.1f})**\n"
                    f"• **ક્રમશઃ ટાર્ગેટ (Pivots):** R1: `{r1:.0f}` ➔ R2: `{r2:.0f}` ➔ R3: `{r3:.0f}`\n"
                    f"• **પૂરી સંભવિત મૂવમેન્ટ (Full Rally):** ઉપરમાં `{max(r3, yr_high):.0f}` સુધી (**+{full_upside:.0f} પોઈન્ટ**ની પૂરી જગ્યા!)\n"
                    f"• **ટ્રેન્ડ હોલ્ડ નિયમ:** જ્યાં સુધી Daily 20 EMA (`{e20:.0f}`) ના તૂટે ત્યાં સુધી પૂરી રેલી રાઈડ કરો."
                )
            elif cur_p < e20 and rsi_d < 45:
                full_downside = cur_p - min(s3, yr_low)
                st.error(
                    f"📉 **FULL BEARISH TREND (Daily 20 EMA નીચે | Daily RSI: {rsi_d:.1f})**\n"
                    f"• **ક્રમશઃ ટાર્ગેટ (Pivots):** S1: `{s1:.0f}` ➔ S2: `{s2:.0f}` ➔ S3: `{s3:.0f}`\n"
                    f"• **પૂરી સંભવિત મૂવમેન્ટ (Full Fall):** નીચેમાં `{min(s3, yr_low):.0f}` સુધી (**-{full_downside:.0f} પોઈન્ટ**ની પૂરી જગ્યા!)\n"
                    f"• **ટ્રેન્ડ હોલ્ડ નિયમ:** જ્યાં સુધી Daily 20 EMA (`{e20:.0f}`) ઉપર બંધ ના થાય ત્યાં સુધી મંદી ચાલુ રહેશે."
                )
            else:
                st.info(
                    f"⚖️ **TRANSITION / PIVOT ZONE (25,280 પાસે | Daily RSI: {rsi_d:.1f})**\n"
                    f"• **ઉપર 100 EMA & Pivot:** `{e100:.0f}` / R1 `{r1:.0f}` તૂટે તો R3 (`{r3:.0f}`) સુધી મોટી તેજી.\n"
                    f"• **નીચે સપોર્ટ:** S1 `{s1:.0f}` તૂટે તો S2 `{s2:.0f}` ➔ S3 `{s3:.0f}` સુધી પૂરી મંદી."
                )
except Exception:
    pass
# 🌍 INDIA & WORLD NEWS + BIG MOVE (CE/PE) RADAR
news_list, bull_pts, bear_pts = get_live_news_radar()
with st.container(border=True):
    st.subheader("🌍 India & World News — Big Move (CE / PE) Radar")
    if bull_pts > bear_pts + 1:
        st.success(f"🟢 ગ્લોબલ & ભારતીય ન્યૂઝ સંકેત: **તેજી (BULLISH — CE બાજુ મોટી મોમેન્ટની શક્યતા)** | (Bullish Points: {bull_pts} vs Bearish: {bear_pts})")
    elif bear_pts > bull_pts + 1:
        st.error(f"🔴 ગ્લોબલ & ભારતીય ન્યૂઝ સંકેત: **મંદી (BEARISH — PE બાજુ મોટી મોમેન્ટની શક્યતા)** | (Bearish Points: {bear_pts} vs Bullish: {bull_pts})")
    else:
        st.info(f"🟡 ગ્લોબલ & ભારતીય ન્યૂઝ સંકેત: **મિશ્ર / સાઈડવેઝ બજાર (ચાર્ટ અને OI મુજબ ટ્રેડ કરો)** | (Bull: {bull_pts} | Bear: {bear_pts})")
    if news_list:
        with st.expander("📰 તાજા માર્કેટ સમાચાર (India & Global Headlines)", expanded=False):
            for hl in news_list:
                st.write("• " + hl)

auto_watchlist = []
watchlist_placeholder = st.empty()

@st.cache_data(ttl=15)
def get_fno_snapshot():
    if not smart_api or fno_eq_df.empty:
        return []
    tmap = dict(zip(fno_eq_df["token"].astype(str), fno_eq_df["name"]))
    toks = list(tmap.keys())
    res = []
    for k in range(0, len(toks), 50):
        try:
            r = smart_api.getMarketData("FULL", {"NSE": toks[k : k + 50]})
            if r and r.get("status") and r.get("data") and "fetched" in r["data"]:
                for it in r["data"]["fetched"]:
                    nm = tmap.get(str(it.get("symbolToken", "")))
                    ltp, cl = float(it.get("ltp", 0)), float(it.get("close", 0))
                    op, hi, lo = float(it.get("open", ltp)), float(it.get("high", ltp)), float(it.get("low", ltp))
                    if nm and ltp > 0 and cl > 0 and (hi - lo) > 0:
                        res.append((nm, str(it.get("symbolToken", "")), ltp, cl, op, hi, lo))
        except Exception:
            continue
    return res

page_sel = "Index 5/5 & Levels"

if page_sel == "Index 5/5 & Levels":
    tf_choice = st.radio("Timeframe:", ["5 Min", "15 Min", "30 Min"], horizontal=True, label_visibility="collapsed")
    tf_map = {"5 Min": "FIVE_MINUTE", "15 Min": "FIFTEEN_MINUTE", "30 Min": "THIRTY_MINUTE"}
    sel_tf = tf_map[tf_choice]
    spots = {}
    idx_list = [
        ("NIFTY", "NIFTY", "NSE", "Nifty 50", "99926000", 50, "NFO"),
        ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000", 100, "BFO"),
        ("BANKNIFTY", "BANKNIFTY", "NSE", "Nifty Bank", "99926009", 100, "NFO"),
        ("FINNIFTY", "FINNIFTY", "NSE", "Nifty Fin Service", "99926037", 50, "NFO"),
        ("MIDCPNIFTY", "MIDCAP", "NSE", "NIFTY MID SELECT", "99926074", 25, "NFO"),
    ]
    import calendar
    def _is_last_week(nm):
        if nm in ["NIFTY", "SENSEX"]:
            return True
        _td = ist_now.date()
        _ld = calendar.monthrange(_td.year, _td.month)[1]
        _ld_dt = datetime(_td.year, _td.month, _ld).date()
        _exp = _ld_dt - timedelta(days=(_ld_dt.weekday() - 3) % 7)
        return 0 <= (_exp - _td).days <= 7

    idx_list = [x for x in idx_list if _is_last_week(x[0])]
    _top_sig_box = st.container()
    row1 = st.columns(4)
    row2 = st.columns(4)
    all_boxes = [row1[0], row1[1], row1[2], row1[3], row2[0], row2[1], row2[2], row2[3]]  

    for i, (nm, disp, ex, sy, tk, stp, oex) in enumerate(idx_list):
        with all_boxes[i]:
            with st.container(border=True):
                lv = get_ltp(ex, sy, tk)
                if not lv:
                    st.write(f"{disp}: Loading...")
                    continue
                mtf = get_tf_data(ex, tk, sel_tf)
                d15 = get_tf_data(ex, tk, "FIFTEEN_MINUTE")
                d30 = get_tf_data(ex, tk, "THIRTY_MINUTE")
                ltp = lv["ltp"]
                spots[nm] = (ltp, stp, oex, lv)
                chg = ltp - lv["close"]
                pct = (chg / lv["close"]) * 100
                ce_sym, ce_pr, ce_vol, ce_oi = get_opt_full(nm, ltp, "CE", stp, "OPTIDX", oex)
                pe_sym, pe_pr, pe_vol, pe_oi = get_opt_full(nm, ltp, "PE", stp, "OPTIDX", oex)
                ce_sc, pe_sc = calc_both_scores_5(lv, mtf, ce_oi, pe_oi, ce_vol, pe_vol)
                oi_guj_txt, oi_dir = get_gujarati_oi_msg(ce_oi, pe_oi)
                ot = "CE" if ce_sc >= pe_sc else "PE"
                m = 1 if ot == "CE" else -1
                atm_k = int(round(ltp / stp) * stp)
                t15 = ("🟢BULL" if ltp > d15["ema9"] else "🔴BEAR") if d15 else "-"
                t30 = ("🟢BULL" if ltp > d30["ema9"] else "🔴BEAR") if d30 else "-"
                st.subheader(f"{disp} {ltp:,.1f} ({pct:+.2f}%)")
                st.caption(f"15m: {t15} | 30m: {t30}")
                st.caption(oi_guj_txt)
                c1, c2 = st.columns(2)
                with c1:
                    st.success(f"**CE {ce_sc}/5** | {atm_k}CE\n\n**@ {ce_pr:.1f}** | SL {round(ce_pr*0.8)}\n\nT: {round(ce_pr*1.2)}/{round(ce_pr*1.4)}/{round(ce_pr*1.6)}/{round(ce_pr*1.8)}")
                with c2:
                    st.error(f"**PE {pe_sc}/5** | {atm_k}PE\n\n**@ {pe_pr:.1f}** | SL {round(pe_pr*0.8)}\n\nT: {round(pe_pr*1.2)}/{round(pe_pr*1.4)}/{round(pe_pr*1.6)}/{round(pe_pr*1.8)}")
                with st.expander("4 Targets & Vol/OI"):
                    l1 = round(ltp + m * ltp * 0.0025, 1)
                    l2 = round(ltp + m * ltp * 0.005, 1)
                    l3 = round(ltp + m * ltp * 0.008, 1)
                    l4 = round(ltp + m * ltp * 0.011, 1)
                    lsl = round(ltp - m * ltp * 0.0035, 1)
                    st.write(f"{ot} Spot T1:{l1:,} | T2:{l2:,} | T3:{l3:,} | T4:{l4:,} | SL:{lsl:,}")
                    st.write(f"CE V:{ce_vol:,} | CE OI:{ce_oi:,}")
                    st.write(f"PE V:{pe_vol:,} | PE OI:{pe_oi:,}")
                    st.info(oi_guj_txt)
                    rev_txt, rev_col = get_reversal_msg(lv, mtf, ce_oi, pe_oi)
                    if rev_col == "GREEN":
                        st.success(rev_txt)
                    elif rev_col == "RED":
                        st.error(rev_txt)
                    else:
                        st.warning(rev_txt)
                for sc_v, s_s, s_p, s_ot in [(ce_sc, ce_sym, ce_pr, "CE"), (pe_sc, pe_sym, pe_pr, "PE")]:
                    if sc_v >= 3 and s_p > 0:
                        auto_watchlist.append((sc_v, "INDEX", s_s, s_ot, s_p, oi_guj_txt))
                        etxt = f"{ist_now.strftime('%H:%M:%S')} - {s_s} ({sc_v}/5) @ Rs.{s_p:.2f}"
                        if not st.session_state["sig_log"] or f"{s_s} ({sc_v}/5)" not in st.session_state["sig_log"][0]:
                            st.session_state["sig_log"] = ([etxt] + st.session_state["sig_log"])[:20]

    fno_snap = get_fno_snapshot()
    with all_boxes[5]:
        with st.container(border=True):
            st.subheader("Early Breakout")
            early_hits = []
            for nm, tk_s, ltp, cl, op, hi, lo in fno_snap:
                pct = ((ltp - cl) / cl) * 100
                pos = (ltp - lo) / (hi - lo)
                if 1.2 <= pct <= 2.5 and pos >= 0.85:
                    early_hits.append((pos, nm, ltp, "CE", pct))
                elif -2.5 <= pct <= -1.2 and pos <= 0.15:
                    early_hits.append((1 - pos, nm, ltp, "PE", pct))
            early_hits.sort(reverse=True)
            if early_hits:
                for _, nm, sp, ot, pct in early_hits[:3]:
                    sym, pr = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
                    if pr > 0:
                        st.info(f"**{nm} {ot}** ({pct:+.1f}%) | **@ {pr:.1f}** | SL:{round(pr*0.88,1)} | T1:{round(pr*1.15,1)} | **{calc_score({'ltp': sp, 'open': sp, 'high': sp, 'low': sp, 'close': sp/(1+pct/100)})[0]}/5**")
            else:
                st.write("Scanning (0.6% - 2.2%)...")

    
    with all_boxes[6]:
        with st.container(border=True):
            st.subheader("3:15 BTST (Index + F&O Gap-Up)")
            if ist_now.hour == 15 and ist_now.minute >= 0:
                btst_found = False
                for nm, disp, ex, sy, tk, stp, oex in idx_list:
                    if nm in spots:
                        ltp, stp_v, oex_v, lv = spots[nm]
                        d30_b = get_angel_rsi_ema(ex, tk, "THIRTY_MINUTE")
                        d1h_b = get_angel_rsi_ema(ex, tk, "ONE_HOUR")
                        if d30_b and d1h_b:
                            r30, e9_30, e20_30 = d30_b["rsi"], d30_b["e9"], d30_b["e20"]
                            r1h, e9_1h, e20_1h = d1h_b["rsi"], d1h_b["e9"], d1h_b["e20"]
                            if r30 > 55 and r1h > 55 and ltp > e9_30 and ltp > e9_1h:
                                sym, pr = get_opt(nm, ltp, "CE", stp, "OPTIDX", oex)
                                if pr > 0:
                                    st.success(f"🟢 **BTST {sym}** | @ Rs.{pr:.1f} | SL:{round(pr*0.85,1)} | T1:{round(pr*1.25,1)}")
                                    btst_found = True
                            elif r30 < 45 and r1h < 45 and ltp < e9_30 and ltp < e9_1h:
                                sym, pr = get_opt(nm, ltp, "PE", stp, "OPTIDX", oex)
                                if pr > 0:
                                    st.error(f"🔴 **BTST {sym}** | @ Rs.{pr:.1f} | SL:{round(pr*0.85,1)} | T1:{round(pr*1.25,1)}")
                                    btst_found = True
                stk_btst = []
                for nm, tk_s, ltp, cl, op, hi, lo in fno_snap:
                    pct = ((ltp - cl) / cl) * 100
                    pos = (ltp - lo) / (hi - lo) if (hi - lo) > 0 else 0.5
                    if 1.5 <= pct <= 6.5 and pos >= 0.88:
                        stk_btst.append((pct + pos * 5, nm, ltp, "CE", pct))
                    elif -6.5 <= pct <= -1.5 and pos <= 0.12:
                        stk_btst.append((abs(pct) + (1 - pos) * 5, nm, ltp, "PE", pct))
                stk_btst.sort(reverse=True)
                for _, nm, sp, ot, pct in stk_btst[:3]:
                    sym, pr = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
                    if pr > 0:
                        msg_b = f"🚀 **F&O BTST: {sym}** ({pct:+.1f}%) | **@ Rs.{pr:.1f}** | SL:{round(pr*0.85,1)} | T1:{round(pr*1.25,1)}"
                        st.success(msg_b) if ot == "CE" else st.error(msg_b)
                        btst_found = True
                if not btst_found:
                    st.write("કોઈ મજબૂત (30m + 1h / F&O High) BTST સેટઅપ નથી.")
            else:
                st.info("3:15 BTST (Index + F&O) સિગ્નલ બપોરે 3:00 પછી લાઈવ થશે.")

    with all_boxes[7]:
        with st.container(border=True):
            st.subheader("Expiry Hero-Zero")
            if ist_now.hour > 14 or (ist_now.hour == 14 and ist_now.minute >= 45):
                hz_found = False
                for nm, disp, ex, sy, tk, stp, oex in idx_list:
                    if nm in spots:
                        ltp, stp_v, oex_v, lv = spots[nm]
                        sc, ot = calc_score(lv)
                        rz = find_hz(nm, ltp, ot, stp_v, oex_v)
                        if rz and str(rz[3].date()) == str(ist_now.date()):
                            hz_found = True
                            if sc >= 3:
                                st.success(f"**{disp} {rz[0]} {ot}** | @{rz[1]:.1f} | {sc}/5")
                            else:
                                st.warning(f"**{disp} {rz[0]} {ot}** | @{rz[1]:.1f} | {sc}/5")
                if not hz_found:
                    st.info("આજે કોઈ Index ની Expiry નથી.")
            else:
                st.info("Hero-Zero સિગ્નલ બપોરે 2:45 વાગ્યે લાઈવ થશે.")


with watchlist_placeholder.container():
    st.subheader("⭐ Auto Watchlist (Strong OI + Trend | 4/5 & 5/5 સ્કોર)")
    if auto_watchlist:
        auto_watchlist.sort(reverse=True, key=lambda x: x[0])
        wcols = st.columns(2)
        for idx_w, (w_sc, w_cat, w_sym, w_ot, w_pr, w_oi_msg) in enumerate(auto_watchlist[:6]):
            with wcols[idx_w % 2]:
                msg = f"🔥 **{w_sym}** ({w_cat}) | **Score: {w_sc}/5** | Entry: **Rs.{w_pr:.2f}**\n\n{w_oi_msg}\n\n🎯 T1: {round(w_pr*1.2,2)} | T2: {round(w_pr*1.4,2)} | T3: {round(w_pr*1.6,2)} | T4: {round(w_pr*1.8,2)} | 🛑 SL: {round(w_pr*0.8,2)}"
                st.success(msg) if w_ot == "CE" else st.error(msg)
    else:
        st.info("⏳ અત્યારે કોઈ Index કે Stock માં 4/5 કે 5/5 નો હાઈ-કન્ફર્મેશન સેટઅપ બન્યો નથી. બનતા જ અહીં સૌથી ઉપર ઓટોમેટિક ઉમેરાઈ જશે.")

st.divider()
with st.expander("Today Signal History Log (4/5 & 5/5)", expanded=False):
    if st.session_state["sig_log"]:
        for lg in st.session_state["sig_log"]:
            st.write("- " + lg)
    else:
        st.write("No 4/5 or 5/5 signal recorded yet.")   
# ==============================================================================
# 🚀 5% FINAL UPGRADE: PRE-MOVE RADAR + 7%–300% RUNNER + VIRTUAL BTST નોંધ
# (જૂના કોડમાં કોઈ ફેરફાર કર્યા વગર સૌથી નીચે ઉમેરવા માટે)
# ==============================================================================
st.markdown("---")
st.markdown("## 🚀 Pro Radar: Pre-Move Alert, 7%–300% Runner & Virtual BTST")

# 1. PRE-MOVE RADAR & 7%–300% JACKPOT RUNNER (INDEX LIVE CHECK)
try:
    _radar_idx = st.selectbox(
        "🔍 Pre-Move & 7%–300% Runner માટે ઇન્ડેક્સ પસંદ કરો:",
        ["NIFTY 50", "BANK NIFTY", "SENSEX"],
        key="pro_radar_idx_select"
    )
    _sym_map = {"NIFTY 50": "^NSEI", "BANK NIFTY": "^NSEBANK", "SENSEX": "^BSESN"}
    _df_r = yf.download(_sym_map[_radar_idx], period="2d", interval="5m", progress=False)

    if not _df_r.empty:
        if isinstance(_df_r.columns, pd.MultiIndex):
            _df_r.columns = _df_r.columns.get_level_values(0)
        _today_r = _df_r[_df_r.index.date == _df_r.index[-1].date()]
        if len(_today_r) < 2:
            _today_r = _df_r.tail(20)

        _ltp_r = float(_today_r["Close"].iloc[-1])
        _low_r = float(_today_r["Low"].min())
        _open_r = float(_today_r["Open"].iloc[0])
        _ema9_r = float(_today_r["Close"].ewm(span=9, adjust=False).mean().iloc[-1])
        _vol_last = float(_today_r["Volume"].iloc[-1])
        _vol_avg = float(_today_r["Volume"].rolling(10).mean().iloc[-1])
        _vol_ratio = round(_vol_last / _vol_avg, 2) if _vol_avg > 0 else 1.0

        _spot_from_low = ((_ltp_r - _low_r) / _low_r) * 100 if _low_r > 0 else 0
        _est_opt_move = round(_spot_from_low * 18, 1)
        _range_4c = ((_today_r["High"].tail(4).max() - _today_r["Low"].tail(4).min()) / _ltp_r) * 100

        # Pre-Move Alert (ભાવ વધ્યા પહેલાંનો સંકેત)
        if _vol_ratio >= 2.2 and _range_4c < 0.35:
            st.warning(f"⚡ **PRE-MOVE ALERT:** ભાવ સ્થિર છે પણ વોલ્યુમ {_vol_ratio}x વધ્યું! મોટા બ્રેકઆઉટની તૈયારી.")
        elif _ltp_r > _ema9_r and _vol_ratio >= 1.5:
            st.success(f"🟢 **EARLY BUYING:** 9 EMA ({round(_ema9_r,2)}) ઉપર ખરીદી શરૂ (Vol: {_vol_ratio}x)")
        else:
            st.info(f"👀 **Pre-Move Radar:** {_radar_idx} Spot: {round(_ltp_r,2)} | Day Low: {round(_low_r,2)} | 9 EMA Trail SL: {round(_ema9_r,2)}")

        # 7% to 300% Dynamic Runner Message
        if _est_opt_move >= 150:
            _r_msg = f"🔥 JACKPOT RUNNER (+{_est_opt_move}% Est. Move) — 9 EMA ({round(_ema9_r,2)}) પર ટ્રેઇલ કરો!"
        elif _est_opt_move >= 50:
            _r_msg = f"🚀 BIG RALLY (+{_est_opt_move}% Est.) — 70% બુક કરો, બાકી 200%–300% માટે રાખો"
        elif _est_opt_move >= 25:
            _r_msg = "💰 +25% HIT — SL ને +15% પર લોક કરો"
        elif _est_opt_move >= 15:
            _r_msg = "✅ +15% HIT — 50% પ્રોફિટ બુક કરો"
        elif _est_opt_move >= 7:
            _r_msg = "🛡️ +7% HIT — SL ખરીદ ભાવ (Cost) પર લાવો"
        else:
            _r_msg = f"⏳ Day Low ({round(_low_r,2)}) સપોર્ટ પાસેથી રિવર્સલ અથવા 9 EMA બ્રેકઆઉટની રાહ જુઓ"

        st.info(f"**🎯 7% ➔ 300% Runner Status:** {_r_msg}")
except Exception:
    st.caption("📡 લાઇવ રડાર ડેટા અપડેટ થઈ રહ્યો છે...")


with _top_sig_box:
        st.subheader("🎯 Exact BUY & SELL Signal (માત્ર 1 પાક્કો ટ્રેડ — CE અથવા PE)")
        _sig_found = False
        _bs_cols = st.columns(2)
        _col_i = 0
        for _nm, _disp, _ex, _sy, _tk, _stp, _oex in idx_list:
            if _nm in spots:
                _ltp, _stp_v, _oex_v, _lv = spots[_nm]
                _mtf = get_tf_data(_ex, _tk, sel_tf)
                _ce_s, _ce_p, _ce_v, _ce_o = get_opt_full(_nm, _ltp, "CE", _stp_v, "OPTIDX", _oex_v)
                _pe_s, _pe_p, _pe_v, _pe_o = get_opt_full(_nm, _ltp, "PE", _stp_v, "OPTIDX", _oex_v)
                _csc, _psc = calc_both_scores_5(_lv, _mtf, _ce_o, _pe_o, _ce_v, _pe_v)

                _pick = None
                if _csc >= 4 and _csc > _psc and _ce_p > 0.5:
                    _pick = (_csc, _ce_s, _ce_p, "CE")
                elif _psc >= 4 and _psc > _csc and _pe_p > 0.5:
                    _pick = (_psc, _pe_s, _pe_p, "PE")

                if _pick:
                    _sc, _sym, _pr, _ot = _pick
                    _sig_found = True
                    _avg_pr = round(_pr * 0.72, 1)   # -28% પર 1 વાર Average લેવલ
                    _sl_pr = round(_pr * 0.65, 1)    # -35% પર પાક્કો Disaster SL
                    _t1_pr = round(_pr * 1.08, 1)    # +8% ટાર્ગેટ 1
                    _t2_pr = round(_pr * 1.25, 1)    # +25% ટાર્ગેટ 2
                    _t3_pr = round(_pr * 1.60, 1)    # +60%+ જેકપોટ ટાર્ગેટ
                    _safe_pr = round(((_pr + _avg_pr) / 2) * 1.50, 1) # મૂડી બહાર કાઢવાનું લેવલ
                    with _bs_cols[_col_i % 2]:
                        if _ot == "CE":
                            st.success(
                                f"🟢 **BUY CE ({_disp} — {_sc}/5 પાક્કું)**\n\n"
                                f"📌 ઓપ્શન: **{_sym}** | 🛒 **BUY:** **₹{_pr:.1f}**\n\n"
                                f"🛡️ **Spike Shield:** ઝટકામાં ગભરાઈને વેચશો નહીં! સપોર્ટ પર **₹{_avg_pr}** પાસે 1 વાર Average | પાક્કો SL: **₹{_sl_pr}**\n\n"
                                f"💰 **SELL (Target):** **₹{_t1_pr}** (8% બુક) | **₹{_t2_pr}** | **₹{_t3_pr}+** *(મૂડી સેફ: ₹{_safe_pr})*"
                            )
                        else:
                            st.error(
                                f"🔴 **BUY PE ({_disp} — {_sc}/5 પાક્કું)**\n\n"
                                f"📌 ઓપ્શન: **{_sym}** | 🛒 **BUY:** **₹{_pr:.1f}**\n\n"
                                f"🛡️ **Spike Shield:** ઝટકામાં ગભરાઈને વેચશો નહીં! સપોર્ટ પર **₹{_avg_pr}** પાસે 1 વાર Average | પાક્કો SL: **₹{_sl_pr}**\n\n"
                                f"💰 **SELL (Target):** **₹{_t1_pr}** (8% બુક) | **₹{_t2_pr}** | **₹{_t3_pr}+** *(મૂડી સેફ: ₹{_safe_pr})*"
                            )
                    _col_i += 1
                elif _csc == _psc and _csc >= 3:
                    _sig_found = True
                    with _bs_cols[_col_i % 2]:
                        st.warning(
                            f"⚠️ **SELL / EXIT ALERT ({_disp})**\n\n"
                            f"🔄 બજાર અહીં અટવાયું (Sideways — CE {_csc}/5 vs PE {_psc}/5). જૂનો નફો **SELL (Book)** કરીને બહાર નીકળો, નવી એન્ટ્રી ટાળો."
                        )
                    _col_i += 1

        if not _sig_found:
            st.info("⏳ અત્યારે કોઈ Index માં 4/5 પાક્કું BUY સિગ્નલ નથી — સાઈડવેઝ માર્કેટમાં ઉતાવળ ન કરવી.")
        
# === 📅 MONTHLY EXPIRY (છેલ્લા 3 ટ્રેડિંગ દિવસ) — F&O શેર્સ BIG MOVE RADAR ===
st.divider()
with st.container(border=True):
    st.subheader("📅 Monthly Expiry (છેલ્લા 3 દિવસ) — F&O શેર્સ Big Move (CE / PE)")
    _m_exp_dt = None
    if not master_df.empty:
        _opt_exps = master_df[(master_df["exch_seg"] == "NFO") & (master_df["instrumenttype"] == "OPTSTK") & (master_df["exp_dt"] >= pd.Timestamp(ist_now.date()))]["exp_dt"]
        if not _opt_exps.empty:
            _m_exp_dt = _opt_exps.min().date()

    if _m_exp_dt:
        _days_left = (_m_exp_dt - ist_now.date()).days
        if 0 <= _days_left <= 5:
            st.success(f"🔥 **Monthly Expiry Active ({_m_exp_dt.strftime('%d %b')})** — છેલ્લા 3 ટ્રેડિંગ દિવસ શરૂ! (ઓછા પ્રીમિયમમાં મોટી મોમેન્ટ)")
            _exp_hits = []
            for nm, tk_s, ltp, cl, op, hi, lo in fno_snap:
                _pct = ((ltp - cl) / cl) * 100
                _pos = (ltp - lo) / (hi - lo) if (hi - lo) > 0 else 0.5
                if _pct >= 1.5 and _pos >= 0.80:
                    _exp_hits.append((_pct, nm, ltp, "CE"))
                elif _pct <= -1.5 and _pos <= 0.20:
                    _exp_hits.append((abs(_pct), nm, ltp, "PE"))
            _exp_hits.sort(reverse=True)
            if _exp_hits:
                for _p_val, nm, sp, ot in _exp_hits[:5]:
                    sym, pr = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
                    if pr > 0:
                        _msg = f"**{sym}** | Spot: `{sp:.1f}` ({'+' if ot=='CE' else '-'}{_p_val:.1f}%) | **Entry: Rs.{pr:.1f}** | SL: `{round(pr*0.85,1)}` | Target: `{round(pr*1.25,1)} / {round(pr*1.5,1)}`"
                        st.success(_msg) if ot == "CE" else st.error(_msg)
            else:
                st.info("⏳ અત્યારે કોઈ F&O શેરમાં 1.5%+ બ્રેકઆઉટ/બ્રેકડાઉન નથી, સ્કેનિંગ ચાલુ છે...")
        else:
            st.info(f"⏳ આગામી Monthly Expiry **{_m_exp_dt.strftime('%d %b')}** ના રોજ છે (હજુ {_days_left} દિવસ બાકી). એક્સપાયરીના છેલ્લા 3 ટ્રેડિંગ દિવસમાં આ રડાર ઓટોમેટિક લાઈવ થશે.")
    else:
        st.info("⏳ Monthly Expiry ડેટા લોડ થઈ રહ્યો છે...")
