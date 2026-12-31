"""Descriptive equal-observation sequence shape matching for the stored scanner.

No model prediction, interpolation of missing market observations, pixel OCR,
execution or claim of verified exchange-session coverage.
"""
from decimal import Decimal, DecimalException, localcontext
from datetime import date

MIN_POINTS = 4
MAX_POINTS = 60
LIMIT = Decimal("1e12")
METHOD = "minmax_mean_absolute_distance_v1"


def _number(value):
    if type(value) not in (str, int, float) or len(str(value)) > 48:
        raise ValueError("invalid pattern point")
    try:
        d = Decimal(str(value))
    except DecimalException:
        raise ValueError("invalid pattern point") from None
    if not d.is_finite() or abs(d) > LIMIT or (d and d.adjusted() < -12):
        raise ValueError("invalid pattern point")
    return d


def validate_pattern(obj):
    if set(obj) != {"pattern", "offset"} or type(obj["offset"]) is not int or not 0 <= obj["offset"] <= 10:
        raise ValueError("invalid pattern operand")
    points = obj["pattern"]
    if not isinstance(points, list) or not MIN_POINTS <= len(points) <= MAX_POINTS:
        raise ValueError("pattern requires 4–60 numeric observations")
    return dict(pattern=[str(_number(x)) for x in points], offset=obj["offset"])


def normalized(values):
    lo, hi = min(values), max(values)
    return [(v-lo)/(hi-lo) for v in values] if hi != lo else [Decimal(0)]*len(values)


def pattern_distance(rows, operand, shift=0):
    """Distance 0..1 between independently scaled query and latest equal-size window.

    Missing samples or invalid chronology return unknown, not a negative match.
    A flat sequence has no rise/fall information and is mapped to zeros.
    """
    n = len(operand["pattern"])
    end = len(rows)-operand["offset"]-shift
    if end < n:
        return None
    window = rows[end-n:end]
    try:
        days = [date.fromisoformat(r["day"]) for r in window]
        if days != sorted(set(days)):
            return None
        values = [_number(r["close"]) for r in window]
        if any(v <= 0 for v in values):
            return None
        with localcontext() as ctx:
            ctx.prec = 40
            query = normalized([_number(v) for v in operand["pattern"]])
            actual = normalized(values)
            return format(sum(abs(a-b) for a,b in zip(query,actual))/n, ".12f")
    except (ValueError, TypeError, KeyError, DecimalException):
        return None


def window_evidence(rows, operand):
    """Bind the actual candidate window, without echoing every input bar."""
    from .research_evidence import canonical
    n = len(operand["pattern"])
    end = max(0,len(rows)-operand["offset"])
    window = rows[max(0,end-n):end]
    return dict(method=METHOD,requested_observations=n,available_observations=len(window),
        first_day=window[0]["day"] if window else None,
        last_day=window[-1]["day"] if window else None,
        candidate_sha256=canonical(window)[1],session_coverage_verified=False,
        distance_min="0",distance_max="1")
