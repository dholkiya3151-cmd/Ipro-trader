def scan_fno():
    if not smart_api or fno_eq_df.empty:
        return [], []
    tmap = dict(zip(fno_eq_df["token"].astype(str), fno_eq_df["name"]))
    toks = list(tmap.keys())
    movers, btst = [], []
    for i in range(0, len(toks), 50):
        try:
            r = smart_api.getMarketData("FULL", {"NSE": toks[i : i + 50]})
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
        except Exception:
            continue
    movers.sort(reverse=True)
    btst.sort(reverse=True)
    r_top, r_btst = [], []
    for _, nm, sp, ot, sc, pct in movers[:6]:
        sym, pr = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
        if pr > 0:
            r_top.append((nm, sp, sym, ot, sc, pct, pr))
    for _, nm, sp, ot, sc, pct in btst[:4]:
        sym, pr = get_opt(nm, sp, ot, None, "OPTSTK", "NFO")
        if pr > 0:
            r_btst.append((nm, sp, sym, ot, sc, pct, pr))
    return r_top, r_btst

def find_hz(name, spot, ot, step, oex):
    if master_df.empty:
        return None
    today = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None).normalize()
    sub = master_df[
        (master_df["exch_seg"] == oex)
        & (master_df["name"] == name)
        & (master_df["instrumenttype"] == "OPTIDX")
        & (master_df["symbol"].str.endswith(ot))
        & (master_df["exp_dt"] >= today)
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
            return row["symbol"], od["ltp"], n_exp.strftime("%d %b")
    return None

if "sig_log" not in st.session_state:
    st.session_state["sig_log"] = []

ist_now = datetime.now(pytz.timezone("Asia/Kolkata"))
st.header(f"iPro Trader 4/4 Option Radar ({ist_now.strftime('%H:%M:%S')})")

vix_d = get_ltp("NSE", "INDIA VIX", "99926017")
vix_txt = ""
if vix_d:
    vc = vix_d["ltp"] - vix_d["close"]
    vix_txt = f" | India VIX: {vix_d['ltp']:.2f} ({vc:+.2f})"

if smart_api:
    st.write(f"Angel One Live | {len(fno_eq_df)} F&O Stocks Radar{vix_txt}")
else:
    st.error(api_status)

tab1, tab2 = st.tabs(["Index 4/4 & Levels", "All F&O, 3:15 BTST & Hero-Zero"])

with tab1:
    cols = st.columns(2)
    spots = {}
    idx_list = [
        ("NIFTY", "NIFTY 50", "NSE", "Nifty 50", "99926000", 50, "NFO"),
        ("BANKNIFTY", "BANK NIFTY", "NSE", "Nifty Bank", "99926009", 100, "NFO"),
        ("MIDCPNIFTY", "MIDCAP NIFTY", "NSE", "NIFTY MID SELECT", "99926074", 25, "NFO"),
        ("SENSEX", "SENSEX", "BSE", "SENSEX", "99919000", 100, "BFO"),
        ("FINNIFTY", "FINNIFTY", "NSE", "Nifty Fin Service", "99926037", 50, "NFO"),
    ]
    for i, (nm, disp, ex, sy, tk, stp, oex) in enumerate(idx_list):
        with cols[i % 2]:
            lv = get_ltp(ex, sy, tk)
            if not lv:
                continue
            m5 = get_early_5m(ex, tk)
            ltp = lv["ltp"]
            spots[nm] = (ltp, stp, oex, lv)
            chg = ltp - lv["close"]
            pct = (chg / lv["close"]) * 100
            ce_sc, pe_sc = calc_both_scores(lv, m5)
            ce_sym, ce_pr, ce_vol, ce_oi = get_opt_full(nm, ltp, "CE", stp, "OPTIDX", oex)
            pe_sym, pe_pr, pe_vol, pe_oi = get_opt_full(nm, ltp, "PE", stp, "OPTIDX", oex)
            ot = "CE" if ce_sc >= pe_sc else "PE"
            m = 1 if ot == "CE" else -1
            st.subheader(f"{disp} | CE: {ce_sc}/4 | PE: {pe_sc}/4")
            st.metric(label="Spot Price", value=f"{ltp:,.2f}", delta=f"{chg:+.2f} ({pct:+.2f}%)")
            c_t1 = round(ce_pr * 1.25, 2)
            c_t2 = round(ce_pr * 1.5, 2)
            c_sl = round(ce_pr * 0.8, 2)
            p_t1 = round(pe_pr * 1.25, 2)
            p_t2 = round(pe_pr * 1.5, 2)
            p_sl = round(pe_pr * 0.8, 2)
            st.success(f"CE ({ce_sc}/4): {ce_sym} @ Rs.{ce_pr:.2f} | T1: {c_t1} | T2: {c_t2} | SL: {c_sl} | Vol: {ce_vol:,} | OI: {ce_oi:,}")
            st.error(f"PE ({pe_sc}/4): {pe_sym} @ Rs.{pe_pr:.2f} | T1: {p_t1} | T2: {p_t2} | SL: {p_sl} | Vol: {pe_vol:,} | OI: {pe_oi:,}")
            l1 = round(ltp + m * ltp * 0.0025, 1)
            l2 = round(ltp + m * ltp * 0.005, 1)
            l3 = round(ltp + m * ltp * 0.008, 1)
            lsl = round(ltp - m * ltp * 0.0035, 1)
            st.info(f"Levels ({ot}): T1: {l1:,} | T2: {l2:,} | T3: {l3:,} | SL: {lsl:,}")
            for sc_v, s_s, s_p in [(ce_sc, ce_sym, ce_pr), (pe_sc, pe_sym, pe_pr)]:
                if sc_v >= 3 and s_p > 0:
                    etxt = f"{ist_now.strftime('%H:%M:%S')} - {s_s} ({sc_v}/4) @ Rs.{s_p:.2f}"
                    if not st.session_state["sig_log"] or f"{s_s} ({sc_v}/4)" not in st.session_state["sig_log"][0]:
                        st.session_state["sig_log"] = ([etxt] + st.session_state["sig_log"])[:15]

with tab2:
    st.subheader(f"All {len(fno_eq_df)} F&O Stocks Top Movers")
    top_s, btst_s = scan_fno()
    scols = st.columns(2)
    for i, (nm, sp, sym, ot, sc, pct, op) in enumerate(top_s):
        with scols[i % 2]:
            st.success(f"{sym} (Spot: Rs.{sp}) | Move: {pct:+.2f}% | Entry: Rs.{op:.2f} | T1: {round(op*1.25,2)} | T2: {round(op*1.5,2)} | SL: {round(op*0.8,2)}")
    st.divider()
    st.subheader("3:15 BTST Scanner (Index & Stocks)")
    bcols = st.columns(2)
    bi = 0
    for nm in ["NIFTY", "BANKNIFTY", "MIDCPNIFTY", "SENSEX"]:
        if nm in spots:
            ltp, stp, oex, lv = spots[nm]
            sc, ot = calc_score(lv)
            sym, op = get_opt(nm, ltp, ot, stp, "OPTIDX", oex)
            if op > 0:
                with bcols[bi % 2]:
                    st.success(f"{sym} (Index BTST) | Entry: Rs.{op:.2f} | T1: {round(op*1.25,2)} | T2: {round(op*1.45,2)} | SL: {round(op*0.8,2)}")
                bi += 1
    for nm, sp, sym, ot, sc, pct, op in btst_s:
        with bcols[bi % 2]:
            st.success(f"{sym} (Stock BTST) | Move: {pct:+.2f}% | Entry: Rs.{op:.2f} | T1: {round(op*1.25,2)} | T2: {round(op*1.5,2)} | SL: {round(op*0.8,2)}")
        bi += 1
    st.divider()
    st.subheader("All Index Hero-Zero Scanner (Rs.10 - Rs.55)")
    for nm in ["SENSEX", "NIFTY", "BANKNIFTY", "MIDCPNIFTY", "FINNIFTY"]:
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

st.link_button("Open Location in Google Maps", "https://maps.app.goo.gl/BVdYTi55MW8zG8S77?g_st=ac")
