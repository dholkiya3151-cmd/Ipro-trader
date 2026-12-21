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
st.set_page_config(page_title="iPro Trader 5/5", page_icon="📈", layout="wide")
st_autorefresh(interval=25000, key="datarefresh")

if st.query_params.get("pin") != "6631":
    st.title("🔐 iPro Trader Login")
    p = st.text_input("4-Digit PIN:", type="password")
    if st.button("Login") and p == "6631":
        st.query_params.update({"pin": "6631", "auth": "1"})
        st.rerun()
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
            last, p1, p2 = cdf.iloc[-1], cdf.iloc[-2], cdf.iloc[-3]
            return {
                "o": float(last["o"]),
                "ema9": float(last["ema9"]),
                "p_h": max(float(p1["h"]), float(p2["h"])),
                "p_l": min(float(p1["l"]), float(p2["l"])),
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
    if m5:
        ce = (ltp > m5.get("ema9", op)) + (ltp > m5.get("ema21", m5.get("ema20", op))) + (ltp > op)
        pe = (ltp < m5.get("ema9", op)) + (ltp < m5.get("ema21", m5.get("ema20", op))) + (ltp < op)
    else:
        ce = (ltp > cl) + (ltp > op)
        pe = (ltp < cl) + (ltp < op)
        if pe_oi > ce_oi:
            ce += 1
        elif ce_oi > pe_oi:
            pe += 1
        if ce_vol > pe_vol:
            ce += 1
        elif pe_vol > ce_vol:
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
    bull_words = ["surge", "rally", "jump", "gain", "bull", "soar", "high", "buy", "inflow", "rate cut", "positive", "record", "up", "green"]
    bear_words = ["crash", "fall", "drop", "plunge", "bear", "slump", "low", "sell", "outflow", "rate hike", "war", "inflation", "down", "weak", "red"]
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
st.write(f"Angel One Live | {len(fno_eq_df)} F&O Stocks Radar{vix_txt}") if smart_api else st.error(api_status)

st.markdown("""
<style>
.block-container {padding-top: 1rem !important; padding-bottom: 1rem !important; padding-left: 1rem !important; padding-right: 1rem !important;}
h2 {font-size: 1.2rem !important; margin-bottom: 0.2rem !important;}
h3 {font-size: 0.95rem !important; margin-top: 0 !important; margin-bottom: 0.2rem !important;}
div[data-testid="stAlert"] {padding: 0.35rem 0.5rem !important; font-size: 0.78rem !important; line-height: 1.25 !important;}
div[data-testid="stExpander"] summary {padding: 0.25rem 0.5rem !important; font-size: 0.75rem !important;}
</style>
""", unsafe_allow_html=True)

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

page_sel = st.radio("Select Page:", ["Index 5/5 & Levels", "All F&O, 3:15 BTST & Hero-Zero"], horizontal=True)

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
                        st.info(f"**{nm} {ot}** ({pct:+.1f}%) | **@ {pr:.1f}** | T1:{round(pr*1.2,1)} T2:{round(pr*1.4,1)} | **{calc_score({'ltp': sp, 'open': sp, 'high': sp, 'low': sp, 'close': sp/(1+pct/100)})[0]}/5**")
            else:
                st.write("Scanning (0.6% - 2.2%)...")

    
    with all_boxes[6]:
        with st.container(border=True):
            st.subheader("3:15 BTST")
            if ist_now.hour == 15 and ist_now.minute >= 0:
                btst_found = False
                for nm, disp, ex, sy, tk, stp, oex in idx_list:
                    if nm in spots:
                        ltp, stp_v, oex_v, lv = spots[nm]
                        sc, ot = calc_score(lv)
                        if sc >= 4:
                            sym, pr = get_opt(nm, round(ltp / stp_v) * stp_v, ot, oex_v)
                            if pr > 0:
                                st.success(f"**{disp} {ot}** | @{pr:.1f} | {sc}/5")
                                btst_found = True
                if not btst_found:
                    st.write("કોઈ મજબૂત (4/5+) BTST સેટઅપ નથી.")
            else:
                st.info("3:15 BTST સિગ્નલ બપોરે 3:00 થી 3:30 વાગ્યે લાઈવ થશે.")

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
                                st.success(f"**{disp} {rz[1]} {ot}** | @{rz[2]:.1f} | {sc}/5")
                            else:
                                st.warning(f"**{disp} {rz[1]} {ot}** | @{rz[2]:.1f} | {sc}/5")
                if not hz_found:
                    st.info("આજે કોઈ Index ની Expiry નથી.")
            else:
                st.info("Hero-Zero સિગ્નલ બપોરે 2:45 વાગ્યે લાઈવ થશે.")

elif page_sel == "All F&O, 3:15 BTST & Hero-Zero":
    fno_snap = get_fno_snapshot()
    st.subheader("Top 6 Big Move F&O Stocks (Live 5/5 & ગુજરાતી OI)")
    m_list = []
    for nm_m, tk_m, ltp_m, cl_m, op_m, hi_m, lo_m in fno_snap:
        pct_m = ((ltp_m - cl_m) / cl_m) * 100
        m_list.append((abs(pct_m), nm_m, tk_m, ltp_m, cl_m, op_m, hi_m, lo_m, pct_m))
    m_list.sort(reverse=True)

    r_s1 = st.columns(4)
    r_s2 = st.columns(4)
    s_boxes = [r_s1[0], r_s1[1], r_s1[2], r_s1[3], r_s2[0], r_s2[1], r_s2[2], r_s2[3]]
    for idx_s, (_, nm_s, tk_s, ltp_s, cl_s, op_s, hi_s, lo_s, pct_s) in enumerate(m_list[:8]):
        with s_boxes[idx_s]:
            
 
                d15_s = get_tf_data("NSE", tk_s, "FIFTEEN_MINUTE")
                time.sleep(0.15)
                d30_s = get_tf_data("NSE", tk_s, "THIRTY_MINUTE")
                lv_s = {"ltp": ltp_s, "close": cl_s, "open": op_s, "high": hi_s, "low": lo_s}
                
                sub_s = master_df[(master_df["exch_seg"] == "NFO") & (master_df["name"] == nm_s) & (master_df["instrumenttype"] == "OPTSTK")]
                stp_s = 10
                if not sub_s.empty:
                    u_st = sorted(sub_s["strike_val"].unique())
                    if len(u_st) > 1:
                        stp_s = u_st[1] - u_st[0]
                ce_sym_s, ce_pr_s, ce_vol_s, ce_oi_s = get_opt_full(nm_s, ltp_s, "CE", stp_s, "OPTSTK", "NFO")
                pe_sym_s, pe_pr_s, pe_vol_s, pe_oi_s = get_opt_full(nm_s, ltp_s, "PE", stp_s, "OPTSTK", "NFO")
                ce_s, pe_s = calc_both_scores_5(lv_s, d15_s, ce_oi_s, pe_oi_s)
                oi_guj_s, _ = get_gujarati_oi_msg(ce_oi_s, pe_oi_s)
                ot_s = "CE" if ce_s >= pe_s else "PE"
                m_s = 1 if ot_s == "CE" else -1
                t15_s = ("🟢BULL" if ltp_s > d15_s["ema9"] else "🔴BEAR") if d15_s else "⏳"
                t30_s = ("🟢BULL" if ltp_s > d30_s["ema9"] else "🔴BEAR") if d30_s else "⏳"
                st.subheader(f"{nm_s} {ltp_s:,.1f} ({pct_s:+.2f}%)")
                st.caption(f"15m: {t15_s} | 30m: {t30_s}")
                st.caption(oi_guj_s)
                sc1, sc2 = st.columns(2)
                with sc1:
                    st.success(f"**CE {ce_s}/5**\n\n@ {ce_pr_s:.1f}")
                with sc2:
                    st.error(f"**PE {pe_s}/5**\n\n@ {pe_pr_s:.1f}")
                with st.expander("4 Targets & Vol/OI"):
                    st.write(f"{ot_s} Spot T1:{round(ltp_s + m_s*ltp_s*0.01, 1)} | T2:{round(ltp_s + m_s*ltp_s*0.02, 1)} | T3:{round(ltp_s + m_s*ltp_s*0.03, 1)} | T4:{round(ltp_s + m_s*ltp_s*0.04, 1)} | SL:{round(ltp_s - m_s*ltp_s*0.01, 1)}")
                    st.write(f"CE V:{ce_vol_s:,} | CE OI:{ce_oi_s:,}")
                    st.write(f"PE V:{pe_vol_s:,} | PE OI:{pe_oi_s:,}")
                    st.info(oi_guj_s)

                for sc_v, s_s, s_p, s_ot in [(ce_s, ce_sym_s, ce_pr_s, "CE"), (pe_s, pe_sym_s, pe_pr_s, "PE")]:
                    if sc_v >= 4 and s_p > 0:
                        auto_watchlist.append((sc_v, "STOCK", s_s, s_ot, s_p, oi_guj_s))

    st.divider()
    if ist_now.hour < 15:
        st.warning("નોંધ: સાચા BTST Signal બપોરે 3:00 PM પછી જ ગણવા (અત્યારે Live Trend બતાવે છે).")

    st.subheader(f"All {len(fno_eq_df)} F&O Stocks Top Movers (4 Targets)")
    movers, btst = [], []
    for nm, tk_s, ltp, cl, op, hi, lo in fno_snap:
        pct = ((ltp - cl) / cl) * 100
        sc, ot = calc_score({"ltp": ltp, "open": op, "high": hi, "low": lo, "close": cl})
        movers.append((abs(pct), nm, ltp, ot, sc, pct))
        pos = (ltp - lo) / (hi - lo)
        if (ot == "CE" and pos >= 0.85 and pct >= 1.2) or (ot == "PE" and pos <= 0.15 and pct <= -1.2):
            btst.append((abs(pct), nm, ltp, ot, sc, pct))
    movers.sort(reverse=True)
    btst.sort(reverse=True)
    scols = st.columns(2)
    for i, (_, nm, sp, ot, sc, pct) in enumerate(movers[:6]):
        sym, op = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
        if op > 0:
            with scols[i % 2]:
                st.success(f"**{sym}** (Spot: Rs.{sp}) | Move: {pct:+.2f}% | Entry: Rs.{op:.2f}\n\n🎯 T1: {round(op*1.2,2)} | T2: {round(op*1.4,2)} | T3: {round(op*1.6,2)} | T4: {round(op*1.8,2)} | 🛑 SL: {round(op*0.8,2)}")

    st.divider()
    st.subheader("3:15 BTST Scanner (Index & Stocks)")
    bcols = st.columns(2)
    bi = 0
    for nm in ["NIFTY", "SENSEX", "BANKNIFTY", "MIDCPNIFTY"]:
        if nm in spots:
            ltp, stp, oex, lv = spots[nm]
            sc, ot = calc_score(lv)
            sym, op = get_opt(nm, ltp, ot, stp, "OPTIDX", oex)
            if op > 0:
                with bcols[bi % 2]:
                    st.success(f"**{sym}** (Index BTST) | Entry: Rs.{op:.2f}\n\n🎯 T1: {round(op*1.2,2)} | T2: {round(op*1.4,2)} | T3: {round(op*1.6,2)} | T4: {round(op*1.8,2)} | 🛑 SL: {round(op*0.8,2)}")
                bi += 1
    for _, nm, sp, ot, sc, pct in btst[:4]:
        sym, op = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
        if op > 0:
            with bcols[bi % 2]:
                st.success(f"**{sym}** (Stock BTST) | Move: {pct:+.2f}% | Entry: Rs.{op:.2f}\n\n🎯 T1: {round(op*1.2,2)} | T2: {round(op*1.4,2)} | T3: {round(op*1.6,2)} | T4: {round(op*1.8,2)} | 🛑 SL: {round(op*0.8,2)}")
            bi += 1

    st.divider()
    st.subheader("All Index Hero-Zero Scanner (Rs.10 - Rs.55)")
    for nm in ["NIFTY", "SENSEX", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]:
        if nm in spots:
            ltp, stp, oex, lv = spots[nm]
            _, pot = calc_score(lv)
            st.write(f"Index: {nm} ({ltp:,.2f})")
            hcols = st.columns(2)
            for idx_o, ot in enumerate([pot, ("PE" if pot == "CE" else "CE")]):
                with hcols[idx_o]:
                    rz = find_hz(nm, ltp, ot, stp, oex)
                    if rz:
                        st.warning(f"{rz[0]} ({rz[2]}) | Entry: Rs.{rz[1]:.2f} | T1: {round(rz[1]*1.8,2)} | T2: {round(rz[1]*2.5,2)} | SL: {round(rz[1]*0.5,2)}")
                    else:
                        st.info(f"{nm} {ot}: No strike in Rs.10-55.")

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
