"""Build one full-window input to the existing historical Builder engine.

Internal worker input only. The caller owns authorization, source/contract
attestation and the reviewed-day plan. No route or coverage claims here.
Raw candle pages are not retained, and replay is never broken into sub-runs.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from math import isfinite
import re


PAGE_DAYS = 8
MAX_SPOT_ROWS = 750_000
MAX_OPTION_ROWS = 8_000_000
MAX_CONTRACTS = 20_000
MAX_PAGE_OPTION_ROWS = 200_000
_HEX = re.compile(r"[0-9a-f]{64}\Z")


class ReplayInputError(ValueError):
    """The bounded, reviewed replay input could not be assembled."""


@dataclass(frozen=True)
class Contract:
    series_id: str
    expiry: date
    right: str
    strike: Decimal
    lot: int


@dataclass(frozen=True)
class Session:
    day: date
    spot_spans: tuple
    option_spans: tuple  # (series_id, exact contract-session spans)
    reviewed_spot_only: bool = False  # caller has independently checked strategy/IV eligibility


@dataclass(frozen=True)
class Page:
    snapshot: str
    spot: dict  # day -> (wall-minute, open, high, low, close, volume)
    options: dict  # (day, series_id) -> same plus open interest


def _count(day, spans):
    end = -1
    rows = 0
    if type(spans) is not tuple:
        raise ReplayInputError(f"{day}: invalid minute spans")
    for span in spans:
        if type(span) is not tuple or len(span) != 2:
            raise ReplayInputError(f"{day}: invalid minute spans")
        a, b = span
        if type(a) is not int or type(b) is not int or not end < a < b <= 1440 or a < 0:
            raise ReplayInputError(f"{day}: invalid minute spans")
        rows += b-a
        end = b-1
    return rows


def _plan(engine, first, last, sessions, contracts):
    if (type(first) is not date or type(last) is not date or not date(1990,1,1) <= first <= last
            or (last-first).days >= 1827):
        raise ReplayInputError("invalid completed replay window")
    _anniversary_day = 28 if first.month == 2 and first.day == 29 else first.day
    if first.year > 9994 or last >= first.replace(year=first.year+5,day=_anniversary_day):
        raise ReplayInputError("replay window exceeds five calendar years")
    if type(contracts) is not tuple or len(contracts) > MAX_CONTRACTS:
        raise ReplayInputError("invalid contract inventory or budget")
    info, lots, keys = {}, {}, set()
    for c in contracts:
        if (type(c) is not Contract or type(c.series_id) is not str or not _HEX.fullmatch(c.series_id)
                or c.series_id in info or type(c.expiry) is not date or c.right not in ("CE","PE")
                or type(c.strike) is not Decimal or not c.strike.is_finite() or c.strike <= 0
                or type(c.lot) is not int or not 1 <= c.lot <= 100_000):
            raise ReplayInputError("invalid exact replay contract")
        strike = float(c.strike)
        expiry = engine.day_int(c.expiry.isoformat())
        key = (expiry,c.right,strike)
        if not isfinite(strike) or strike <= 0 or key in keys:
            raise ReplayInputError("ambiguous replay contract strike")
        if lots.setdefault(expiry,c.lot) != c.lot:
            raise ReplayInputError("exact consistent archived contract lots required")
        info[c.series_id] = (key,c.lot,c.expiry)
        keys.add(key)
    by_id = dict.fromkeys(info,0)
    spot_count = open_days = 0
    if type(sessions) is not tuple or len(sessions) != (last-first).days+1:
        raise ReplayInputError("reviewed calendar must cover the whole replay window")
    for i, s in enumerate(sessions):
        day = first+timedelta(days=i)
        if (type(s) is not Session or s.day != day or type(s.option_spans) is not tuple
                or type(s.reviewed_spot_only) is not bool):
            raise ReplayInputError(f"{day}: missing reviewed session")
        n = _count(day,s.spot_spans)
        if not n:
            if s.option_spans or s.reviewed_spot_only:
                raise ReplayInputError(f"{day}: closed session has options")
            continue
        if not s.option_spans and not s.reviewed_spot_only:
            raise ReplayInputError(f"{day}: no exact strategy contracts")
        if s.option_spans and s.reviewed_spot_only:
            raise ReplayInputError(f"{day}: conflicting spot-only session attestation")
        spot_count += n
        open_days += 1
        seen = set()
        for pair in s.option_spans:
            if type(pair) is not tuple or len(pair)!=2:
                raise ReplayInputError(f"{day}: invalid option schedule")
            sid,spans=pair
            if (type(sid) is not str or sid in seen or sid not in info or info[sid][2] < day
                    or not (nopt:=_count(day,spans))):
                raise ReplayInputError(f"{day}: invalid option schedule")
            seen.add(sid)
            by_id[sid]+=nopt
    if any(n==0 for n in by_id.values()) or not open_days:
        raise ReplayInputError("no reviewed open sessions or unused contract inventory")
    if spot_count>MAX_SPOT_ROWS or sum(by_id.values())>MAX_OPTION_ROWS:
        raise ReplayInputError("replay input exceeds candle budget")
    return info,lots,spot_count,by_id


def _allocate(np, n, k):
    return (np.empty(n,dtype="int64"),*(np.empty(n,dtype="float64") for _ in range(k-1)))


def _copy(np, columns, offset, source, day, spans, series):
    n = _count(day,spans)
    message = f"{day}: incomplete or invalid exact {series} candles"
    if type(source) is not tuple or len(source)!=len(columns):
        raise ReplayInputError(message)
    # Bound before coercion so a surplus input cannot force an allocation.
    if any(type(v) is not np.ndarray or v.ndim!=1 or len(v)!=n for v in source):
        raise ReplayInputError(message)
    t, o, h, l, c, *counts = source
    if t.dtype!=np.dtype("int64") or any(v.dtype!=np.dtype("float64") for v in source[1:]):
        raise ReplayInputError(message)
    pos=0
    base=(day.toordinal()-719163)*1440
    for a,b in spans:
        if not np.array_equal(t[pos:pos+b-a],np.arange(base+a,base+b,dtype="int64")):
            raise ReplayInputError(message)
        pos+=b-a
    if (any(not np.all(np.isfinite(v) & (v>0)) for v in (o,h,l,c))
            or np.any((l>o)|(l>c)|(h<o)|(h<c))):
        raise ReplayInputError(message)
    for v in counts:
        known=v[~np.isnan(v)]
        if np.any(~np.isfinite(known) | (known<0) | (known>2**53) | (known!=np.floor(known))):
            raise ReplayInputError(message)
    for dest, src in zip(columns,source):
        dest[offset:offset+n]=src
    return offset+n


def assemble(engine, first, last, sessions, contracts, snapshot, read_page):
    """Assemble immutable engine columns from one authorized, pinned reader.

    `read_page(snapshot, tuple[Session])` must stream bounded pages of canonical
    broker/archive evidence already associated with the supplied contract IDs
    and decimals. Counts that cannot be represented exactly use NaN upstream.
    """
    if type(snapshot) is not str or not _HEX.fullmatch(snapshot):
        raise ReplayInputError("invalid replay snapshot")
    info,lots,spot_n,by_id=_plan(engine,first,last,sessions,contracts)
    np=engine.np
    opened=[s for s in sessions if s.spot_spans]
    for i in range(0,len(opened),PAGE_DAYS):
        # Complete validation precedes even the first archive read.
        if sum(_count(s.day,spans) for s in opened[i:i+PAGE_DAYS] for _,spans in s.option_spans)>MAX_PAGE_OPTION_ROWS:
            raise ReplayInputError("replay page exceeds option candle budget")
    columns=_allocate(np,spot_n,6)
    series={sid:_allocate(np,n,7) for sid,n in by_id.items()}
    offsets=dict.fromkeys(series,0)
    pos=0
    for i in range(0,len(opened),PAGE_DAYS):
        requested=tuple(opened[i:i+PAGE_DAYS])
        page=read_page(snapshot,requested)
        if (type(page) is not Page or page.snapshot!=snapshot or type(page.spot) is not dict
                or type(page.options) is not dict or page.spot.keys()!={s.day for s in requested}
                or page.options.keys()!={(s.day,sid) for s in requested for sid,_ in s.option_spans}):
            raise ReplayInputError(f"{requested[0].day}: wrong snapshot or incomplete candle page")
        for item in requested:
            day=item.day
            pos=_copy(np,columns,pos,page.spot[day],day,item.spot_spans,"spot")
            for sid,spans in item.option_spans:
                offsets[sid]=_copy(np,series[sid],offsets[sid],page.options[day,sid],day,spans,"option")
        del page
    D=engine.Data()
    D._bars,D._cache,D.opt,D.opt_liq,D.opt_contract_lot,D.strikes,D.exp_range={},{},{},{},{},{},{}
    D.t,D.o,D.h,D.l,D.c,D.v=columns
    for sid,data in series.items():
        key,lot,_=info[sid]
        D.opt[key]=data[:5]
        D.opt_liq[key]=(data[5],data[6],1)
        D.opt_contract_lot[key]=lot
        expiry=key[0]
        ends=(int(data[0][0]),int(data[0][-1]))
        old=D.exp_range.get(expiry,ends)
        D.exp_range[expiry]=min(ends[0],old[0]),max(ends[1],old[1])
    D.exp_lot=lots
    for column in (*columns,*(v for data in series.values() for v in data)):
        column.setflags(write=False)
    engine._spot_finish(D,lambda *args:None,view=True)
    D.base=1
    engine._opt_finish(D,lambda *args:None)
    return D


def replay(engine, settings, first, last, sessions, contracts, snapshot, read_page):
    """Call the same Builder engine once with the entire exact input grid."""
    from copy import deepcopy

    raw=deepcopy(settings)
    for field,day in (("from",first),("to",last)):
        setting=raw["general"].get(field)
        if setting:
            bound=date.fromisoformat(setting)
            if (field=="from" and day<bound) or (field=="to" and day>bound):
                raise ReplayInputError("requested history outside saved strategy date bounds")
    D=assemble(engine,first,last,sessions,contracts,snapshot,read_page)
    raw["general"].update({"from":first.isoformat(),"to":last.isoformat()})
    if not engine.RUN_LOCK.acquire(blocking=False):
        raise ReplayInputError("Builder engine busy")
    previous=engine.BASE_TF
    old_src,old_adv=dict(engine.SRC_CACHE),dict(engine.ADV_CACHE)
    try:
        engine.BASE_TF=1
        return engine.clean(engine.backtest(D,raw))
    finally:
        engine.BASE_TF=previous
        for cache,old in ((engine.SRC_CACHE,old_src),(engine.ADV_CACHE,old_adv)):
            cache.clear()
            cache.update(old)
        engine.RUN_LOCK.release()
