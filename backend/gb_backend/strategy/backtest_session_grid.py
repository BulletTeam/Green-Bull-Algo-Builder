"""Exact paired exchange session geometry, separate from Backtest admission.

Reviewed calendars define the timestamps; a nominal 375-minute assumption
must not turn a shortened or Muhurat session into missing data. This planning
metadata does not certify candle presence or expand the existing shared
engine/snapshot geometry. Until those consumers support non-nominal sessions,
only the legacy continuous equity grid is executable. A later F&O close can
be explicitly projected onto that equity grid, never silently relabelled.
"""
from dataclasses import dataclass
from datetime import date
from typing import Optional

from gb_backend.market_data.chart_sessions import reviewed_calendar_day


EPOCH = date(1970, 1, 1)
NOMINAL_SPANS = ((9 * 60 + 15, 15 * 60 + 30),)


def _spans(spans):
    if type(spans) not in (list, tuple) or len(spans) > 12:
        raise ValueError("invalid reviewed session geometry")
    result = []
    for item in spans:
        if (type(item) not in (tuple, list) or len(item) != 2
                or any(type(x) is not int for x in item)
                or not 0 <= item[0] < item[1] < 1440
                or (result and result[-1][1] > item[0])):
            raise ValueError("invalid reviewed session geometry")
        result.append(tuple(item))
    return tuple(result)


def wall_minutes(day, spans):
    """Yield exact wall-minute identities, retaining breaks and actual times."""
    if type(day) is not date:
        raise ValueError("invalid reviewed session date")
    origin = (day - EPOCH).days * 1440
    for start, stop in _spans(spans):
        yield from range(origin + start, origin + stop)


def _intersect(a, b):
    # Inputs are independently reviewed, ordered non-overlapping spans.
    # Preserve interval boundaries rather than merging distinct sessions.
    result = []
    for start, stop in a:
        for other_start, other_stop in b:
            left, right = max(start, other_start), min(stop, other_stop)
            if left < right:
                result.append((left, right))
    return tuple(result)


def _count(spans):
    return None if spans is None else sum(stop - start for start, stop in spans)


def _json_spans(spans):
    return None if spans is None else [list(pair) for pair in spans]


@dataclass(frozen=True)
class ReviewedSessionGrid:
    day: date
    equity_status: str
    derivative_status: str
    equity_spans: Optional[tuple]
    derivative_spans: Optional[tuple]
    common_spans: Optional[tuple]
    model_spans: tuple
    calendar_evidence: tuple
    state: str
    reason: Optional[str]

    @property
    def engine_supported(self):
        return self.state == "ready"

    @property
    def has_projection(self):
        return (self.engine_supported and self.derivative_spans != self.model_spans)

    def detail(self):
        """Explicit JSON receipt detail; no historical-data coverage claim."""
        return dict(date=self.day.isoformat(), geometry_state=self.state,
                    reason=self.reason, equity_status=self.equity_status,
                    derivative_status=self.derivative_status,
                    equity_spans=_json_spans(self.equity_spans),
                    derivative_spans=_json_spans(self.derivative_spans),
                    common_spans=_json_spans(self.common_spans),
                    model_spans=_json_spans(self.model_spans),
                    equity_expected_minutes=_count(self.equity_spans),
                    derivative_expected_minutes=_count(self.derivative_spans),
                    common_expected_minutes=_count(self.common_spans),
                    modeled_expected_minutes=_count(self.model_spans),
                    unmodeled_derivative_minutes=(
                        _count(self.derivative_spans) - _count(self.model_spans)
                        if self.has_projection else None),
                    calendar_evidence=list(self.calendar_evidence),
                    engine_supported=self.engine_supported,
                    coverage_verified=False)


def reviewed_pair(calendar, equity_segment, stamp):
    """Resolve both exact reviewed calendars before selecting a model grid.

    Closed/unknown/conflicting dates are distinct. Even with compatible
    non-nominal reviewed spans, the current long typed canonical fragments,
    snapshot codec, and shared engine all have nominal-session contracts.
    Deny that model admission explicitly, retaining the exact source grid.
    """
    if equity_segment not in ("NSE_EQ", "BSE_EQ"):
        raise ValueError("invalid reviewed equity segment")
    day = date.fromisoformat(stamp)
    if day.isoformat() != stamp:
        raise ValueError("invalid reviewed session date")
    eq = reviewed_calendar_day(calendar, equity_segment, stamp)
    fo = reviewed_calendar_day(calendar, equity_segment.replace("_EQ", "_FNO"), stamp)
    states = eq["status"], fo["status"]
    evidence = (eq.get("evidence_digest"), fo.get("evidence_digest"))
    a = None if eq["status"] == "unknown" else _spans(eq["spans"])
    b = None if fo["status"] == "unknown" else _spans(fo["spans"])
    common = None if a is None or b is None else _intersect(a, b)

    def result(state, reason=None, model=()):
        return ReviewedSessionGrid(day, *states, a, b, common, model,
                                   evidence, state, reason)

    if states == ("closed", "closed"):
        return result("closed")
    if "unknown" in states:
        return result("unavailable", "reviewed_calendar_unavailable")
    if states != ("open", "open"):
        return result("conflict", "reviewed_calendar_status_mismatch")
    # Existing model/strategy contract is exact equity 09:15–15:30.
    # F&O may officially continue after the equity close. No equity or
    # common-minute is lost; expose the distinct derivative geometry and
    # retain existing audited counts of raw option exclusions.
    if (a == NOMINAL_SPANS and len(b) == 1
            and b[0][0] == NOMINAL_SPANS[0][0]
            and b[0][1] >= NOMINAL_SPANS[0][1]):
        return result("ready", model=NOMINAL_SPANS)
    if a != b:
        # Exchanges can deliberately declare different segment hours, e.g.
        # equity's special session ends before F&O. Known overlapping spans
        # are not missing or contradictory source evidence. They are an
        # unsupported model geometry, with an explicitly calculable common
        # grid. Completely disjoint hours cannot form a paired session.
        if common:
            return result("engine_unsupported", "reviewed_different_segment_hours_engine_unsupported")
        return result("conflict", "reviewed_disjoint_segment_sessions")
    if len(a) > 1:
        return result("engine_unsupported", "reviewed_split_session_engine_unsupported")
    return result("engine_unsupported", "reviewed_non_nominal_session_engine_unsupported")
