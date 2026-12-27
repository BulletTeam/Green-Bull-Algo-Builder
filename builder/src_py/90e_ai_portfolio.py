# =====================================================================
#  GB-QAI v4 · পোর্টফোলিও কোয়ান্ট
#  ইকুইটি: HHI/কার্যকর-বেট, covariance MCTR, ডাউনসাইড টেইল-কোরিলেশন, inverse-downside-vol রিব্যালান্স,
#  বাজার-শক স্ট্রেস, হোল্ডিং-ভিত্তিক অ্যাকশন, থিসিস-অডিট, নিষ্ক্রিয় মূলধন।
#  অ্যালগো: টেইল-কোরিলেশন, শীর্ষ-মার্জিন ওভারল্যাপ, inverse-CVaR ওজন, যৌথ DSR/CVaR।
#  ডেমো ডেটায় সব রায় বন্ধ।
# =====================================================================

def _ai_hhi(ws):
    w = np.asarray([x for x in ws if x > 0], float)
    if not len(w):
        return {"hhi": None, "effective_bets": None}
    w = w / w.sum()
    h = float((w ** 2).sum())
    return {"hhi": _f(h, 4), "effective_bets": _f(1.0 / h, 2)}


def _ai_align_matrix(series):
    """{sym: rows} → (dates, closes matrix T×n) তারিখ-ছেদে; ফেরত None যদি ছেদ < 30"""
    maps = {}
    for s, rows in series.items():
        maps[s] = {int(r[0]) // 86400: float(r[4]) for r in rows if r[4]}
    common = None
    for m in maps.values():
        common = set(m) if common is None else common & set(m)
    common = sorted(common or [])
    if len(common) < 30:
        return None, None
    syms = list(series)
    return common, np.array([[maps[s][d] for s in syms] for d in common], float)


def _ai_cap_weights(raw, sectors, cap_stock=0.15, cap_sector=0.30):
    """অনুপাতিক ওজনে স্টক ≤ cap_stock, সেক্টর ≤ cap_sector; উদ্বৃত্ত বাকিদের মধ্যে পুনর্বণ্টন। অসম্ভব হলে অবণ্টিত অংশ cash"""
    n = len(raw)
    w = np.zeros(n)
    free = set(range(n))
    rem = 1.0
    r = np.asarray(raw, float)
    for _ in range(60):
        if not free or rem <= 1e-9:
            break
        tot = sum(r[i] for i in free)
        if tot <= 0:
            break
        trial = {i: w[i] + rem * r[i] / tot for i in free}
        viol = False
        for i in list(free):
            if trial[i] > cap_stock + 1e-12:
                rem -= (cap_stock - w[i])
                w[i] = cap_stock
                free.discard(i)
                viol = True
        if viol:
            continue
        sec_tot = {}
        for i in range(n):
            sec_tot[sectors[i]] = sec_tot.get(sectors[i], 0.0) + (trial[i] if i in free else w[i])
        bad = [sc for sc, v in sec_tot.items() if v > cap_sector + 1e-12]
        if bad:
            sc = bad[0]
            mem = [i for i in range(n) if sectors[i] == sc]
            fm = [i for i in mem if i in free]
            fixed = sum(w[i] for i in mem if i not in free)
            room = max(cap_sector - fixed, 0.0)
            ts = sum(r[i] for i in fm) or 1.0
            for i in fm:
                add = room * r[i] / ts
                rem -= (add - w[i])
                w[i] = add
                free.discard(i)
            continue
        for i in free:
            w[i] = trial[i]
        rem = 0.0
        break
    return w, max(rem, 0.0)


def _ai_thesis_audit(h, row):
    """থিসিসের কীওয়ার্ড বনাম আসল তথ্য। ফেরত: [{claim,status,evidence}]"""
    th = str(h.get("thesis") or "").lower()
    if not th.strip():
        return []
    out = []
    sc, info = row.get("scorecard") or {}, row.get("fundamentals") or {}
    checks = (
        (("momentum", "trend", "মোমেন্টাম", "ট্রেন্ড", "breakout", "ব্রেকআউট"), "মোমেন্টাম/ট্রেন্ড",
         lambda: ((sc.get("res_mom") or 0) > 0 and (sc.get("smoothness") or 0) > 0, "রেসিডুয়াল মোমেন্টাম %s, স্মুথনেস %s" % (sc.get("res_mom"), sc.get("smoothness")), sc.get("res_mom") is None)),
        (("growth", "গ্রোথ", "বৃদ্ধি", "revenue"), "প্রবৃদ্ধি",
         lambda: ((info.get("rev_g") or 0) > 0, "রাজস্ব-বৃদ্ধি %s" % info.get("rev_g"), info.get("rev_g") is None)),
        (("value", "cheap", "undervalued", "ভ্যালু", "সস্তা"), "মূল্যায়ন",
         lambda: ((info.get("pe") or 1e9) < 25, "P/E %s" % info.get("pe"), info.get("pe") is None)),
        (("quality", "roe", "কোয়ালিটি"), "মান (ROE)",
         lambda: ((info.get("roe") or 0) >= 0.12, "ROE %s" % info.get("roe"), info.get("roe") is None)),
        (("safe", "defensive", "stable", "নিরাপদ"), "স্থিতিশীলতা",
         lambda: ((sc.get("downside_dev_pct") or 99) < 25, "ডাউনসাইড-ডেভ %s%%" % sc.get("downside_dev_pct"), sc.get("downside_dev_pct") is None)),
    )
    for keys, claim, fn in checks:
        if any(k in th for k in keys):
            ok, ev, missing = fn()
            out.append({"claim": claim, "status": "UNVERIFIED" if missing else ("SUPPORTED" if ok else "WEAKENED"), "evidence": ev if not missing else "যাচাইয়ের তথ্য নেই"})
    if not out:
        out.append({"claim": "থিসিস (মুক্ত-লেখা)", "status": "UNVERIFIED", "evidence": "যাচাইযোগ্য কীওয়ার্ড (মোমেন্টাম/গ্রোথ/ভ্যালু/কোয়ালিটি/নিরাপদ) পাওয়া যায়নি"})
    return out


def _analyze_portfolio_core(uid, capital=None, data_override=None, holdings=None):
    """ইকুইটি-হোল্ডিংয়ের পূর্ণ কোয়ান্ট-পরীক্ষা। data_override/holdings শুধু পরীক্ষার জন্য।"""
    hs = holdings if holdings is not None else [h for h in STORE.list_holdings(uid) if (h.get("status") or "OPEN") == "OPEN" and (h.get("qty") or 0) > 0 and (h.get("asset_type") or "EQ") == "EQ"]
    out = {"ok": True, "demo_blocked": False, "disclaimer": AI_DISCLAIMER}
    if not hs:
        return {"ok": True, "empty": True, "demo_blocked": False, "message": "ইকুইটি-হোল্ডিং নেই"}
    syms = sorted({h["symbol"] for h in hs})
    bench = _ai_get(AI_BENCH, data_override)
    data = {s: _ai_get(s, data_override) for s in syms} if data_override is not None else {k: v for k, v in md_daily_many(syms).items()}
    if bench[1] or any(data[s][1] for s in syms):
        out.update({"demo_blocked": True, "message": AI_DEMO_MSG})
        return out
    ok_syms = [s for s in syms if data[s][0] and len(data[s][0]) >= 60]
    if not ok_syms:
        return {"ok": False, "demo_blocked": False, "error": "হোল্ডিংয়ের পর্যাপ্ত দৈনিক ডেটা নেই"}
    ltp = {s: float(data[s][0][-1][4]) for s in ok_syms}
    hs = [h for h in hs if h["symbol"] in ltp]
    val = {}
    for h in hs:
        val[h["symbol"]] = val.get(h["symbol"], 0.0) + ltp[h["symbol"]] * float(h["qty"])
    tot = sum(val.values())
    cap = float(capital) if capital and capital > 0 else tot
    ws = {s: val[s] / tot for s in val}
    sec_w = {}
    for s, w in ws.items():
        sec_w[SECTOR_OF.get(s, "অন্যান্য")] = sec_w.get(SECTOR_OF.get(s, "অন্যান্য"), 0.0) + w
    out["concentration"] = {"stock": _ai_hhi(list(ws.values())), "sector": _ai_hhi(list(sec_w.values())), "top_stock": max(ws, key=ws.get), "top_stock_pct": _f(100 * max(ws.values()), 1),
                            "top_sector": max(sec_w, key=sec_w.get), "top_sector_pct": _f(100 * max(sec_w.values()), 1), "n_holdings": len(ws)}
    # ---- রিটার্ন ম্যাট্রিক্স ----
    ser = {s: data[s][0] for s in ws}
    ser["__B__"] = bench[0]
    dates, P = _ai_align_matrix(ser)
    out["as_of"] = _ai_dt.date.fromtimestamp(float(bench[0][-1][0])).isoformat()
    if P is None:
        out["risk"] = {"available": False, "reason": "সাধারণ ট্রেডিং-তারিখ ৩০টির কম"}
        out["holdings_action"] = _ai_holding_actions(hs, capital, data_override, ltp)
        return out
    names = list(ws)
    R = np.diff(np.log(P), axis=0)
    Rs, rb = R[:, :-1], R[:, -1]
    w = np.array([ws[s] for s in names])
    n = len(names)
    cov = np.cov(Rs.T) if n > 1 else np.array([[float(np.var(Rs[:, 0], ddof=1))]])
    cov = np.atleast_2d(cov)
    pv = float(w @ cov @ w)
    sp = math.sqrt(pv) if pv > 0 else 0.0
    mctr = (cov @ w) / sp if sp > 0 else np.zeros(n)
    pct_rc = (w * mctr) / sp * 100 if sp > 0 else np.zeros(n)
    risk = {"available": True, "vol_ann_pct": _f(sp * math.sqrt(252) * 100, 2), "n_days": int(len(R)),
            "contrib": [{"sym": names[i], "weight_pct": _f(100 * w[i], 1), "risk_pct": _f(pct_rc[i], 1), "mctr": _f(mctr[i] * 100, 4), "flag": bool(pct_rc[i] > 30)} for i in range(n)]}
    risk["contrib"].sort(key=lambda x: -x["risk_pct"])
    risk["flags"] = ["%s পোর্টফোলিও-ঝুঁকির %.0f%% দিচ্ছে (মূলধনের %.0f%%): ৩০%% সীমার বেশি" % (c["sym"], c["risk_pct"], c["weight_pct"]) for c in risk["contrib"] if c["flag"]]
    out["risk"] = risk
    # ---- টেইল-কোরিলেশন ----
    tail = {"available": False}
    if n >= 2 and len(rb) >= 60:
        k = max(10, int(round(0.10 * len(rb))))
        idx = np.argsort(rb)[:k]
        def avgcorr(M):
            c = np.corrcoef(M.T)
            c = np.nan_to_num(c, nan=0.0)
            iu = np.triu_indices(n, 1)
            return float(c[iu].mean())
        full, tl = avgcorr(Rs), avgcorr(Rs[idx])
        tail = {"available": True, "tail_days": int(k), "avg_corr_full": _f(full, 3), "avg_corr_tail": _f(tl, 3), "delta": _f(tl - full, 3), "false_diversification": bool(tl - full >= 0.25),
                "note": "বাজারের সবচেয়ে খারাপ ১০%% দিনে সম্পর্ক %s: %s" % ("বেড়েছে" if tl > full else "কমেছে", "ডাইভারসিফিকেশন কঠিন সময়ে ভেঙে পড়ে" if tl - full >= 0.25 else "ডাইভারসিফিকেশন মোটামুটি টিকছে")}
    out["tail_correlation"] = tail
    # ---- বিটা ও স্ট্রেস ----
    vb = float(np.var(rb, ddof=1))
    betas, dbetas = {}, {}
    dn = rb < 0
    for i, s in enumerate(names):
        betas[s] = float(np.cov(Rs[:, i], rb)[0, 1] / vb) if vb > 0 else 1.0
        vd = float(np.var(rb[dn], ddof=1)) if dn.sum() > 10 else 0.0
        dbetas[s] = float(np.cov(Rs[dn, i], rb[dn])[0, 1] / vd) if vd > 0 else betas[s]
    stress = []
    for sh_ in (-3.0, -5.0):
        loss = sum(ws[s] * tot * max(dbetas[s], betas[s]) * sh_ / 100.0 for s in names)
        stress.append({"market_shock_pct": sh_, "portfolio_pnl": _f(loss, 0), "portfolio_pct": _f(100 * loss / tot, 2), "pct_of_capital": _f(100 * loss / cap, 2),
                       "by_stock": sorted([{"sym": s, "pnl": _f(ws[s] * tot * max(dbetas[s], betas[s]) * sh_ / 100.0, 0), "beta_used": _f(max(dbetas[s], betas[s]), 2)} for s in names], key=lambda x: x["pnl"])[:5]})
    out["stress"] = {"scenarios": stress, "portfolio_beta": _f(sum(ws[s] * betas[s] for s in names), 2), "portfolio_downside_beta": _f(sum(ws[s] * dbetas[s] for s in names), 2),
                     "method": "লক্ষ্য-বিটা = max(সাধারণ β, ডাউনসাইড β), ইতিহাস থেকে; পূর্বাভাস নয়"}
    # ---- inverse-downside-vol রিব্যালান্স ----
    dsd = np.array([downside_semidev(P[:, i], 120) or 0.0 for i in range(n)], float)
    inv = np.where(dsd > 0, 1.0 / np.where(dsd > 0, dsd, 1.0), 0.0)
    if inv.sum() > 0:
        secs = [SECTOR_OF.get(s, "অন্যান্য") for s in names]
        tw, unalloc = _ai_cap_weights(inv, secs, 0.15, 0.30)
        out["rebalance"] = {"method": "ওজন ∝ 1/ডাউনসাইড-ডেভ; স্টক ≤ 15%, সেক্টর ≤ 30%", "unallocated_pct": _f(100 * unalloc, 1),
                            "rows": sorted([{"sym": names[i], "now_pct": _f(100 * w[i], 1), "target_pct": _f(100 * tw[i], 1), "delta_amount": _f((tw[i] - w[i]) * tot, 0),
                                             "downside_dev_pct": _f(dsd[i], 2)} for i in range(n)], key=lambda x: x["delta_amount"])}
    out["value"] = _f(tot, 0)
    out["capital_used"] = _f(cap, 0)
    out["holdings_action"] = _ai_holding_actions(hs, capital, data_override, ltp)
    return out


def _ai_holding_actions(hs, capital, data_override, ltp):
    """প্রতি হোল্ডিংয়ে analyze_equity_full(holding=…) + থিসিস-অডিট + নিষ্ক্রিয় মূলধন + SL/টার্গেট-অনুপস্থিতি"""
    rows, dead, missing = [], [], []
    today = _ai_dt.date.today()
    for h in hs:
        sym = h["symbol"]
        try:
            age = (today - _ai_dt.date.fromisoformat(str(h.get("buy_date") or "")[:10])).days if h.get("buy_date") else None
        except ValueError:
            age = None
        hz = "longterm" if ((age or 0) > 90 or "longterm" in (h.get("tags") or [])) else "swing"
        A = analyze_equity_full(sym, hz, capital or 500000, 1.0, holding={"avg_price": h.get("avg_price"), "qty": h.get("qty"), "sl": h.get("sl"), "target": h.get("target"), "buy_date": h.get("buy_date")},
                                data_override=data_override)
        if not A.get("ok") or A.get("demo_blocked"):
            rows.append({"sym": sym, "action": None, "error": A.get("error") or A.get("message")})
            continue
        pos = A["plans"][hz].get("position") or {}
        v = {"TRAIL_SL": "TRAIL_SL_TO", "EXIT_NOW": "EXIT_SL_BREACHED"}.get(pos.get("verdict"), pos.get("verdict"))
        ret = (ltp[sym] / float(h["avg_price"]) - 1) * 100 if h.get("avg_price") else None
        row = {"sym": sym, "horizon": hz, "action": v, "reason": pos.get("reason"), "ltp": _f(ltp[sym], 2), "avg_price": _f(h.get("avg_price"), 2), "return_pct": _f(ret, 2),
               "r_multiple": pos.get("r_multiple"), "new_sl": pos.get("new_sl"), "days_held": age, "thesis_audit": _ai_thesis_audit(h, {"scorecard": A.get("scorecard"), "fundamentals": A.get("fundamentals")}),
               "alerts": pos.get("alerts") or []}
        rows.append(row)
        if age is not None and age > 120 and ret is not None and ret < 3.0:
            dead.append({"sym": sym, "days_held": age, "return_pct": _f(ret, 2), "locked_amount": _f(ltp[sym] * float(h["qty"]), 0)})
        if not h.get("sl") or float(h.get("sl") or 0) <= 0 or not h.get("target") or float(h.get("target") or 0) <= 0:
            missing.append({"sym": sym, "missing": [k for k, v_ in (("SL", h.get("sl")), ("টার্গেট", h.get("target"))) if not v_ or float(v_) <= 0]})
    return {"rows": rows, "dead_capital": dead, "missing_levels": missing}


def analyze_algo_portfolio_quant(D, payload):
    """portfolio_run-এর ওপর কোয়ান্ট স্তর: টেইল-কোরিলেশন, শীর্ষ-মার্জিন ওভারল্যাপ, inverse-CVaR ওজন, যৌথ DSR/CVaR95, dd_benefit"""
    base = portfolio_run(D, payload, keep_trades=True)
    M = base.pop("_daily")
    merged = base.pop("_merged")
    names = base["names"]
    cap = float(base["combined"]["cap"])
    n, T = M.shape
    comb = M.sum(axis=0)
    out = {"ok": True, "base": base, "names": names}
    # টেইল-কোরিলেশন (যৌথ P&L-এর সবচেয়ে খারাপ ১০% দিন)
    k = max(5, int(round(0.10 * T)))
    idx = np.argsort(comb)[:k]
    def cm(X):
        if X.shape[1] < 3:
            return np.zeros((n, n))
        c = np.corrcoef(X)
        return np.nan_to_num(c, nan=0.0)
    ct = cm(M[:, idx])
    out["tail_corr"] = {"tail_days": int(k), "matrix": [[_f(v, 3) for v in row] for row in ct],
                        "avg_tail": _f(float(ct[np.triu_indices(n, 1)].mean()), 3) if n > 1 else None,
                        "avg_full": _f(float(np.array(base["corr"])[np.triu_indices(n, 1)].mean()), 3) if n > 1 else None}
    # শীর্ষ মার্জিন ওভারল্যাপ
    by_day = {}
    observed_exposure = 0
    for t in merged:
        mg = next((float(v) for v in (t.get("margin"), t.get("deployed"))
                   if v is not None and math.isfinite(float(v)) and float(v) > 0), None)
        if mg is None:
            continue
        a, b = hm(t["in"]), hm(t["out"])
        if b < a:
            continue
        by_day.setdefault(t["date"], []).append((a, b, mg))
        observed_exposure += 1
    peak, peak_day = 0.0, None
    for d, lst in by_day.items():
        # Minute OHLC cannot prove the exit happened before another entry.
        # Charge all same-minute entries before releasing exits. This is a
        # conservative modeled overlap bound, including same-minute trades.
        ev = sorted([(a, 0, m) for a, b, m in lst] + [(b, 1, m) for a, b, m in lst])
        cur = 0.0
        for tm, kind, m in ev:
            cur += m if kind == 0 else -m
            if cur > peak:
                peak, peak_day = cur, d
    complete_exposure = observed_exposure == len(merged) and observed_exposure > 0
    out["margin_overlap"] = {"peak_margin": _f(peak, 0) if complete_exposure else None,
                             "peak_day": peak_day if complete_exposure else None, "capital": _f(cap, 0),
                             "peak_pct_of_capital": _f(100 * peak / cap, 1) if cap and complete_exposure else None,
                             "over_capital": bool(peak > cap) if cap and complete_exposure else None,
                             "observed_peak_margin": _f(peak, 0) if observed_exposure else None,
                             "coverage":{"observed":observed_exposure,"total":len(merged)},
                             "basis":"weighted_model_minute_upper_bound",
                             "note": "Weighted modeled exposure; same-minute entries precede releases, a conservative overlap estimate, not broker margin; total unavailable if exposure evidence incomplete"}
    # inverse-CVaR ওজন
    cv = []
    for a in range(n):
        tl = tail_risk_stats(M[a], cap)
        cv.append(float(tl.get("cvar95") or 0.0))
    cv = np.array(cv)
    if (cv > 0).all():
        inv = 1.0 / cv
        wn = inv / inv.sum()
        out["inverse_cvar_weights"] = [{"name": names[i], "weight_pct": _f(100 * wn[i], 1), "cvar95_daily": _f(cv[i], 0)} for i in range(n)]
    else:
        out["inverse_cvar_weights"] = None
    out["combined_quant"] = {"tail": tail_risk_stats(comb, cap), "dsr": deflated_sharpe_ratio(comb, max(1, n), capital=cap), "dd_benefit_pct": _f(base["combined"]["dd_benefit_pct"], 1)}
    return out


def check_portfolio_overlap(uid, candidate_sym, candidate_sector=None, candidate_type="EQ", candidate_value=None, holdings=None, ltp_map=None):
    """নতুন প্রার্থী যোগ করলে সেক্টর > 30%, স্টক > 15% বা ঝুঁকি-বাজেট ভাঙে কি না"""
    hs = holdings if holdings is not None else [h for h in STORE.list_holdings(uid) if (h.get("status") or "OPEN") == "OPEN" and (h.get("qty") or 0) > 0]
    sym = str(candidate_sym or "").upper()
    sec = candidate_sector or SECTOR_OF.get(sym, "অন্যান্য")
    val, sval = {}, {}
    for h in hs:
        px = (ltp_map or {}).get(h["symbol"]) or float(h.get("avg_price") or 0)
        v = px * float(h["qty"])
        val[h["symbol"]] = val.get(h["symbol"], 0.0) + v
        s_ = SECTOR_OF.get(h["symbol"], "অন্যান্য")
        sval[s_] = sval.get(s_, 0.0) + v
    tot = sum(val.values())
    cv = float(candidate_value or 0.0)
    ntot = tot + cv
    res = {"ok": True, "symbol": sym, "sector": sec, "type": candidate_type, "violations": [], "current_total": _f(tot, 0)}
    if ntot <= 0:
        res["note"] = "পোর্টফোলিও ফাঁকা ও প্রার্থীর মূল্য অজানা: সীমা যাচাই সম্ভব নয়"
        return res
    sw = (sval.get(sec, 0.0) + cv) / ntot
    tw = (val.get(sym, 0.0) + cv) / ntot
    res.update({"stock_weight_after_pct": _f(100 * tw, 1), "sector_weight_after_pct": _f(100 * sw, 1)})
    if candidate_type == "EQ":
        if tw > 0.15:
            res["violations"].append({"rule": "STOCK_15", "msg": "%s-এর ওজন %.1f%% হবে (সীমা ১৫%%)" % (sym, 100 * tw)})
        if sw > 0.30:
            res["violations"].append({"rule": "SECTOR_30", "msg": "%s সেক্টরের ওজন %.1f%% হবে (সীমা ৩০%%)" % (sec, 100 * sw)})
    res["max_additional_value"] = _f(max(0.0, min(0.15 * ntot - val.get(sym, 0.0), 0.30 * ntot - sval.get(sec, 0.0))), 0) if tot > 0 else None
    res["allowed"] = not res["violations"]
    return res
