# =====================================================================
#  চার্ট বার ও ইন্ডিকেটর
# =====================================================================

class Bars:
    pass


def get_bars(D, tf):
    tf = int(tf)
    if not 1 <= tf <= 1440:
        raise ValueError('invalid chart timeframe')
    if tf in D._bars:
        return D._bars[tf]
    key = D.day * 1000 + (D.mod - OPEN_MIN) // tf
    ch = np.flatnonzero(np.r_[True, key[1:] != key[:-1]]) if len(key) else np.empty(0, dtype='int64')
    en = np.r_[ch[1:], len(key)] if len(ch) else ch
    B = Bars()
    B.tf = tf
    B.o = D.o[ch]
    B.h = np.maximum.reduceat(D.h, ch)
    B.l = np.minimum.reduceat(D.l, ch)
    B.c = D.c[en - 1]
    if getattr(D,"_exact_archive_counts",False):
        # Each loaded nominal-session bucket has at most 375 exact integral
        # source rows, so its sum fits signed int64 before the Float64 bound
        # check. A rounded sum must not masquerade as observed volume.
        if np.any(en-ch>375):
            B.v=np.full(len(ch),np.nan)
        else:
            values=D.v
            valid=np.isfinite(values)&(values>=0)&(values<=MAX_ARCHIVE_EXACT_COUNT)&(values==np.floor(values))
            exact=np.add.reduceat(np.where(valid,values,0).astype("int64"),ch)
            known=np.logical_and.reduceat(valid,ch)&(exact<=MAX_ARCHIVE_EXACT_COUNT)
            B.v=np.where(known,exact.astype("float64"),np.nan)
    else:
        B.v = np.add.reduceat(D.v, ch)
    B.t = D.t[ch]
    B.e = B.t + tf
    B.day = D.day[ch]
    B.mod = D.mod[ch]
    B.n = len(ch)
    # Expose the regular-session geometry separately from legacy strategy
    # timestamps. Missing base bars are not manufactured or marked complete.
    base = int(getattr(D, "base", 1))
    if base <= 0:
        raise ValueError("invalid base timeframe")
    B.anchor_t = B.day * 1440 + OPEN_MIN + ((B.mod - OPEN_MIN) // tf) * tf
    B.anchor_end = np.minimum(B.anchor_t + tf, B.day * 1440 + OPEN_MIN + 375)
    duration = B.anchor_end - B.anchor_t
    B.observed = en - ch
    B.expected = np.maximum(0, duration // base)
    # Count bad edges only inside each group, not across session boundaries.
    bad = np.r_[0, np.cumsum(np.diff(D.t) != base)]
    B.coverage_complete = ((duration > 0) & (duration % base == 0) &
        (B.observed == B.expected) & (B.t == B.anchor_t) &
        (D.t[en - 1] + base == B.anchor_end) & (bad[en - 1] == bad[ch]))
    D._bars[tf] = B
    return B


def shift_arr(a, k):
    k = int(k)
    if k <= 0:
        return a
    out = np.full(len(a), np.nan)
    if k < len(a):
        out[k:] = a[:-k]
    return out


def price_src(X, name):
    if name == "open":
        return X.o
    if name == "high":
        return X.h
    if name == "low":
        return X.l
    if name == "hl2":
        return (X.h + X.l) / 2
    if name == "hlc3":
        return (X.h + X.l + X.c) / 3
    if name == "ohlc4":
        return (X.o + X.h + X.l + X.c) / 4
    return X.c


def wma_calc(x, n):
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    n = int(n)
    if n < 1 or len(x) < n:
        return out
    w = np.arange(1, n + 1, dtype=float)
    win = np.lib.stride_tricks.sliding_window_view(x, n)
    out[n - 1:] = win @ w / w.sum()
    return out


def ma_calc(x, typ, n):
    n = max(int(n), 1)
    s = pd.Series(x)
    if typ == "ema":
        return s.ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()
    if typ == "sma":
        return s.rolling(n).mean().to_numpy()
    if typ == "rma":
        return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().to_numpy()
    if typ == "wma":
        return wma_calc(x, n)
    if typ == "hma":
        raw = 2 * wma_calc(x, max(n // 2, 1)) - wma_calc(x, n)
        return wma_calc(raw, max(int(round(math.sqrt(n))), 1))
    raise ValueError("অজানা MA টাইপ: %s" % typ)


def rma_arr(x, n):
    return np.array(pd.Series(x).ewm(alpha=1.0 / max(int(n), 1), adjust=False, min_periods=int(n)).mean().to_numpy(), dtype=float)


def rsi_calc(x, n):
    s = pd.Series(x)
    d = s.diff()
    up = d.clip(lower=0)
    dn = (-d).clip(lower=0)
    ru = up.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().to_numpy()
    rd = dn.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 100 - 100 / (1 + ru / rd)
    r = np.where((rd == 0) & (ru > 0), 100.0, r)
    r = np.where((rd == 0) & (ru == 0), 50.0, r)
    r[np.isnan(ru) | np.isnan(rd)] = np.nan
    return r


def tr_calc(h, l, c):
    pc = shift_arr(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    return tr


def dmi_calc(h, l, c, n, sm):
    up = h - shift_arr(h, 1)
    dn = shift_arr(l, 1) - l
    up = np.nan_to_num(up)
    dn = np.nan_to_num(dn)
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr = rma_arr(tr_calc(h, l, c), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        dip = 100 * rma_arr(pdm, n) / atr
        dim = 100 * rma_arr(mdm, n) / atr
        dx = 100 * np.abs(dip - dim) / (dip + dim)
    # DX is unavailable until both directional indices are observed.
    # Counting their warm-up as zero biases ADX and exposes it too early.
    # An observed, positive-range bar with neither direction is truly DX=0.
    known = np.isfinite(dip) & np.isfinite(dim)
    dx = np.where(known & ((dip + dim) == 0), 0.0,
                  np.where(known & np.isfinite(dx), dx, np.nan))
    adx = rma_arr(dx, sm)
    adx[~np.isfinite(dx)] = np.nan
    return adx, dip, dim


def supertrend_calc(h, l, c, n, mult):
    atr = rma_arr(tr_calc(h, l, c), n)
    hl2 = (h + l) / 2
    ub = hl2 + mult * atr
    lb = hl2 - mult * atr
    N = len(c)
    st = np.full(N, np.nan)
    di = np.full(N, np.nan)
    fu = np.full(N, np.nan)
    fl = np.full(N, np.nan)
    d = 1
    started = False
    for i in range(N):
        if np.isnan(atr[i]):
            continue
        if not started:
            fu[i], fl[i] = ub[i], lb[i]
            d = 1
            started = True
        else:
            fl[i] = lb[i] if (lb[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
            fu[i] = ub[i] if (ub[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
            if d == 1 and c[i] < fl[i]:
                d = -1
            elif d == -1 and c[i] > fu[i]:
                d = 1
        st[i] = fl[i] if d == 1 else fu[i]
        di[i] = d
    return st, di


def confirmed_indicator_values(H,fn):
    """Compute an indicator on complete observed contiguous bar segments.

    The base chart and higher timeframe use the same evidence contract;
    overnight continuity remains as previously defined, while known partial
    or absent same-session groups require fresh indicator warmup/state.
    """
    complete = H.coverage_complete
    adjacent = ((H.day[1:] != H.day[:-1]) |
                (H.anchor_t[1:] == H.anchor_end[:-1]))
    if complete.all() and adjacent.all():
        return fn(H)
    else:
        # Only split on observed gaps; crossing sessions remains compatible
        # with existing overnight indicator history. No calendar inference.
        ix = np.flatnonzero(complete)
        cuts = (np.flatnonzero((np.diff(ix) != 1) |
                (~adjacent[ix[:-1]])) + 1) if len(ix) > 1 else []
        res = None
        for segment in np.split(ix, cuts):
            if not len(segment):
                continue
            X = Bars()
            for k, values in H.__dict__.items():
                if k.startswith("_"):
                    continue
                setattr(X,k,values[segment] if isinstance(values,np.ndarray) and values.shape==(H.n,) else values)
            X.n = len(segment)
            result = fn(X)
            if res is None:
                res = {k: np.full(H.n, np.nan) for k in result}
            for k, values in result.items():
                res[k][segment] = values
        if res is None:
            # Get the indicator's output keys without publishing any values.
            res = {k: np.full(H.n, np.nan) for k in fn(H)}
    return res


def tf_apply(D, B, tf_ind, fn):
    """Align confirmed indicator values to the chart's closed bars."""
    tf_ind = int(tf_ind or 0)
    if tf_ind <= B.tf:
        return confirmed_indicator_values(B,fn)
    H = get_bars(D,tf_ind)
    complete=H.coverage_complete
    res=confirmed_indicator_values(H,fn)
    pos = np.searchsorted(H.e, B.e, side="right") - 1
    ix = np.flatnonzero(pos >= 0)
    # If a whole HTF interval is absent, searchsorted points at an older
    # confirmed bar. Do not bridge that stale value over the missing close.
    session_open = B.day * 1440 + OPEN_MIN
    expected_close = session_open + ((np.minimum(B.e, session_open + 375) - session_open) // tf_ind) * tf_ind
    prior = pos[ix]
    current_confirmed = complete[prior] & ((H.anchor_end[prior] >= expected_close[ix]) |
                        (expected_close[ix] <= session_open[ix]))
    ix = ix[current_confirmed]
    out = {}
    for k, a in res.items():
        m = np.full(B.n, np.nan)
        m[ix] = a[pos[ix]]
        out[k] = m
    return out


SOURCES = [
    ("close", "Close", "দাম"), ("open", "Open", "দাম"), ("high", "High", "দাম"), ("low", "Low", "দাম"),
    ("body", "Candle Body (পয়েন্ট)", "ক্যান্ডেল"), ("bodyp", "Body % (রেঞ্জের)", "ক্যান্ডেল"),
    ("rng", "Candle Range (High-Low)", "ক্যান্ডেল"), ("uw", "Upper Wick (পয়েন্ট)", "ক্যান্ডেল"),
    ("lw", "Lower Wick (পয়েন্ট)", "ক্যান্ডেল"), ("uwp", "Upper Wick % (রেঞ্জের)", "ক্যান্ডেল"),
    ("lwp", "Lower Wick % (রেঞ্জের)", "ক্যান্ডেল"), ("cdir", "Candle রং (+1 সবুজ / -1 লাল)", "ক্যান্ডেল"),
    ("bodyatr", "Body ÷ ATR", "ক্যান্ডেল"),
    ("hl2", "HL2", "দাম"), ("hlc3", "HLC3 (Typical)", "দাম"), ("ohlc4", "OHLC4", "দাম"),
    ("number", "— সংখ্যা (Number) —", "মান"),
    ("volume", "Volume", "ভলিউম"), ("volsma", "Volume SMA", "ভলিউম"),
    ("minsopen", "Minutes Since Open (9:15 থেকে)", "সময়"),
    ("ma1", "MA 1", "ইন্ডিকেটর"), ("ma2", "MA 2", "ইন্ডিকেটর"), ("ma3", "MA 3", "ইন্ডিকেটর"),
    ("rsi", "RSI", "ইন্ডিকেটর"), ("adx", "ADX", "ইন্ডিকেটর"), ("dip", "DI+", "ইন্ডিকেটর"), ("dim", "DI-", "ইন্ডিকেটর"),
    ("atr", "ATR", "ইন্ডিকেটর"),
    ("st1", "Supertrend 1", "ইন্ডিকেটর"), ("st1dir", "Supertrend 1 Dir (+1 উপরে / -1 নিচে)", "ইন্ডিকেটর"),
    ("st2", "Supertrend 2", "ইন্ডিকেটর"), ("st2dir", "Supertrend 2 Dir (+1 / -1)", "ইন্ডিকেটর"),
    ("macd_l", "MACD Line", "ইন্ডিকেটর"), ("macd_s", "MACD Signal", "ইন্ডিকেটর"), ("macd_h", "MACD Histogram", "ইন্ডিকেটর"),
    ("vwap", "VWAP (দিনের শুরু থেকে)", "ইন্ডিকেটর"),
    ("bbup", "BB Upper", "ইন্ডিকেটর"), ("bbmid", "BB Middle", "ইন্ডিকেটর"), ("bblow", "BB Lower", "ইন্ডিকেটর"),
    ("bbw", "BB Width %", "ইন্ডিকেটর"),
    ("donhi", "Highest High (আগের N বার)", "ইন্ডিকেটর"), ("donlo", "Lowest Low (আগের N বার)", "ইন্ডিকেটর"),
    ("orbh", "ORB High", "ORB / দিন"), ("orbl", "ORB Low", "ORB / দিন"), ("orbm", "ORB Mid", "ORB / দিন"),
    ("orbr", "ORB Range (High-Low)", "ORB / দিন"),
    ("dayo", "Day Open", "ORB / দিন"), ("dayh", "Day High (এ পর্যন্ত)", "ORB / দিন"), ("dayl", "Day Low (এ পর্যন্ত)", "ORB / দিন"),
    ("pdh", "Prev Day High", "আগের দিন"), ("pdl", "Prev Day Low", "আগের দিন"), ("pdc", "Prev Day Close", "আগের দিন"),
    ("gap", "Gap % (Day Open vs Prev Close)", "আগের দিন"),
    ("pivp", "Pivot P", "Pivot / CPR"), ("r1", "Pivot R1", "Pivot / CPR"), ("r2", "Pivot R2", "Pivot / CPR"),
    ("r3", "Pivot R3", "Pivot / CPR"), ("s1", "Pivot S1", "Pivot / CPR"), ("s2", "Pivot S2", "Pivot / CPR"),
    ("s3", "Pivot S3", "Pivot / CPR"),
    ("cprt", "CPR Top", "Pivot / CPR"), ("cprb", "CPR Bottom", "Pivot / CPR"), ("cprw", "CPR Width %", "Pivot / CPR"),
    ("swh", "Swing High (নিশ্চিত, ৩ বার)", "প্রাইস অ্যাকশন / SMC"), ("swl", "Swing Low (নিশ্চিত, ৩ বার)", "প্রাইস অ্যাকশন / SMC"),
    ("bos", "BOS (+1 ওপরে ভাঙল / -1 নিচে)", "প্রাইস অ্যাকশন / SMC"), ("choch", "CHoCH (+1 বুলিশ / -1 বেয়ারিশ রিভার্সাল)", "প্রাইস অ্যাকশন / SMC"),
    ("fvgb", "বুলিশ FVG সাইজ % (এই বারে)", "প্রাইস অ্যাকশন / SMC"), ("fvgs", "বেয়ারিশ FVG সাইজ % (এই বারে)", "প্রাইস অ্যাকশন / SMC"),
    ("insb", "Inside Bar (1/0)", "প্রাইস অ্যাকশন / SMC"), ("nr7", "NR7 — ৭ বারের সবচেয়ে ছোট রেঞ্জ (1/0)", "প্রাইস অ্যাকশন / SMC"),
    ("rvol", "Relative Volume (Volume ÷ Vol SMA)", "প্রাইস অ্যাকশন / SMC"),
    ("vrpz", "VRP z-স্কোর (আগের দিনের ATM IV − Yang-Zhang ভোল, ৬০-দিনের z)", "ভোলাটিলিটি (অপশন ডেটা লাগে)"),
]
# Explicit secondary index sources exist only in pinned historical setup
# research. The canonical single-instrument compute_sources never fabricates
# these arrays; normal model/trading boundaries reject a secondary binding.
SECONDARY_INDEX_CODES=frozenset(("N50","BN","FIN","SEN"))
SECONDARY_SOURCE_IDS=frozenset(("ref_open","ref_high","ref_low","ref_close","ref_volume"))
SOURCES += [(key,"Secondary index "+key[4:].title()+" (historical only)","Paired index research")
            for key in sorted(SECONDARY_SOURCE_IDS)]
SRC_IDS = {s[0] for s in SOURCES}
OPS = [("cross_above", "Crosses Above"), ("cross_below", "Crosses Below"), ("above", "Is Above"),
       ("below", "Is Below"), ("rising", "Is Rising"), ("falling", "Is Falling")]


def price_action_sources(B):
    """Immutable bar-derived features shared across all indicator variations.

    B belongs to get_bars' dataset/timeframe cache. No indicator parameter
    enters these calculations; new dataset or timeframe builds a new B.
    """
    if hasattr(B, "_price_action_cache"):
        return B._price_action_cache
    n = B.n
    # ---- প্রাইস অ্যাকশন / SMC (কোনো রিপেইন্ট নেই: সুইং ৩ বার পরে নিশ্চিত হয়, দিন-ভিত্তিক রিসেট) ----
    NSW = 3
    swh = np.full(n, np.nan)
    swl = np.full(n, np.nan)
    bos = np.zeros(n)
    choch = np.zeros(n)
    fvgb = np.zeros(n)
    fvgs = np.zeros(n)
    insb = np.zeros(n)
    nr7 = np.zeros(n)
    day_ = B.day
    hi_, lo_, cl_ = B.h, B.l, B.c
    cur_h = cur_l = np.nan
    trend = 0
    used_h = used_l = False
    for i in range(n):
        if i == 0 or day_[i] != day_[i - 1]:
            cur_h = cur_l = np.nan
            trend = 0
            used_h = used_l = False
            d0 = i
        k = i - NSW                                  # k বারের সুইং এখন নিশ্চিত
        if k - NSW >= d0:
            if hi_[k] == np.max(hi_[k - NSW:i + 1]) and hi_[k] > np.max(hi_[k - NSW:k]):
                cur_h, used_h = hi_[k], False
            if lo_[k] == np.min(lo_[k - NSW:i + 1]) and lo_[k] < np.min(lo_[k - NSW:k]):
                cur_l, used_l = lo_[k], False
        swh[i], swl[i] = cur_h, cur_l
        if not used_h and np.isfinite(cur_h) and cl_[i] > cur_h:
            bos[i] = 1
            used_h = True
            if trend == -1:
                choch[i] = 1
            trend = 1
        elif not used_l and np.isfinite(cur_l) and cl_[i] < cur_l:
            bos[i] = -1
            used_l = True
            if trend == 1:
                choch[i] = -1
            trend = -1
        if i >= d0 + 2:
            if lo_[i] > hi_[i - 2]:
                fvgb[i] = (lo_[i] - hi_[i - 2]) / (cl_[i] if cl_[i] else 1e-9) * 100
            if hi_[i] < lo_[i - 2]:
                fvgs[i] = (lo_[i - 2] - hi_[i]) / (cl_[i] if cl_[i] else 1e-9) * 100
        if i > d0 and hi_[i] < hi_[i - 1] and lo_[i] > lo_[i - 1]:
            insb[i] = 1
        if i >= d0 + 6 and (hi_[i] - lo_[i]) <= np.min(hi_[i - 6:i + 1] - lo_[i - 6:i + 1]) + 1e-12:
            nr7[i] = 1
    result = dict(zip(("swh", "swl", "bos", "choch", "fvgb", "fvgs", "insb", "nr7"),
                      (swh, swl, bos, choch, fvgb, fvgs, insb, nr7)))
    for array in result.values():
        array.setflags(write=False)
    B._price_action_cache = result
    return result


def cached_indicator_group(D,B,name,params,fn):
    """One immutable latest parameter result per indicator and exact Bars.

    Advisor variations often change only one knob. Keep the other indicator
    calculations and allocations shared, without retaining an unbounded grid
    of historical parameter variants or sharing across data/timeframes.
    """
    cache=B.__dict__.setdefault("_indicator_group_cache",{})
    key=json.dumps(params,sort_keys=True)
    previous=cache.get(name)
    if previous is not None and previous[0]==key:
        return previous[1]
    result=tf_apply(D,B,params["tf"],fn)
    for array in result.values():
        array.setflags(write=False)
    cache[name]=(key,result)
    return result


def exact_interval_extrema(D,start,minutes):
    """Observed, complete regular-grid extrema by date for one interval."""
    base=int(getattr(D,"base",1))
    key=(start,minutes,base)
    cache=D.__dict__.setdefault("_exact_interval_cache",{})
    if key in cache:return cache[key]
    verified=pd.DataFrame({"h":[],"l":[]})
    if base>0 and OPEN_MIN<=start and minutes>0 and start+minutes<=OPEN_MIN+375 and minutes%base==0:
        m=(D.mod>=start)&(D.mod<start+minutes)
        if m.any():
            observed=(np.isfinite(D.h[m]) & np.isfinite(D.l[m]) & (D.h[m]>=D.l[m]) & ((D.mod[m]-start)%base==0))
            odf=pd.DataFrame({"d":D.day[m],"t":D.t[m],"h":D.h[m],"l":D.l[m],"observed":observed}).groupby("d").agg(
                h=("h","max"),l=("l","min"),count=("t","size"),unique=("t","nunique"),
                first=("t","min"),last=("t","max"),observed=("observed","all"))
            opening=odf.index.to_numpy()*1440+start
            expected=minutes//base
            exact=(odf["observed"]&(odf["count"]==expected)&(odf["unique"]==expected)&
                   (odf["first"]==opening)&(odf["last"]==opening+minutes-base))
            verified=odf.loc[exact,["h","l"]]
    if len(cache)>=8:cache.pop(next(iter(cache)))
    cache[key]=verified
    return verified


def session_boundary_values(D):
    """Exact observed regular opening and closing prices per observed date.

    A known final candle can establish its close even if an earlier candle
    is absent. No earlier row or nonregular observation substitutes for it.
    This is not certification of the trading calendar or another source.
    """
    base=int(getattr(D,"base",1))
    hit=getattr(D,"_exact_session_boundary_cache",None)
    if hit is not None and hit[0]==base:return hit[1],hit[2]

    def boundary(minute,values):
        target=D.du*1440+minute
        ix=np.searchsorted(D.t,target)
        good=np.flatnonzero(ix<len(D.t))
        good=good[D.t[ix[good]]==target[good]]
        sample=values[ix[good]]
        valid=np.isfinite(sample)&(sample>0)
        result=np.full(len(target),np.nan)
        result[good[valid]]=sample[valid]
        result.setflags(write=False)
        return result

    opening=boundary(OPEN_MIN,D.o)
    closing=boundary(OPEN_MIN+375-base,D.c) if base>0 and 375%base==0 else np.full(len(D.du),np.nan)
    closing.setflags(write=False)
    D._exact_session_boundary_cache=(base,opening,closing)
    return opening,closing


def _observed_session_gap_ratio(D,d):
    """Exact nominal percent of the already loaded model price decimals.

    The source arrays contain floats, not original provider lexemes. Convert
    their shortest round-trippable decimal strings to exact rationals; do
    not guess additional price precision or add a comparison tolerance.
    """
    from fractions import Fraction
    opening,closing=session_boundary_values(D)
    i=int(np.searchsorted(D.du,d))
    if i<=0 or i>=len(D.du) or D.du[i]!=d:return None
    o,c=opening[i],closing[i-1]
    if not (np.isfinite(o) and np.isfinite(c) and o>0 and c>0):return None
    a,b=Fraction(str(float(o))),Fraction(str(float(c)))
    return (a-b)*100/b


def observed_session_gap(D,d):
    """Display percent; never use its rounded float as a gate comparison."""
    gap=_observed_session_gap_ratio(D,d)
    if gap is None:return None
    try:return float(gap)
    except OverflowError:return None


def observed_session_gap_exceeds(D,d,limit):
    """Strict absolute nominal-gap limit; equality is accepted, missing unknown."""
    from fractions import Fraction
    maximum=float(limit)
    if not math.isfinite(maximum) or maximum<0:
        raise ValueError("Invalid session gap limit")
    gap=_observed_session_gap_ratio(D,d)
    return None if gap is None else abs(gap)>Fraction(str(maximum))


def compute_sources(D, tf, ind):
    key = json.dumps([tf, ind], sort_keys=True)
    if key in D._cache:
        return D._cache[key]
    B = get_bars(D, tf)
    n = B.n
    option_view = bool(getattr(D, "_option_view", False))
    volume = np.where(B.coverage_complete, B.v, np.nan) if option_view else B.v
    option_gap = np.zeros(n, dtype=bool)
    if option_view and n:
        first = np.r_[True, B.day[1:] != B.day[:-1]]
        option_gap = ((first & (B.anchor_t != B.day*1440+OPEN_MIN)) |
                      (~first & np.r_[False, B.anchor_t[1:] != B.anchor_end[:-1]]))
    S = {"close": B.c, "open": B.o, "high": B.h, "low": B.l, "hl2": (B.h + B.l) / 2,
         "hlc3": (B.h + B.l + B.c) / 3, "ohlc4": (B.o + B.h + B.l + B.c) / 4, "volume": volume,
         "minsopen": (B.mod - OPEN_MIN).astype(float)}
    rng_ = B.h - B.l
    top_, bot_ = np.maximum(B.o, B.c), np.minimum(B.o, B.c)
    safe_ = np.where(rng_ > 0, rng_, np.nan)
    S["body"], S["rng"], S["uw"], S["lw"] = np.abs(B.c - B.o), rng_, B.h - top_, bot_ - B.l
    S["bodyp"] = np.nan_to_num(S["body"] / safe_ * 100)
    S["uwp"] = np.nan_to_num(S["uw"] / safe_ * 100)
    S["lwp"] = np.nan_to_num(S["lw"] / safe_ * 100)
    S["cdir"] = np.sign(B.c - B.o)
    vol_window = max(int(ind["vol"]["len"]), 1)
    vol_series = pd.Series(volume)
    # A fully absent minute is not an adjacent observation in an option
    # volume moving average. Restart that window after the observed gap.
    if option_view and option_gap.any():
        S["volsma"] = vol_series.groupby(np.cumsum(option_gap)).transform(lambda x: x.rolling(vol_window).mean()).to_numpy()
    else:
        S["volsma"] = vol_series.rolling(vol_window).mean().to_numpy()

    for k in ("ma1", "ma2", "ma3"):
        p = ind[k]
        S[k] = cached_indicator_group(D,B,k,p,lambda X,p=p: {"v": ma_calc(price_src(X,p["src"]),p["type"],p["len"])})["v"]
    p = ind["rsi"]
    S["rsi"] = cached_indicator_group(D,B,"rsi",p,lambda X: {"v": rsi_calc(price_src(X,p["src"]),int(p["len"]))})["v"]
    p = ind["adx"]
    r = cached_indicator_group(D,B,"adx",p,lambda X: dict(zip(("adx","dip","dim"),dmi_calc(X.h,X.l,X.c,int(p["len"]),int(p["smooth"])))))
    S["adx"], S["dip"], S["dim"] = r["adx"], r["dip"], r["dim"]
    p = ind["atr"]
    S["atr"] = cached_indicator_group(D,B,"atr",p,lambda X: {"v": rma_arr(tr_calc(X.h,X.l,X.c),int(p["len"]))})["v"]
    with np.errstate(all="ignore"):
        S["bodyatr"] = S["body"] / S["atr"]
    for k in ("st1", "st2"):
        p = ind[k]
        r = cached_indicator_group(D,B,k,p,lambda X,p=p: dict(zip(("st","dir"),supertrend_calc(X.h,X.l,X.c,int(p["len"]),float(p["mult"])))))
        S[k], S[k + "dir"] = r["st"], r["dir"]
    p = ind["macd"]

    def _macd(X):
        c = pd.Series(X.c)
        m = c.ewm(span=int(p["fast"]), adjust=False).mean() - c.ewm(span=int(p["slow"]), adjust=False).mean()
        s = m.ewm(span=int(p["sig"]), adjust=False).mean()
        return {"l": m.to_numpy(), "s": s.to_numpy(), "h": (m - s).to_numpy()}
    r = cached_indicator_group(D,B,"macd",p,_macd)
    S["macd_l"], S["macd_s"], S["macd_h"] = r["l"], r["s"], r["h"]
    p = ind["bb"]

    def _bb(X):
        s = pd.Series(price_src(X, p["src"]))
        mid = s.rolling(int(p["len"])).mean()
        sd = s.rolling(int(p["len"])).std(ddof=0)
        up, lo = mid + float(p["mult"]) * sd, mid - float(p["mult"]) * sd
        with np.errstate(divide="ignore", invalid="ignore"):
            w = ((up - lo) / mid * 100)
        return {"up": up.to_numpy(), "mid": mid.to_numpy(), "low": lo.to_numpy(), "w": w.to_numpy()}
    r = cached_indicator_group(D,B,"bb",p,_bb)
    S["bbup"], S["bbmid"], S["bblow"], S["bbw"] = r["up"], r["mid"], r["low"], r["w"]
    nn = max(int(ind["don"]["n"]), 1)
    S["donhi"] = pd.Series(B.h).rolling(nn).max().shift(1).to_numpy()
    S["donlo"] = pd.Series(B.l).rolling(nn).min().shift(1).to_numpy()

    # VWAP (ইনডেক্সে ভলিউম না থাকলে টাইপিক্যাল প্রাইসের গড়)
    tp = (B.h + B.l + B.c) / 3
    df = pd.DataFrame({"d": B.day, "pv": tp * volume, "v": volume, "tp": tp})
    g = df.groupby("d")
    cv, cpv = g["v"].cumsum().to_numpy(), g["pv"].cumsum().to_numpy()
    cnt, ctp = (g.cumcount() + 1).to_numpy(), g["tp"].cumsum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        if option_view:
            # A premium VWAP needs observed volume across the session, not
            # a price-only fallback or a partial cumulative sum over gaps.
            missing = option_gap | ~np.isfinite(volume) | (volume < 0) | ~np.isfinite(tp)
            incomplete = pd.Series(missing).groupby(B.day).cumsum().to_numpy() > 0
            S["vwap"] = np.where(~incomplete & (cv > 0), cpv / cv, np.nan)
        else:
            S["vwap"] = np.where(cv > 0, cpv / np.where(cv > 0, cv, 1), ctp / cnt)

    # দিনের লেভেল
    dpos = np.searchsorted(D.du, B.day)
    opening,closing=session_boundary_values(D)
    S["dayo"] = opening[dpos]
    S["dayh"] = pd.Series(B.h).groupby(B.day).cummax().to_numpy()
    S["dayl"] = pd.Series(B.l).groupby(B.day).cummin().to_numpy()
    daily=exact_interval_extrema(D,OPEN_MIN,375)
    high=pd.Series(D.du).map(daily["h"]).to_numpy(float)
    low=pd.Series(D.du).map(daily["l"]).to_numpy(float)
    pH = np.r_[np.nan, high[:-1]][dpos]
    pL = np.r_[np.nan, low[:-1]][dpos]
    pC = np.r_[np.nan, closing[:-1]][dpos]
    S["pdh"], S["pdl"], S["pdc"] = pH, pL, pC
    with np.errstate(divide="ignore", invalid="ignore"):
        S["gap"] = (S["dayo"] - pC) / pC * 100
        P = (pH + pL + pC) / 3
        S["pivp"] = P
        S["r1"], S["s1"] = 2 * P - pL, 2 * P - pH
        S["r2"], S["s2"] = P + (pH - pL), P - (pH - pL)
        S["r3"], S["s3"] = pH + 2 * (P - pL), pL - 2 * (pH - P)
        bc = (pH + pL) / 2
        tc = 2 * P - bc
        S["cprt"], S["cprb"] = np.maximum(tc, bc), np.minimum(tc, bc)
        S["cprw"] = (S["cprt"] - S["cprb"]) / P * 100

    # ORB and full-session prior extrema share the exact interval mesh.
    mins = int(ind["orb"]["mins"])
    verified=exact_interval_extrema(D,OPEN_MIN,mins)
    orh=pd.Series(B.day).map(verified["h"]).to_numpy(float)
    orl=pd.Series(B.day).map(verified["l"]).to_numpy(float)
    # Preserve the existing rule release at the first chart bar starting
    # after the opening interval; do not infer or roll forward another day.
    valid = B.mod >= OPEN_MIN + mins
    orh = np.where(valid, orh, np.nan)
    orl = np.where(valid, orl, np.nan)
    S["orbh"], S["orbl"], S["orbm"], S["orbr"] = orh, orl, (orh + orl) / 2, orh - orl

    S.update(price_action_sources(B))
    with np.errstate(all="ignore"):
        S["rvol"] = volume / S["volsma"]
    try:                                   # আগের ট্রেডিং-দিনের VRP z (শুধু অতীত — লিকেজ নেই); অপশন ডেটা না থাকলে nan
        vz = vrp_series_all(D)
        arr = np.array([vz.get(int(D.du[i - 1]), np.nan) if i > 0 else np.nan for i in range(len(D.du))], float)
        S["vrpz"] = arr[dpos]
    except Exception:
        S["vrpz"] = np.full(n, np.nan)

    if len(D._cache) >= 6:
        D._cache.pop(next(iter(D._cache)))
    D._cache[key] = (S, B)
    return S, B


