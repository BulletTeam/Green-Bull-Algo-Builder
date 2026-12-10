"""Opening-gap statistics from supplied daily bars: how often gaps fill the same day.

Reports per direction with a Wilson lower bound; below the minimum sample it
says so instead of quoting a rate.
"""
import math

MIN_SAMPLE = 30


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
    stats = {"up": [0, 0, 0.0], "down": [0, 0, 0.0]}  # n, filled, sum |gap%|
    for d in days or []:
        if (not isinstance(d, (tuple, list)) or len(d) != 5
                or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in d)
                or d[2] < max(d[1], d[4]) or d[3] > min(d[1], d[4])):
            return {"state": "invalid_input"}
        prev, o, h, l, _ = d
        gap = (o - prev) / prev * 100
        if abs(gap) < threshold_pct:
            continue
        key = "up" if gap > 0 else "down"
        s = stats[key]
        s[0] += 1
        s[2] += abs(gap)
        if (key == "up" and l <= prev) or (key == "down" and h >= prev):
            s[1] += 1
    out = {"state": "ok", "threshold_pct": threshold_pct}
    for key, (n, filled, tot) in stats.items():
        if n < min_sample:
            out[key] = {"state": "insufficient_sample", "n": n}
        else:
            out[key] = {"state": "ok", "n": n, "fill_rate_pct": round(filled / n * 100, 2),
                        "fill_rate_wilson_low_pct": wilson_low_pct(filled, n), "avg_gap_pct": round(tot / n, 3)}
    return out
