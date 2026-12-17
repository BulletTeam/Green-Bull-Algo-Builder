"""Canonical, bounded historical input for the existing Builder engine.

GB-01-11: no SQLite runtime connection, no provider requests, no data writes.
The admin inspector can select an exact source; saved backtests use reviewed archives automatically.
The result is research/backtest input only, never a live quote or order binding.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sys

from sqlalchemy import text
from .pg_index_minutes import INSTRUMENTS, SOURCES, SOURCE, UPSTOX_SOURCE, EPOCH
from .derivative_plans import IST, WALL_EPOCH, completed_range, wall_bounds, epoch_bounds
from .derivative_identity import verify_identity
from .derivative_reader import series_row
from .reference_plans import digest

MAX_DAYS = 31
MAX_OPTION_ROWS = 250000
MAX_CONTRACTS = 1000
MAX_EXACT_FLOAT_INT = 2**53


def q(c,statement,**params):
    return c.execute(text(statement),params)


def quant_lab_spot_inventory(pool, *, now=None):
    """Read exact, closed stored index observations for the original home cards."""
    if pool.service != "reader":
        raise ValueError("market reader required")
    from .market_inspector import INDEX_SEGMENTS
    stamp=now or datetime.now(IST)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("observation read requires a timezone")
    local=stamp.astimezone(IST)
    # Stored minute indexes use exchange-local wall time. Never show a future
    # or still-open minute merely because a provider retained it.
    before=(local.date()-EPOCH).days*1440+local.hour*60+local.minute
    with pool.transaction() as c:
        # The primary key starts with instrument and source. Both scans are
        # bounded; no full-table aggregation or provider calls on sign-in.
        rows=q(c,"""SELECT u.instrument,
           (SELECT minute FROM gb_market.index_minute_bars
            WHERE instrument=u.instrument AND source=:provider AND minute<:before
            ORDER BY minute LIMIT 1) AS first_minute,
           COALESCE(observed.samples,'[]'::jsonb) AS samples
          FROM unnest(CAST(:instruments AS text[])) AS u(instrument)
          LEFT JOIN LATERAL (
            SELECT jsonb_agg(jsonb_build_object('minute',b.minute,'close',cast(b.close AS text))
                             ORDER BY b.minute) AS samples
              FROM (SELECT minute,close FROM gb_market.index_minute_bars
                WHERE instrument=u.instrument AND source=:provider AND minute<:before
                ORDER BY minute DESC LIMIT 24) b
          ) observed ON true
          ORDER BY u.instrument""",instruments=sorted(INSTRUMENTS),provider=UPSTOX_SOURCE,before=before).mappings().all()
    def iso(minute):
        return (EPOCH+timedelta(days=minute//1440)).isoformat() if minute is not None else None
    def observation(row):
        minute=row["minute"]
        day=iso(minute)
        clock=f"{minute%1440//60:02d}:{minute%60:02d}"
        return dict(at=day+"T"+clock+":00+05:30",close=row["close"])
    out=[]
    for row in rows:
        samples=row["samples"]
        latest=samples[-1] if samples else None
        out.append(dict(instrument=row["instrument"],segment=INDEX_SEGMENTS[row["instrument"]],
            first=iso(row["first_minute"]),last=iso(latest["minute"]) if latest else None,
            source=UPSTOX_SOURCE,state="stored" if latest else "unavailable",
            interval_minutes=1,coverage_verified=False,live=False,
            last_observation=observation(latest) if latest else None,
            recent_observations=[observation(x) for x in samples]))
    return out


def quant_market_intelligence(pool, *, now=None):
    """Read dated Upstox index prices and exact-date NSE archive breadth.

    This is not a full exchange census, a total return series, or a real-time
    feed. The catalog describes the comparison cohort, not historical index
    membership. No provider, user download, writes, or order routes.
    """
    if pool.service != "reader":
        raise ValueError("market reader required")
    stamp=now or datetime.now(IST)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("an aware clock is required")
    today=stamp.astimezone(IST).date()
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day
    from .market_inspector import calendar_rows
    # Existing indexed spot helper closes incomplete minutes without loading
    # the entire archive. The equity cohort below has a separate snapshot.
    result=dict(spot=quant_lab_spot_inventory(pool,now=stamp),
                live=False,execution_eligible=False,snapshot_atomic=False,
                breadth=dict(state="calendar_unavailable",prior=None,day=None,cohort_day=None,
                    catalog_count=None,matched=None,advancing=None,declining=None,unchanged=None,
                    missing=None,leaders=[],laggards=[]))
    b=result["breadth"]
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        c.exec_driver_sql("SET LOCAL statement_timeout='4500ms'")
        calendar=calendar_rows(c,(today-timedelta(days=21)).isoformat(),(today-timedelta(days=1)).isoformat())
        sessions=[]
        for segment,day in sorted(calendar,reverse=True):
            if segment!="NSE_EQ" or not today-timedelta(days=21)<=date.fromisoformat(day)<today:
                continue
            row=reviewed_calendar_day(calendar,segment,day)
            if row["status"]=="open" and row["source_review"] is not None:
                sessions.append(row["trade_day"])
                if len(sessions)==2:break
        if len(sessions)!=2:return result
        day,prior=sessions
        b.update(day=day,prior=prior,state="catalog_unavailable")
        # Require one dated NSE catalog snapshot with explicit common-share
        # series, never fill cohort members from a different snapshot day.
        cohort=q(c,"""SELECT max(u.observed_day) FROM gb_market.universe_observations u
          JOIN gb_market.instruments i USING(instrument_id)
          WHERE i.exchange='NSE' AND u.series='EQ' AND u.observed_day BETWEEN :oldest AND :today
          """,oldest=today-timedelta(days=45),today=today).scalar_one()
        if cohort is None:return result
        b["cohort_day"]=cohort.isoformat()
        rows=q(c,"""WITH cohort AS (
            SELECT u.instrument_id,u.symbol FROM gb_market.universe_observations u
            JOIN gb_market.instruments i USING(instrument_id)
            WHERE u.observed_day=:cohort AND i.exchange='NSE' AND i.isin IS NOT NULL
             AND u.active AND u.series='EQ' ORDER BY u.instrument_id LIMIT 5001
          ) SELECT u.symbol,latest_row.close AS latest,prior_row.close AS previous
          FROM cohort u LEFT JOIN LATERAL (
            SELECT close FROM gb_market.daily_observations o
            WHERE o.instrument_id=u.instrument_id AND o.provider='yahoo' AND o.trade_day=:day
              AND o.observed_at<=:stamp ORDER BY o.observed_at DESC LIMIT 1
          ) latest_row ON true LEFT JOIN LATERAL (
            SELECT close FROM gb_market.daily_observations o
            WHERE o.instrument_id=u.instrument_id AND o.provider='yahoo' AND o.trade_day=:prior
              AND o.observed_at<=:stamp ORDER BY o.observed_at DESC LIMIT 1
          ) prior_row ON true""",cohort=cohort,day=date.fromisoformat(day),prior=date.fromisoformat(prior),
          stamp=stamp).mappings().all()
    if len(rows)>5000:
        b["state"]="scope_exceeds_limit"
        return result
    if not rows:return result
    matches=[]
    for row in rows:
        start,end=row["previous"],row["latest"]
        if not isinstance(start,Decimal) or not isinstance(end,Decimal) or not all(x.is_finite() and x>0 for x in (start,end)):
            continue
        # Classify the sign before display rounding; a tiny advance is not
        # an unchanged instrument. Use the stored close; no return-basis normalization.
        matches.append(((end-start)/start*100,row["symbol"]))
    positive=sorted((x for x in matches if x[0]>0),key=lambda x:(-x[0],x[1]))
    negative=sorted((x for x in matches if x[0]<0),key=lambda x:(x[0],x[1]))
    def display(items):
        return [dict(symbol=symbol,change_pct=format(value,".4f")) for value,symbol in items[:8]]
    b.update(state="observed_sample" if matches else "no_matching_closes",
        catalog_count=len(rows),matched=len(matches),advancing=len(positive),declining=len(negative),
        unchanged=len(matches)-len(positive)-len(negative),missing=len(rows)-len(matches),
        leaders=display(positive),laggards=display(negative))
    return result


def request_scope(body,*,today=None):
    if not isinstance(body,dict) or set(body)!={"instrument","first","last","spot_source","option_archive"}:
        raise ValueError("invalid historical dataset scope")
    if body["instrument"] not in INSTRUMENTS or body["spot_source"] not in SOURCES:
        raise ValueError("explicit supported instrument and spot source required")
    if body["option_archive"] not in (None,"upstox_option"):
        raise ValueError("only retained exact option keys supported; no rolling-strike substitution")
    first,last=completed_range(body["first"],body["last"],today)
    if (last-first).days>=MAX_DAYS:
        raise ValueError("historical dataset window exceeds 31 calendar days")
    return dict(body),first,last


def _spot_rows(c,scope,first,last,*,reviewed_days=None,regular_session_only=False,excluded=None):
    if regular_session_only and reviewed_days is None:
        raise ValueError("reviewed dates required to project spot sessions")
    lo,hi=wall_bounds(first,last)
    days=None
    day_clause=""
    day_params={}
    if reviewed_days is not None:
        if any(type(d) is not date or not first<=d<=last for d in reviewed_days):
            raise ValueError("invalid reviewed spot days")
        days={(d-EPOCH).days for d in reviewed_days}
        if not days:return []
        day_clause=" AND minute / 1440=ANY(CAST(:reviewed_day_numbers AS integer[]))"
        day_params["reviewed_day_numbers"]=sorted(days)
    # Only an automatic backtest with exact reviewed days projects the continuous
    # session (as the option reader does). Closing-auction prints stay stored,
    # are never used and are counted. Raw/manual reads below remain strict.
    window_clause=(" AND minute % 1440 BETWEEN 555 AND 929" if regular_session_only else
                   " AND minute%1440>=555 AND minute%1440<930" if days is not None else "")
    cap=((last-first).days+1 if days is None else len(days))*375
    rows=q(c,f"""SELECT minute,open,high,low,close,volume
        FROM gb_market.index_minute_bars WHERE instrument=:instrument AND source=:source
        AND minute>=:lo AND minute<:hi{day_clause}{window_clause} ORDER BY minute LIMIT :cap""",
        instrument=scope["instrument"],source=scope["spot_source"],lo=lo,hi=hi,**day_params,cap=cap+1).mappings().all()
    if days is not None and excluded is not None:
        for r in q(c,f"""SELECT minute/1440 AS day_number,count(*) AS n FROM gb_market.index_minute_bars
            WHERE instrument=:instrument AND source=:source AND minute>=:lo AND minute<:hi{day_clause}
            AND NOT (minute%1440>=555 AND minute%1440<930) GROUP BY 1 ORDER BY 1""",
            instrument=scope["instrument"],source=scope["spot_source"],lo=lo,hi=hi,**day_params).mappings().all():
            excluded[(EPOCH+timedelta(days=r["day_number"])).isoformat()]=r["n"]
    if len(rows)>cap or any(not 555<=r["minute"]%1440<930
                           or days is not None and r["minute"]//1440 not in days for r in rows):
        raise ValueError("historical window includes unsupported non-nominal session minutes")
    return [dict(r) for r in rows]


def _option_rows(c,scope,first,last,*,reviewed_days=None,excluded=None):
    """Select archive inputs without modifying their original records.

    Only an automatic backtest with exact, paired session evidence can
    project a regular-session slice. All manual/raw archive reads stay strict.
    """
    if scope["option_archive"] is None:return [],[]
    lo,hi=epoch_bounds(first,last)
    day_clause=""
    day_params={}
    if reviewed_days is not None:
        if any(type(d) is not date or not first<=d<=last for d in reviewed_days):
            raise ValueError("invalid reviewed option days")
        if not reviewed_days:return [],[]
        day_clause=" AND b.trade_day=ANY(CAST(:reviewed_days AS date[]))"
        day_params["reviewed_days"]=sorted(reviewed_days)
    # Selection mirrors the existing Builder expiry horizon, but reads only
    # exact retained source keys, never Dhan rolling or nearest-future proxies.
    params=dict(instrument=scope["instrument"],first=first,expiry_limit=last+timedelta(days=45),lo=lo,hi=hi)
    raw=q(c,f"""SELECT s.* FROM gb_market.derivative_series s
        WHERE s.archive='upstox_option' AND s.identity_kind='expired_option'
          AND s.underlying=:instrument AND s.interval_minutes=1
          AND s.expiry BETWEEN :first AND :expiry_limit
          AND EXISTS(SELECT 1 FROM gb_market.derivative_observations b
            WHERE b.series_id=s.series_id AND b.ts>=:lo AND b.ts<:hi{day_clause})
        ORDER BY s.expiry,s.option_type,s.strike,s.series_id LIMIT :cap""",
        **params,**day_params,cap=MAX_CONTRACTS+1).mappings().all()
    if len(raw)>MAX_CONTRACTS:raise ValueError("historical contract budget exceeded")
    contracts=[verify_identity(series_row(r)) for r in raw]
    keys=set()
    for item in contracts:
        key=(item["expiry"],item["option_type"],Decimal(item["strike"]))
        if key in keys:raise ValueError("ambiguous retained option identity for Builder strike key")
        keys.add(key)
    if not contracts:return [],[]
    rows=q(c,f"""SELECT b.series_id,b.ts,b.trade_day,b.open,b.high,b.low,b.close,b.volume,b.oi,
            b.volume_zero_ambiguous,b.oi_zero_ambiguous,b.revision_epoch,b.batch_digest
        FROM gb_market.derivative_observations b
        WHERE b.series_id=ANY(:ids) AND b.ts>=:lo AND b.ts<:hi{day_clause}
        ORDER BY b.series_id,b.ts,b.revision_epoch LIMIT :cap""",
        ids=[r["series_id"] for r in contracts],lo=lo,hi=hi,**day_params,cap=MAX_OPTION_ROWS+1).mappings().all()
    if len(rows)>MAX_OPTION_ROWS:raise ValueError("historical option candle budget exceeded")
    previous=None
    kept=[]
    for r in rows:
        local=datetime.fromtimestamp(r["ts"],IST)
        identity=(r["series_id"],r["ts"])
        day=r["trade_day"]
        if (r["revision_epoch"]!=0 or identity==previous or local.second or local.microsecond
                or local.date()!=day or (reviewed_days is not None and day not in reviewed_days)):
            raise ValueError("unsupported exact archived option observation")
        previous=identity
        if not 555<=local.hour*60+local.minute<930:
            if reviewed_days is None:
                raise ValueError("unsupported exact archived option observation")
            if excluded is not None:
                key=day.isoformat()
                excluded[key]=excluded.get(key,0)+1
            continue
        kept.append(dict(r))
    return contracts,kept


def _canonical_row(row):
    return {k:(str(v) if isinstance(v,Decimal) else v.isoformat() if isinstance(v,date) else v)
            for k,v in row.items()}


def read_dataset(pool,body,*,today=None):
    if pool.service!="reader":raise ValueError("market reader required")
    scope,first,last=request_scope(body,today=today)
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        spot=_spot_rows(c,scope,first,last)
        contracts,options=_option_rows(c,scope,first,last)
    return _dataset_receipt(scope,spot,contracts,options)


def _dataset_receipt(scope,spot,contracts,options,**coverage):
    # Preserve exact integers and unknown fields in the evidence digest, even
    # when the existing numeric engine cannot exactly represent those values.
    data=dict(scope=scope,spot=[_canonical_row(r) for r in spot],
              contracts=contracts,options=[_canonical_row(r) for r in options])
    receipt=dict(scope=scope,spot_rows=len(spot),option_contracts=len(contracts),option_rows=len(options),
                 state="no_spot_history" if not spot else "no_option_history" if scope["option_archive"] and not options else "stored_history",
                 dataset_sha256=digest(dict(data,coverage=coverage)) if coverage else digest(data),spot_volume_unknown=sum(r["volume"] is None for r in spot),
                 option_volume_unknown=sum(r["volume"] is None or r["volume_zero_ambiguous"] for r in options),
                 option_oi_unknown=sum(r["oi"] is None or r["oi_zero_ambiguous"] for r in options),
                 option_volume_precision_limited=sum(r["volume"] is not None and r["volume"]>MAX_EXACT_FLOAT_INT for r in options),
                 option_oi_precision_limited=sum(r["oi"] is not None and r["oi"]>MAX_EXACT_FLOAT_INT for r in options),
                 live=False,execution_eligible=False,coverage_verified=False,calendar_verified=False)
    return data,{**receipt,**coverage}


def _saved_window(body,today,*,max_days=MAX_DAYS):
    if not isinstance(body,dict) or set(body)!={"instrument","first","last"} or body["instrument"] not in INSTRUMENTS:
        raise ValueError("invalid historical dataset scope")
    if not all(isinstance(body[k],str) for k in ("first","last")):
        raise ValueError("invalid archive date scope")
    first,last=(date.fromisoformat(body[k]) for k in ("first","last"))
    if ((first.isoformat(),last.isoformat())!=(body["first"],body["last"])
            or not date(1990,1,1)<=first<=last<=today or (last-first).days>=max_days):
        raise ValueError(f"choose a historical window of 1 to {max_days} calendar days")
    return first,last


def _automatic_history(pool,body,first,last,today,*,private_archive=None,snapshot_conn=None,pinned_spot_source=None):
    """Resolve a single complete spot stream and exact archived option bars.

    Calendar and both archives are read from one repeatable snapshot. Never
    return a result for a silently truncated/synthetic set of sessions.
    """
    from contextlib import nullcontext
    from .market_inspector import calendar_rows,INDEX_SEGMENTS
    from ..market_data.chart_sessions import reviewed_calendar_day

    if pool.service!="reader":raise ValueError("market reader required")
    scope=dict(body,spot_source=None,option_archive="upstox_option")
    days=[first+timedelta(days=i) for i in range((last-first).days+1)]
    expected=set();expected_days=set();gaps=[];witness={};candidates={}
    def unavailable(state):
        return None,dict(scope=scope,state=state,gaps=gaps,source_policy="one_complete_spot_archive",
                         spot_rows=0,option_rows=0,coverage_verified=False,calendar_verified=False,
                         live=False,execution_eligible=False)
    if last==today:
        gaps.append(dict(date=last.isoformat(),reason="same_day_archive_publication_unverified"))
        return unavailable("history_unavailable")

    with (nullcontext(snapshot_conn) if snapshot_conn is not None else pool.transaction()) as c:
        if snapshot_conn is None:c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        calendar=calendar_rows(c,body["first"],body["last"])
        segment=INDEX_SEGMENTS[scope["instrument"]]
        for day in days:
            stamp=day.isoformat()
            equity=reviewed_calendar_day(calendar,segment,stamp)
            fno=reviewed_calendar_day(calendar,segment.replace("_EQ","_FNO"),stamp)
            witness[stamp]=[equity.get("evidence_digest"),fno.get("evidence_digest")]
            states=(equity["status"],fno["status"])
            if states==("closed","closed"):continue
            if "unknown" in states:
                gaps.append(dict(date=stamp,reason="reviewed_calendar_unavailable"));continue
            if states!=("open","open") or any(r["spans"]!=[[555,930]] for r in (equity,fno)):
                gaps.append(dict(date=stamp,reason="unsupported_or_conflicting_session"));continue
            day_num=(day-EPOCH).days
            expected_days.add(day)
            expected.update(range(day_num*1440+555,day_num*1440+930))
        if gaps:return unavailable("history_unavailable")
        if not expected:return unavailable("no_reviewed_open_sessions")
        if private_archive is not None:
            try:spot,contracts,options=private_archive(scope["instrument"],expected_days,calendar,segment,today)
            except ValueError:
                gaps.append(dict(date=last.isoformat(),reason="private_archive_evidence_unavailable"))
                return unavailable("history_unavailable")
            present={r["trade_day"] for r in options}
            seen={r["minute"] for r in spot}
            for day in sorted(expected_days):
                opening=(day-EPOCH).days*1440+555
                if not all(m in seen for m in range(opening,opening+375)):
                    gaps.append(dict(date=day.isoformat(),reason="missing_private_spot_archive"))
                if day not in present:
                    gaps.append(dict(date=day.isoformat(),reason="missing_private_option_archive"))
            if gaps or len(spot)!=len(expected) or seen!=expected:return unavailable("history_unavailable")
            scope["spot_source"]="owner_private_upstox"
            return _dataset_receipt(scope,spot,contracts,options,calendar_verified=True,
                source_policy="owner_private_upstox",reviewed_open_dates=sorted(d.isoformat() for d in expected_days),
                calendar_evidence=witness,reviewed_spot_minutes=len(expected),gaps=[])
        # Stable tie break prefers the canonical Upstox acquisition evidence.
        # A partial provider never fills holes in another provider's history.
        spot_excluded={}
        for source in ((pinned_spot_source,) if pinned_spot_source else (UPSTOX_SOURCE,SOURCE)):
            source_excluded={}
            try:rows=_spot_rows(c,dict(scope,spot_source=source),first,last,reviewed_days=expected_days,
                                excluded=source_excluded)
            except ValueError:
                candidates[source]=dict(rows=[],seen=set(),invalid=True)
                continue
            selected=[r for r in rows if r["minute"] in expected]
            seen={r["minute"] for r in selected}
            candidates[source]=dict(rows=selected,seen=seen,invalid=False)
            if expected==seen and len(rows)==len(expected):
                scope["spot_source"]=source;spot=selected;spot_excluded=source_excluded;break
        else:
            best=max(candidates,key=lambda key:len(candidates[key]["seen"]))
            missing=expected-candidates[best]["seen"]
            for day in sorted(expected_days):
                n=sum(m//1440==(day-EPOCH).days for m in missing)
                if n:gaps.append(dict(date=day.isoformat(),reason="missing_archived_spot_minutes",missing_minutes=n))
            return unavailable("history_unavailable")
        excluded={}
        try:contracts,options=_option_rows(c,scope,first,last,reviewed_days=expected_days,excluded=excluded)
        except ValueError:
            gaps.extend(dict(date=day.isoformat(),reason="unsupported_archived_option_evidence")
                        for day in sorted(expected_days))
            return unavailable("history_unavailable")
        options=[r for r in options if r["trade_day"] in expected_days]
        present={r["trade_day"] for r in options}
        for day in sorted(expected_days-present):
            gaps.append(dict(date=day.isoformat(),reason="missing_exact_archived_options"))
        if gaps:return unavailable("history_unavailable")
        retained={r["series_id"] for r in options}
        contracts=[r for r in contracts if r["series_id"] in retained]
    return _dataset_receipt(scope,spot,contracts,options,calendar_verified=True,
        source_policy="one_complete_spot_archive",reviewed_open_dates=sorted(day.isoformat() for day in expected_days),
        calendar_evidence=witness,reviewed_spot_minutes=len(expected),
        excluded_outside_reviewed_session=excluded,
        **({"excluded_spot_outside_reviewed_session":spot_excluded} if spot_excluded else {}),gaps=[])


def saved_backtest_availability(pool,saved,*,today=None,archive_end=None,private_archive=None):
    """Prove selectable trading days within a requested completed archive cutoff."""
    from .market_inspector import calendar_rows,INDEX_SEGMENTS
    from ..market_data.chart_sessions import reviewed_calendar_day
    today=today or datetime.now(IST).date()
    latest=today-timedelta(days=1)
    general=saved["settings"]["general"]
    lower=date.fromisoformat(general["from"]) if general.get("from") else None
    upper=date.fromisoformat(general["to"]) if general.get("to") else None
    end=min(latest,upper) if upper is not None else latest
    reason=None
    if archive_end is not None:
        if type(archive_end) is not str or len(archive_end)!=10:
            raise ValueError("invalid historical archive cutoff")
        requested=date.fromisoformat(archive_end)
        if archive_end!=requested.isoformat() or requested<date(2000,1,1):
            raise ValueError("invalid historical archive cutoff")
        if requested>latest:
            reason="archive_cutoff_not_completed"
        elif (upper is not None and requested>upper) or (lower is not None and requested<lower):
            reason="archive_cutoff_outside_saved_revision"
        end=requested
    begin=end-timedelta(days=MAX_DAYS-1)
    if lower is not None:begin=max(begin,lower)
    identity=dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                  instrument=saved["instrument"],engine_calendar_cap=MAX_DAYS,
                  checked_first=begin.isoformat(),checked_last=end.isoformat(),
                  same_day_archive="publication_unverified",execution_eligible=False,live_orders_enabled=False)
    if archive_end is not None:identity["archive_end"]=archive_end
    def unavailable(reason):
        return dict(identity,state="unavailable",reason=reason,through_date=None,max_days=None,
                    covered_dates=[],coverage_token=None,spot_source=None)
    if pool.service!="reader":raise ValueError("market reader required")
    if reason:return unavailable(reason)
    if begin>end:return unavailable("saved_revision_outside_completed_archive_window")
    window=dict(instrument=saved["instrument"],first=begin.isoformat(),last=end.isoformat(),option_archive="upstox_option")
    segment=INDEX_SEGMENTS[saved["instrument"]]
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        calendar=calendar_rows(c,window["first"],window["last"])
        session_states={}
        reviewed_days=set()
        for i in range((end-begin).days+1):
            day=begin+timedelta(days=i)
            stamp=day.isoformat()
            eq=reviewed_calendar_day(calendar,segment,stamp)
            fno=reviewed_calendar_day(calendar,segment.replace("_EQ","_FNO"),stamp)
            session_states[day]=(eq["status"],fno["status"])
            if session_states[day]==("open","open") and eq["spans"]==fno["spans"]==[[555,930]]:
                reviewed_days.add(day)
        if not reviewed_days:return unavailable("no_reviewed_fully_covered_session")
        try:
            if private_archive is not None:
                private_spot,contracts,options=private_archive(window["instrument"],reviewed_days,calendar,segment,today)
            else:contracts,options=_option_rows(c,window,begin,end,reviewed_days=reviewed_days)
        except ValueError:return unavailable("exact_option_archive_proof_unavailable")
        # Require complete option-minute evidence for each right used by the
        # revision, not merely a row count or a different option side.
        required={leg.get("opt",case.get("opt","CE"))
                  for case in saved["settings"]["cases"] if case.get("on",True)
                  for leg in case.get("legs") or (case,)}
        if not required or not required.issubset({"CE","PE"}):
            return unavailable("saved_strategy_option_scope_unverified")
        by_id={r["series_id"]:r["option_type"] for r in contracts}
        counts={}
        for bar in options:
            key=(bar["trade_day"],bar["series_id"])
            counts[key]=counts.get(key,0)+1
        rights={}
        for (day,series),n in counts.items():
            if n==375:rights.setdefault(day,set()).add(by_id[series])
        option_dates={day for day,known in rights.items() if required.issubset(known)}
        if not option_dates:return unavailable("no_complete_exact_option_archive_in_checked_window")
        spot={}
        if private_archive is not None:
            spot["owner_private_upstox"]={r["minute"] for r in private_spot}
        else:
            for source in (UPSTOX_SOURCE,SOURCE):
                try:spot[source]={r["minute"] for r in _spot_rows(
                    c,dict(window,spot_source=source),begin,end,reviewed_days=reviewed_days)}
                except ValueError:spot[source]=set()
        eligible=[];start=end;possible=set(spot)
        while start>=begin:
            if session_states[start]==("closed","closed"):start-=timedelta(days=1);continue
            opening=(start-EPOCH).days*1440+555
            exact_regular=start in reviewed_days
            suitable={source for source in possible
                      if all(m in spot[source] for m in range(opening,opening+375))}
            if exact_regular and suitable and start in option_dates:
                eligible.append(start.isoformat());possible=suitable
            elif eligible:break
            start-=timedelta(days=1)
    if not eligible:return unavailable("no_reviewed_fully_covered_session")
    # Prove the engine can evaluate the exact saved strategy over this whole
    # trailing window, rather than treating any archived option as a match.
    candidate=dict(instrument=window["instrument"],first=eligible[-1],last=eligible[0])
    try:proof=run_saved_backtest(pool,saved,candidate,today=today,**({"private_archive":private_archive} if private_archive else {}))
    except ValueError:return unavailable("saved_strategy_archive_fit_unverified")
    if not proof["backtest_performed"]:return unavailable("saved_strategy_archive_fit_unverified")
    result=dict(identity,state="verified",reason=None,through_date=eligible[0],max_days=len(eligible),
                covered_dates=eligible,spot_source=proof["dataset"]["scope"]["spot_source"],
                dataset_sha256=proof["dataset"]["dataset_sha256"])
    return dict(result,coverage_token=digest(result))


def _saved_result(saved,receipt,*,result=None):
    return dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                instrument=saved["instrument"],dataset=receipt,result=result,
                backtest_performed=result is not None,coverage_verified=False,
                execution_eligible=False,live_orders_enabled=False,
                limitations=["Historical simulation only. The stored data scope is not a certification of every option contract or fill.",
                             "No broker order or live readiness is inferred."])


def engine_count(value,ambiguous=False):
    # Do not round bigint volume/OI or encode unknown as observed zero.
    if value is None or ambiguous or value>MAX_EXACT_FLOAT_INT:return float("nan")
    return float(value)


def builder_input(data,engine):
    """Construct the existing Data object without a SQLite file or another engine.

    No global timeframe mutation. Caller uses the existing RUN_LOCK and normal
    engine timeframe handling for evaluation. No completeness/validity claims.
    """
    np=engine.np
    if not data["spot"]:raise ValueError("historical spot data unavailable")
    D=engine.Data()
    D._bars,D._cache={},{}
    D.t=np.array([r["minute"] for r in data["spot"]],dtype="int64")
    D.o,D.h,D.l,D.c=(np.array([float(r[k]) for r in data["spot"]],dtype="float64")
                      for k in ("open","high","low","close"))
    D.v=np.array([engine_count(r["volume"]) for r in data["spot"]],dtype="float64")
    D.opt,D.opt_liq,D.opt_contract_lot,D.strikes,D.exp_lot,D.exp_range={},{},{},{},{},{}
    D.expiries=[]
    grouped={}
    for row in data["options"]:grouped.setdefault(row["series_id"],[]).append(row)
    expiry_lots={}
    for contract in data["contracts"]:
        rows=grouped[contract["series_id"]]
        ex=engine.day_int(contract["expiry"])
        key=(ex,contract["option_type"],float(contract["strike"]))
        if key in D.opt:raise ValueError("option strike precision collision")
        times=np.array([int((datetime.fromtimestamp(r["ts"],IST)-WALL_EPOCH).total_seconds()//60)
                        for r in rows],dtype="int64")
        D.opt[key]=(times,*(np.array([float(r[k]) for r in rows],dtype="float64")
                             for k in ("open","high","low","close")))
        D.opt_liq[key]=(np.array([engine_count(r["volume"],r["volume_zero_ambiguous"]) for r in rows]),
                        np.array([engine_count(r["oi"],r["oi_zero_ambiguous"]) for r in rows]),1)
        lot=contract["lot_size"]
        if lot is not None:D.opt_contract_lot[key]=lot
        expiry_lots.setdefault(ex,set()).add(lot)
        lo,hi=int(times[0]),int(times[-1])
        if ex in D.exp_range:lo,hi=min(lo,D.exp_range[ex][0]),max(hi,D.exp_range[ex][1])
        D.exp_range[ex]=(lo,hi)
    for ex,lots in expiry_lots.items():
        if len(lots)==1 and None not in lots:D.exp_lot[ex]=next(iter(lots))
    engine._spot_finish(D,lambda *args:None,view=True)
    D.base=1
    engine._opt_finish(D,lambda *args:None)
    return D


def load_builder_dataset(pool,body,*,today=None,engine=None):
    data,receipt=read_dataset(pool,body,today=today)
    if engine is None:
        builder=str(Path(__file__).resolve().parents[3]/"builder")
        if builder not in sys.path:sys.path.insert(0,builder)
        import algo_builder as engine
    return engine,builder_input(data,engine),receipt


def preview_saved_payoff(pool,saved,day,expiry,case_index,*,today=None):
    """One completed exchange session, using the same engine and retained prices."""
    from desk_auth import Denied

    today=today or datetime.now(IST).date()
    scope=dict(instrument=saved['instrument'],first=day,last=day)
    first,last=_saved_window(scope,today)
    raw=saved['settings']
    general=raw['general']
    if ((general.get('from') and first<date.fromisoformat(general['from'])) or
        (general.get('to') and last>date.fromisoformat(general['to']))):
        raise ValueError('historical observation outside strategy bounds')
    if type(case_index) is not int or not 0<=case_index<len(raw['cases']):
        raise ValueError('invalid case index')
    if expiry is not None and (not isinstance(expiry,str) or date.fromisoformat(expiry).isoformat()!=expiry):
        raise ValueError('invalid expiry')
    data,receipt=_automatic_history(pool,scope,first,last,today)
    proof=dict(strategy_id=saved['strategy_id'],snapshot_hash=saved['snapshot_hash'],
               instrument=saved['instrument'],dataset=receipt,execution_eligible=False,live_orders_enabled=False)
    if data is None:
        return dict(proof,state='unavailable',preview=None)
    builder=str(Path(__file__).resolve().parents[3]/'builder')
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder as engine
    if not engine.RUN_LOCK.acquire(blocking=False):
        raise Denied('rate_limited')
    previous=engine.BASE_TF
    try:
        engine.BASE_TF=1
        st=engine.norm_settings(raw)
        case=st['cases'][case_index]
        if not case['on']:raise ValueError('case is disabled')
        cfg=engine.unified_to_sell_cfg(st,case)
        cfg['entry']['time']=case['entry_time'] if case['trigger']!='cond' else st['general']['win_from']
        result=engine.sell_preview(builder_input(data,engine),cfg,day,expiry)
        return dict(proof,state='observed',preview=result)
    finally:
        engine.BASE_TF=previous
        engine.RUN_LOCK.release()


def run_builder_normal_backtest(pool, saved, start, end, *, today=None):
    """Run explicit dates or the whole stored interval, never a trailing slice."""
    from copy import deepcopy
    today=today or datetime.now(IST).date()
    def parse(value):
        if type(value) is not str:
            raise ValueError("invalid backtest date")
        if not value:
            return None
        day=date.fromisoformat(value)
        if day.isoformat()!=value or day<date(2000,1,1):
            raise ValueError("invalid backtest date")
        return day
    first,last=parse(start),parse(end)
    selection=dict(first=start,last=end)
    scope=dict(instrument=saved["instrument"],first=start or None,last=end or None)
    def unavailable(state):
        return dict(_saved_result(saved,dict(scope=scope,state=state,gaps=[],
                    spot_rows=0,option_rows=0)),normal_dates=selection)
    if (first is not None and first>=today) or (last is not None and last>=today):
        return unavailable("completed_dates_required")
    if first is not None and last is not None and first>last:
        return unavailable("backtest_dates_reversed")
    if pool.service!="reader":raise ValueError("market reader required")
    if first is None or last is None:
        rights={leg.get("opt",case.get("opt","CE"))
                for case in saved["settings"]["cases"] if case.get("on",True)
                for leg in case.get("legs") or (case,)}
        if not rights or not rights.issubset({"CE","PE"}):
            return unavailable("no_stored_backtest_range")
        with pool.transaction() as c:
            c.exec_driver_sql("SET LOCAL statement_timeout = '2500ms'")
            rows=q(c,"""SELECT s.option_type, min(lo.trade_day) AS first,
                              max(hi.trade_day) AS last
                FROM gb_market.derivative_series s
                CROSS JOIN LATERAL (
                    SELECT b.trade_day FROM gb_market.derivative_observations b
                    WHERE b.series_id=s.series_id AND b.trade_day>=:low AND b.trade_day<=:high
                    ORDER BY b.trade_day ASC LIMIT 1
                ) lo
                CROSS JOIN LATERAL (
                    SELECT b.trade_day FROM gb_market.derivative_observations b
                    WHERE b.series_id=s.series_id AND b.trade_day>=:low AND b.trade_day<=:high
                    ORDER BY b.trade_day DESC LIMIT 1
                ) hi
                WHERE s.archive='upstox_option' AND s.identity_kind='expired_option'
                  AND s.underlying=:instrument AND s.interval_minutes=1
                  AND s.option_type=ANY(CAST(:rights AS text[]))
                GROUP BY s.option_type""",low=first or date(2000,1,1),
                high=last or today-timedelta(days=1),instrument=saved["instrument"],
                rights=sorted(rights)).mappings().all()
        if {row["option_type"] for row in rows}!=rights:
            return unavailable("no_stored_backtest_range")
        first=first or max(row["first"] for row in rows)
        last=last or min(row["last"] for row in rows)
        if first>last:return unavailable("no_stored_backtest_range")
    scope.update(first=first.isoformat(),last=last.isoformat())
    from .direct_long_replay import MAX_CALENDAR_DAYS
    duration=(last-first).days+1
    if duration>MAX_CALENDAR_DAYS:
        return unavailable("whole_backtest_range_exceeds_engine_limit")
    # Only the run period may be overridden; the strategy and owner revision
    # are pinned by the caller, and nothing is written back to the Library.
    replay=deepcopy(saved)
    replay["settings"]["general"].update({"from":scope["first"],"to":scope["last"]})
    if duration<=MAX_DAYS:
        return dict(run_saved_backtest(pool,replay,scope,today=today),normal_dates=selection)
    from sqlalchemy.exc import OperationalError
    try:
        result=run_saved_backtest(pool,replay,scope,today=today,continuous=True)
    except OperationalError as exc:
        if getattr(exc.orig,"sqlstate",None)!="57014":raise
        return unavailable("whole_backtest_resource_limit")
    return dict(result,normal_dates=selection)


def run_saved_backtest(pool, saved, scope, *, today=None, private_archive=None, continuous=False):
    """Run the actual Builder engine against an exact, bounded central dataset.

    The caller resolves the active owner-owned revision. This function never
    starts trading, modifies settings or substitutes missing lot sizes.
    """
    import json
    from copy import deepcopy
    from desk_auth import Denied

    today=today or datetime.now(IST).date()
    auto=isinstance(scope,dict) and set(scope)=={"instrument","first","last"}
    if continuous and (not auto or private_archive is not None):
        raise ValueError("continuous history needs an exact shared archive scope")
    if auto:
        if continuous:
            from .direct_long_replay import MAX_CALENDAR_DAYS,assemble
            first,last=_saved_window(scope,today,max_days=MAX_CALENDAR_DAYS)
            if last>=today:raise ValueError("choose completed historical dates")
        else:
            first,last=_saved_window(scope,today)
        validated=scope
    else:
        validated,first,last=request_scope(scope,today=today)
        if validated["option_archive"]!="upstox_option":
            raise ValueError("exact archived option history required")
    if saved["instrument"]!=validated["instrument"]:
        raise ValueError("saved strategy instrument differs from historical scope")
    raw=deepcopy(saved["settings"])
    if not raw["cases"]:
        raise ValueError("saved strategy has no cases")
    for field,chosen in (("from",first),("to",last)):
        value=raw["general"].get(field)
        if value:
            bound=date.fromisoformat(value)
            if (field=="from" and chosen<bound) or (field=="to" and chosen>bound):
                raise ValueError("requested history outside saved strategy date bounds")

    if auto and not continuous:
        data,receipt=_automatic_history(pool,validated,first,last,today,**({"private_archive":private_archive} if private_archive else {}))
        if data is None:return _saved_result(saved,receipt)
    builder=str(Path(__file__).resolve().parents[3]/"builder")
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder as engine
    if not engine.RUN_LOCK.acquire(blocking=False):
        raise Denied("rate_limited")
    previous=engine.BASE_TF
    old_src=dict(engine.SRC_CACHE)
    old_adv=dict(engine.ADV_CACHE)
    try:
        engine.BASE_TF=1
        normalized=engine.norm_settings(raw)
        enabled=[c for c in normalized["cases"] if c["on"]]
        if not enabled:
            raise ValueError("saved strategy has no enabled cases")
        if not 1<=normalized["general"]["max_trades"]<=100:
            raise ValueError("historical run trade limit must be 1 to 100 per day")
        for case in enabled:
            if case["trigger"]!="time" and not any(s["on"] for s in case["entry"]):
                raise ValueError("enabled conditional case has no entry conditions")
        if auto:
            if continuous:
                D,expiry_dates,receipt=assemble(pool,validated,first,last,today,normalized,engine)
                if D is None:return _saved_result(saved,receipt)
            else:
                D=builder_input(data,engine)
                by_id={r["series_id"]:engine.day_int(r["expiry"]) for r in data["contracts"]}
                expiry_dates={(by_id[r["series_id"]],r["trade_day"]) for r in data["options"]}
            from bisect import bisect_left
            expiries=D.expiries
            settings=normalized["general"];expiry_gaps=[]
            for day in receipt["reviewed_open_dates"]:
                d=engine.day_int(day)
                if ((d+3)%7) not in settings["dows"]:continue
                k=bisect_left(expiries,d+settings["min_dte"])
                if k<len(expiries) and expiries[k]==d and settings["skip_expiry_day"]:continue
                if (k>=len(expiries) or expiries[k]-d>settings["max_dte"]
                        or (expiries[k],day) not in expiry_dates):
                    expiry_gaps.append(dict(date=day,reason="missing_strategy_expiry_archive"))
            if expiry_gaps:
                return _saved_result(saved,dict(receipt,state="history_unavailable",gaps=expiry_gaps))
            # The engine applies all other saved settings unchanged.
            raw["general"].update({"from":first.isoformat(),"to":last.isoformat()})
        else:
            _,D,receipt=load_builder_dataset(pool,validated,today=today,engine=engine)
        if receipt["state"]!="stored_history" or not D.opt:
            raise ValueError("exact historical option data unavailable")
        # The legacy single-leg evaluator uses an expiry-wide lot. Refuse
        # unknown or inconsistent lots rather than accepting its fallback of 1.
        if any(ex not in D.exp_lot for ex in D.expiries) or any(
                key not in D.opt_contract_lot or D.opt_contract_lot[key]!=D.exp_lot[key[0]]
                for key in D.opt):
            raise ValueError("exact consistent archived contract lots required")
        result=engine.clean(engine.backtest(D,raw))
        if len(json.dumps(result,ensure_ascii=False,allow_nan=False).encode("utf-8"))>4_000_000:
            if continuous:return _saved_result(saved,dict(receipt,state="whole_backtest_resource_limit"))
            raise ValueError("backtest result exceeds response budget; narrow the date range")
        if auto:
            skipped=result.get("meta",{}).get("skipped",{})
            # An IV/gap strategy filter intentionally removes sessions. The
            # other known skips denote missing or unsupported model inputs.
            unsafe={reason:count for reason,count in skipped.items()
                    if count and reason.split("] ")[-1] not in ("IV ফিল্টার","গ্যাপ ফিল্টার")}
            if unsafe:return _saved_result(saved,dict(receipt,state="strategy_inputs_incomplete",engine_skips=unsafe))
        return _saved_result(saved,receipt,result=result)
    finally:
        engine.BASE_TF=previous
        engine.SRC_CACHE.clear()
        engine.SRC_CACHE.update(old_src)
        engine.ADV_CACHE.clear()
        engine.ADV_CACHE.update(old_adv)
        engine.RUN_LOCK.release()
