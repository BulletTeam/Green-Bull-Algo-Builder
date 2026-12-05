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
    return (isinstance(p,dict) and integer(p.get("len"),1,375)
            and type(p.get("tf")) is int and p["tf"] in (0,timeframe)
            and p.get("src") in PRICE)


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
    if not np.isfinite(data.v).all():
        for key in VOLUME & available:
            selected[key]=np.full(bars.n,np.nan)
    elif "vwap" in selected:
        # The Builder uses typical-price fallback when cumulative volume is
        # zero. For observed-volume research that fallback is unavailable.
        selected["vwap"]=np.where(np.cumsum(bars.v)>0,selected["vwap"],np.nan)
    return selected,bars
