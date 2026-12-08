"""Swing highs/lows and clustered support/resistance with no look-ahead.

A swing at bar i needs n bars on each side, so it is only reported once bar
i+n exists. Ties are not swings. Levels cluster prices within a % tolerance.
"""
MAX_BARS = 10000
MAX_WIDTH = 250
MIN_PRICE = 1e-8
MAX_PRICE = 1e12


def _price(x):
    return type(x) in (int,float) and MIN_PRICE <= x < MAX_PRICE


def _ok(bars):
    if not isinstance(bars,(list,tuple)) or len(bars)>MAX_BARS:
        return False
    for b in bars:
        if (not isinstance(b,(tuple,list)) or len(b)<3
                or not all(_price(x) for x in b[:3])
                or not b[1]<=b[2]<=b[0]):
            return False
    return True


def swings(bars, n=2):
    """bars: [(high, low, close)]. Returns [(index, 'high'|'low', price)] confirmed by n later bars."""
    if not _ok(bars) or not isinstance(n, int) or isinstance(n, bool) or not 1<=n<=MAX_WIDTH:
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
    if type(tol_pct) not in (int,float) or not 0<=tol_pct<=100:
        raise ValueError('invalid clustering tolerance')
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
            "confirmed_index": c["last_index"] + n,
            "kind": "resistance" if c["_mean"] > last else "support"} for c in clusters]
    res.sort(key=lambda r: abs(r["price"] - last))
    return {"state": "ok", "last_close": last, "levels": res}
