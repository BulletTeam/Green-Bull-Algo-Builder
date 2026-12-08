"""Opening-gap statistics from supplied daily bars: how often gaps fill the same day.

Reports per direction with a Wilson lower bound; below the minimum sample it
says so instead of quoting a rate.
"""
import math

MIN_SAMPLE = 30
MAX_OBSERVATIONS = 10000


def wilson_low_pct(wins, n, z=1.96):
    if type(n) is not int or type(wins) is not int or not 0<=wins<=n or n>MAX_OBSERVATIONS:
        raise ValueError("invalid binomial counts")
    if type(z) not in (int,float) or not 0<z<=10:
        raise ValueError("invalid interval multiplier")
    if n == 0:
        return None
    p = wins / n
    d = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return round(max(0,min(100,(centre - margin) / d * 100)), 2)


def gap_fill_stats(days, threshold_pct=0.3, min_sample=MIN_SAMPLE):
    """days: [(prev_close, open, high, low, close)]. A gap fills when price trades back to prev_close."""
    if (not isinstance(days,(list,tuple)) or len(days)>MAX_OBSERVATIONS
            or type(threshold_pct) not in (int,float) or not 0<=threshold_pct<=100
            or type(min_sample) is not int or not 1<=min_sample<=MAX_OBSERVATIONS):
        return {"state":"invalid_input"}
    stats = {"up": [0, 0, 0.0], "down": [0, 0, 0.0]}  # n, filled, sum |gap%|
    for d in days or []:
        if (not isinstance(d, (tuple, list)) or len(d) != 5
                or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not 1e-8 <= x < 1e12 for x in d)
                or d[2] < max(d[1], d[4]) or d[3] > min(d[1], d[4])):
            return {"state": "invalid_input"}
        prev, o, h, l, _ = d
        gap = (o - prev) / prev * 100
        if gap == 0 or abs(gap) < threshold_pct:
            continue
        key = "up" if gap > 0 else "down"
        s = stats[key]
        s[0] += 1
        s[2] += abs(gap)
        if (key == "up" and l <= prev) or (key == "down" and h >= prev):
            s[1] += 1
    out = {"state": "ok", "threshold_pct": threshold_pct,
           "observations":len(days),"minimum_sample":min_sample,
           "method":"Observed same-bar gap fills; Wilson lower bound assumes independent observations, not a calibrated forecast."}
    for key, (n, filled, tot) in stats.items():
        if n < min_sample:
            out[key] = {"state": "insufficient_sample", "n": n,"filled":filled}
        else:
            out[key] = {"state": "ok", "n": n, "filled":filled, "fill_rate_pct": round(filled / n * 100, 2),
                        "fill_rate_wilson_low_pct": wilson_low_pct(filled, n), "avg_gap_pct": round(tot / n, 3)}
    return out
