"""Opening-gap statistics from supplied daily bars: how often gaps fill the same day.

Reports per direction with a Wilson lower bound; below the minimum sample it
says so instead of quoting a rate.
"""
import math
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from .instrument_research import MAX_BARS

MIN_SAMPLE = 30
MAX_OBSERVATIONS = MAX_BARS  # canonical direct daily research window
_PRICE = re.compile(r'[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?\Z', re.ASCII)


def _positive(value, maximum):
    # Preserve decimal price spellings across the exact threshold. Reject
    # non-finite, coercible and unbounded inputs rather than fabricate gaps.
    if type(value) not in (int, float, str):return None
    try:
        raw=str(value)
        if len(raw)>64 or not _PRICE.fullmatch(raw):return None
        d=Decimal(raw)
    except (InvalidOperation, ValueError, OverflowError):return None
    if not d.is_finite() or not 0<d<=maximum or not -64<=d.as_tuple().exponent<=64:return None
    return Fraction(d)


def wilson_low_pct(wins, n, z=1.96):
    if n <= 0:
        return None
    p = wins / n
    d = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return round((centre - margin) / d * 100, 2)


def gap_fill_stats(days, threshold_pct=0.3, min_sample=MIN_SAMPLE):
    """days: [(prev_close, open, high, low, close)]. A gap fills when price trades back to prev_close."""
    threshold=_positive(threshold_pct,1000000)
    if (threshold is None or type(min_sample) is not int or not 1<=min_sample<=MAX_OBSERVATIONS
            or not isinstance(days,(list,tuple)) or len(days)>MAX_OBSERVATIONS):
        return {"state":"invalid_input"}
    stats = {"up": [0, 0, Fraction(0)], "down": [0, 0, Fraction(0)]}
    for d in days:
        if not isinstance(d,(tuple,list)) or len(d)!=5:
            return {"state":"invalid_input"}
        prices=[_positive(v,10**12) for v in d]
        if any(v is None for v in prices):
            return {"state":"invalid_input"}
        prev,o,h,l,close=prices
        if h<max(o,close) or l>min(o,close):
            return {"state":"invalid_input"}
        gap=(o-prev)*100/prev
        if abs(gap)<threshold:
            continue
        key="up" if gap>0 else "down"
        s=stats[key]
        s[0]+=1;s[2]+=abs(gap)
        if (key=="up" and l<=prev) or (key=="down" and h>=prev):
            s[1]+=1
    out={"state":"ok","threshold_pct":float(threshold)}
    for key,(n,filled,tot) in stats.items():
        if n<min_sample:
            out[key]={"state":"insufficient_sample","n":n}
        else:
            out[key]={"state":"ok","n":n,"fill_rate_pct":round(filled/n*100,2),
                      "fill_rate_wilson_low_pct":wilson_low_pct(filled,n),
                      "avg_gap_pct":float(round(tot/n,3))}
    return out
