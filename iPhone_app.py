import streamlit as st
import pandas as pd
import requests
import pyotp
import pytz
from datetime import datetime, timedelta
from SmartApi import SmartConnect
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="iPro Trader 4/4", page_icon="📈", layout="wide")
st_autorefresh(interval=15000, key="datarefresh")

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
                return {"ltp": ltp, "close": float(d.get("close", ltp)), "open": float(d.get("open", ltp)), "high": float(d.get("high", ltp)), "low": float(d.get("low", ltp))}
        except Exception: pass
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

def get_opt_full(name, spot, ot, step=None, itype="OPTIDX", oex="NFO"):
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    if not master_df.empty:
        sub = master_df[(master_df["exch_seg"] == oex) & (master_df["name"] == name) & (master_df["instrumenttype"] == itype) & (master_df["symbol"].str.endswith(ot)) & (master_df["exp_dt"] >= today)].copy()
        if not sub.empty:
            sub["diff"] = (sub["strike_val"] - (round(spot / step) * step if step else spot)).abs()
            for _, row in sub.sort_values(["exp_dt", "diff"]).head(6).iterrows():
                tok, sym = str(row["token"]), row["symbol"]
                try:
                    md = smart_api.getMarketData("FULL", {oex: [tok]}) if smart_api else None
                    if md and md.get("status") and md.get("data") and md["data"].get("fetched"):
                        it = md["data"]["fetched"][0]; pr = float(it.get("ltp", 0))
                        if pr > 0: return sym, pr, int(it.get("tradeVolume", 0)), int(it.get("opnInterest", 0))
                except Exception: pass
                od = get_ltp(oex, sym, tok)
                if od and od["ltp"] > 0: return sym, od["ltp"], 0, 0
    return f"{name} {int(spot)} {ot}", 0.0, 0, 0

def get_opt(name, spot, ot, step=None, itype="OPTIDX", oex="NFO"):
    return get_opt_full(name, spot, ot, step, itype, oex)[:2]

def calc_both_scores(d, m5=None):
    ltp, op, hi, lo, cl = d["ltp"], d["open"], d["high"], d["low"], d["close"]
    if m5:
        ce = (ltp > m5["ema9"]) + (ltp > m5["p_h"]) + (ltp > m5["o"]) + (ltp > cl)
        pe = (ltp < m5["ema9"]) + (ltp < m5["p_l"]) + (ltp < m5["o"]) + (ltp < cl)
    else:
        rng = (hi - lo) if (hi - lo) > 0 else 1.0
        ce = (ltp > cl) + (ltp > op) + (((ltp - lo) / rng) > 0.6) + (ltp >= hi * 0.996)
        pe = (ltp < cl) + (ltp < op) + (((hi - ltp) / rng) > 0.6) + (ltp <= lo * 1.004)
    return max(int(ce), 1), max(int(pe), 1)


def calc_score(d):
    c, p = calc_both_scores(d)
    return (max(c, 3), "CE") if c >= p else (max(p, 3), "PE")
    

    

def scan_fno():
    if not smart_api or fno_eq_df.empty: return [], []
    tmap = dict(zip(fno_eq_df["token"].astype(str), fno_eq_df["name"]))
    toks = list(tmap.keys()); movers, btst = [], []
    for i in range(0, len(toks), 50):
        try:
            r = smart_api.getMarketData("FULL", {"NSE": toks[i:i+50]})
            if r and r.get("status") and r.get("data") and "fetched" in r["data"]:
                for it in r["data"]["fetched"]:
                    nm = tmap.get(str(it.get("symbolToken", "")))
                    ltp, cl = float(it.get("ltp", 0)), float(it.get("close", 0))
                    op, hi, lo = float(it.get("open", ltp)), float(it.get("high", ltp)), float(it.get("low", ltp))
                    if nm and ltp > 0 and cl > 0 and (hi - lo) > 0:
                        pct = ((ltp - cl) / cl) * 100
                        sc, ot = calc_score({"ltp": ltp, "open": op, "high": hi, "low": lo, "close": cl})
                        movers.append((abs(pct), nm, ltp, ot, sc, pct))
                        pos = (ltp - lo) / (hi - lo)
                        if (ot == "CE" and pos >= 0.85 and pct >= 1.2) or (ot == "PE" and pos <= 0.15 and pct <= -1.2):
                            btst.append((abs(pct), nm, ltp, ot, sc, pct))
        except Exception: continue
    movers.sort(reverse=True); btst.sort(reverse=True)
    r_top = [(nm, sp, sym, ot, sc, pct, pr) for _, nm, sp, ot, sc, pct in movers[:6] for sym, pr in [get_opt(nm, sp, ot, None, "OPTSTK", "NFO")] if pr > 0]
    r_btst = [(nm, sp, sym, ot, sc, pct, pr) for _, nm, sp, ot, sc, pct in btst[:4] for sym, pr in [get_opt(nm, sp, ot, None, "OPTSTK", "NFO")] if pr > 0]
    return r_top, r_btst

def find_hz(name, spot, ot, step, oex):
    if master_df.empty: return None
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    sub = master_df[(master_df["exch_seg"] == oex) & (master_df["name"] == name) & (master_df["instrumenttype"] == "OPTIDX") & (master_df["symbol"].str.endswith(ot)) & (master_df["exp_dt"] >= today)].copy()
    if sub.empty: return None
    n_exp = sub["exp_dt"].min(); sub = sub[sub["exp_dt"] == n_exp].copy(); atm = round(spot / step) * step
    sub = sub[(sub["strike_val"] >= atm) & (sub["strike_val"] <= atm + 10 * step)].sort_values("strike_val") if ot == "CE" else sub[(sub["strike_val"] <= atm) & (sub["strike_val"] >= atm - 10 * step)].sort_values("strike_val", ascending=False)
    for _, row in sub.iterrows():
        od = get_ltp(oex, row["symbol"], row["token"])
        if od and 10.0 <= od["ltp"] <= 55.0: return row["symbol"], od["ltp"], n_exp.strftime("%d %b")
    return None

if "sig_log" not in st.session_state: st.session_state["sig_log"] = []
ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
st.header(f"iPro Trader 4/4 Option Radar ({ist_now.strftime('%H:%M:%S')})")
vix_d = get_ltp("NSE", "INDIA VIX", "26017")
vix_txt = f" | India VIX: {vix_d['ltp']:.2f} ({vix_d['ltp']-vix_d['close']:+.2f})" if vix_d else ""
st.write(f"Angel One Live | {len(fno_eq_df)} F&O Stocks Radar{vix_txt}") if smart_api else st.error(api_status)

tab1, tab2 = st.tabs(["Index 4/4 & Levels", "All F&O, 3:15 BTST & Hero-Zero"])

st.markdown("""
<style>
.block-container {padding-top: 1rem !important; padding-bottom: 1rem !important; padding-left: 1rem !important; padding-right: 1rem !important;}
h2 {font-size: 1.2rem !important; margin-bottom: 0.2rem !important;}
h3 {font-size: 0.95rem !important; margin-top: 0 !important; margin-bottom: 0.2rem !important;}
div[data-testid="stAlert"] {padding: 0.35rem 0.5rem !important; font-size: 0.78rem !important; line-height: 1.25 !important;}
div[data-testid="stExpander"] summary {padding: 0.25rem 0.5rem !important; font-size: 0.75rem !important;}
</style>
""", unsafe_allow_html=True)

@st.cache_data(ttl=60)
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
                        res.append((nm, ltp, cl, op, hi, lo))
        except Exception:
            continue
    return res

with tab1:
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
    row1 = st.columns(3)
    row2 = st.columns(3)
    all_boxes = [row1[0], row1[1], row1[2], row2[0], row2[1]]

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
                ce_sc, pe_sc = calc_both_scores(lv, mtf)
                ce_sym, ce_pr, ce_vol, ce_oi = get_opt_full(nm, ltp, "CE", stp, "OPTIDX", oex)
                pe_sym, pe_pr, pe_vol, pe_oi = get_opt_full(nm, ltp, "PE", stp, "OPTIDX", oex)
                ot = "CE" if ce_sc >= pe_sc else "PE"
                m = 1 if ot == "CE" else -1
                atm_k = int(round(ltp / stp) * stp)
                t15 = ("🟢BULL" if ltp > d15["ema9"] else "🔴BEAR") if d15 else "-"
                t30 = ("🟢BULL" if ltp > d30["ema9"] else "🔴BEAR") if d30 else "-"
                st.subheader(f"{disp} {ltp:,.1f} ({pct:+.2f}%)")
                st.caption(f"15m: {t15} | 30m: {t30}")
                c1, c2 = st.columns(2)
                with c1:
                    st.success(f"**CE {ce_sc}/4** | {atm_k}CE\n\n**@ {ce_pr:.1f}** | SL {round(ce_pr*0.8)}\n\nT: {round(ce_pr*1.25)} / {round(ce_pr*1.5)}")
                with c2:
                    st.error(f"**PE {pe_sc}/4** | {atm_k}PE\n\n**@ {pe_pr:.1f}** | SL {round(pe_pr*0.8)}\n\nT: {round(pe_pr*1.25)} / {round(pe_pr*1.5)}")
                with st.expander("Levels & Vol/OI"):
                    l1 = round(ltp + m * ltp * 0.0025, 1)
                    l2 = round(ltp + m * ltp * 0.005, 1)
                    lsl = round(ltp - m * ltp * 0.0035, 1)
                    st.write(f"{ot} T1:{l1:,} T2:{l2:,} SL:{lsl:,}")
                    st.write(f"CE V:{ce_vol:,} OI:{ce_oi:,}")
                    st.write(f"PE V:{pe_vol:,} OI:{pe_oi:,}")
                    diff_oi = (pe_oi - ce_oi) / 100000
                    st.info(f"PE OI +{diff_oi:.1f}L (Support)" if diff_oi > 0 else f"CE OI +{abs(diff_oi):.1f}L (Resistance)")

                for sc_v, s_s, s_p in [(ce_sc, ce_sym, ce_pr), (pe_sc, pe_sym, pe_pr)]:
                    if sc_v >= 3 and s_p > 0:
                        etxt = f"{ist_now.strftime('%H:%M:%S')} - {s_s} ({sc_v}/4) @ Rs.{s_p:.2f}"
                        if not st.session_state["sig_log"] or f"{s_s} ({sc_v}/4)" not in st.session_state["sig_log"][0]:
                            st.session_state["sig_log"] = ([etxt] + st.session_state["sig_log"])[:15]

    fno_snap = get_fno_snapshot()
    with row2[2]:
        with st.container(border=True):
            st.subheader("Early Breakout")
            early_hits = []
            for nm, ltp, cl, op, hi, lo in fno_snap:
                pct = ((ltp - cl) / cl) * 100
                pos = (ltp - lo) / (hi - lo)
                if 0.6 <= pct <= 2.2 and pos >= 0.85:
                    early_hits.append((pos, nm, ltp, "CE", pct))
                elif -2.2 <= pct <= -0.6 and pos <= 0.15:
                    early_hits.append((1 - pos, nm, ltp, "PE", pct))
            early_hits.sort(reverse=True)
            if early_hits:
                for _, nm, sp, ot, pct in early_hits[:3]:
                    sym, pr = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
                    if pr > 0:
                        st.info(f"**{nm} {ot}** ({pct:+.1f}%) | **@ {pr:.1f}** | T1: {round(pr*1.25,1)}")
            else:
                st.write("Scanning (0.6% - 2.2%)...")
                st.divider()
st.subheader("Expiry Hero-Zero (2:45 PM+)")
if ist_now.hour > 14 or (ist_now.hour == 14 and ist_now.minute >= 45):
    hz_found = False
    for nm, disp, ex, sy, tk, stp, oex in [
        ("NIFTY", "NIFTY", "NSE", "Nifty 50", "99926000", 50, "NFO"),
        ("BANKNIFTY", "BANKNIFTY", "NSE", "Nifty Bank", "99926009", 100, "NFO"),
        ("FINNIFTY", "FINNIFTY", "NSE", "Nifty Fin Service", "99926037", 50, "NFO"),
        ("MIDCPNIFTY", "MIDCAP", "NSE", "NIFTY MID SELECT", "99926074", 25, "NFO"),
        ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000", 100, "BFO")
    ]:
        if nm in spots:
            ltp, stp_v, oex_v, lv = spots[nm]
            sc, ot = calc_score(lv)
            rz = find_hz(nm, ltp, ot, stp_v, oex_v)
            if rz and str(rz[2].date()) == str(ist_now.date()):
                hz_found = True
                if sc >= 3:
                    st.success(f"{disp} Expiry Hero-Zero: {rz[0]} | Buy @ Rs.{rz[1]:.1f} | Target: Rs.{rz[1]*2:.1f} - Rs.{rz[1]*3:.1f} | SL: Rs.{rz[1]*0.5:.1f}")
                else:
                    st.warning(f"{disp} Expiry Today ({rz[0]} @ Rs.{rz[1]:.1f}) - Score {sc}/4 (Wait for 3/4)")
    if not hz_found:
        st.info("Aaje koi pan Index ni Expiry nathi athva Rs.10-55 no option nathi.")
else:
    st.info("Expiry Hero-Zero Signal bapore 2:45 PM pachi j active thase.")

with tab2:
    st.subheader("Top 6 Moment F&O Stocks (Live 4/4 & OI)")
    _, _ = [], []
    m_list = []
    if smart_api and not fno_eq_df.empty:
        tmap_m = dict(zip(fno_eq_df["token"].astype(str), fno_eq_df["name"]))
        toks_m = list(tmap_m.keys())
        for idx_m in range(0, len(toks_m), 50):
            try:
                rm = smart_api.getMarketData("FULL", {"NSE": toks_m[idx_m:idx_m+50]})
                if rm and rm.get("status") and rm.get("data"):
                    for it in rm["data"]["fetched"]:
                        nm_m = tmap_m.get(str(it.get("symbolToken")))
                        ltp_m, cl_m = float(it.get("ltp", 0)), float(it.get("close", 0))
                        op_m, hi_m, lo_m = float(it.get("open", ltp_m)), float(it.get("high", ltp_m)), float(it.get("low", ltp_m))
                        if nm_m and ltp_m > 0 and cl_m > 0:
                            pct_m = ((ltp_m - cl_m) / cl_m) * 100
                            m_list.append((abs(pct_m), nm_m, str(it.get("symbolToken")), ltp_m, cl_m, op_m, hi_m, lo_m, pct_m))
            except Exception:
                continue
    m_list.sort(reverse=True)
    r_s1 = st.columns(3)
    r_s2 = st.columns(3)
    s_boxes = [r_s1[0], r_s1[1], r_s1[2], r_s2[0], r_s2[1], r_s2[2]]
    for idx_s, (_, nm_s, tk_s, ltp_s, cl_s, op_s, hi_s, lo_s, pct_s) in enumerate(m_list[:6]):
        with s_boxes[idx_s]:
            with st.container(border=True):
                d15_s = get_tf_data("NSE", tk_s, "FIFTEEN_MINUTE")
                d30_s = get_tf_data("NSE", tk_s, "THIRTY_MINUTE")
                lv_s = {"ltp": ltp_s, "close": cl_s, "open": op_s, "high": hi_s, "low": lo_s}
                ce_s, pe_s = calc_both_scores(lv_s)
                sub_s = master_df[(master_df["exch_seg"] == "NFO") & (master_df["name"] == nm_s) & (master_df["instrumenttype"] == "OPTSTK")]
                stp_s = 10
                if not sub_s.empty:
                    u_st = sorted(sub_s["strike_val"].unique())
                    if len(u_st) > 1:
                        stp_s = u_st[1] - u_st[0]
                ce_sym_s, ce_pr_s, ce_vol_s, ce_oi_s = get_opt(nm_s, ltp_s, "CE", stp_s, "NFO")
                pe_sym_s, pe_pr_s, pe_vol_s, pe_oi_s = get_opt(nm_s, ltp_s, "PE", stp_s, "NFO")
                ot_s = "CE" if ce_s >= pe_s else "PE"
                m_s = 1 if ot_s == "CE" else -1
                t15_s = ("🟢BULL" if ltp_s > d15_s["ema9"] else "🔴BEAR") if d15_s else "⏳"
                t30_s = ("🟢BULL" if ltp_s > d30_s["ema9"] else "🔴BEAR") if d30_s else "⏳"
                st.subheader(f"{nm_s} {ltp_s:,.1f} ({pct_s:+.2f}%)")
                st.caption(f"15m: {t15_s} | 30m: {t30_s}")
                sc1, sc2 = st.columns(2)
                with sc1:
                    st.success(f"**CE {ce_s}/4**")
                with sc2:
                    st.error(f"**PE {pe_s}/4**")
                with st.expander("Levels & Vol/OI"):
                    st.write(f"{ot_s} T1:{round(ltp_s + m_s*ltp_s*0.01, 1)} T2:{round(ltp_s + m_s*ltp_s*0.02, 1)} SL:{round(ltp_s - m_s*ltp_s*0.01, 1)}")
                    st.write(f"CE V:{ce_vol_s:,} OI:{ce_oi_s:,}")
                    st.write(f"PE V:{pe_vol_s:,} OI:{pe_oi_s:,}")
                    diff_s = (pe_oi_s - ce_oi_s) / 100000
                    st.info(f"PE OI +{diff_s:.1f}L (Support)" if diff_s > 0 else f"CE OI +{abs(diff_s):.1f}L (Resistance)")
    st.divider()
    if ist_now.hour < 15:
        st.warning("Note: Sacha BTST Signal bapore 3:00 PM pachi j ganava (Atyare Live Trend batave che).")

    
    st.subheader(f"All {len(fno_eq_df)} F&O Stocks Top Movers")
    movers, btst = [], []
    for nm, ltp, cl, op, hi, lo in fno_snap:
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
                st.success(f"{sym} (Spot: Rs.{sp}) | Move: {pct:+.2f}% | Entry: Rs.{op:.2f} | T1: {round(op*1.25,2)} | T2: {round(op*1.5,2)} | SL: {round(op*0.8,2)}")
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
                    st.success(f"{sym} (Index BTST) | Entry: Rs.{op:.2f} | T1: {round(op*1.25,2)} | T2: {round(op*1.45,2)} | SL: {round(op*0.8,2)}")
                bi += 1
    for _, nm, sp, ot, sc, pct in btst[:4]:
        sym, op = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
        if op > 0:
            with bcols[bi % 2]:
                st.success(f"{sym} (Stock BTST) | Move: {pct:+.2f}% | Entry: Rs.{op:.2f} | T1: {round(op*1.25,2)} | T2: {round(op*1.5,2)} | SL: {round(op*0.8,2)}")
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

st.divider()
with st.expander("Today Signal History Log (3/4 & 4/4)", expanded=False):
    if st.session_state["sig_log"]:
        for lg in st.session_state["sig_log"]:
            st.write("- " + lg)
    else:
        st.write("No 3/4 or 4/4 signal recorded yet.")

st.link_button("Open Location in Google Maps", "https://goo.gl")
