# =====================================================================
#  পরিসংখ্যান
# =====================================================================

def _trade_drawdown(pn):
    """Trade-list cumulative P&L, including the initial zero P&L peak.

    This is not intraday mark-to-market drawdown. Preserve input ordering
    so equity and trade-chart indices refer to the same observations.
    """
    equity = np.r_[0.0, np.cumsum(np.asarray(pn, float))]
    peaks = np.maximum.accumulate(equity)
    dd = equity - peaks
    trough = int(np.argmin(dd))
    if dd[trough] >= 0:
        return dd[1:], None, None, None
    peak = int(np.flatnonzero(equity[:trough] == peaks[trough])[-1])
    recovered = np.flatnonzero(equity[trough + 1:] >= peaks[trough])
    recovery = trough + 1 + int(recovered[0]) if len(recovered) else None
    return dd[1:], peak, trough, recovery


def calc_stats(trs, capital):
    n = len(trs)
    z = dict(n=0, win=0.0, net=0.0, gross=0.0, costs=0.0, pf=0.0, exp=0.0, avg_w=0.0, avg_l=0.0,
             dd=0.0, dd_pct=0.0, mcl=0, mcw=0, best=0.0, worst=0.0, rr=0.0, rec=0.0, hold=0.0,
             avg_r=None, pm=0.0, nm=0, dd_len=0, skew=0.0, cvar95_trade=0.0, kelly_q=0.0, wins=0, losses=0, flat=0,
             profit_factor_state="no_trades", payoff_ratio_state="no_trades", drawdown_basis="trade_list_cumulative_pnl")
    if n == 0:
        return z
    pn = np.array([t["net"] for t in trs], float)
    if not np.all(np.isfinite(pn)):
        raise ValueError("Nonfinite trade P&L")
    wins, loss = pn[pn > 0], pn[pn < 0]
    lsum = abs(loss.sum())
    pf = (wins.sum() / lsum) if lsum > 0 else (99.0 if wins.sum() > 0 else 0.0)
    ddv, _, _, _ = _trade_drawdown(pn)
    dd = float(ddv.min())
    mcl = mcw = cur = cw = 0
    for x in pn:
        cur = cur + 1 if x < 0 else 0
        cw = cw + 1 if x > 0 else 0
        mcl, mcw = max(mcl, cur), max(mcw, cw)
    dl = best_dl = 0
    for x in ddv:
        dl = dl + 1 if x < 0 else 0
        best_dl = max(best_dl, dl)
    aw = float(wins.mean()) if len(wins) else 0.0
    al = float(loss.mean()) if len(loss) else 0.0
    rs = [t["r"] for t in trs if t.get("r") is not None]
    mon = {}
    for t in trs:
        mon[t["date"][:7]] = mon.get(t["date"][:7], 0.0) + t["net"]
    pm = 100.0 * sum(1 for v in mon.values() if v > 0) / len(mon)
    net = float(pn.sum())
    return dict(n=n, win=float(100 * (pn > 0).mean()), net=net,
                gross=float(sum(t["gross"] for t in trs)), costs=float(sum(t["costs"] for t in trs)),
                pf=float(min(pf, 99.0)), exp=float(pn.mean()), avg_w=aw, avg_l=al,
                dd=dd, dd_pct=float(100 * dd / capital) if capital else 0.0, mcl=int(mcl), mcw=int(mcw),
                best=float(pn.max()), worst=float(pn.min()),
                rr=float(aw / abs(al)) if al < 0 else 0.0, rec=float(net / abs(dd)) if dd < 0 else 0.0,
                hold=float(np.mean([t.get("hold", 0) for t in trs])),
                avg_r=float(np.mean(rs)) if rs else None, pm=float(pm), nm=len(mon), dd_len=int(best_dl),
                skew=_skew(pn), cvar95_trade=_cvar_pos(pn, 0.05),
                kelly_q=quarter_kelly(float(100 * (pn > 0).mean()), aw, al),
                wins=int(len(wins)), losses=int(len(loss)), flat=int(np.sum(pn == 0)),
                profit_factor_state=("finite" if lsum > 0 and pf <= 99 else "capped" if lsum > 0 else "unbounded" if len(wins) else "undefined"),
                payoff_ratio_state="finite" if len(loss) and len(wins) else "unavailable",
                drawdown_basis="trade_list_cumulative_pnl")


def _pctl(a, q):
    return float(np.percentile(a, q)) if len(a) else 0.0


def _finite_number(value):
    return isinstance(value,(int,float,np.integer,np.floating)) and not isinstance(value,(bool,np.bool_)) and np.isfinite(value)


def basket_excursion_values(t):
    """Gross modeled joint-mark excursion, relative to positive modeled margin."""
    margin,low,peak=t.get("margin"),t.get("mtm_low"),t.get("mtm_peak")
    if not all(_finite_number(x) for x in (margin,low,peak)) or margin<=0 or low>peak:
        return None,None
    return round(max(-low,0)/margin*100,2),round(max(peak,0)/margin*100,2)


def excursion_partition(trades):
    """Do not average premium returns with modeled basket-margin returns."""
    groups={};unknown=0
    for t in trades:
        basket=bool(t.get("basket"))
        basis="basket_model_margin_pct" if basket else "single_entry_premium_pct"
        if basket:
            adverse,favorable=basket_excursion_values(t)
            rret=t.get("gross")
            rret=100*rret/t["margin"] if adverse is not None and _finite_number(rret) else None
        else:
            adverse,favorable=t.get("mae"),t.get("mfe")
            rret=t.get("rret",t.get("ret"))
            if not _finite_number(t.get("entry")) or t["entry"]<=0:adverse=favorable=None
        if not all(_finite_number(x) and x>=0 for x in (adverse,favorable)):
            unknown+=1;continue
        groups.setdefault(basis,[]).append((float(adverse),float(favorable),float(t["net"]),
                                             float(rret) if _finite_number(rret) else None))
    return groups,unknown


def excursion_summary(trades):
    buckets,unknown=excursion_partition(trades)
    groups=[]
    for basis,values in sorted(buckets.items()):
        mae=np.array([r[0] for r in values]);mfe=np.array([r[1] for r in values]);pn=np.array([r[2] for r in values])
        w=pn>0;lost=pn<0
        gb=[max(mfe[i]-r[3],0) for i,r in enumerate(values) if w[i] and r[3] is not None]
        groups.append(dict(basis=basis,observed=len(values),nw=int(w.sum()),nl=int(lost.sum()),flat=int((pn==0).sum()),
            mae_w=[_pctl(mae[w],q) for q in (50,75,90,100)],mae_l=[_pctl(mae[lost],q) for q in (50,75,90,100)],
            mfe_w=[_pctl(mfe[w],q) for q in (25,50,75,90)],mfe_l=[_pctl(mfe[lost],q) for q in (25,50,75,90)],
            give_med=_pctl(gb,50) if gb else None,give_avg=float(np.mean(gb)) if gb else None,give_count=len(gb),
            l_touch={str(x):float(100*np.mean(mfe[lost]>=x)) if lost.any() else None for x in (5,10,20,30)},
            eratio=float(mfe.mean()/mae.mean()) if mae.mean()>0 else None,
            scatter=[[round(a,1),round(f,1),1 if p>0 else -1 if p<0 else 0] for a,f,p,_ in values[:1500]]))
    state="unavailable" if not groups else "mixed_bases" if len(groups)>1 else "partial" if unknown else "available"
    result=dict(state=state,total=len(trades),observed=len(trades)-unknown,unknown=unknown,groups=groups,
        nw=sum(t["net"]>0 for t in trades),nl=sum(t["net"]<0 for t in trades),flat=sum(t["net"]==0 for t in trades),
        coverage={"winning_trades":sum(t["net"]>0 for t in trades),"losing_trades":sum(t["net"]<0 for t in trades),
                  "excursions_are_trade_model_observations":True})
    # Old homogeneous, fully observed consumers retain their fields. Mixed or
    # incomplete samples never receive aggregate compatibility values.
    if state=="available":
        result.update({k:v for k,v in groups[0].items() if k not in ("scatter","observed")})
    return result


DOWN = ["সোম", "মঙ্গল", "বুধ", "বৃহ", "শুক্র", "শনি", "রবি"]


def backtest_pnl_evidence(trades, capital):
    """Closed-trade report; per-leg gross never allocates unobserved costs."""
    def numeric(v):
        return isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool) and np.isfinite(v)

    def money(v):
        return round(float(v), 2)

    closed = [t for t in trades if not t.get("open")]
    basket = [t for t in closed if t.get("basket")]
    single = [t for t in closed if not t.get("basket")]

    def sums(rows):
        return dict(count=len(rows), **{k: money(math.fsum(t[k] for t in rows))
                                        for k in ("gross", "costs", "net")})

    pn = np.array([t["net"] for t in closed], dtype=float)
    if not np.isfinite(pn).all():
        raise ValueError("Nonfinite trade P&L")
    groups = {}
    missing = unreconciled = 0
    for trade in basket:
        legs = trade.get("legs")
        if (not legs or any(not isinstance(l, dict) or l.get("act") not in ("BUY","SELL")
                            or l.get("opt") not in ("CE","PE") or not numeric(l.get("pnl")) for l in legs)):
            missing += 1
            continue
        if abs(math.fsum(l["pnl"] for l in legs) - trade["gross"]) > .005 * (len(legs) + 1) + 1e-8:
            unreconciled += 1
            continue
        for leg in legs:
            key = (leg["act"], leg["opt"], str(leg.get("role") or "unspecified"))
            groups.setdefault(key, []).append(leg["pnl"])

    leg_rows = [dict(action=act, option=opt, role=role, count=len(values),
                     gross=money(math.fsum(values)), net=None) for (act,opt,role),values in sorted(groups.items())]
    known = len(basket) - missing - unreconciled
    dd, _, _, _ = _trade_drawdown(pn)
    return dict(
        status="observed" if len(closed) else "no_closed_trades",
        basis="closed_trade_model_not_intraday_mark_to_market",
        equity=[money(x) for x in float(capital) + np.r_[0.0, np.cumsum(pn)]]
            if numeric(capital) and capital > 0 else None,
        max_drawdown=money(dd.min()) if len(dd) else None,
        open_excluded=len(trades) - len(closed), basket=sums(basket), single=sums(single),
        distribution={key: money(np.percentile(pn,q)) if len(pn) else None
                      for key,q in (("p10",10),("median",50),("p90",90))},
        leg_gross=dict(status=("not_applicable" if not basket else "observed" if known == len(basket) else "partial"),
                       observed_baskets=known, missing_baskets=missing, unreconciled_baskets=unreconciled,
                       cost_allocation="not_observed", groups=leg_rows),
        costs_basis="simulated_trade_costs_not_actual_broker_tariffs",
    )


def case_breakdown_stats(trades, capital):
    """Separate strategy cases by the recorded positional identity, not name.

    Names are mutable labels and can be identical across different cases.
    The shared engine records its zero-based case index on each trade, which
    also selects the retained chart settings. Older trades without that
    identity remain separately grouped as unverified labels.
    """
    exact, legacy = {}, {}
    for trade in trades:
        name = trade.get("case")
        name = name if isinstance(name, str) and name.strip() else "Unnamed case"
        index = trade.get("case_index")
        if type(index) is int and index >= 0:
            prior_name, rows = exact.setdefault(index, (name, []))
            if name != prior_name:
                raise ValueError("Inconsistent recorded case identity")
            rows.append(trade)
        else:
            legacy.setdefault(name, []).append(trade)
    return [
        dict(k=f"Case #{index + 1} · {name}", case_index=index, case_name=name,
             case_identity="exact_case_index", **calc_stats(rows, capital))
        for index, (name, rows) in sorted(exact.items())
    ] + [
        dict(k=f"Unverified case label · {name}", case_index=None, case_name=name,
             case_identity="unverified_legacy_label", **calc_stats(rows, capital))
        for name, rows in sorted(legacy.items())
    ]


def analyze(trades, cap, base):
    """ট্রেড তালিকা থেকে বিস্তারিত বিশ্লেষণ: টাইমিং, DD, RR, MAE/MFE, SL/TP what-if"""
    out = {"pnl_evidence": backtest_pnl_evidence(trades, cap)}
    if not trades:
        return out

    def grp(keyf, order=None):
        g = {}
        for t in trades:
            g.setdefault(keyf(t), []).append(t)
        ks = order if order else sorted(g)
        return [dict(k=k, **calc_stats(g[k], cap)) for k in ks if k in g]

    def mins(t):
        return int(t["in"][:2]) * 60 + int(t["in"][3:5])

    def slotk(t):
        m = mins(t)
        b = (m - OPEN_MIN) // 30 * 30 + OPEN_MIN
        return "%s-%s" % (hm_str(b), hm_str(b + 30))

    def bucket(v, edges, labels):
        for e, l in zip(edges, labels):
            if v <= e:
                return l
        return labels[-1]

    out["by_slot"] = grp(slotk)
    out["by_dow"] = grp(lambda t: t["dow"], DOWN)
    out["by_reason"] = grp(lambda t: t["reason"])
    out["by_case"] = case_breakdown_stats(trades, cap)
    out["by_type"] = grp(lambda t: "BASKET" if t.get("basket") else t["side"].split()[1] if len(t["side"].split()) > 1 else t["side"])
    dl = ["০ দিন (এক্সপায়ারি দিন)", "১ দিন", "২ দিন", "৩-৫ দিন", "৬-১০ দিন", "১১-২০ দিন", "২১+ দিন"]
    out["by_dte"] = grp(lambda t: bucket(t["dte"], [0, 1, 2, 5, 10, 20], dl), dl)
    hl = ["≤৯ মিনিট", "১০-১৯ মিনিট", "২০-৩৯ মিনিট", "৪০-৫৯ মিনিট", "১-২ ঘণ্টা", "২ ঘণ্টার বেশি"]
    out["by_hold"] = grp(lambda t: bucket(t["hold"], [9, 19, 39, 59, 120], hl), hl)
    pl = ["<১০০", "১০০-২৫০", "২৫০-৪০০", "৪০০-৭০০", "৭০০-১০০০", "১০০০+"]
    out["by_prem"] = grp(lambda t: bucket(t["entry"], [100, 250, 400, 700, 1000], pl), pl)

    # Trade-list drawdown: the initial zero P&L peak is not a trade.
    pn = np.array([t["net"] for t in trades], float)
    dd, peak, trough, recovery = _trade_drawdown(pn)
    def date_at(i):
        return trades[i - 1]["date"] if i is not None and i > 0 else None
    out["dd"] = [round(float(x), 1) for x in dd]
    worst = float(dd.min())
    out["dd_info"] = {"max": worst, "pct": float(100 * worst / cap) if cap else 0.0,
                      "peak_date": date_at(peak), "trough_date": date_at(trough),
                      "rec_date": date_at(recovery),
                      "trades_in_dd": trough - peak if trough is not None else 0,
                      "recovered": recovery is not None,
                      "peak_at_initial_capital": peak == 0,
                      "basis": "trade_list_cumulative_pnl",
                      "state": "no_drawdown" if trough is None else "recovered" if recovery is not None else "unrecovered"}
    # দিন অনুযায়ী
    dm = {}
    for t in trades:
        dm[t["date"]] = dm.get(t["date"], 0.0) + t["net"]
    dv = [dm[d] for d in sorted(dm)]
    cl = mx = 0
    for x in dv:
        cl = cl + 1 if x < 0 else 0
        mx = max(mx, cl)
    out["days"] = {"n": len(dv), "win": float(100 * np.mean([x > 0 for x in dv])), "best": float(max(dv)),
                   "worst": float(min(dv)), "avg": float(np.mean(dv)), "mcl": int(mx),
                   "tpd": float(len(trades) / len(dv))}
    out["exc"]=excursion_summary(trades)
    return out


# ============================================================
# প্রাতিষ্ঠানিক ঝুঁকি ও ওভারফিটিং-বিরোধী গণিত (শুধু math/numpy — scipy ছাড়া)
# ============================================================
def _std_ncdf(x):
    return 0.5 * math.erfc(-float(x) / math.sqrt(2.0))


_ACK_A = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
_ACK_B = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01)
_ACK_C = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
_ACK_D = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00)


def _ppf1(p):
    p = min(max(float(p), 1e-12), 1.0 - 1e-12)
    a, b, c, d = _ACK_A, _ACK_B, _ACK_C, _ACK_D
    if p < 0.02425:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    elif p > 1.0 - 0.02425:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    else:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    e = _std_ncdf(x) - p                      # একটি Halley ধাপ — নির্ভুলতা ~1e-9 থেকে ~1e-15
    u = e * math.sqrt(2.0 * math.pi) * math.exp(x * x / 2.0)
    return x - u / (1.0 + x * u / 2.0)


def norm_ppf(p):
    """স্ট্যান্ডার্ড নরমালের ইনভার্স CDF (Acklam + Halley); স্কেলার ও অ্যারে — p কে [1e-12, 1-1e-12]-এ ক্ল্যাম্প"""
    if np.ndim(p) == 0:
        return _ppf1(p)
    return np.vectorize(_ppf1, otypes=[float])(np.asarray(p, float))


def _skew(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 3:
        return 0.0
    s = x.std()
    return float(((x - x.mean()) ** 3).mean() / s ** 3) if s > 1e-12 else 0.0


def _kurt_raw(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 4:
        return 3.0
    s = x.std()
    return float(((x - x.mean()) ** 4).mean() / s ** 4) if s > 1e-12 else 3.0


def _cvar_pos(x, q=0.05):
    """সবচেয়ে খারাপ q অংশের গড় — ধনাত্মক ক্ষতির পরিমাণ (লাভ হলে 0)"""
    x = np.sort(np.asarray(x, float)[np.isfinite(np.asarray(x, float))])
    if len(x) == 0:
        return 0.0
    k = max(1, int(math.ceil(q * len(x))))
    return float(max(0.0, -x[:k].mean()))


def tail_risk_stats(daily_pnl, capital, rf=0.07):
    x = np.asarray(daily_pnl, float)
    x = x[np.isfinite(x)]
    z = dict(n=int(len(x)), sharpe_rf=0.0, skew=0.0, kurt=0.0, kurt_raw=3.0, var95=0.0, cvar95=0.0, ulcer_index=0.0, omega_ratio=0.0)
    z["state"] = "insufficient_sample" if len(x) < 5 else "invalid_capital"
    if len(x) < 5 or not math.isfinite(float(capital or 0)) or float(capital or 0) <= 0:
        return z
    r = x / float(capital)
    sd = r.std(ddof=1)
    sh = (r.mean() - rf / 252.0) / sd * math.sqrt(252.0) if sd > 1e-12 else 0.0
    eq = float(capital) + np.cumsum(x)
    pk = np.maximum.accumulate(np.r_[float(capital), eq])[1:]
    ddp = 100.0 * (eq - pk) / np.maximum(pk, 1e-9)
    gain, loss = x[x > 0].sum(), abs(x[x < 0].sum())
    return dict(n=int(len(x)), sharpe_rf=float(sh), skew=_skew(x), kurt=_kurt_raw(x) - 3.0, kurt_raw=_kurt_raw(x),
                var95=float(max(0.0, -np.percentile(x, 5))), cvar95=_cvar_pos(x, 0.05), ulcer_index=float(np.sqrt((ddp ** 2).mean())),
                omega_ratio=float(gain / loss) if loss > 1e-12 else (99.0 if gain > 0 else 0.0),
                state="observed", omega_ratio_state="finite" if loss > 1e-12 else "unbounded" if gain > 0 else "undefined")


def deflated_sharpe_ratio(daily_pnl, n_trials, sr_var=None, capital=None):
    """Bailey & López de Prado (2014): n_trials বার চেষ্টার পর সেরা শার্পটি ভাগ্যের চেয়ে বেশি কি না।
    sr/sr0 বার্ষিক (√252); dsr = সম্ভাব্যতা (0..1)"""
    x = np.asarray(daily_pnl, float)
    x = x[np.isfinite(x)]
    n_trials = max(int(n_trials or 1), 1)
    out = {"sr": 0.0, "sr0": 0.0, "dsr": 0.0, "p_value": 1.0, "pass": False, "n_trials": n_trials, "n_days": int(len(x))}
    out["state"] = "insufficient_sample" if len(x) < 10 else "zero_variance"
    if len(x) < 10 or x.std(ddof=1) < 1e-12:
        return out
    if sr_var is not None and (not math.isfinite(float(sr_var)) or float(sr_var) < 0):
        raise ValueError("Invalid Sharpe estimator variance")
    T = len(x)
    sr = float(x.mean() / x.std(ddof=1))                      # দৈনিক শার্প (স্কেল-মুক্ত)
    g3, g4 = _skew(x), _kurt_raw(x)
    den = 1.0 - g3 * sr + (g4 - 1.0) / 4.0 * sr * sr
    den = max(den, 1e-9)
    var = sr_var if sr_var is not None else den / (T - 1.0)    # শার্প-এস্টিমেটরের ভ্যারিয়েন্স
    if n_trials > 1:
        emc = 0.5772156649015329
        sr0 = math.sqrt(max(var, 0.0)) * ((1.0 - emc) * norm_ppf(1.0 - 1.0 / n_trials) + emc * norm_ppf(1.0 - 1.0 / (n_trials * math.e)))
    else:
        sr0 = 0.0
    dsr = _std_ncdf((sr - sr0) * math.sqrt(T - 1.0) / math.sqrt(den))
    out.update(state="observed", sr=float(sr * math.sqrt(252.0)), sr0=float(sr0 * math.sqrt(252.0)), dsr=float(dsr), p_value=float(1.0 - dsr), **{"pass": bool(dsr >= 0.90)})
    return out


def quarter_kelly(win_rate_pct, avg_win, avg_loss, cap_frac=0.05):
    """0.25 × (p·b − (1−p)) / b ; [0, cap_frac]-এ ক্ল্যাম্প"""
    try:
        p = min(max(float(win_rate_pct) / 100.0, 0.0), 1.0)
        b = float(avg_win) / abs(float(avg_loss)) if avg_loss and float(avg_loss) != 0 else 0.0
        if b <= 0 or not math.isfinite(b) or not math.isfinite(p) or not math.isfinite(float(cap_frac)) or cap_frac < 0:
            return 0.0
        k = 0.25 * (p * b - (1.0 - p)) / b
        return float(min(max(k, 0.0), cap_frac))
    except Exception:
        return 0.0

