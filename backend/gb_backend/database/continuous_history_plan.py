"""Bounded five-calendar-year admission proof for a future single replay.

This is deliberately not a trading or Backtest endpoint. Reader callbacks must
come from one authorized immutable snapshot, never from an HTTP request body.
Evidence pins exact regular sessions and exact contract-minute series. No replay
or result is produced here, and the existing Backtest limits are unchanged.
"""
from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Callable, Iterable

from .reference_plans import digest

HISTORY_PAGE_DAYS = 8
MAX_REQUIRED_SERIES = 32
REGULAR_MINUTES = tuple(range(555, 930))
_HEX = re.compile(r"[0-9a-f]{64}\Z")


class HistoryGap(ValueError):
    def __init__(self, day, reason):
        self.day = day.isoformat() if isinstance(day, date) else day
        self.reason = reason
        super().__init__(f"{self.day}: {reason}")


def _is_hash(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


@dataclass(frozen=True)
class ExactSeries:
    identity: str
    expiry: date
    right: str


@dataclass(frozen=True)
class Session:
    day: date
    equity_digest: str
    derivative_digest: str
    is_open: bool
    required_series: tuple[ExactSeries, ...]
    equity_spans: tuple[tuple[int, int], ...]
    derivative_spans: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class MinuteProof:
    """Local minutes from one immutable, independently verified archive slice."""
    minutes: tuple[int, ...]
    content_digest: str


@dataclass(frozen=True)
class SessionEvidence:
    day: date
    equity_digest: str
    derivative_digest: str
    spot: MinuteProof
    options: tuple[tuple[ExactSeries, MinuteProof], ...]


@dataclass(frozen=True)
class EvidencePage:
    snapshot_digest: str
    sessions: tuple[SessionEvidence, ...]


@dataclass(frozen=True)
class ContinuousHistoryPlan:
    first: date
    last: date
    snapshot_digest: str
    sessions: tuple[Session, ...]
    evidence_digest: str
    verified_pages: int

    @property
    def reviewed_open_count(self):
        return sum(row.is_open for row in self.sessions)


def _anniversary(day):
    # Leap day has no Feb 29 in the target ordinary year; use Feb 28.
    try:return day.replace(year=day.year+5)
    except ValueError:return day.replace(year=day.year+5,day=28)


def _minute_digest(proof, day):
    if (type(proof) is not MinuteProof or proof.minutes!=REGULAR_MINUTES or
            any(type(i) is not int for i in proof.minutes) or not _is_hash(proof.content_digest)):
        raise HistoryGap(day,"incomplete exact minute grid")
    return proof.content_digest


def seal_continuous_history(
    first: date, last: date, today: date, snapshot_digest: str,
    sessions: Iterable[Session],
    read_page: Callable[[str, tuple[Session, ...]], EvidencePage],
) -> ContinuousHistoryPlan:
    """Verify a complete window sequentially; trust no count-only coverage.

    `sessions` must be constructed from exact reviewed exchange rows and
    already resolved strategy contract identities, not calendar assumptions.
    `read_page` must pin the same snapshot on every read. Plan digest binds
    the requested range, session state, exchange evidence, contract/expiry
    identity and all input content digests without retaining candle pages.
    """
    if (any(type(d) is not date for d in (first,last,today)) or
            not date(1990,1,1)<=first<=last<today or first.year>9994 or
            last>=_anniversary(first) or not _is_hash(snapshot_digest)):
        raise ValueError("invalid completed five-year window or snapshot")
    expected=(last-first).days+1
    iterator=iter(sessions)
    plan=[]; batch=[]; page_count=0; open_count=0
    chain=digest(dict(version=1,first=first.isoformat(),last=last.isoformat(),snapshot=snapshot_digest))

    def verify_page():
        nonlocal chain,page_count
        requested=tuple(batch)
        result=read_page(snapshot_digest,requested)
        if (type(result) is not EvidencePage or result.snapshot_digest!=snapshot_digest or
                type(result.sessions) is not tuple or len(result.sessions)!=len(requested)):
            raise HistoryGap(requested[0].day,"wrong snapshot or incomplete coverage page")
        for wanted,actual in zip(requested,result.sessions):
            if (type(actual) is not SessionEvidence or actual.day!=wanted.day or
                    actual.equity_digest!=wanted.equity_digest or actual.derivative_digest!=wanted.derivative_digest):
                raise HistoryGap(wanted.day,"reviewed session evidence changed")
            if (type(actual.options) is not tuple or len(actual.options)!=len(wanted.required_series) or
                    any(type(pair) is not tuple or len(pair)!=2 for pair in actual.options)):
                raise HistoryGap(wanted.day,"missing exact option series")
            if tuple(item for item,_ in actual.options)!=wanted.required_series:
                raise HistoryGap(wanted.day,"option identity or expiry changed")
            chain=digest(dict(previous=chain,day=wanted.day.isoformat(),
                equity=wanted.equity_digest,fno=wanted.derivative_digest,
                spot=_minute_digest(actual.spot,wanted.day),
                options=[(contract.identity,contract.expiry.isoformat(),contract.right,
                          _minute_digest(proof,wanted.day)) for contract,proof in actual.options]))
        batch.clear()
        page_count+=1

    for i in range(expected):
        day=first+timedelta(days=i)
        row=next(iterator,None)
        if (type(row) is not Session or row.day!=day or type(row.is_open) is not bool or
                not _is_hash(row.equity_digest) or not _is_hash(row.derivative_digest) or
                type(row.required_series) is not tuple):
            raise HistoryGap(day,"missing or invalid reviewed calendar session")
        spans=((555,930),) if row.is_open else ()
        if any(type(v) is not tuple or v!=spans or any(type(w) is not tuple or
                    any(type(n) is not int for n in w) for w in v)
               for v in (row.equity_spans,row.derivative_spans)):
            raise HistoryGap(day,"unsupported or conflicting reviewed session")
        if row.is_open:
            series=row.required_series
            if (not 1<=len(series)<=MAX_REQUIRED_SERIES or any(
                    type(k) is not ExactSeries or not _is_hash(k.identity) or
                    type(k.expiry) is not date or not day<=k.expiry<today or
                    k.expiry>day+timedelta(days=45) or
                    k.right not in ("CE","PE") for k in series) or
                    len({k.identity for k in series})!=len(series) or
                    tuple(sorted(series,key=lambda k:k.identity))!=series):
                raise HistoryGap(day,"invalid exact strategy contract scope")
            open_count+=1
            batch.append(row)
        elif row.required_series:
            raise HistoryGap(day,"closed session has option requirements")
        else:
            # Pin closed sessions also; continuity never guesses weekends.
            chain=digest(dict(previous=chain,closed=day.isoformat(),
                              equity=row.equity_digest,fno=row.derivative_digest))
        plan.append(row)
        if len(batch)==HISTORY_PAGE_DAYS:verify_page()
    if next(iterator,None) is not None:raise HistoryGap(last,"extra calendar evidence")
    if batch:verify_page()
    if not open_count:raise HistoryGap(first,"no reviewed open sessions")
    return ContinuousHistoryPlan(first,last,snapshot_digest,tuple(plan),chain,page_count)
