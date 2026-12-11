"""Historical velocity across actual observed prices or valuation marks."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext

WINDOWS = (1, 5, 20)
CAP = 1000
_BPS = Decimal(10000)
_STEP = Decimal("0.0001")
_NUMERIC = re.compile(r"[0-9]+(?:[.][0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", re.ASCII)


def _stamp(value, resolution):
    if resolution == "minute":
        if type(value) is not int or not 946684800000 <= value <= 4102444800000 or value % 60000:
            raise ValueError("invalid observed minute")
        return value // 60000
    if not isinstance(value, str):
        raise ValueError("invalid observed day")
    stamp = date.fromisoformat(value)
    if stamp.isoformat() != value:
        raise ValueError("day must be canonical")
    return stamp.toordinal()


def _value(value):
    if type(value) not in (str, int, float, Decimal):
        raise ValueError("invalid observed value")
    raw = str(value)
    if len(raw) > 64 or _NUMERIC.fullmatch(raw) is None:
        raise ValueError("invalid observed value")
    try:
        n = Decimal(raw)
    except InvalidOperation:
        raise ValueError("invalid observed value") from None
    if not n.is_finite() or not Decimal("1e-12") <= n < Decimal("1e18"):
        raise ValueError("observed value outside bounds")
    return n


def _format(n):
    point = n.quantize(_STEP)
    return format(point if point else abs(point), "f")


def measure(points, *, resolution="day"):
    """Describe return per elapsed calendar unit. Never fill missing intervals.

    Each point is (ISO calendar day or UTC epoch-minute milliseconds, value).
    The 1/5/20 windows count observed intervals, not assumed sessions. A previous
    rate is computed only when an equally long observed window exists.
    """
    if resolution not in ("day", "minute") or not isinstance(points, (tuple, list)) or len(points) > CAP:
        raise ValueError("invalid speed series")
    timestamps, levels = [], []
    for point in points:
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            raise ValueError("invalid speed point")
        stamp = _stamp(point[0], resolution)
        if timestamps and stamp <= timestamps[-1]:
            raise ValueError("speed observations must be strictly ordered")
        timestamps.append(stamp)
        levels.append(_value(point[1]))
    report = dict(state="observed" if len(points) > 1 else "insufficient_observations",
                  basis="calendar_day" if resolution == "day" else "elapsed_minute",
                  observation_count=len(points), as_of=points[-1][0] if points else None,
                  forecast=False, annualized=False, execution_eligible=False, windows={}, recent_intervals=[])
    with localcontext() as context:
        context.prec = 48
        def interval(first, last):
            elapsed = timestamps[last] - timestamps[first]
            delta = levels[last] - levels[first]
            bps = _BPS * delta / levels[first]
            return elapsed, delta, bps, bps / elapsed
        last = len(points) - 1
        for end in range(max(1,last-19),last+1):
            elapsed, delta, bps, rate = interval(end-1,end)
            report["recent_intervals"].append(dict(start=points[end-1][0],end=points[end][0],
                elapsed_units=elapsed,value_change=_format(delta),bps_per_unit=_format(rate)))
        for window in WINDOWS:
            if last < window:
                report["windows"][str(window)] = None
                continue
            start = last - window
            elapsed, delta, bps, rate = interval(start, last)
            prior_rate = interval(start-window, start)[-1] if start >= window else None
            report["windows"][str(window)] = dict(
                start=points[start][0], end=points[last][0], observations=window + 1,
                elapsed_units=elapsed, value_change=_format(delta), return_bps=_format(bps),
                bps_per_unit=_format(rate),
                direction="up" if delta > 0 else "down" if delta < 0 else "flat",
                prior_bps_per_unit=_format(prior_rate) if prior_rate is not None else None,
                pace_change=_format(rate-prior_rate) if prior_rate is not None else None)
    return report
