"""Implied-volatility rank, percentile and term slope from supplied IV history.

No default history length is assumed: short or invalid history returns an
explicit state instead of a number.
"""
import math

MIN_HISTORY = 60


def _clean(xs):
    out = []
    for x in xs or []:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0:
            return None
        out.append(float(x))
    return out


def iv_rank_percentile(history, current, min_history=MIN_HISTORY):
    h, c = _clean(history), _clean([current])
    if h is None or c is None:
        return {"state": "invalid_input", "rank": None, "percentile": None}
    if len(h) < min_history:
        return {"state": "insufficient_history", "rank": None, "percentile": None, "n": len(h)}
    lo, hi, cur = min(h), max(h), c[0]
    rank = None if hi == lo else round(min(max((cur - lo) / (hi - lo), 0.0), 1.0) * 100, 2)
    pct = round(sum(1 for v in h if v < cur) / len(h) * 100, 2)
    return {"state": "ok", "rank": rank, "percentile": pct, "n": len(h), "low": lo, "high": hi,
            "outside_range": cur < lo or cur > hi}


def term_slope(points, flat_tol_pct=1.0):
    """points: [(days_to_expiry, iv)]. Compares nearest and farthest expiry."""
    pts = []
    for p in points or []:
        try:
            d, v = p
        except (TypeError, ValueError):
            return {"state": "invalid_input", "shape": None}
        if _clean([v]) is None or isinstance(d, bool) or not isinstance(d, (int, float)) or d <= 0:
            return {"state": "invalid_input", "shape": None}
        pts.append((float(d), float(v)))
    if len({d for d, _ in pts}) < 2:
        return {"state": "insufficient", "shape": None}
    pts.sort()
    near, far = pts[0], pts[-1]
    rel = (far[1] - near[1]) / near[1] * 100
    shape = "flat" if abs(rel) <= flat_tol_pct else "contango" if rel > 0 else "backwardation"
    return {"state": "ok", "shape": shape, "far_minus_near_pct": round(rel, 2),
            "near_days": near[0], "far_days": far[0]}
