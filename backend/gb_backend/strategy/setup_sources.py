"""Finite, session-local subset of canonical Builder condition sources.

Recursive indicators and cross-session dependencies are intentionally not
approximated using a session reset. Only exact finite windows are exposed.
"""
import math

PRICE = frozenset(("open","high","low","close","hl2","hlc3","ohlc4"))
LOCAL = PRICE | frozenset(("body","bodyp","rng","uw","lw","uwp","lwp","cdir","minsopen",
    "dayo","dayh","dayl","swh","swl","bos","choch","fvgb","fvgs","insb","nr7"))
ORB = frozenset(("orbh","orbl","orbm","orbr"))
BANDS = frozenset(("bbup","bbmid","bblow","bbw"))
DON = frozenset(("donhi","donlo"))
VOLUME = frozenset(("volume","volsma","rvol","vwap"))
MA = frozenset(("ma1","ma2","ma3"))


def integer(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def price_params(p, timeframe):
    if not (isinstance(p,dict) and integer(p.get("len"),1,375)
            and type(p.get("tf")) is int and p.get("src") in PRICE):
        return False
    tf=p["tf"]
    # Existing Builder tf_apply aligns completed higher-timeframe bars to
    # closed chart bars. Admit only exact regular-session divisors and whole
    # multiples of the chart (and therefore of the original source interval).
    # A lower interval silently substitutes chart data in tf_apply, so refuse.
    return tf in (0,timeframe) or (timeframe<tf<=375 and tf%timeframe==0 and 375%tf==0)


def source_plan(engine, settings):
    """Use only supported saved indicator settings; defaults for unused sources.

    The shared compute_sources implementation evaluates all indicator families.
    Unused or unsupported configurations must not cause unbounded computation
    or accidentally substitute a different indicator in a selected condition.
    """
    tf=settings["general"]["tf"]
    saved=settings["ind"]
    params=engine.default_settings()["ind"]
    available=set(LOCAL)
    p=saved["orb"]
    if isinstance(p,dict) and integer(p.get("mins"),1,375):
        params["orb"]={"mins":p["mins"]};available.update(ORB)
    p=saved["don"]
    if isinstance(p,dict) and integer(p.get("n"),1,375):
        params["don"]={"n":p["n"]};available.update(DON)
    p=saved["bb"]
    if (price_params(p,tf) and type(p.get("mult")) in (int,float)
            and math.isfinite(p["mult"]) and 0<p["mult"]<=20):
        params["bb"]={k:p[k] for k in ("len","tf","src","mult")};available.update(BANDS)
    for key in MA:
        p=saved[key]
        if price_params(p,tf) and p.get("type") in ("sma","wma","hma"):
            params[key]={k:p[k] for k in ("type","len","tf","src")};available.add(key)
    p=saved["vol"]
    if isinstance(p,dict) and integer(p.get("len"),1,375):
        params["vol"]={"len":p["len"]};available.update(("volsma","rvol"))
    available.update(("volume","vwap"))
    return params,frozenset(available)


def session_sources(engine, data, timeframe, params, available):
    """Canonical arrays, with missing actual volume never silently imputed."""
    np=engine.np
    sources,bars=engine.compute_sources(data,timeframe,params)
    selected={key:sources[key] for key in available}
    # get_bars uses reduceat: any missing constituent minute propagates
    # to the aggregate. Do not discard earlier or later independent bars.
    valid=np.isfinite(bars.v)&(bars.v>=0)
    if "volume" in selected:
        selected["volume"]=np.where(valid,selected["volume"],np.nan)
    for key in ("volsma","rvol"):
        if key in selected:
            width=params["vol"]["len"]
            ready=np.zeros(bars.n,dtype=bool)
            if bars.n>=width:
                ready[width-1:]=np.lib.stride_tricks.sliding_window_view(valid,width).all(axis=1)
            selected[key]=np.where(ready&np.isfinite(selected[key]),selected[key],np.nan)
    if "vwap" in selected:
        # Session VWAP cannot recover after a missing constituent, unlike
        # finite-window indicators. Never expose the zero-volume fallback.
        # VWAP resets only at each session boundary. A missing volume
        # invalidates that session's remaining prefix, not the next session.
        ready=np.zeros(bars.n,dtype=bool)
        for day in np.unique(bars.day):
            mask=bars.day==day
            prefix=np.logical_and.accumulate(valid[mask])
            total=np.cumsum(np.where(valid[mask],bars.v[mask],0))
            ready[mask]=prefix&(total>0)
        selected["vwap"]=np.where(ready&np.isfinite(selected["vwap"]),selected["vwap"],np.nan)
    return selected,bars
