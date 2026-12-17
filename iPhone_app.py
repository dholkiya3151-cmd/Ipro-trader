import streamlit as st, pandas as pd, requests, pyotp, pytz
from datetime import datetime
from SmartApi import SmartConnect
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="iPro Trader 4/4 Option Radar", page_icon="📈", layout="wide")
st_autorefresh(interval=30000, key="datarefresh")

if st.query_params.get("pin") != "6631":
    st.title("🔐 iPro Trader Login")
    p = st.text_input("4-Digit PIN:", type="password")
    if st.button("Login"):
        if p == "6631":
            st.query_params.update({"pin": "6631", "auth": "1"})
            st.rerun()
        else:
            st.error("❌ ખોટો PIN!")
    st.stop()

@st.cache_resource(ttl=3600)
def connect_angel():
    ak, cid = st.secrets.get("ANGEL_API_KEY", ""), st.secrets.get("ANGEL_CLIENT_ID", "")
    pwd, totp = st.secrets.get("ANGEL_PASSWORD", ""), st.secrets.get("ANGEL_TOTP_SECRET", "")
    if not (ak and cid and pwd and totp):
        return None, "Streamlit Secrets માં API Key / TOTP બાકી છે"
    try:
        obj = SmartConnect(api_key=ak)
        data = obj.generateSession(cid, pwd, pyotp.TOTP(totp).now())
        return (obj, "Connected") if (data and data.get("status")) else (None, "Login Failed")
    except Exception as e:
        return None, str(e)

smart_api, api_status = connect_angel()

@st.cache_data(ttl=43200)
def load_master():
    url = "https://" + "margincalculator" + "about:sanitized"
    try:
        df = pd.DataFrame(requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=45).json())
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
            res = smart_api.ltpData(exch, sym, tok)
            if res and res.get("status") and res.get("data"):
                d = res["data"]
                ltp = float(d["ltp"])
                return {"ltp": ltp, "close": float(d.get("close", ltp)), "open": float(d.get("open", ltp)), "high": float(d.get("high", ltp)), "low": float(d.get("low", ltp))}
        except Exception:
            pass
    return None

def get_option_ltp(name, spot, ot, step=None, itype="OPTIDX", oex="NFO"):
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    if not master_df.empty:
        sub = master_df[(master_df["exch_seg"] == oex) & (master_df["name"] == name) & (master_df["instrumenttype"] == itype) & (master_df["symbol"].str.endswith(ot)) & (master_df["exp_dt"] >= today)].copy()
        if not sub.empty:
            sub["diff"] = (sub["strike_val"] - (round(spot / step) * step if step else spot)).abs()
            for _, row in sub.sort_values(["exp_dt", "diff"]).head(6).iterrows():
                od = get_ltp(oex, row["symbol"], row["token"])
                if od and od["ltp"] > 0:
                    return row["symbol"], od["ltp"]
    return f"{name} {int(spot)} {ot}", 0.0

def calc_score(d):
    ltp, op, hi, lo, cl = d["ltp"], d["open"], d["high"], d["low"], d["close"]
    sc = (1 if ltp > cl else 0) + (1 if ltp > op else 0) + (1 if (hi - lo) > 0 and ((ltp - lo) / (hi - lo)) > 0.65 else 0) + (1 if ltp >= hi * 0.997 else 0)
    ot = "CE" if ltp >= cl else "PE"
    return max(sc if ot == "CE" else (4 - sc), 3), ot

def scan_all_fno():
    if not smart_api or fno_eq_df.empty:
        return [], []
    tmap = dict(zip(fno_eq_df["token"].astype(str), fno_eq_df["name"]))
    toks = list(tmap.keys())
    movers, btst = [], []
    for i in range(0, len(toks), 50):
        try:
            res = smart_api.getMarketData("FULL", {"NSE": toks[i:i+50]})
            if res and res.get("status") and res.get("data") and "fetched" in res["data"]:
                for it in res["data"]["fetched"]:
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
        except Exception:
            continue
    movers.sort(reverse=True); btst.sort(reverse=True)
    r_top, r_btst = [], []
    for _, nm, sp, ot, sc, pct in movers[:6]:
        sym, pr = get_option_ltp(nm, sp, ot, None, "OPTSTK", "NFO")
        if pr > 0: r_top.append((nm, sp, sym, ot, sc, pct, pr))
    for _, nm, sp, ot, sc, pct in btst[:4]:
        sym, pr = get_option_ltp(nm, sp, ot, None, "OPTSTK", "NFO")
        if pr > 0: r_btst.append((nm, sp, sym, ot, sc, pct, pr))
    return r_top, r_btst

def find_hz(name, spot, ot, step, oex):
    if master_df.empty: return None
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    sub = master_df[(master_df["exch_seg"] == oex) & (master_df["name"] == name) & (master_df["instrumenttype"] == "OPTIDX") & (master_df["symbol"].str.endswith(ot)) & (master_df["exp_dt"] >= today)].copy()
    if sub.empty: return None
    n_exp = sub["exp_dt"].min()
    sub = sub[sub["exp_dt"] == n_exp].copy()
    atm = round(spot / step) * step
    sub = sub[(sub["strike_val"] >= atm) & (sub["strike_val"] <= atm + 10 * step)].sort_values("strike_val") if ot == "CE" else sub[(sub["strike_val"] <= atm) & (sub["strike_val"] >= atm - 10 * step)].sort_values("strike_val", ascending=False)
    for _, row in sub.iterrows():
        od = get_ltp(oex, row["symbol"], row["token"])
        if od and 10.0 <= od["ltp"] <= 55.0: return row["symbol"], od["ltp"], n_exp.strftime("%d %b")
    return None

ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
st.markdown(f"## 📈 iPro Trader 4/4 Option Radar ({ist_now.strftime('%H:%M:%S')})")
st.markdown(f"🟢 **Angel One Live Active | All {len(fno_eq_df)} F&O Stocks Auto-Radar**") if smart_api else st.error(f"🔴 API Error: {api_status}")
tab1, tab2 = st.tabs(["🎯 Index 4/4 Score & CE/PE Levels", "🚀 All F&O Stocks, 3:15 BTST & Hero-Zero"])

with tab1:
    cols = st.columns(2); spots = {}
    for i, (nm, disp, ex, sy, tk, stp, oex) in enumerate([("NIFTY", "NIFTY 50", "NSE", "Nifty 50", "99926000", 50, "NFO"), ("BANKNIFTY", "BANK NIFTY", "NSE", "Nifty Bank", "99926009", 100, "NFO"), ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000", 100, "BFO"), ("FINNIFTY", "FINNIFTY", "NSE", "Nifty Fin Service", "99926037", 50, "NFO")]):
        with cols[i % 2]:
            lv = get_ltp(ex, sy, tk)
            if not lv: continue
            ltp = lv["ltp"]; spots[nm] = (ltp, stp, oex, lv)
            chg = ltp - lv["close"]; pct = (chg / lv["close"]) * 100; sc, ot = calc_score(lv)
            sym, pr = get_option_ltp(nm, ltp, ot, stp, "OPTIDX", oex)
            st.markdown(f"**{disp}** | Score: {sc}/4\n### {ltp:,.2f}\n:{'green' if chg>=0 else 'red'}[{'↑' if chg>=0 else '↓'} {chg:+.2f} ({pct:+.2f}%)]")
            st.success(f"🟢 **BEST {ot}:** 👉 **{sym} @ ₹{pr:.2f}**\n\n**Target:** ₹{round(pr*1.25,2)} / ₹{round(pr*1.5,2)} | **SL:** ₹{round(pr*0.8,2)} | **Score:** {sc}/4")
            m = 1 if ot == "CE" else -1
            st.info(f"📊 **Levels:** T1: {round(ltp+m*ltp*0.0025,1):,} | T2: {round(ltp+m*ltp*0.005,1):,} | T3: {round(ltp+m*ltp*0.008,1):,} | T4: {round(ltp+m*ltp*0.012,1):,} | SL: {round(ltp-m*ltp*0.0035,1):,}")

with tab2:
    st.markdown(f"### 🔥 All {len(fno_eq_df)} F&O Stocks Big Move Radar (Top 6 Live CE / PE)")
    top_s, btst_s = scan_all_fno()
    scols = st.columns(2)
    for i, (nm, sp, sym, ot, sc, pct, op) in enumerate(top_s):
        with scols[i % 2]: st.success(f"✅ **{sym}** (Spot: ₹{sp}) | Score: {sc}/4\n\n• **Move:** {pct:+.2f}% | **Entry:** ₹{op:.2f} | **T1:** ₹{round(op*1.25,2)} | **T2:** ₹{round(op*1.5,2)} | **SL:** ₹{round(op*0.8,2)}")
    st.divider()
    win = "🟢 LIVE 3:15 BUY WINDOW ACTIVE" if (ist_now.hour == 15 and ist_now.minute <= 30) else "⏳ 3:15 PM માટે એડવાન્સ BTST વોચલિસ્ટ"
    st.markdown(f"### ⚡ 3:15 BTST Scanner — Index & F&O Stocks ({win})")
    bcols = st.columns(2); bi = 0
    for nm in ["NIFTY", "BANKNIFTY", "SENSEX"]:
        if nm in spots:
            ltp, stp, oex, lv = spots[nm]; sc, ot = calc_score(lv); sym, op = get_option_ltp(nm, ltp, ot, stp, "OPTIDX", oex)
            if op > 0:
                with bcols[bi % 2]: st.success(f"🎯 **{sym} (Index BTST)** | Score: {sc}/4\n\n• **Entry:** ₹{op:.2f} | **T1:** ₹{round(op*1.25,2)} | **T2:** ₹{round(op*1.45,2)} | **SL:** ₹{round(op*0.8,2)}")
                bi += 1
    for nm, sp, sym, ot, sc, pct, op in btst_s:
        with bcols[bi % 2]: st.success(f"🚀 **{sym} (Stock BTST)** | Move: {pct:+.2f}%\n\n• **Entry:** ₹{op:.2f} | **T1:** ₹{round(op*1.25,2)} | **T2:** ₹{round(op*1.5,2)} | **SL:** ₹{round(op*0.8,2)}")
        bi += 1
    st.divider()
    st.markdown("### 🦸‍♂️ All Index Hero-Zero Scanner (₹10 - ₹55 Zone)")
    for nm in ["SENSEX", "NIFTY", "BANKNIFTY", "FINNIFTY"]:
        if nm in spots:
            ltp, stp, oex, lv = spots[nm]; _, pot = calc_score(lv); st.markdown(f"**📌 {nm} (Spot: {ltp:,.2f})**"); hcols = st.columns(2)
