"""Bounded one-run Backtest across the same exact shared Builder archive."""
from collections import Counter, defaultdict
from datetime import timedelta
from time import monotonic

from . import builder_history as h
from .market_inspector import INDEX_SEGMENTS, calendar_rows
from .reference_plans import digest
from ..market_data.chart_sessions import reviewed_calendar_day


PAGE_DAYS = 8
MAX_CALENDAR_DAYS = 1827
MAX_SPOT_ROWS = 500_000
MAX_OPTION_ROWS = 1_200_000
MAX_CONTRACTS = 5000
READ_SECONDS = 35
_REGULAR = [[555,930]]


def _calendar(conn, instrument, first, last):
    tested=calendar_rows(conn,first.isoformat(),last.isoformat())
    segment=INDEX_SEGMENTS[instrument]
    days,witness,gaps=set(),{},[]
    for i in range((last-first).days+1):
        day=first+timedelta(days=i); stamp=day.isoformat()
        equity,fno=(reviewed_calendar_day(tested,name,stamp)
                    for name in (segment,segment.replace("_EQ","_FNO")))
        witness[stamp]=[equity["evidence_digest"],fno["evidence_digest"]]
        pair=equity["status"],fno["status"]
        if pair==("closed","closed"):continue
        if "unknown" in pair:
            gaps.append(dict(date=stamp,reason="reviewed_calendar_unavailable"))
        elif pair!=("open","open") or equity["spans"]!=_REGULAR or fno["spans"]!=_REGULAR:
            gaps.append(dict(date=stamp,reason="unsupported_or_conflicting_session"))
        else:
            days.add(day)
    return days,witness,gaps


def _one_complete_spot_source(conn, instrument, first, last, days):
    lo,hi=h.wall_bounds(first,last)
    # Count only minutes inside the already reviewed regular session. The
    # archive may also hold valid pre-/post-session bars, which are not input
    # to this replay. The storage PK guarantees one bar per source/minute.
    observed=h.q(conn,"""SELECT source,minute / 1440 AS day,count(*) AS n
        FROM gb_market.index_minute_bars
        WHERE instrument=:instrument AND source IN (:canonical,:legacy)
          AND minute>=:lo AND minute<:hi
          AND minute / 1440=ANY(CAST(:days AS integer[]))
          AND minute % 1440 BETWEEN 555 AND 929
        GROUP BY source,minute / 1440""",instrument=instrument,canonical=h.UPSTOX_SOURCE,
        legacy=h.SOURCE,lo=lo,hi=hi,days=sorted((d-h.EPOCH).days for d in days)).mappings().all()
    by={(x["source"],x["day"]):x["n"] for x in observed}
    gaps={}
    for source in (h.UPSTOX_SOURCE,h.SOURCE):
        bad=[]
        for day in sorted(days):
            n=by.get((source,(day-h.EPOCH).days),0)
            if n!=375:
                bad.append(dict(date=day.isoformat(),reason="missing_archived_spot_minutes",
                    missing_minutes=max(0,375-n)))
        if not bad:return source,[]
        gaps[source]=bad
    best=min(gaps,key=lambda s:len(gaps[s]))
    return best,gaps[best]


def _required_option_gaps(data, rights):
    by={r["series_id"]:r["option_type"] for r in data["contracts"]}
    counts=Counter((r["trade_day"],r["series_id"]) for r in data["options"])
    sides=defaultdict(set)
    for (day,sid),count in counts.items():
        if count==375:sides[day].add(by[sid])
    partial={day for (day,_),count in counts.items() if count!=375}
    gaps=[]
    for day in sorted({d for d,_ in counts}):
        if not rights.issubset(sides[day]):
            gaps.append(dict(date=day,reason="missing_complete_archived_option_side"))
        elif day in partial:
            gaps.append(dict(date=day,reason="incomplete_exact_option_minutes"))
    return gaps


def assemble(pool,scope,first,last,today,normalized,engine):
    """Page raw candles within one repeatable read; preserve one engine state."""
    if pool.service!="reader":raise ValueError("market reader required")
    scope=dict(scope,spot_source=None,option_archive="upstox_option")
    def fail(state,gaps=()):
        counts=Counter(x["reason"] for x in gaps)
        return None,set(),dict(scope=scope,state=state,gaps=list(gaps[:12]),gap_total=len(gaps),
            gap_counts=dict(counts),spot_rows=0,option_rows=0,calendar_verified=False,
            coverage_verified=False,live=False,execution_eligible=False)
    rights={leg["opt"] for c in normalized["cases"] if c["on"] for leg in c["legs"]}
    if not rights or not rights.issubset({"CE","PE"}):
        return fail("history_unavailable")
    deadline=monotonic()+READ_SECONDS
    np=engine.np
    total_spot=total_opt=0
    spot_chunks=[];options=defaultdict(list);liquidity=defaultdict(list)
    lots={};key_lots={};expiry_dates=set();seen_keys={};pages=[]
    with pool.transaction() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.exec_driver_sql("SET LOCAL statement_timeout = '6s'")
        days,witness,gaps=_calendar(conn,scope["instrument"],first,last)
        if gaps:return fail("history_unavailable",gaps)
        if not days:return fail("no_reviewed_open_sessions")
        if len(days)*375>MAX_SPOT_ROWS:return fail("whole_backtest_resource_limit")
        source,gaps=_one_complete_spot_source(conn,scope["instrument"],first,last,days)
        scope["spot_source"]=source
        if gaps:return fail("history_unavailable",gaps)
        for i in range(0,(last-first).days+1,PAGE_DAYS):
            if monotonic()>=deadline:return fail("whole_backtest_resource_limit")
            lo=first+timedelta(days=i);hi=min(last,lo+timedelta(days=PAGE_DAYS-1))
            if not any(lo<=day<=hi for day in days):continue
            requested=dict(instrument=scope["instrument"],first=lo.isoformat(),last=hi.isoformat())
            data,page=h._automatic_history(pool,requested,lo,hi,today,snapshot_conn=conn,
                                            pinned_spot_source=source)
            if data is None:return fail(page["state"],page.get("gaps",[]))
            if page["scope"]["spot_source"]!=source or not page["calendar_verified"]:
                return fail("archive_continuity_unavailable")
            gaps=_required_option_gaps(data,rights)
            if gaps:return fail("history_unavailable",gaps)
            total_spot+=len(data["spot"]);total_opt+=len(data["options"])
            if total_spot>MAX_SPOT_ROWS or total_opt>MAX_OPTION_ROWS:
                return fail("whole_backtest_resource_limit")
            sid={}
            for row in data["contracts"]:
                key=(engine.day_int(row["expiry"]),row["option_type"],float(row["strike"]))
                previous=seen_keys.setdefault(key,row["series_id"])
                if previous!=row["series_id"]:return fail("archive_continuity_unavailable")
                sid[row["series_id"]]=key[0]
            if len(seen_keys)>MAX_CONTRACTS:return fail("whole_backtest_resource_limit")
            expiry_dates.update((sid[r["series_id"]],r["trade_day"]) for r in data["options"])
            D=h.builder_input(data,engine)
            spot_chunks.append((D.t,D.o,D.h,D.l,D.c,D.v))
            for expiry,lot in D.exp_lot.items():
                if lots.setdefault(expiry,lot)!=lot:return fail("archive_continuity_unavailable")
            for key,columns in D.opt.items():
                lot=D.opt_contract_lot.get(key)
                if lot is None or D.exp_lot.get(key[0])!=lot or key_lots.setdefault(key,lot)!=lot:
                    return fail("archive_continuity_unavailable")
                if options[key] and options[key][-1][0][-1]>=columns[0][0]:
                    return fail("archive_continuity_unavailable")
                options[key].append(columns)
                liquidity[key].append(D.opt_liq[key][:2])
            pages.append(dict(first=lo.isoformat(),last=hi.isoformat(),digest=page["dataset_sha256"]))
            del data,D
    if total_spot!=len(days)*375 or not options:
        return fail("archive_continuity_unavailable")
    def concatenate(chunks):
        result=tuple(np.concatenate(col) if len(col)>1 else col[0] for col in zip(*chunks))
        for column in result:column.setflags(write=False)
        return result
    D=engine.Data()
    D.t,D.o,D.h,D.l,D.c,D.v=concatenate(spot_chunks)
    D._bars,D._cache,D.strikes,D.exp_range={},{},{},{}
    D.expiries=[]
    D.opt={key:concatenate(chunks) for key,chunks in options.items()}
    D.opt_liq={key:(*concatenate(chunks),1) for key,chunks in liquidity.items()}
    D.opt_contract_lot,D.exp_lot=key_lots,lots
    for (exp,_,_),cols in D.opt.items():
        a,b=int(cols[0][0]),int(cols[0][-1])
        prior=D.exp_range.get(exp,(a,b))
        D.exp_range[exp]=(min(a,prior[0]),max(b,prior[1]))
    engine._spot_finish(D,lambda *_:None,view=True)
    D.base=1
    engine._opt_finish(D,lambda *_:None)
    spot_policy="independently_reviewed_regular_session_only"
    receipt=dict(scope=scope,state="stored_history",gaps=[],gap_total=0,spot_session_policy=spot_policy,
                 dataset_sha256=digest(dict(scope=scope,calendar=witness,pages=pages,spot_session_policy=spot_policy)),
                 spot_rows=total_spot,option_rows=total_opt,option_contracts=len(options),
                 reviewed_open_dates=sorted(d.isoformat() for d in days),reviewed_spot_minutes=total_spot,
                 calendar_verified=True,coverage_verified=False,live=False,execution_eligible=False,
                 source_policy="one_complete_spot_archive",replay_mode="one_continuous_run",archive_pages=len(pages))
    return D,expiry_dates,receipt
