"""Deterministic research-only synthetic candles from already authorized archive legs.

A candle combines exact shared interval starts. Source highs and lows give a
conservative price envelope, not synchronized observed trades or fills.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
import re

MAX_LEGS = 8
MAX_BARS_PER_LEG = 4096
MAX_PRICE = Decimal("1000000000000")
_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._: &/-]{0,95}", re.ASCII)
_NUMBER = re.compile(r"-?[0-9]{1,15}(?:\.[0-9]{1,12})?", re.ASCII)
_FIELDS = ("open", "high", "low", "close")


def _tag(value):
    if type(value) is not str or not _TAG.fullmatch(value):
        raise ValueError("invalid synthetic series identity")
    return value


def _number(value, *, maximum, signed=False):
    if type(value) not in (str, int, Decimal) or len(str(value)) > 30:
        raise ValueError("synthetic values require bounded exact decimals")
    raw = str(value)
    if not _NUMBER.fullmatch(raw):
        raise ValueError("invalid synthetic decimal")
    num = Decimal(raw)
    if abs(num) > maximum or (num < 0 and not signed):
        raise ValueError("synthetic decimal outside supported range")
    return num


def _iso_stamp(value):
    if type(value) is not str or not 19 <= len(value) <= 40:
        raise ValueError("synthetic evidence requires a timezone-aware timestamp")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("synthetic evidence requires a timezone-aware timestamp")
    return stamp.astimezone(timezone.utc)


def _text(value):
    if not value:
        return "0"
    raw = format(value, "f")
    return raw.rstrip("0").rstrip(".") if "." in raw else raw


def _contract(value):
    if type(value) is not dict or set(value) != {"underlying", "expiry", "strike", "option_type"}:
        raise ValueError("a straddle requires exact option identities")
    if value["option_type"] not in ("CE", "PE"):
        raise ValueError("invalid option side")
    expiry = value["expiry"]
    if type(expiry) is not str or len(expiry) != 10 or date.fromisoformat(expiry).isoformat() != expiry:
        raise ValueError("invalid option expiry")
    strike = _number(value["strike"], maximum=MAX_PRICE)
    if not strike:
        raise ValueError("invalid option strike")
    return (_tag(value["underlying"]), expiry, strike, value["option_type"])


def _read_leg(leg, cutoff):
    keys = {"series_id", "source", "interval_minutes", "bars"}
    if type(leg) is not dict or not keys <= set(leg) <= keys | {"contract"}:
        raise ValueError("invalid synthetic leg")
    series_id, source = _tag(leg["series_id"]), _tag(leg["source"])
    period, bars = leg["interval_minutes"], leg["bars"]
    if type(period) is not int or not 1 <= period <= 1440 or type(bars) is not list or len(bars) > MAX_BARS_PER_LEG:
        raise ValueError("invalid interval or synthetic input size")
    contract = _contract(leg["contract"]) if "contract" in leg else None
    previous = None
    all_timestamps, available = set(), {}
    for bar in bars:
        if type(bar) is not dict or set(bar) != {*_FIELDS, "ts", "observed_at"}:
            raise ValueError("invalid synthetic candle")
        ts = bar["ts"]
        if type(ts) is not int or not 0 < ts < 4133980800 or (previous is not None and ts-previous < period*60):
            raise ValueError("synthetic candles must be ordered, unique and non-overlapping")
        previous = ts
        stamp = _iso_stamp(bar["observed_at"])
        closed = datetime.fromtimestamp(ts + period*60, timezone.utc)
        if stamp < closed:
            raise ValueError("observation precedes the close of its source bar")
        o,h,l,c = (_number(bar[k],maximum=MAX_PRICE) for k in _FIELDS)
        if l > min(o,c) or h < max(o,c):
            raise ValueError("invalid source candle range")
        all_timestamps.add(ts)
        if cutoff is None or stamp <= cutoff:
            available[ts] = (o,h,l,c,stamp.isoformat())
    return (series_id, source, period, contract, all_timestamps, available)


def build_series(legs, *, mode, weights=None, as_of=None):
    """Build a spread, ratio, matched CE+PE straddle, or weighted synthetic series.

    Input legs and their acquisition timestamps must have been selected and
    authorized by the caller. Missing/stale legs and division by zero yield
    gaps, without forward filling or dropping the coverage warning.
    """
    if type(legs) is not list or not 2 <= len(legs) <= MAX_LEGS or mode not in ("spread", "ratio", "straddle", "weighted"):
        raise ValueError("invalid synthetic mode or leg count")
    if mode != "weighted" and len(legs) != 2:
        raise ValueError("a spread, ratio or straddle requires two legs")
    if mode == "weighted":
        if type(weights) is not list or len(weights) != len(legs):
            raise ValueError("every synthetic leg requires one signed weight")
        coeff = [_number(w, maximum=Decimal("1000000"), signed=True) for w in weights]
        if not all(coeff):
            raise ValueError("zero weights are not synthetic legs")
    elif weights is not None:
        raise ValueError("custom weights are only allowed for a weighted series")
    else:
        coeff = [Decimal(1), Decimal(-1 if mode == "spread" else 1)]
    cutoff = _iso_stamp(as_of) if as_of is not None else None
    inputs = [_read_leg(leg,cutoff) for leg in legs]
    if len({leg[0] for leg in inputs}) != len(inputs) or len({leg[2] for leg in inputs}) != 1:
        raise ValueError("synthetic legs must be distinct and use the same interval")
    if mode == "straddle":
        a,b = (leg[3] for leg in inputs)
        if a is None or b is None or a[:3]!=b[:3] or {a[3],b[3]}!={"CE","PE"}:
            raise ValueError("straddles require matching expiry, strike and complementary option sides")
    observed = set().union(*(leg[4] for leg in inputs))
    eligible = set().union(*(set(leg[5]) for leg in inputs))
    common = set.intersection(*(set(leg[5]) for leg in inputs))
    missing = len(eligible-common)
    excluded = len(observed-eligible)
    zero = 0
    rows = []
    with localcontext() as ctx:
        ctx.prec = 50
        for ts in sorted(common):
            aligned = [leg[5][ts] for leg in inputs]
            if mode == "ratio":
                n,d = aligned
                if not all(d[i]>0 for i in (0,1,2,3)):
                    zero += 1
                    continue
                o,c,lo,hi = n[0]/d[0],n[3]/d[3],n[2]/d[1],n[1]/d[2]
            else:
                o=sum(q*bar[0] for q,bar in zip(coeff,aligned))
                c=sum(q*bar[3] for q,bar in zip(coeff,aligned))
                lo=sum(q*bar[2 if q>0 else 1] for q,bar in zip(coeff,aligned))
                hi=sum(q*bar[1 if q>0 else 2] for q,bar in zip(coeff,aligned))
            rows.append(dict(ts=ts,open=_text(o),close=_text(c),low_bound=_text(lo),high_bound=_text(hi),
                             source_observed_at=[bar[4] for bar in aligned]))
    return dict(state="unavailable" if not rows else "partial" if missing or excluded or zero else "aligned",
                operation=mode, interval_minutes=inputs[0][2], as_of=cutoff.isoformat() if cutoff else None,
                extrema="conservative_envelope_not_observed_high_low",
                missing_intervals=missing, cutoff_excluded_intervals=excluded, zero_denominator_intervals=zero,
                sources=[dict(series_id=leg[0],source=leg[1]) for leg in inputs],
                weights=[_text(w) for w in coeff] if mode!="ratio" else None,
                bars=rows, live=False, execution_eligible=False)
