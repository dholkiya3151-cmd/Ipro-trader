with tab2:
    st.markdown(f"### 🔥 All {len(fno_eq_df)} F&O Stocks Big Move Radar (Top 6 Live CE / PE)")
    top_stocks, btst_stocks = scan_all_fno_stocks()
    if not top_stocks:
        st.warning("⚠️ શેરનો લાઈવ ડેટા લોડ થઈ રહ્યો છે.")
    else:
        scols = st.columns(2)
        for i, (nm, spot, osym, ot, sc, pct, op) in enumerate(top_stocks):
            with scols[i % 2]:
                t1, t2, sl = round(op * 1.25, 2), round(op * 1.50, 2), round(op * 0.80, 2)
                st.success(f"✅ **{osym}** (Spot: ₹{spot}) | Score: {sc}/4\n\n• **Move:** {pct:+.2f}% | **Entry:** ₹{op:.2f} | **T1:** ₹{t1} | **T2:** ₹{t2} | **SL:** ₹{sl}")

    st.divider()
    is_btst_time = (ist_now.hour == 15 and ist_now.minute <= 30)
    btst_badge = "🟢 LIVE 3:15 BUY WINDOW ACTIVE" if is_btst_time else "⏳ 3:15 PM માટે એડવાન્સ BTST વોચલિસ્ટ"
    st.markdown(f"### ⚡ 3:15 BTST Scanner — Index & F&O Stocks ({btst_badge})")

    bcols = st.columns(2)
    b_idx = 0
    for nm in ["NIFTY", "BANKNIFTY", "SENSEX"]:
        if nm in index_spots:
            ltp, stp, oex, lv = index_spots[nm]
            sc, ot = calc_score(lv)
            osym, op = get_option_ltp(nm, ltp, ot, stp, "OPTIDX", oex)
            if op > 0:
                with bcols[b_idx % 2]:
                    t1, t2, sl = round(op * 1.25, 2), round(op * 1.45, 2), round(op * 0.80, 2)
                    st.success(f"🎯 **{osym} (Index BTST)** | Score: {sc}/4\n\n• **Entry:** ₹{op:.2f} | **T1:** ₹{t1} | **T2:** ₹{t2} | **SL:** ₹{sl}")
                b_idx += 1

    for nm, spot, osym, ot, sc, pct, op in btst_stocks:
        with bcols[b_idx % 2]:
            t1, t2, sl = round(op * 1.25, 2), round(op * 1.50, 2), round(op * 0.80, 2)
            st.success(f"🚀 **{osym} (Stock BTST)** | Move: {pct:+.2f}%\n\n• **Entry:** ₹{op:.2f} | **T1:** ₹{t1} | **T2:** ₹{t2} | **SL:** ₹{sl}")
        b_idx += 1

    st.divider()
    st.markdown("### 🦸‍♂️ All Index Hero-Zero Scanner (₹10 - ₹55 Zone)")
    for nm in ["SENSEX", "NIFTY", "BANKNIFTY", "FINNIFTY"]:
        if nm in index_spots:
            ltp, stp, oex, lv = index_spots[nm]
            _, pref_ot = calc_score(lv)
            st.markdown(f"**📌 {nm} (Spot: {ltp:,.2f})**")
            hcols = st.columns(2)
            for idx_ot, ot in enumerate([pref_ot, ("PE" if pref_ot == "CE" else "CE")]):
                with hcols[idx_ot]:
                    res_hz = find_hero_zero(nm, ltp, ot, stp, oex)
                    if res_hz:
                        hsym, hprice, hexp = res_hz
                        ht1, ht2, hsl = round(hprice * 1.8, 2), round(hprice * 2.5, 2), round(hprice * 0.5, 2)
                        badge = "🔥 Trend Side" if ot == pref_ot else "⚡ Reversal Side"
                        st.warning(f"**{hsym}** ({hexp} | {badge})\n\n• **Entry:** ₹{hprice:.2f} | **T1:** ₹{ht1} | **T2:** ₹{ht2} | **SL:** ₹{hsl}")
                    else:
                        st.info(f"ℹ️ {nm} {ot} માં ₹10-₹55 રેન્જમાં કોઈ સ્ટ્રાઈક નથી.")
