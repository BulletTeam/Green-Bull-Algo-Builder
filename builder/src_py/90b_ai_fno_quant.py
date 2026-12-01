# =====================================================================
#  GB-QAI v4 · F&O কোয়ান্ট লেয়ার
#  Yang-Zhang ভোলাটিলিটি, ভ্যারিয়েন্স-রেশিও, Kaufman ER, ফিউচার্স ফ্লো,
#  ভোল-সারফেস স্ন্যাপশট, VRP z-স্কোর, OI কোয়াড্রান্ট (Tier-2), রেজিম শ্রেণিবিন্যাস
#  সব হিসাব শুধু D (OHLC + অপশন বার) থেকে; কোনো ভবিষ্যৎ বার ব্যবহৃত হয় না।
# =====================================================================

_AI_SQ252 = math.sqrt(252.0)


def _f(x, nd=4):
    """NaN/inf নিরাপদ গোল-করা float; অসম্ভব হলে None"""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return round(x, nd)


def yang_zhang_vol(o, h, l, c, window=20):
    """Yang-Zhang দৈনিক ভোলাটিলিটি (বার্ষিক, দশমিকে)। ইনপুট দৈনিক O/H/L/C; আউটপুট একই দৈর্ঘ্যের অ্যারে
    (প্রথম `window` টি nan)। i-তম মান শুধু i পর্যন্ত বার ব্যবহার করে।"""
    o, h, l, c = (np.asarray(a, float) for a in (o, h, l, c))
    n = len(c)
    out = np.full(n, np.nan)
    window = int(window)
    if n < window + 1 or window < 2:
        return out
    with np.errstate(all="ignore"):
        ok = (o > 0) & (h > 0) & (l > 0) & (c > 0)
        lo_ = np.log(np.where(ok, o, np.nan))
        lh_ = np.log(np.where(ok, h, np.nan))
        ll_ = np.log(np.where(ok, l, np.nan))
        lc_ = np.log(np.where(ok, c, np.nan))
        ov = np.full(n, np.nan)
        ov[1:] = lo_[1:] - lc_[:-1]                       # ওভারনাইট
        oc = lc_ - lo_                                    # ওপেন→ক্লোজ
        rs = (lh_ - lc_) * (lh_ - lo_) + (ll_ - lc_) * (ll_ - lo_)   # Rogers-Satchell
        k = 0.34 / (1.34 + (window + 1.0) / (window - 1.0))
        for i in range(window, n):
            a, b, r = ov[i - window + 1:i + 1], oc[i - window + 1:i + 1], rs[i - window + 1:i + 1]
            if np.isnan(a).any() or np.isnan(b).any() or np.isnan(r).any():
                continue
            s_o = np.var(a, ddof=1)
            s_c = np.var(b, ddof=1)
            s_rs = float(np.mean(r))
            v = s_o + k * s_c + (1.0 - k) * s_rs
            if v >= 0:
                out[i] = math.sqrt(v) * _AI_SQ252
    return out


def variance_ratio(close, q=5, window=60):
    """Lo-MacKinlay ভ্যারিয়েন্স-রেশিও (শেষ `window` রিটার্ন)। >1 ট্রেন্ড/মোমেন্টাম, <1 মিন-রিভার্সন। অসম্ভব হলে nan"""
    c = np.asarray(close, float)
    c = c[np.isfinite(c) & (c > 0)]
    q = int(q)
    if len(c) < max(q * 4, 12):
        return float("nan")
    lc = np.log(c[-(int(window) + 1):])
    r1 = np.diff(lc)
    if len(r1) < q * 3:
        return float("nan")
    v1 = float(np.var(r1, ddof=1))
    if v1 <= 1e-18:
        return float("nan")
    rq = lc[q:] - lc[:-q]
    vq = float(np.var(rq, ddof=1))
    return vq / (q * v1)


def kaufman_er(close, n=14):
    """Kaufman Efficiency Ratio = |নেট পরিবর্তন| / Σ|প্রতি-বার পরিবর্তন| (0..1)। অসম্ভব হলে nan"""
    c = np.asarray(close, float)
    c = c[np.isfinite(c)]
    n = int(n)
    if len(c) < n + 1:
        return float("nan")
    w = c[-(n + 1):]
    path = float(np.abs(np.diff(w)).sum())
    if path <= 1e-12:
        return 0.0
    return float(abs(w[-1] - w[0]) / path)


def futures_volume_flow(B, window=20):
    """সাইনড ভলিউম-ফ্লো, ক্রমযোগী ডেল্টা, RVOL ও সেশন-VWAP z-স্কোর (বন্ধ হওয়া বার ধরে)।
    ভলিউম না থাকলে (ইনডেক্স স্পট) volume_available=False এবং শুধু VWAP-হীন সূচক ফেরত যায়।"""
    n = int(getattr(B, "n", 0))
    out = {"volume_available": False, "flow_last": None, "cum_delta": None, "cum_delta_slope": None,
           "rvol": None, "vwap": None, "vwap_z": None, "flow_bias": 0}
    if n < 3:
        return out
    o, h, l, c, v = (np.asarray(x, float) for x in (B.o, B.h, B.l, B.c, B.v))
    window = int(window)
    if not np.isfinite(v).any() or float(np.nansum(v[-window:])) <= 0:
        # ভলিউমহীন (ইনডেক্স স্পট): সমান-ওজনের সেশন-গড় (TWAP) দিয়ে ভিডব্লিউএপি-বিকল্প
        day = np.asarray(B.day)
        m = day == day[-1]
        if m.sum() >= 3:
            tp = (h[m] + l[m] + c[m]) / 3.0
            tw = np.cumsum(tp) / np.arange(1, len(tp) + 1)
            dev = c[m] - tw
            sd = float(np.std(dev, ddof=1))
            out["vwap"] = _f(tw[-1], 2)
            out["vwap_z"] = _f(dev[-1] / sd, 3) if sd > 1e-9 else 0.0
            out["vwap_basis"] = "TWAP (ভলিউম নেই)"
        return out
    out["volume_available"] = True
    out["vwap_basis"] = "VWAP"
    with np.errstate(all="ignore"):
        sf = v * (c - o) / (h - l + 1e-9)
    sf = np.where(np.isfinite(sf), sf, 0.0)
    cd = np.cumsum(sf)
    out["flow_last"] = _f(sf[-1], 2)
    out["cum_delta"] = _f(cd[-1], 2)
    w = min(window, n)
    xs = np.arange(w, dtype=float)
    ys = cd[-w:]
    if w >= 3 and np.ptp(ys) > 0:
        out["cum_delta_slope"] = _f(np.polyfit(xs, ys, 1)[0] / (np.mean(np.abs(v[-w:])) + 1e-9), 4)
    base = v[max(0, n - 1 - window):n - 1]
    if len(base) >= 3 and np.mean(base) > 0:
        out["rvol"] = _f(v[-1] / np.mean(base), 3)
    # শেষ বারের দিনের VWAP
    day = np.asarray(B.day)
    m = day == day[-1]
    tp = (h[m] + l[m] + c[m]) / 3.0
    vv = v[m]
    if vv.sum() > 0 and m.sum() >= 3:
        vw = np.cumsum(tp * vv) / np.cumsum(vv)
        dev = c[m] - vw
        sd = float(np.std(dev, ddof=1)) if len(dev) > 2 else 0.0
        out["vwap"] = _f(vw[-1], 2)
        out["vwap_z"] = _f(dev[-1] / sd, 3) if sd > 1e-9 else 0.0
    sl = out["cum_delta_slope"]
    out["flow_bias"] = 0 if sl is None else (1 if sl > 0.05 else (-1 if sl < -0.05 else 0))
    return out


def _ai_pick_expiry(D, d, min_dte=0):
    k = bisect.bisect_left(D.expiries, d + int(min_dte))
    return D.expiries[k] if k < len(D.expiries) else None


def _ai_atm_quote(D, ex, te, spot):
    """(strike, ce_price, pe_price) — te সময়ের (অথবা ১০ মিনিটের মধ্যে প্রথম) বারের ক্লোজ; না পেলে None"""
    stk = D.strikes.get((ex, "CE"))
    if stk is None or not len(stk):
        return None
    for k in np.argsort(np.abs(stk - spot))[:3]:
        K = float(stk[k])
        a = _find_ct(D, ex, "CE", K, te)
        b = _find_ct(D, ex, "PE", K, te)
        if a and b:
            return K, float(a[0][4][a[1]]), float(b[0][4][b[1]])
    return None


def vol_surface_snapshot(D, d, te, ex):
    """একটি মুহূর্তের ভোল-সারফেস: ATM IV, ২৫-ডেল্টা IV, RR/BF, স্ট্র্যাডল ও প্রত্যাশিত মুভ।
    অপশন বার না থাকলে {"available": False, ...}"""
    res = {"available": False, "reason": ""}
    spot = _spot_at(D, te)
    if spot is None:
        res["reason"] = "স্পট বার নেই"
        return res
    q = _ai_atm_quote(D, ex, te, spot)
    if q is None:
        res["reason"] = "ATM অপশন বার নেই"
        return res
    K, pc, pp = q
    T = _T_years(ex, te)
    ivc = float(bs_iv(pc, spot, K, T, "CE"))
    ivp = float(bs_iv(pp, spot, K, T, "PE"))
    ivs = [x for x in (ivc, ivp) if math.isfinite(x)]
    if not ivs:
        res["reason"] = "IV নির্ণয় করা যায়নি"
        return res
    atm_iv = float(np.mean(ivs))
    straddle = pc + pp
    em = 0.85 * straddle

    def d25(typ):
        stk = D.strikes.get((ex, typ))
        if stk is None or not len(stk):
            return None
        a = int(np.argmin(np.abs(stk - spot)))
        best = None
        for s_ in stk[max(0, a - 40): a + 41]:
            if (typ == "CE" and s_ < spot) or (typ == "PE" and s_ > spot):
                continue
            hit = _find_ct(D, ex, typ, float(s_), te)
            if not hit:
                continue
            px = float(hit[0][4][hit[1]])
            iv = float(bs_iv(px, spot, float(s_), T, typ))
            if not math.isfinite(iv):
                continue
            dl = abs(float(bs_greeks(spot, float(s_), T, iv, typ)["delta"]))
            g = abs(dl - 0.25)
            if best is None or g < best[0]:
                best = (g, iv, float(s_), dl)
        return best

    c25, p25 = d25("CE"), d25("PE")
    rr = bf = None
    if c25 and p25:
        rr = c25[1] - p25[1]
        bf = 0.5 * (c25[1] + p25[1]) - atm_iv
    # টার্ম-স্লোপ: পরের এক্সপায়ারির ATM IV − এই এক্সপায়ারির ATM IV
    slope = None
    k = D.expiries.index(ex) if ex in D.expiries else -1
    if 0 <= k < len(D.expiries) - 1:
        ex2 = D.expiries[k + 1]
        q2 = _ai_atm_quote(D, ex2, te, spot)
        if q2:
            iv2 = float(bs_iv(q2[1], spot, q2[0], _T_years(ex2, te), "CE"))
            if math.isfinite(iv2):
                slope = iv2 - atm_iv
    res.update({
        "available": True, "spot": _f(spot, 2), "atm_strike": _f(K, 2), "expiry": day_str(ex),
        "dte": int(ex - d), "atm_iv": _f(atm_iv * 100, 2),
        "iv_25d_ce": _f(c25[1] * 100, 2) if c25 else None, "iv_25d_pe": _f(p25[1] * 100, 2) if p25 else None,
        "strike_25d_ce": _f(c25[2], 2) if c25 else None, "strike_25d_pe": _f(p25[2], 2) if p25 else None,
        "rr_25d": _f(rr * 100, 2) if rr is not None else None, "bf_25d": _f(bf * 100, 2) if bf is not None else None,
        "ce_prem": _f(pc, 2), "pe_prem": _f(pp, 2),
        "straddle_prem": _f(straddle, 2), "expected_move": _f(em, 2), "expected_move_pct": _f(100.0 * em / spot, 3),
        "term_slope": _f(slope * 100, 2) if slope is not None else None,
    })
    return res


def vrp_history_and_zscore(D, te_m=560, lookback=60, upto_day=None):
    """Variance Risk Premium = ATM IV (দিনের te_m মিনিটে) − Yang-Zhang(20) (আগের দিন পর্যন্ত)।
    প্রতিটি দিনের YZ শুধু তার আগের দিনগুলোর বার দিয়ে — ফলে লিকেজ নেই। z = (আজকের − গড়)/σ, গড়/σ শুধু আগের দিনগুলো থেকে।"""
    days = [int(x) for x in D.du.tolist()]
    if upto_day is not None:
        days = [x for x in days if x <= int(upto_day)]
    out = {"available": False, "n": 0, "current": None, "z": None, "mean": None, "sd": None, "hist": []}
    if len(days) < 25 or not D.expiries:
        return out
    yz = yang_zhang_vol(D.dO, D.dH, D.dL, D.dC, 20)
    du_all = [int(x) for x in D.du.tolist()]
    pos = {dd: i for i, dd in enumerate(du_all)}
    hist = []
    for d in days[-(int(lookback) + 2):]:
        i = pos[d]
        if i < 1 or not np.isfinite(yz[i - 1]):
            continue
        ex = _ai_pick_expiry(D, d, 1)
        if ex is None:
            continue
        te = d * 1440 + int(te_m)
        j = int(np.searchsorted(D.t, te))
        if j >= len(D.t) or D.t[j] >= (d + 1) * 1440:
            continue
        te = int(D.t[j])
        sp = _spot_at(D, te)
        if sp is None:
            continue
        q = _ai_atm_quote(D, ex, te, sp)
        if q is None:
            continue
        T = _T_years(ex, te)
        iv = float(bs_iv(q[1], sp, q[0], T, "CE"))
        iv2 = float(bs_iv(q[2], sp, q[0], T, "PE"))
        v = [x for x in (iv, iv2) if math.isfinite(x)]
        if not v:
            continue
        hist.append((d, float(np.mean(v)) - float(yz[i - 1])))
    out["n"] = len(hist)
    if len(hist) < 8:
        return out
    cur = hist[-1][1]
    prev = np.array([x[1] for x in hist[:-1]], float)
    sd = float(np.std(prev, ddof=1)) if len(prev) > 2 else 0.0
    out.update({"available": True, "current": _f(cur * 100, 2), "mean": _f(prev.mean() * 100, 2), "sd": _f(sd * 100, 2),
                "z": _f((cur - prev.mean()) / sd, 3) if sd > 1e-9 else 0.0,
                "hist": [[day_str(a), _f(b * 100, 2)] for a, b in hist[-30:]]})
    return out


def vrp_series_all(D, te_m=840, lookback=60):
    """প্রতিটি দিনের VRP z (IV দিনের te_m মিনিটে − YZ(আগের দিন পর্যন্ত)); z-এর গড়/σ শুধু আগের দিনগুলো থেকে।
    ক্যাশ: D._vrpz। ব্যবহার: compute_sources 'vrpz' (আগের দিনের মান বসে, তাই জিরো-লিকেজ)।"""
    cache = D.__dict__.setdefault("_vrpz", {})
    ck = (int(te_m), int(lookback))
    if ck in cache:
        return cache[ck]
    out = {}
    if not D.opt or not D.expiries or len(D.du) < 25:
        cache[ck] = out
        return out
    yz = yang_zhang_vol(D.dO, D.dH, D.dL, D.dC, 20)
    raw = []
    for i, d in enumerate(D.du.tolist()):
        d = int(d)
        if i < 1 or not np.isfinite(yz[i - 1]):
            continue
        ex = _ai_pick_expiry(D, d, 1)
        if ex is None:
            continue
        j = int(np.searchsorted(D.t, d * 1440 + int(te_m)))
        if j >= len(D.t) or D.t[j] >= (d + 1) * 1440:
            continue
        te = int(D.t[j])
        sp = _spot_at(D, te)
        q = _ai_atm_quote(D, ex, te, sp) if sp is not None else None
        if q is None:
            continue
        T = _T_years(ex, te)
        v = [x for x in (float(bs_iv(q[1], sp, q[0], T, "CE")), float(bs_iv(q[2], sp, q[0], T, "PE"))) if math.isfinite(x)]
        if v:
            raw.append((d, float(np.mean(v)) - float(yz[i - 1])))
    for k in range(len(raw)):
        prev = np.array([x[1] for x in raw[max(0, k - int(lookback)):k]], float)
        if len(prev) < 15:
            continue
        sd = float(np.std(prev, ddof=1))
        out[raw[k][0]] = float((raw[k][1] - prev.mean()) / sd) if sd > 1e-9 else 0.0
    cache[ck] = out
    return out


def fno_live_oi_layer(oi_chain=None):
    """Tier-2: লাইভ OI চেইন। ইনপুট {"spot":..,"rows":[{strike,ce_oi,pe_oi,ce_oi_chg,pe_oi_chg,ce_ltp_chg,pe_ltp_chg}]}
    OHLC-ভিত্তিক Tier-1 সবসময় সক্রিয়; OI না থাকলে Tier-2 নিষ্ক্রিয়।"""
    if not oi_chain or not isinstance(oi_chain, dict) or not oi_chain.get("rows"):
        return {"tier2_active": False, "note": "OHLC Vol-Surface Tier-1 active; connect OI feed for Tier-2"}
    rows = [r for r in oi_chain["rows"] if isinstance(r, dict) and r.get("strike") is not None]
    if not rows:
        return {"tier2_active": False, "note": "OI চেইনে কোনো বৈধ সারি নেই"}

    def g(r, k):
        try:
            x = float(r.get(k) or 0.0)
            return x if math.isfinite(x) else 0.0
        except (TypeError, ValueError):
            return 0.0

    def quad(px, oi):
        if px >= 0 and oi >= 0:
            return "FRESH_BUYING"
        if px < 0 and oi >= 0:
            return "INSTITUTIONAL_WRITING"
        if px >= 0 and oi < 0:
            return "SHORT_COVERING"
        return "LONG_UNWINDING"

    tot = {"CE": {}, "PE": {}}
    for r in rows:
        for side, pk, ok in (("CE", "ce_ltp_chg", "ce_oi_chg"), ("PE", "pe_ltp_chg", "pe_oi_chg")):
            oi = g(r, ok)
            if oi == 0:
                continue
            qd = quad(g(r, pk), oi)
            tot[side][qd] = tot[side].get(qd, 0.0) + abs(oi)
    ce_oi = sum(g(r, "ce_oi") for r in rows)
    pe_oi = sum(g(r, "pe_oi") for r in rows)
    pcr = pe_oi / ce_oi if ce_oi > 0 else None
    strikes = sorted({float(r["strike"]) for r in rows})
    ce_by = {float(r["strike"]): g(r, "ce_oi") for r in rows}
    pe_by = {float(r["strike"]): g(r, "pe_oi") for r in rows}
    best = None
    for k in strikes:
        pain = sum(max(0.0, k - s) * ce_by.get(s, 0.0) for s in strikes) + sum(max(0.0, s - k) * pe_by.get(s, 0.0) for s in strikes)
        if best is None or pain < best[1]:
            best = (k, pain)
    mp = best[0] if best else None
    spot = oi_chain.get("spot")
    spot = float(spot) if spot is not None and math.isfinite(float(spot)) else None
    pin = bool(mp is not None and spot and abs(spot - mp) / spot <= 0.003)
    wall_ce = max(strikes, key=lambda s: ce_by.get(s, 0.0)) if strikes else None
    wall_pe = max(strikes, key=lambda s: pe_by.get(s, 0.0)) if strikes else None
    ce_dom = max(tot["CE"], key=tot["CE"].get) if tot["CE"] else None
    pe_dom = max(tot["PE"], key=tot["PE"].get) if tot["PE"] else None
    bias = 0
    if pe_dom in ("INSTITUTIONAL_WRITING",) or ce_dom in ("LONG_UNWINDING",):
        bias += 1
    if ce_dom in ("INSTITUTIONAL_WRITING",) or pe_dom in ("LONG_UNWINDING",):
        bias -= 1
    return {"tier2_active": True, "pcr": _f(pcr, 3), "max_pain": _f(mp, 2), "pinning": pin,
            "resistance_wall": _f(wall_ce, 2), "support_wall": _f(wall_pe, 2),
            "ce_flow": {k: _f(v, 0) for k, v in tot["CE"].items()}, "pe_flow": {k: _f(v, 0) for k, v in tot["PE"].items()},
            "ce_dominant": ce_dom, "pe_dominant": pe_dom, "oi_bias": int(np.sign(bias)),
            "note": "Tier-2 OI quadrant সক্রিয়"}


def _ai_session_atr(B, n=14):
    """বন্ধ হওয়া বারে ATR(n) অ্যারে (RMA)"""
    if B.n < n + 2:
        return np.full(B.n, np.nan)
    tr = tr_calc(B.h, B.l, B.c)
    return rma_arr(tr, n)


def analyze_fno_state(D, tf=5, date_str=None, time_str=None, oi_chain=None, capital=500000, bt_diag=None, open_pos=None, style="auto"):
    """একটি মুহূর্তের F&O রেজিম + সম্পূর্ণ এক্সিকিউশন প্ল্যান।
    রেজিম: TREND_EXPANSION / MEAN_REVERT_RANGE / VOL_SHOCK / DEAD_CHOP। শুধু te-এর আগে বন্ধ হওয়া বার ব্যবহৃত।"""
    days = [int(x) for x in D.du.tolist()]
    if not days:
        return {"ok": False, "regime": None, "error": "ডেটায় কোনো দিন নেই"}
    d = day_int(date_str) if date_str else days[-1]
    if d not in set(days):
        prior = [x for x in days if x <= d]
        d = prior[-1] if prior else days[0]
    tf = int(tf)
    B = get_bars(D, tf)
    if time_str:
        te = d * 1440 + hm(time_str)
    else:
        m = D.day == d
        te = int(D.t[m][-1]) + int(getattr(D, "base", tf))
    closed = int(np.searchsorted(B.e, te, "right"))            # B.e <= te : পুরোপুরি বন্ধ বার
    if closed < 30:
        return {"ok": False, "regime": None, "error": "বিশ্লেষণের জন্য পর্যাপ্ত বন্ধ বার নেই (≥30 দরকার)", "date": day_str(d)}

    class _V:
        pass
    V = _V()
    for a in ("o", "h", "l", "c", "v", "t", "e", "day", "mod"):
        setattr(V, a, getattr(B, a)[:closed])
    V.n = closed
    c = V.c
    ex = _ai_pick_expiry(D, d, 0)
    dte = int(ex - d) if ex is not None else None
    ii = int(np.searchsorted(D.du, d))
    # দৈনিক YZ (আগের দিন পর্যন্ত)
    yz = yang_zhang_vol(D.dO[:ii], D.dH[:ii], D.dL[:ii], D.dC[:ii], 20)
    yz_last = float(yz[-1]) if len(yz) and np.isfinite(yz[-1]) else None
    vr = variance_ratio(c, 5, 60)
    er = kaufman_er(c, 14)
    flow = futures_volume_flow(V, 20)
    atr = _ai_session_atr(V, 14)
    atr_now = float(atr[-1]) if np.isfinite(atr[-1]) else None
    # আজকের আগের ৫ দিনের ATR মিডিয়ান
    prev_m = V.day < d
    atr_base = None
    if prev_m.sum() > 40:
        pa = atr[prev_m]
        pa = pa[np.isfinite(pa)]
        pa = pa[-(5 * max(1, int(375 // tf))):]
        if len(pa) >= 20:
            atr_base = float(np.median(pa))
    atr_ratio = (atr_now / atr_base) if (atr_now and atr_base and atr_base > 0) else None
    tm = V.day == d
    day_hi = float(V.h[tm].max()) if tm.any() else float(V.h[-1])
    day_lo = float(V.l[tm].min()) if tm.any() else float(V.l[-1])
    day_open = float(V.o[tm][0]) if tm.any() else float(V.o[-1])
    spot = float(c[-1])
    surf = {"available": False, "reason": "ex নেই"}
    if ex is not None:
        surf = vol_surface_snapshot(D, d, int(V.t[-1]), ex)
    vrp = vrp_history_and_zscore(D, te_m=int(V.mod[-1]) if int(V.mod[-1]) > 0 else 560, lookback=60, upto_day=d) if D.expiries else {"available": False}
    oi = fno_live_oi_layer(oi_chain)

    em = surf.get("expected_move") if surf.get("available") else None
    range_ratio = ((day_hi - day_lo) / em) if em else None
    move_ratio = (abs(spot - day_open) / em) if em else None
    vz = flow.get("vwap_z")
    # ---- রেজিম স্কোরিং ----
    sc = {"TREND_EXPANSION": 0.0, "MEAN_REVERT_RANGE": 0.0, "VOL_SHOCK": 0.0, "DEAD_CHOP": 0.0}
    why = []
    if er == er:
        sc["TREND_EXPANSION"] += 2.0 * max(0.0, (er - 0.25) / 0.35)
        sc["DEAD_CHOP"] += 1.5 * max(0.0, (0.20 - er) / 0.20)
        sc["MEAN_REVERT_RANGE"] += 1.0 * max(0.0, (0.35 - er) / 0.35)
    if vr == vr:
        sc["TREND_EXPANSION"] += 1.5 * max(0.0, min(1.0, (vr - 1.0) / 0.4))
        sc["MEAN_REVERT_RANGE"] += 1.5 * max(0.0, min(1.0, (1.0 - vr) / 0.3))
    if vz is not None:
        sc["TREND_EXPANSION"] += 1.0 * max(0.0, min(1.0, (abs(vz) - 0.8) / 1.2))
        sc["MEAN_REVERT_RANGE"] += 0.7 * (1.0 if abs(vz) < 1.0 else 0.0)
        sc["DEAD_CHOP"] += 0.7 * (1.0 if abs(vz) < 0.5 else 0.0)
    if flow.get("rvol") is not None:
        sc["TREND_EXPANSION"] += 0.8 * max(0.0, min(1.0, (flow["rvol"] - 1.0) / 1.0))
        sc["DEAD_CHOP"] += 0.8 * max(0.0, min(1.0, (0.8 - flow["rvol"]) / 0.4))
    if atr_ratio is not None:
        sc["VOL_SHOCK"] += 3.0 * max(0.0, min(1.5, (atr_ratio - 1.4) / 0.6))
        sc["DEAD_CHOP"] += 1.0 * max(0.0, min(1.0, (0.75 - atr_ratio) / 0.35))
    if range_ratio is not None:
        sc["VOL_SHOCK"] += 2.5 * max(0.0, min(1.5, (range_ratio - 0.9) / 0.5))
        sc["DEAD_CHOP"] += 1.5 * max(0.0, min(1.0, (0.35 - range_ratio) / 0.25))
        sc["MEAN_REVERT_RANGE"] += 0.8 * (1.0 if 0.35 <= range_ratio <= 0.9 and (move_ratio or 0) < 0.45 else 0.0)
    if vrp.get("available") and vrp.get("z") is not None:
        sc["MEAN_REVERT_RANGE"] += 0.8 * max(0.0, min(1.0, vrp["z"] / 1.5))
        sc["TREND_EXPANSION"] += 0.5 * max(0.0, min(1.0, -vrp["z"] / 1.5))
    if surf.get("available") and surf.get("bf_25d") is not None:
        sc["VOL_SHOCK"] += 0.8 * max(0.0, min(1.0, (surf["bf_25d"] - 1.0) / 1.5))
    regime = max(sc, key=sc.get)
    tot = sum(sc.values())
    conf = (sc[regime] / tot) if tot > 0 else 0.0
    if tot <= 0.5:
        regime, conf = "DEAD_CHOP", 0.0
    if oi.get("tier2_active") and oi.get("pinning") and regime == "MEAN_REVERT_RANGE":
        conf = min(1.0, conf + 0.1)
    # দিক
    dirv = 0
    if vz is not None:
        dirv += 1 if vz > 0.3 else (-1 if vz < -0.3 else 0)
    dirv += flow.get("flow_bias", 0)
    dirv += oi.get("oi_bias", 0) if oi.get("tier2_active") else 0
    if len(c) > 20:
        dirv += 1 if c[-1] > c[-21] else -1
    dirv += 1 if spot > day_open else (-1 if spot < day_open else 0)
    direction = "BULL" if dirv >= 2 else ("BEAR" if dirv <= -2 else "NEUTRAL")
    if regime == "TREND_EXPANSION":
        txt = "ট্রেন্ড-এক্সপ্যানশন: দক্ষতা অনুপাত ও ভ্যারিয়েন্স-রেশিও দিকনির্দেশক গতি দেখাচ্ছে"
    elif regime == "MEAN_REVERT_RANGE":
        txt = "মিন-রিভার্টিং রেঞ্জ: দাম VWAP-এর চারপাশে সীমিত, প্রিমিয়াম বিক্রির অনুকূল"
    elif regime == "VOL_SHOCK":
        txt = "ভোলাটিলিটি শক: ATR/রেঞ্জ প্রত্যাশিত মুভের তুলনায় অস্বাভাবিক বেশি, আকার কমিয়ে ঝুঁকি সীমিত রাখুন"
    else:
        txt = "ডেড-চপ: দিকহীন ও সংকুচিত গতি, এখন এজ নেই"
    state = {
        "ok": True, "date": day_str(d), "time": "%02d:%02d" % divmod(int(V.mod[-1]) + tf if time_str is None else hm(time_str), 60),
        "tf": tf, "spot": _f(spot, 2), "expiry": day_str(ex) if ex is not None else None, "dte": dte,
        "regime": regime, "confidence": _f(conf, 3), "direction": direction, "regime_scores": {k: _f(v, 3) for k, v in sc.items()},
        "summary": txt,
        "features": {"yz_vol_pct": _f(yz_last * 100, 2) if yz_last else None, "variance_ratio": _f(vr, 3), "kaufman_er": _f(er, 3),
                     "atr": _f(atr_now, 2), "atr_ratio": _f(atr_ratio, 3), "day_high": _f(day_hi, 2), "day_low": _f(day_lo, 2),
                     "day_open": _f(day_open, 2), "range_ratio": _f(range_ratio, 3), "move_ratio": _f(move_ratio, 3)},
        "flow": flow, "vol_surface": surf, "vrp": vrp, "oi": oi,
        "lot": int(D.exp_lot.get(ex, 0)) if ex is not None and getattr(D, "exp_lot", None) else 0,
        "sqoff_min": 915, "T_years": _f(_T_years(ex, int(V.t[-1])), 8) if ex is not None else None,
        "strike_step": _f(float(np.median(np.diff(D.strikes[(ex, "CE")]))), 2) if ex is not None and (ex, "CE") in D.strikes and len(D.strikes[(ex, "CE")]) > 1 else 50.0,
        "data_tier": "Tier-2 (OHLC + OI)" if oi.get("tier2_active") else "Tier-1 (OHLC Vol-Surface)",
    }
    try:
        state["exec_plan"] = build_fno_plan(getattr(D, "inst", None) or "INDEX", state, capital=capital, style=style, bt_diag=bt_diag, open_pos=open_pos)
    except Exception as e:
        state["exec_plan"] = {"ok": False, "error": "প্ল্যান তৈরি ব্যর্থ: %s" % e}
    return state
