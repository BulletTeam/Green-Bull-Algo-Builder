"""Research close series from aligned, canonical per-contract observations.

Each leg supplies its series_id, source, currency, interval_seconds and bars.
Times are integer Unix seconds. A caller selects one revision per timestamp.
The result covers only the union of supplied timestamps. It does not infer
sessions, backfill gaps or use independent leg highs/lows as basket extrema.
"""
from datetime import date
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext


def _number(value):
    if type(value) not in (str, int, float, Decimal) or len(str(value)) > 64:
        raise ValueError("invalid numeric value")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid numeric value") from exc
    if not result.is_finite() or result.copy_abs() > 10**18 or result.as_tuple().exponent < -18:
        raise ValueError("numeric value out of range")
    return result


def _text(value):
    if not value:
        return "0"
    digits = format(value, "f")
    return digits.rstrip("0").rstrip(".") if "." in digits else digits


def _bars(leg):
    rows = leg.get("bars")
    if not isinstance(rows, (list, tuple)) or len(rows) > 10000:
        raise ValueError("supply at most 10000 bars per leg")
    by_time = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid bar")
        ts, observed = row.get("ts"), row.get("observed_at")
        if type(ts) is not int or ts < 0 or ts in by_time:
            raise ValueError("invalid or duplicate observation timestamp")
        if type(observed) is not int or observed < ts:
            raise ValueError("invalid observation acquisition time")
        close = None if row.get("close") is None else _number(row["close"])
        if close is not None and close < 0:
            raise ValueError("negative source close")
        by_time[ts] = close, observed
    return by_time


def _source(leg, straddle):
    if not isinstance(leg, dict):
        raise ValueError("invalid series descriptor")
    keys = ("series_id", "source", "currency")
    if any(not isinstance(leg.get(k), str) or not leg[k].strip() for k in keys):
        raise ValueError("series identity, data source and currency are required")
    interval = leg.get("interval_seconds")
    if type(interval) is not int or interval <= 0:
        raise ValueError("positive interval required")
    source = {k: leg[k] for k in keys}
    source["interval_seconds"] = interval
    if straddle:
        expiry, underlying = leg.get("expiry"), leg.get("underlying_id")
        if not isinstance(expiry, str) or date.fromisoformat(expiry).isoformat() != expiry:
            raise ValueError("exact expiry required")
        strike = _number(leg.get("strike"))
        if strike <= 0 or not isinstance(underlying, str) or not underlying.strip() or leg.get("option_type") not in ("CE", "PE"):
            raise ValueError("exact option contract required")
        source.update(underlying_id=underlying, expiry=expiry, strike=_text(strike), option_type=leg["option_type"])
    return source


def build_synthetic_series(kind, legs, *, weights=None):
    """Build ratio (first/second), spread (first-second), straddle or weighted close."""
    if kind not in ("ratio", "spread", "straddle", "weighted") or not isinstance(legs, (list, tuple)):
        raise ValueError("unsupported series")
    if not 2 <= len(legs) <= 8 or (kind != "weighted" and len(legs) != 2):
        raise ValueError("invalid leg count")
    sources = [_source(leg, kind == "straddle") for leg in legs]
    ids = [s["series_id"] for s in sources]
    if len(set(ids)) != len(ids) or len({(s["interval_seconds"], s["currency"]) for s in sources}) != 1:
        raise ValueError("distinct compatible leg series required")
    if kind == "straddle":
        if ({s["option_type"] for s in sources} != {"CE", "PE"} or
                len({(s["underlying_id"], s["expiry"], s["strike"]) for s in sources}) != 1):
            raise ValueError("straddle requires a matched call and put")
    if kind == "weighted":
        if not isinstance(weights, (list, tuple)) or len(weights) != len(legs):
            raise ValueError("one signed weight per leg required")
        factors = [_number(v) for v in weights]
        if any(v == 0 for v in factors):
            raise ValueError("exclude zero-weight legs")
    else:
        if weights is not None:
            raise ValueError("custom weights require a weighted series")
        factors = [1, -1 if kind == "spread" else 1]
    index = [_bars(leg) for leg in legs]
    points, gaps = [], []
    # Isolate division precision, rounding and traps from the caller.
    with localcontext(Context(prec=80, rounding=ROUND_HALF_EVEN)):
        for ts in sorted(set().union(*index)):
            missing = [key for key, bars in zip(ids, index) if ts not in bars or bars[ts][0] is None]
            if missing:
                gaps.append({"ts": ts, "missing": missing})
                continue
            closes = [bars[ts][0] for bars in index]
            if kind == "ratio":
                if closes[1] == 0:
                    gaps.append({"ts": ts, "reason": "zero_denominator"})
                    continue
                value = closes[0] / closes[1]
            else:
                value = sum(price * factor for price, factor in zip(closes, factors))
            points.append({"ts": ts, "close": _text(value), "observed_at": [bars[ts][1] for bars in index]})
    return {"kind": kind, "sources": sources, "weights": [str(v) for v in factors] if kind != "ratio" else None,
            "unit": "ratio" if kind == "ratio" else sources[0]["currency"],
            "state": ("partial" if gaps else "available") if points else "unavailable",
            "points": points, "gaps": gaps, "execution_eligible": False}
