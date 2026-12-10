"""Swing highs/lows and clustered support/resistance with no look-ahead.

A swing at bar i needs n bars on each side, so it is only reported once bar
i+n exists. Ties are not swings. Levels cluster prices within a % tolerance.
"""
import math


def _ok(bars):
    for b in bars or []:
        if (not isinstance(b, (tuple, list)) or len(b) < 3
                or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in b[:3])
                or b[0] < b[1]):
            return False
    return True


def swings(bars, n=2):
    """bars: [(high, low, close)]. Returns [(index, 'high'|'low', price)] confirmed by n later bars."""
    if not _ok(bars) or not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ValueError("invalid bars or swing width")
    out = []
    for i in range(n, len(bars) - n):
        hi, lo = bars[i][0], bars[i][1]
        around = [j for j in range(i - n, i + n + 1) if j != i]
        if all(hi > bars[j][0] for j in around):
            out.append((i, "high", hi))
        if all(lo < bars[j][1] for j in around):
            out.append((i, "low", lo))
    return out


def levels(bars, n=2, tol_pct=0.5):
    """Cluster swing prices; return levels sorted by distance from the last close."""
    sw = swings(bars, n)
    if not sw:
        return {"state": "no_swings", "levels": []}
    last = bars[-1][2]
    clusters = []
    for idx, _, price in sorted(sw, key=lambda s: s[2]):
        if clusters and abs(price - clusters[-1]["_mean"]) / clusters[-1]["_mean"] * 100 <= tol_pct:
            c = clusters[-1]
            c["_prices"].append(price)
            c["_mean"] = sum(c["_prices"]) / len(c["_prices"])
            c["last_index"] = max(c["last_index"], idx)
        else:
            clusters.append({"_prices": [price], "_mean": price, "last_index": idx})
    res = [{"price": round(c["_mean"], 4), "touches": len(c["_prices"]), "last_index": c["last_index"],
            "kind": "resistance" if c["_mean"] > last else "support"} for c in clusters]
    res.sort(key=lambda r: abs(r["price"] - last))
    return {"state": "ok", "last_close": last, "levels": res}
