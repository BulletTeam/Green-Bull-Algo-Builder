# =====================================================================
#  GB-QAI v4 · ইকুইটি কোয়ান্ট লেয়ার
#  রেসিডুয়াল মোমেন্টাম (বনাম ^NSEI), ট্রেন্ড-স্মুথনেস, OU অর্ধায়ু, VCP স্কুইজ,
#  Amihud, ডাউনসাইড সেমি-ডেভ, ৩-স্টেট রেজিম, সেক্টর-নিরপেক্ষ ফান্ডামেন্টাল স্কোর।
#  ডেমো ডেটা হলে সব রায়/স্কোর কঠোরভাবে বন্ধ (demo_blocked)। স্কোর = নিয়ম-ভিত্তিক র‍্যাংকিং, পূর্বাভাস নয়।
# =====================================================================

AI_BENCH = "^NSEI"
AI_DEMO_MSG = "বাজার-ডেটা DEMO মোডে আছে। ডেমো দামের ওপর কোনো ক্রয়/বিক্রয়/হোল্ড রায় দেওয়া হয় না। Data পেজে লাইভ উৎস সক্রিয় করুন।"
_AI_UNI_CACHE = {}
_AI_UNI_LOCK = threading.Lock()


def _ai_ema(x, n):
    x = np.asarray(x, float)
    out = np.empty(len(x))
    if not len(x):
        return out
    a = 2.0 / (n + 1.0)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def _ai_align(rows_s, rows_b):
    """তারিখ-মিলিয়ে (স্টক, বেঞ্চমার্ক) ক্লোজ অ্যারে"""
    kb = {int(r[0]) // 86400: float(r[4]) for r in rows_b}
    cs, cb = [], []
    for r in rows_s:
        k = int(r[0]) // 86400
        if k in kb and r[4] and kb[k]:
            cs.append(float(r[4]))
            cb.append(kb[k])
    return np.array(cs), np.array(cb)


def _ai_ols(y, x):
    """সরল OLS: y = a + b x → (a, b, residuals)"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    vx = float(np.var(x))
    if len(x) < 5 or vx <= 1e-18:
        return 0.0, 0.0, y - y.mean()
    b = float(np.cov(x, y, bias=True)[0, 1] / vx)
    a = float(y.mean() - b * x.mean())
    return a, b, y - (a + b * x)


def residual_momentum(stock_c, bench_c, windows=(126, 252), skip=5):
    """Blitz-শৈলী রেসিডুয়াল মোমেন্টাম: window দিনের ডেইলি রিটার্ন বেঞ্চমার্কে রিগ্রেস করে অবশিষ্টের
    Σ/(σ√n) (t-স্ট্যাট ধরনের); β শুধু বাদ যায়, আলফা থাকে। শেষ `skip` দিন বাদ (শর্ট-টার্ম রিভার্সাল এড়াতে)। অপর্যাপ্ত ডেটায় সেই window = None"""
    s = np.asarray(stock_c, float)
    b = np.asarray(bench_c, float)
    n = min(len(s), len(b))
    out = {"by_window": {}, "beta": {}, "combined": None}
    vals = []
    for w in windows:
        w = int(w)
        if n < w + skip + 2:
            out["by_window"][str(w)] = None
            continue
        s_, b_ = s[:n - skip], b[:n - skip]
        rs = np.diff(np.log(s_[-(w + 1):]))
        rb = np.diff(np.log(b_[-(w + 1):]))
        a, beta, _r = _ai_ols(rs, rb)
        res = rs - beta * rb            # বাজার-অংশ বাদ; আলফা (নিজস্ব প্রবণতা) অবশিষ্টেই থাকে
        sd = float(np.std(res, ddof=1)) if len(res) > 2 else 0.0
        mom = float(res.sum() / (sd * math.sqrt(len(res)))) if sd > 1e-12 else 0.0
        out["by_window"][str(w)] = _f(mom, 4)
        out["beta"][str(w)] = _f(beta, 3)
        vals.append(mom)
    out["combined"] = _f(float(np.mean(vals)), 4) if vals else None
    return out


def trend_smoothness(c, window=90):
    """Clenow-শৈলী: ln(দাম)-এর রৈখিক রিগ্রেশনের বার্ষিক ঢাল × R²। R² যত বেশি, ট্রেন্ড তত মসৃণ"""
    c = np.asarray(c, float)
    c = c[np.isfinite(c) & (c > 0)]
    window = int(window)
    if len(c) < window:
        return {"score": None, "r2": None, "slope_ann_pct": None}
    y = np.log(c[-window:])
    x = np.arange(window, dtype=float)
    a, b, res = _ai_ols(y, x)
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - float((res ** 2).sum()) / ss_tot if ss_tot > 1e-18 else 0.0
    ann = (math.exp(b * 252.0) - 1.0) * 100.0 if b * 252.0 < 20 else float("inf")
    return {"score": _f(ann * r2, 3), "r2": _f(r2, 4), "slope_ann_pct": _f(ann, 2)}


def ou_half_life(c, ema_len=50, window=60):
    """x = ln(দাম) − ln(EMA50); Δx = a + b·x(−1)। −1<b<0 হলে অর্ধায়ু = −ln2/ln(1+b) (ট্রেডিং-দিন)।
    মিন-রিভার্সন না থাকলে half_life = None"""
    c = np.asarray(c, float)
    c = c[np.isfinite(c) & (c > 0)]
    window = int(window)
    if len(c) < max(ema_len + window, 90):
        return {"half_life": None, "b": None, "dev_z": None, "reverting": False, "reason": "পর্যাপ্ত বার নেই"}
    lc = np.log(c)
    x = lc - _ai_ema(lc, int(ema_len))
    xs = x[-(window + 1):]
    a, b, res = _ai_ols(np.diff(xs), xs[:-1])
    hl = None
    if -1.0 < b < 0.0:
        hl = -math.log(2.0) / math.log(1.0 + b)
    sd = float(np.std(xs, ddof=1))
    return {"half_life": _f(hl, 2), "b": _f(b, 4), "dev": _f(x[-1], 4), "dev_z": _f(x[-1] / sd, 3) if sd > 1e-12 else 0.0,
            "reverting": hl is not None, "reason": "" if hl is not None else "মিন-রিভার্সন প্রমাণিত নয় (b ≥ 0)"}


def vcp_squeeze(h, l, c, v=None):
    """ভোলাটিলিটি-সংকোচন: ATR(10)/ATR(50) (<0.75 = স্কুইজ) এবং ৩টি ১০-দিনের রেঞ্জ ক্রমহ্রাসমান কি না"""
    h, l, c = (np.asarray(a, float) for a in (h, l, c))
    if len(c) < 60:
        return {"vcp": None, "contracting": False, "squeeze": False}
    tr = tr_calc(h, l, c)
    a10 = float(tr[-10:].mean())
    a50 = float(tr[-50:].mean())
    ratio = a10 / a50 if a50 > 0 else None
    rg = [float(h[-30 + 10 * i:len(h) - 20 + 10 * i].max() - l[-30 + 10 * i:len(l) - 20 + 10 * i].min()) for i in range(3)]
    contracting = rg[0] > rg[1] > rg[2]
    dry = None
    if v is not None and len(v) >= 50:
        v = np.asarray(v, float)
        dry = _f(float(v[-5:].mean() / v[-50:].mean()), 3) if v[-50:].mean() > 0 else None
    return {"vcp": _f(ratio, 3), "contracting": bool(contracting), "squeeze": bool(ratio is not None and ratio < 0.75), "range_10d": [_f(x, 2) for x in rg], "vol_dryup": dry}


def amihud_illiquidity(c, v, window=60):
    """Amihud = mean(|r| / (দাম × ভলিউম)) × 10⁹ (যত বেশি, তত অতরল) এবং গড় দৈনিক টার্নওভার (₹)"""
    c = np.asarray(c, float)
    v = np.asarray(v, float)
    n = min(len(c), len(v))
    if n < window + 2:
        return {"amihud": None, "avg_turnover": None}
    c, v = c[-(window + 1):], v[-(window + 1):]
    r = np.abs(np.diff(c) / c[:-1])
    tv = c[1:] * v[1:]
    ok = tv > 0
    if ok.sum() < window // 2:
        return {"amihud": None, "avg_turnover": None}
    return {"amihud": _f(float(np.mean(r[ok] / tv[ok])) * 1e9, 4), "avg_turnover": _f(float(tv[ok].mean()), 0)}


def downside_semidev(c, window=120, mar=0.0):
    """বার্ষিক ডাউনসাইড সেমি-ডেভিয়েশন (%) — শুধু MAR-এর নিচের রিটার্ন"""
    c = np.asarray(c, float)
    c = c[np.isfinite(c) & (c > 0)]
    if len(c) < window // 2 + 2:
        return None
    r = np.diff(c[-(window + 1):]) / c[-(window + 1):-1]
    d = np.minimum(r - mar, 0.0)
    return _f(float(np.sqrt(np.mean(d ** 2)) * math.sqrt(252.0) * 100.0), 3)


def equity_regime_3state(bench_c):
    """BULL_CALM / CONSOLIDATION / BEAR_VOLATILE — বেঞ্চমার্কের ২০০-দিনের গড়, ৫০-দিনের ঢাল, ২০-দিনের রিয়ালাইজড ভোল ও ড্রডাউন থেকে"""
    c = np.asarray(bench_c, float)
    c = c[np.isfinite(c) & (c > 0)]
    if len(c) < 120:
        return {"regime": "CONSOLIDATION", "reason": "বেঞ্চমার্কে ১২০টির কম বার; ডিফল্ট স্টেট", "limited": True}
    r = np.diff(np.log(c))
    vol20 = float(r[-20:].std(ddof=1) * math.sqrt(252))
    rv = np.array([r[i - 20:i].std(ddof=1) for i in range(20, len(r) + 1)])
    vmed = float(np.median(rv)) if len(rv) else vol20
    v70 = float(np.percentile(rv, 70)) if len(rv) else vol20
    ma = float(c[-200:].mean()) if len(c) >= 200 else float(c[-120:].mean())
    sl50 = float(c[-50:].mean() / c[-60:-10].mean() - 1.0)
    dd = float(c[-1] / c[-252:].max() - 1.0) if len(c) >= 60 else 0.0
    above = c[-1] > ma
    if (not above and (vol20 > vmed * 1.15 or dd < -0.10)) or dd < -0.15:
        reg = "BEAR_VOLATILE"
    elif above and sl50 > 0 and vol20 <= v70:
        reg = "BULL_CALM"
    else:
        reg = "CONSOLIDATION"
    return {"regime": reg, "above_200dma": bool(above), "slope_50d_pct": _f(sl50 * 100, 2), "vol20_pct": _f(vol20 * 100, 2),
            "vol_median_pct": _f(vmed * 100, 2), "drawdown_52w_pct": _f(dd * 100, 2), "limited": len(c) < 200}


def _ai_zwin(vals):
    """১–৯৯% উইনসরাইজড Z-স্কোর; None → None"""
    idx = [i for i, v in enumerate(vals) if v is not None and math.isfinite(v)]
    out = [None] * len(vals)
    if len(idx) < 3:
        for i in idx:
            out[i] = 0.0
        return out
    a = np.array([vals[i] for i in idx], float)
    lo, hi = np.percentile(a, 1), np.percentile(a, 99)
    a = np.clip(a, lo, hi)
    sd = float(a.std(ddof=1))
    z = (a - a.mean()) / sd if sd > 1e-12 else np.zeros(len(a))
    for k, i in enumerate(idx):
        out[i] = float(z[k])
    return out


def _ai_sector_z(vals, sectors):
    """সেক্টর-নিরপেক্ষ Z: সেক্টরে ≥৩ স্টক থাকলে সেক্টরের ভেতরে, নইলে গ্লোবাল"""
    g = _ai_zwin(vals)
    out = list(g)
    by = {}
    for i, s in enumerate(sectors):
        if vals[i] is not None and math.isfinite(vals[i]):
            by.setdefault(s, []).append(i)
    for s, ii in by.items():
        if len(ii) >= 3:
            z = _ai_zwin([vals[i] for i in ii])
            for k, i in enumerate(ii):
                out[i] = z[k]
    return out


def _ai_phi100(z):
    return None if z is None else round(100.0 * _std_ncdf(float(z)), 1)


def _ai_get(sym, override=None):
    if override is not None and sym in override:
        rows, demo, err = override[sym]
        return rows, bool(demo), err
    return md_daily(sym)


def _ai_info(sym, override=None):
    if override is not None and ("info", sym) in override:
        return override[("info", sym)]
    v, demo, err = md_get("info", sym, "quote_info", sym)
    return v if not demo else None


def _score_universe_core(syms=None, include_fundamentals=True, delivery_map=None, data_override=None):
    """পুরো ইউনিভার্সের ফ্যাক্টর-স্কোর। ডেমো হলে {"demo_blocked": True, "rows": []}।
    longterm = 0.30·রেসিডুয়াল-মোমেন্টাম + 0.20·স্মুথনেস + 0.35·ফান্ডামেন্টাল + 0.15·নিরাপত্তা (ডাউনসাইড+তারল্য)
    swing = 0.35·রেসিডুয়াল(১২৬) + 0.30·স্মুথনেস + 0.20·নিরাপত্তা + 0.15·সেটআপ (OU/VCP) [delivery_map থাকলে +0.10]"""
    syms = list(syms) if syms else [s for s, _ in UNIVERSE]
    key = (tuple(syms), bool(include_fundamentals), bool(delivery_map), data_override is not None)
    now = time.time()
    if data_override is None:
        with _AI_UNI_LOCK:
            hit = _AI_UNI_CACHE.get(key)
            if hit and now - hit[0] < 600:
                return hit[1]
    res = {"ok": True, "demo_blocked": False, "rows": [], "skipped": [], "regime": None, "as_of": None, "note": "নিয়ম-ভিত্তিক র‍্যাংকিং; ভবিষ্যৎ রিটার্নের পূর্বাভাস নয়"}
    if data_override is not None:
        bench = _ai_get(AI_BENCH, data_override)
        data = {s: _ai_get(s, data_override) for s in syms}
    else:
        got = md_daily_many(syms + [AI_BENCH])
        bench, data = got[AI_BENCH], {s: got[s] for s in syms}
    if bench[1] or any(d[1] for d in data.values()):
        res.update({"demo_blocked": True, "message": AI_DEMO_MSG})
        return res
    brows = bench[0]
    if not brows or len(brows) < 130:
        res.update({"ok": False, "error": "বেঞ্চমার্ক (%s) ডেটা অপর্যাপ্ত" % AI_BENCH})
        return res
    res["regime"] = equity_regime_3state([r[4] for r in brows])
    res["as_of"] = _ai_dt.date.fromtimestamp(float(brows[-1][0])).isoformat()
    feats = []
    for s in syms:
        rows, demo, err = data[s]
        if not rows or len(rows) < 140:
            res["skipped"].append({"sym": s, "reason": "বার কম (%d)" % (len(rows) if rows else 0)})
            continue
        a = analyze_rows(rows)
        cs, cb = _ai_align(rows, brows)
        rm = residual_momentum(cs, cb, (126, 252), 5)
        ts = trend_smoothness(a["c"], 90)
        ou = ou_half_life(a["c"], 50, 60)
        vc = vcp_squeeze(a["h"], a["l"], a["c"], a["v"])
        am = amihud_illiquidity(a["c"], a["v"], 60)
        dsd = downside_semidev(a["c"], 120)
        feats.append({"sym": s, "sector": SECTOR_OF.get(s, "অন্যান্য"), "rm": rm, "ts": ts, "ou": ou, "vc": vc, "am": am, "dsd": dsd,
                      "ltp": float(a["c"][-1]), "info": _ai_info(s, data_override) if include_fundamentals else None})
    if len(feats) < 3:
        res.update({"ok": False, "error": "র‍্যাংকিংয়ের জন্য অন্তত ৩টি স্টকের বৈধ ডেটা দরকার"})
        return res
    secs = [f["sector"] for f in feats]
    z_rm = _ai_zwin([f["rm"]["combined"] for f in feats])
    z_rm126 = _ai_zwin([f["rm"]["by_window"].get("126") for f in feats])
    z_ts = _ai_zwin([f["ts"]["score"] for f in feats])
    z_ds = _ai_zwin([-f["dsd"] if f["dsd"] is not None else None for f in feats])
    z_lq = _ai_zwin([(-f["am"]["amihud"]) if f["am"]["amihud"] is not None else None for f in feats])

    def fz(key, sign=1.0, skip_fin=False):
        vals = []
        for f in feats:
            v = (f["info"] or {}).get(key) if f["info"] else None
            if v is not None and skip_fin and f["sector"] in ("Banking", "Financials"):
                v = None
            vals.append(sign * float(v) if v is not None and math.isfinite(float(v)) else None)
        return _ai_sector_z(vals, secs)
    if include_fundamentals:
        comps = [fz("roe"), fz("rev_g"), fz("margin"), fz("de", -1.0, True), fz("pe", -0.5)]
    else:
        comps = []
    z_dl = _ai_zwin([(delivery_map or {}).get(f["sym"]) for f in feats]) if delivery_map else None
    rows_out = []
    for i, f in enumerate(feats):
        fvals = [c[i] for c in comps if c and c[i] is not None]
        zf = float(np.mean(fvals)) if fvals else None
        safety_p = [v for v in (z_ds[i], z_lq[i]) if v is not None]
        zs = float(np.mean(safety_p)) if safety_p else None
        hl = f["ou"]["half_life"]
        setup = 0.0
        if hl is not None and 3 <= hl <= 18:
            setup += 1.0
        if f["vc"]["squeeze"]:
            setup += 0.7
        if f["vc"]["contracting"]:
            setup += 0.3
        lt_parts = [(0.30, z_rm[i]), (0.20, z_ts[i]), (0.35, zf), (0.15, zs)]
        sw_parts = [(0.35, z_rm126[i] if z_rm126[i] is not None else z_rm[i]), (0.30, z_ts[i]), (0.20, zs), (0.15, setup - 0.5)]
        if z_dl is not None and z_dl[i] is not None:
            sw_parts.append((0.10, z_dl[i]))

        def comb(parts):
            ps = [(w, v) for w, v in parts if v is not None]
            tw = sum(w for w, _ in ps)
            return sum(w * v for w, v in ps) / tw if tw > 0 else None
        lt, sw = comb(lt_parts), comb(sw_parts)
        rows_out.append({
            "sym": f["sym"], "sector": f["sector"], "ltp": _f(f["ltp"], 2),
            "longterm_score": _ai_phi100(lt), "swing_score": _ai_phi100(sw), "longterm_z": _f(lt, 3), "swing_z": _f(sw, 3),
            "res_mom": f["rm"]["combined"], "res_mom_126": f["rm"]["by_window"].get("126"), "res_mom_252": f["rm"]["by_window"].get("252"),
            "beta": f["rm"]["beta"].get("126"), "smoothness": f["ts"]["score"], "r2": f["ts"]["r2"],
            "ou_half_life": hl, "vcp": f["vc"]["vcp"], "vcp_contracting": f["vc"]["contracting"],
            "downside_dev_pct": f["dsd"], "amihud": f["am"]["amihud"], "avg_turnover": f["am"]["avg_turnover"],
            "fund_z": _f(zf, 3), "fund_available": zf is not None,
            "regime": res["regime"]["regime"]})
    rows_out.sort(key=lambda r: -(r["longterm_score"] if r["longterm_score"] is not None else -1))
    res["rows"] = rows_out
    if data_override is None:
        with _AI_UNI_LOCK:
            _AI_UNI_CACHE[key] = (now, res)
            if len(_AI_UNI_CACHE) > 8:
                _AI_UNI_CACHE.pop(next(iter(_AI_UNI_CACHE)))
    return res


_AI_VRANK = {"BUY_NOW": 5, "BUY_ON_BREAKOUT": 4, "BUY_ON_PULLBACK": 4, "WAIT_BETTER_PRICE": 2, "AVOID": 1}


def _analyze_equity_core(sym, horizon="both", capital=500000, risk_pct=1.0, holding=None, data_override=None, include_fundamentals=True):
    """একটি স্টকের পূর্ণ কোয়ান্ট-বিশ্লেষণ + এক্সিকিউশন প্ল্যান। demo হলে কোনো রায় নেই"""
    sym = str(sym or "").upper().strip()
    out = {"ok": True, "symbol": sym, "demo_blocked": False, "verdict": None}
    if not sym:
        return {"ok": False, "symbol": sym, "error": "সিম্বল দেওয়া হয়নি", "demo_blocked": False, "verdict": None}
    rows, demo, err = _ai_get(sym, data_override)
    bench = _ai_get(AI_BENCH, data_override)
    if demo or bench[1]:
        out.update({"demo_blocked": True, "message": AI_DEMO_MSG, "data_error": err or bench[2], "verdict": None})
        return out
    if not rows or len(rows) < 60:
        return {"ok": False, "symbol": sym, "error": "বিশ্লেষণের জন্য অন্তত ৬০টি দৈনিক বার দরকার (পাওয়া গেছে %d)" % (len(rows) if rows else 0), "demo_blocked": False, "verdict": None}
    a = analyze_rows(rows)
    smc = smc_zones(a)
    st = stock_stats(a)
    brows = bench[0]
    cs, cb = _ai_align(rows, brows)
    reg = equity_regime_3state(cb if len(cb) else [r[4] for r in brows])
    rm = residual_momentum(cs, cb, (126, 252), 5)
    ts = trend_smoothness(a["c"], 90)
    ou = ou_half_life(a["c"], 50, 60)
    vc = vcp_squeeze(a["h"], a["l"], a["c"], a["v"])
    am = amihud_illiquidity(a["c"], a["v"], 60)
    dsd = downside_semidev(a["c"], 120)
    uni_syms = [s for s, _ in UNIVERSE]
    if sym not in uni_syms:
        uni_syms.append(sym)
    uni = score_universe_quant(uni_syms, include_fundamentals, data_override=data_override)
    srow = None
    if uni.get("ok") and not uni.get("demo_blocked"):
        srow = next((r for r in uni["rows"] if r["sym"] == sym), None)
    info = _ai_info(sym, data_override) if include_fundamentals else None
    qs = {"ou_half_life": ou["half_life"], "vcp": vc["vcp"], "regime": reg["regime"]}
    plans = {}
    hz = str(horizon).lower()
    want = ["swing", "longterm"] if hz.startswith("b") else ["longterm" if hz.startswith("l") else "swing"]
    for hzn in want:
        plans[hzn] = build_equity_plan(sym, a, smc, st, qs, hzn, capital, risk_pct, holding)
    best = None
    for hzn, p in plans.items():
        if p.get("ok") and (best is None or _AI_VRANK.get(p["verdict"], 0) > _AI_VRANK.get(plans[best]["verdict"], 0)):
            best = hzn
    top = plans[best]["verdict"] if best else None
    if holding and best:
        top = plans[best]["verdict"]
    parts = ["%s · রেজিম %s" % (sym, reg["regime"])]
    if srow:
        parts.append("স্কোর: দীর্ঘমেয়াদি %s, সুইং %s (র‍্যাংক-ভিত্তিক, পূর্বাভাস নয়)" % (srow["longterm_score"], srow["swing_score"]))
    for hzn, p in plans.items():
        if p.get("ok"):
            lab = "সুইং" if hzn == "swing" else "দীর্ঘমেয়াদি"
            parts.append("%s: %s, এন্ট্রি ₹%s, SL ₹%s, T1 ₹%s" % (lab, p["verdict"], p["entry"], p["sl"], p["t1"]))
    out.update({
        "verdict": top, "best_horizon": best, "ltp": _f(st["ltp"], 2), "regime": reg, "scorecard": srow, "ou": ou, "vcp": vc,
        "residual_momentum": rm, "trend": ts, "liquidity": am, "downside_dev_pct": dsd, "smc": smc, "stats": {k: _f(v, 3) for k, v in st.items()},
        "fundamentals": info, "plans": plans, "summary": "। ".join(parts) + "।", "bars": len(rows),
        "provenance": {"source":"provided_data" if data_override is not None else "yahoo_local", "asof":(_ai_dt.date(1970,1,1)+_ai_dt.timedelta(days=int(rows[-1][0])//86400)).isoformat(),
                       "benchmark_asof":(_ai_dt.date(1970,1,1)+_ai_dt.timedelta(days=int(brows[-1][0])//86400)).isoformat() if brows else None,
                       "daily_bars":len(rows),"fundamentals_available":bool(info),"ranked_symbols":len(uni.get("rows",[])),"requested_symbols":uni.get("requested_symbols")},
        "universe_rank": {"n": len(uni.get("rows", [])), "longterm_rank": (1 + [r["sym"] for r in uni.get("rows", [])].index(sym)) if srow else None},
    })
    return out
