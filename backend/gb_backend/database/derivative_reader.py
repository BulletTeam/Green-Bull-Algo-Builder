"""Bounded read-only provider archive queries for the existing Data Centre."""
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import re
from zoneinfo import ZoneInfo

from sqlalchemy import text
from .derivative_identity import ARCHIVES,INDICES,INSTRUMENTS,integer
from .derivative_plans import (completed_range,epoch_bounds,verify_future_contract_evidence,
                               verify_option_contract_evidence)
from .reference_plans import digest,hash_text
from .market_inspector import calendar_rows
from .derivative_quality import summarize
from .derivative_store import batch_receipt

IST=ZoneInfo("Asia/Kolkata")
KINDS=("rolling_relative","provider_security","expired_option","continuous_future_proxy")
CATALOG_LIMIT=40
BAR_LIMIT=500
MAX_DAYS=7
MAX_SUMMARY_ROWS=MAX_DAYS*1440
MAX_JOB_ROWS=100
DECIMAL_FIELDS=("strike",)
BAR_DECIMALS=("open","high","low","close","iv","observed_strike","spot")


def q(c,sql,**params):
    return c.execute(text(sql),params)


def require_reader(pool):
    if pool.service!="reader":raise ValueError("reader service required")


def optional_enum(value,choices):
    if value is not None and (not isinstance(value,str) or value not in choices):
        raise ValueError("invalid archive filter")
    return value


def day(v):
    if not isinstance(v,str):raise ValueError("invalid date")
    d=date.fromisoformat(v)
    if d.isoformat()!=v:raise ValueError("invalid date")
    return d


def seal(payload):
    return dict(payload,evidence_sha256=digest(payload))


def archive_catalog_scope(body):
    keys={"archive","identity_kind","underlying","instrument_kind","expiry","security_id","after"}
    if not isinstance(body,dict) or set(body)!=keys:
        raise ValueError("invalid archive catalog scope")
    archive=optional_enum(body["archive"],ARCHIVES)
    kind=optional_enum(body["identity_kind"],KINDS)
    underlying=optional_enum(body["underlying"],INDICES)
    instrument=optional_enum(body["instrument_kind"],INSTRUMENTS)
    expiry=body["expiry"]
    if expiry is not None:day(expiry)
    sid=body["security_id"]
    if sid is not None:
        from .derivative_identity import security_id
        security_id(sid)
        if not isinstance(sid,str):raise ValueError("security ID must be exact text")
        if archive!="dhan":raise ValueError("security ID search requires Dhan archive")
    after=body["after"]
    if after is not None:hash_text(after)
    return dict(archive=archive,identity_kind=kind,underlying=underlying,
                instrument_kind=instrument,expiry=expiry,security_id=sid,after=after)


def series_row(r):
    out=dict(r)
    out["expiry"]=r["expiry"].isoformat() if r["expiry"] is not None else None
    out["strike"]=format(r["strike"],".8f") if r["strike"] is not None else None
    return out


def identity_flags(identity):
    return dict(relative_selector=identity["identity_kind"]=="rolling_relative",
                future_proxy=identity["identity_kind"]=="continuous_future_proxy",
                archived_exact_option_key=identity["identity_kind"]=="expired_option",
                provider_certified=False,execution_eligible=False,live=False,
                historical_acquisition_available=identity["archive"]=="dhan",
                exact_exchange_contract_verified=False)


def _load_series(c,sid):
    row=q(c,"SELECT * FROM gb_market.derivative_series WHERE series_id=:sid",sid=sid).mappings().one_or_none()
    if row is None:raise ValueError("unknown derivative archive series")
    return series_row(row)


def catalog(pool,body):
    require_reader(pool)
    scope=archive_catalog_scope(body)
    clauses=["s.series_id>:after"];params={"after":scope["after"] or ""}
    for column in ("archive","identity_kind","underlying","instrument_kind","expiry"):
        if scope[column] is not None:
            clauses.append("s."+column+"=:"+column)
            params[column]=day(scope[column]) if column=="expiry" else scope[column]
    if scope["security_id"] is not None:
        clauses.append("s.metadata->>'security_id'=:security_id")
        params["security_id"]=scope["security_id"]
    # Columns and clauses above are static; user values remain bound.
    sql="""SELECT s.*,
        (SELECT o.ts FROM gb_market.derivative_observations o
         WHERE o.series_id=s.series_id ORDER BY o.ts LIMIT 1) AS first_ts,
        (SELECT o.ts FROM gb_market.derivative_observations o
         WHERE o.series_id=s.series_id ORDER BY o.ts DESC LIMIT 1) AS last_ts
        FROM gb_market.derivative_series s WHERE """+" AND ".join(clauses)+"""
        ORDER BY s.series_id LIMIT 41"""
    with pool.transaction() as c:
        rows=q(c,sql,**params).mappings().all()
    more=len(rows)>CATALOG_LIMIT;rows=rows[:CATALOG_LIMIT]
    items=[]
    for r in rows:
        data=series_row(r)
        first=data.pop("first_ts");last=data.pop("last_ts")
        items.append(dict(identity=data,first_ts=first,last_ts=last,**identity_flags(data)))
    return seal(dict(scope=scope,items=items,next=items[-1]["identity"]["series_id"] if more else None,
                     live=False,execution_eligible=False,snapshot_atomic=False,
                     note="Imported source identities only; no cross-provider mapping or current contract guarantee."))


def read_scope(body,*,page=False,today=None,now=None):
    keys={"series_id","first","last","as_of"}|({"after"} if page else set())
    if not isinstance(body,dict) or set(body)!=keys:raise ValueError("invalid archive read scope")
    sid=hash_text(body["series_id"])
    now=now or datetime.now(timezone.utc)
    a,b=completed_range(body["first"],body["last"],today or now.astimezone(IST).date())
    if (b-a).days>=MAX_DAYS:raise ValueError("select at most seven completed calendar days")
    cutoff=body["as_of"]
    if cutoff is not None:
        if not isinstance(cutoff,str):raise ValueError("invalid acquisition cutoff")
        t=datetime.fromisoformat(cutoff)
        if t.utcoffset() is None or t>now or t.microsecond:
            raise ValueError("acquisition cutoff must be an explicit past offset timestamp to seconds")
        cutoff=t.astimezone(timezone.utc).isoformat()
    result=dict(series_id=sid,first=a.isoformat(),last=b.isoformat(),as_of=cutoff)
    if page:
        after=body["after"]
        if after is not None:
            lo,hi=epoch_bounds(a,b)
            integer(after,lo,hi-1)
        result["after"]=after
    return result


def cutoff_epoch(identity,scope):
    if scope["as_of"] is None:return None
    if identity["archive"]!="dhan":
        raise ValueError("acquisition-time filtering unavailable for legacy Upstox archive")
    return int(datetime.fromisoformat(scope["as_of"]).timestamp())


def _bar(r):
    out=dict(r)
    out["trade_day"]=r["trade_day"].isoformat()
    for k in BAR_DECIMALS:
        out[k]=format(r[k],".8f") if r[k] is not None else None
    # JS cannot exactly round-trip all bigint counts. Render as decimal text.
    for k in ("volume","oi"):
        out[k]=str(r[k]) if r[k] is not None else None
    out["observed_at"]=datetime.fromtimestamp(r["revision_epoch"],timezone.utc).isoformat() if r["revision_epoch"] else None
    return out


def _rows(c,identity,scope,limit):
    a,b=day(scope["first"]),day(scope["last"])
    lo,hi=epoch_bounds(a,b)
    after=scope.get("after")
    cutoff=cutoff_epoch(identity,scope)
    params=dict(sid=identity["series_id"],lo=lo,hi=hi,after=after if after is not None else lo-1,
                a=a,b=b,limit=limit)
    condition=""
    if cutoff is not None:
        condition=" AND revision_epoch>0 AND revision_epoch<=:cutoff"
        params["cutoff"]=cutoff
    # Latest eligible revision per source timestamp; a legacy revision zero
    # has no source acquisition timestamp. Never substitute another series.
    sql="""SELECT DISTINCT ON(ts) ts,trade_day,revision_epoch,open,high,low,close,
           volume,oi,iv,observed_strike,spot,volume_zero_ambiguous,oi_zero_ambiguous,batch_digest
        FROM gb_market.derivative_observations
        WHERE series_id=:sid AND ts>=:lo AND ts<:hi AND ts>:after
          AND trade_day BETWEEN :a AND :b"""+condition+"""
        ORDER BY ts,revision_epoch DESC LIMIT :limit"""
    return [_bar(r) for r in q(c,sql,**params).mappings().all()]


def _retained_revision_rows(c,identity,scope):
    """All retained exact keys, not latest bars or import attempt counts."""
    a,b=day(scope["first"]),day(scope["last"])
    lo,hi=epoch_bounds(a,b)
    params=dict(sid=identity["series_id"],lo=lo,hi=hi,a=a,b=b)
    cutoff=cutoff_epoch(identity,scope)
    condition=""
    if cutoff is not None:
        condition=" AND revision_epoch>0 AND revision_epoch<=:cutoff"
        params["cutoff"]=cutoff
    return q(c,"""SELECT trade_day,count(*) AS retained_rows,
              count(DISTINCT ts) AS timestamp_count,
              count(DISTINCT (ts,revision_epoch)) AS exact_key_count,
              count(*) FILTER (WHERE revision_epoch=0) AS unknown_acquisition_rows,
              min(revision_epoch) FILTER (WHERE revision_epoch>0) AS first_acquisition_epoch,
              max(revision_epoch) FILTER (WHERE revision_epoch>0) AS latest_acquisition_epoch
        FROM gb_market.derivative_observations
        WHERE series_id=:sid AND ts>=:lo AND ts<:hi AND trade_day BETWEEN :a AND :b"""+condition+"""
        GROUP BY trade_day ORDER BY trade_day""",**params).mappings().all()


def retained_revision_evidence(dates,aggregate,quality,scope):
    """Cross-check selected timestamp counts against latest eligible bars."""
    indexed={}
    for row in aggregate:
        d=row["trade_day"].isoformat()
        if d not in dates or d in indexed:raise ValueError("invalid retained revision day")
        indexed[d]=row
    observed={row["day"]:row["observations"] for row in quality["days"]}
    if set(observed)!=set(dates):raise ValueError("retained evidence date mismatch")
    result=[]
    cutoff=int(datetime.fromisoformat(scope["as_of"]).timestamp()) if scope["as_of"] else None
    for d in dates:
        raw=indexed.get(d,{})
        n,t,k,u=(raw.get(key,0) for key in ("retained_rows","timestamp_count","exact_key_count","unknown_acquisition_rows"))
        first,last=(raw.get(key) for key in ("first_acquisition_epoch","latest_acquisition_epoch"))
        if (any(type(x) is not int or not 0<=x<=2**53-1 for x in (n,t,k,u))
                or not t<=k<=n or u>n or t!=observed[d] or (raw and not t)
                or (cutoff is not None and u)):
            raise ValueError("invalid retained revision counts")
        if n==u:
            if first is not None or last is not None:raise ValueError("unknown acquisition cannot have timestamps")
        elif (type(first) is not int or type(last) is not int or not 0<first<=last
                or (cutoff is not None and last>cutoff)):
            raise ValueError("invalid retained acquisition scope")
        # Revisions and exact-key duplicates are deliberately distinct.
        # PK(series_id, ts, revision_epoch) prevents duplicate exact keys;
        # this read does not count rejected retry attempts.
        result.append(dict(day=d,retained_rows=n,distinct_timestamps=t,
                        additional_revision_keys=k-t,duplicate_exact_keys=n-k,
                        unknown_acquisition_rows=u,
                        first_acquired_at=datetime.fromtimestamp(first,timezone.utc).isoformat() if first else None,
                        latest_acquired_at=datetime.fromtimestamp(last,timezone.utc).isoformat() if last else None,
                        state="no_retained_observations" if not n else
                              "exact_duplicate_keys_detected" if n>k else
                              "acquisition_unknown" if u==n else
                              "acquisition_partial" if u else "acquisition_observed"))
    return dict(days=result,cutoff_applied=cutoff is not None,
                retention_scope="exact selected provider series and requested completed days",
                import_attempt_counts_included=False,coverage_verified=False,
                note="Additional retained acquisition revisions are not duplicate exact keys; legacy revision zero has unknown acquisition, and empty retained dates do not prove no market activity.")


def bars(pool,body):
    require_reader(pool)
    scope=read_scope(body,page=True)
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        identity=_load_series(c,scope["series_id"])
        rows=_rows(c,identity,scope,BAR_LIMIT+1)
        read_at=q(c,"SELECT now()").scalar_one().isoformat()
    more=len(rows)>BAR_LIMIT;rows=rows[:BAR_LIMIT]
    return seal(dict(scope=scope,identity=identity,items=rows,next=rows[-1]["ts"] if more else None,
                     read_at=read_at,**identity_flags(identity),snapshot_atomic=False,
                     note="Exact source timestamp keyset; later imports may change subsequent pages. Acquisition filtering is not a historical central-database snapshot."))


def _job_rows(c,identity,scope):
    if identity["archive"]!="dhan":
        return dict(state="not_retained_for_this_archive",items=[],truncated=False)
    # Keep the latest centrally imported snapshot per source window, but the
    # source job has no acquisition timestamp. Never use it as as-of proof.
    rows=q(c,"""SELECT DISTINCT ON(first_day,end_exclusive)
            first_day,end_exclusive,status,attempts,reported_rows,snapshot_digest,imported_at,batch_digest
        FROM gb_market.derivative_source_jobs
        WHERE series_id=:sid AND first_day<=:b AND end_exclusive>:a
        ORDER BY first_day,end_exclusive,imported_at DESC,snapshot_digest LIMIT 101""",
        sid=identity["series_id"],a=day(scope["first"]),b=day(scope["last"])).mappings().all()
    truncated=len(rows)>MAX_JOB_ROWS
    items=[dict(r,first_day=r["first_day"].isoformat(),end_exclusive=r["end_exclusive"].isoformat(),
                imported_at=r["imported_at"].isoformat()) for r in rows[:MAX_JOB_ROWS]]
    return dict(state="latest_imported_job_snapshots",items=items,truncated=truncated,
                coverage_verified=False,acquisition_cutoff_applied=False)


def _future_evidence(c,identity,scope):
    if identity["archive"]!="dhan" or identity["instrument_kind"] not in ("FUTIDX","FUTSTK"):
        return dict(state="not_applicable",items=[],exchange_verified=False)
    rows=q(c,"""SELECT source_scope->'future_contract_evidence'
        FROM gb_market.derivative_batches
        WHERE series_id=:sid AND source_scope ? 'future_contract_evidence'
        ORDER BY jsonb_array_length(source_scope->'future_contract_evidence') DESC,imported_at DESC,digest DESC
        LIMIT 1""",sid=identity["series_id"]).scalar_one_or_none()
    if rows is None:
        return dict(state="not_retained",items=[],exchange_verified=False)
    verify_future_contract_evidence(identity,rows,datetime.now(timezone.utc))
    cutoff=datetime.fromisoformat(scope["as_of"]) if scope["as_of"] else None
    entries=[entry for entry in rows if cutoff is None or
             datetime.fromisoformat(entry["evidence"]["source"]["observed_at"])<=cutoff]
    return dict(state="provider_master_observed" if entries else "not_observed_at_cutoff",
                items=entries,exchange_verified=False,
                note="Observed provider master snapshots only. No inference of earlier contract terms or listing inception.")


def _option_evidence(c,identity,scope,*,now=None):
    unavailable=dict(items=[],exchange_verified=False,execution_eligible=False)
    if (identity["archive"]!="dhan" or identity["identity_kind"]!="provider_security"
            or identity["instrument_kind"] not in ("OPTIDX","OPTSTK")):
        return dict(unavailable,state="not_applicable")
    # Use a single bounded, previously sealed page for the exact series.
    # Relative rolling rows and other provider IDs cannot supply these terms.
    rows=q(c,"""SELECT source_scope->'option_contract_evidence'
        FROM gb_market.derivative_batches
        WHERE series_id=:sid AND source_scope ? 'option_contract_evidence'
        ORDER BY jsonb_array_length(source_scope->'option_contract_evidence') DESC,imported_at DESC,digest DESC
        LIMIT 1""",sid=identity["series_id"]).scalar_one_or_none()
    if rows is None:
        return dict(unavailable,state="not_retained")
    verify_option_contract_evidence(identity,rows,now or datetime.now(timezone.utc))
    cutoff=datetime.fromisoformat(scope["as_of"]) if scope["as_of"] else None
    entries=[entry for entry in rows if cutoff is None or
             datetime.fromisoformat(entry["evidence"]["source"]["observed_at"])<=cutoff]
    return dict(unavailable,state="provider_master_observed" if entries else "not_observed_at_cutoff",
                items=entries,note="Scoped provider-master metadata, not proof of exchange listing, coverage or execution authorization.")


def inspect(pool,body):
    require_reader(pool)
    scope=read_scope(body)
    a,b=day(scope["first"]),day(scope["last"])
    dates=[(a+timedelta(days=i)).isoformat() for i in range((b-a).days+1)]
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        identity=_load_series(c,scope["series_id"])
        rows=_rows(c,identity,scope,MAX_SUMMARY_ROWS+1)
        if len(rows)>MAX_SUMMARY_ROWS:raise ValueError("archive summary row bound exceeded")
        revisions=_retained_revision_rows(c,identity,scope)
        cal=calendar_rows(c,scope["first"],scope["last"])
        jobs=_job_rows(c,identity,scope)
        future_contract_evidence=_future_evidence(c,identity,scope)
        option_contract_evidence=_option_evidence(c,identity,scope)
        read_at=q(c,"SELECT now()").scalar_one().isoformat()
    quality=summarize(identity,dates,rows,cal)
    return seal(dict(scope=scope,identity=identity,quality=quality,jobs=jobs,
                     retained_revisions=retained_revision_evidence(dates,revisions,quality,scope),
                     future_contract_evidence=future_contract_evidence,
                     option_contract_evidence=option_contract_evidence,read_at=read_at,
                     **identity_flags(identity),snapshot_atomic=True,
                     limitations=["Archived observations only; no live order or execution authority.",
                        "Dhan rolling relative strikes and legacy futures proxy rows are never treated as exact contracts.",
                        "OI change uses only consecutive observed same-source comparable minute bars within a day.",
                        "Legacy Upstox zeros may mean missing fields; acquisition times are not stored.",
                        "Reviewed session grid comparison is nominal only; actual contract trading activity and inception are not inferred.",
                        "A cutoff applies to Dhan bar acquisition timestamps, not later-imported job or calendar evidence."]))


def overview(pool):
    require_reader(pool)
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        rows=q(c,"""SELECT archive,identity_kind,instrument_kind,interval_minutes,count(*) AS series
            FROM gb_market.derivative_series GROUP BY archive,identity_kind,instrument_kind,interval_minutes
            ORDER BY archive,identity_kind,instrument_kind,interval_minutes""").mappings().all()
        receipts=q(c,"""SELECT archive,count(*) AS batches,sum(observation_count) AS row_attempts,
            min(first_day) AS first_requested,max(last_day) AS last_requested,max(imported_at) AS latest_import
            FROM gb_market.derivative_batches GROUP BY archive ORDER BY archive""").mappings().all()
        recent=q(c,"""SELECT digest,archive,series_id,first_day,last_day,observation_count,imported_at
            FROM gb_market.derivative_batches ORDER BY imported_at DESC,digest LIMIT 20""").mappings().all()
    return dict(series=[dict(r) for r in rows],
                batches=[dict(r,first_requested=r["first_requested"].isoformat(),last_requested=r["last_requested"].isoformat(),
                              latest_import=r["latest_import"].isoformat(),row_attempts=str(r["row_attempts"])) for r in receipts],
                recent=[dict(r,first_day=r["first_day"].isoformat(),last_day=r["last_day"].isoformat(),
                             imported_at=r["imported_at"].isoformat()) for r in recent],
                live=False,execution_eligible=False,coverage_verified=False,
                note="Row attempts include exact repeated keys and acquisition revisions; requested dates are import scopes, not observed coverage.")


def receipt(pool,body):
    if not isinstance(body,dict) or set(body)!={"digest"}:
        raise ValueError("invalid derivative receipt scope")
    return seal(batch_receipt(pool,body["digest"]))

# The existing Workspace replay consumes this exact archive adapter. It is
# deliberately not a second pricing, OI or support/resistance engine.
LAB_UNDERLYINGS={"NIFTY":"N50","BANKNIFTY":"BN","SENSEX":"SEN","FINNIFTY":"FIN"}


def _lab_underlying(value):
    if value not in LAB_UNDERLYINGS:raise ValueError("unsupported archived underlying")
    return LAB_UNDERLYINGS[value]


def lab_expiries(pool,underlying,year,month):
    require_reader(pool)
    code=_lab_underlying(underlying)
    integer(year,1990,datetime.now(IST).year);integer(month,1,12)
    start=date(year,month,1);end=date(year+int(month==12),1 if month==12 else month+1,1)
    with pool.transaction() as c:
        rows=q(c,"""SELECT DISTINCT expiry FROM gb_market.derivative_series
            WHERE archive='upstox_option' AND identity_kind='expired_option' AND underlying=:u
              AND expiry>=:a AND expiry<:b ORDER BY expiry LIMIT 32""",u=code,a=start,b=end).scalars().all()
    return dict(underlying=underlying,expiries=[r.isoformat() for r in rows],
                source="central_upstox_option_archive",coverage_verified=False)


def lab_contracts(pool,underlying,expiry,prefix,after):
    require_reader(pool)
    code=_lab_underlying(underlying);ex=day(expiry)
    if not isinstance(prefix,str) or not re.fullmatch(r"[0-9.]{0,20}",prefix):
        raise ValueError("invalid archive strike prefix")
    integer(after,0,10000)
    with pool.transaction() as c:
        rows=q(c,"""SELECT * FROM gb_market.derivative_series
          WHERE archive='upstox_option' AND identity_kind='expired_option'
            AND underlying=:u AND expiry=:ex AND strike::text LIKE :prefix
          ORDER BY strike,option_type,series_id OFFSET :offset LIMIT 101""",
          u=code,ex=ex,prefix=prefix+"%",offset=after).mappings().all()
    items=[]
    for raw in rows[:100]:
        r=series_row(raw)
        items.append(dict(symbol=r["series_id"],label=r["metadata"]["trading_symbol"] or r["source_key"],
            expiry=r["expiry"],strike=r["strike"],option_type=r["option_type"],exchange=r["segment"].split("_")[0],
            lot_size=r["lot_size"],tick_size=None,provider_key=r["source_key"],series_id=r["series_id"],
            metadata_digest=r["metadata_digest"],identity_certified=False))
    return dict(underlying=underlying,expiry=expiry,contracts=items,
                next=after+100 if len(rows)>100 and after<10000 else None,
                source="central_upstox_option_archive",lot_tick_verified=False)


def _lab_sample(rows,calendar,segment,session_day):
    from gap_recovery import minute_grid
    from .market_inspector import empty_calendar
    cal=calendar.get((segment,session_day),empty_calendar(segment,session_day))
    expected=None if cal["status"]=="unknown" else minute_grid(cal["spans"])
    base=(day(session_day)-date(1970,1,1)).days*1440
    kept=[];extra=[]
    for r in rows:
        minute=r[0]-base
        if expected is not None and minute not in expected:extra.append(r[0])
        else:kept.append(r)
    return dict(rows=kept,expected_minutes=len(expected) if expected is not None else None,
                missing_minutes=len(expected-{r[0]-base for r in kept}) if expected is not None else None,
                excluded_outside_reviewed_grid=extra,calendar=cal)


def lab_session(pool,underlying,expiry,selected,session_day,*,include_source_evidence=False):
    """One exact stored session, no broker requests, no implicit source fallback."""
    require_reader(pool)
    code=_lab_underlying(underlying);ex=day(expiry);d=day(session_day)
    if not date(1990,1,1)<=d<datetime.now(IST).date() or d>ex:
        raise ValueError("choose completed session before or on archived expiry")
    if not isinstance(selected,list) or not 1<=len(selected)<=4:
        raise ValueError("select one to four archived contract IDs")
    selected=[hash_text(x) for x in selected]
    if len(set(selected))!=len(selected):raise ValueError("duplicate archived contract")
    from .pg_index_minutes import EPOCH,SOURCE
    from .market_inspector import INDEX_SEGMENTS
    from .derivative_quality import actual_count
    from .derivative_identity import INDICES
    base=(d-EPOCH).days*1440
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        calendar=calendar_rows(c,session_day,session_day)
        expiry_cal=calendar_rows(c,expiry,expiry).get((INDICES[code],expiry))
        if expiry_cal and expiry_cal["status"]=="closed":
            raise ValueError("archived expiry conflicts with reviewed closed session")
        expiry_end=expiry_cal["spans"][-1][1] if expiry_cal and expiry_cal["status"]=="open" else 930
        raw_spot=q(c,"""SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_bars
            WHERE instrument=:u AND source=:source AND minute>=:lo AND minute<:hi ORDER BY minute LIMIT 1441""",
            u=code,source=SOURCE,lo=base,hi=base+1440).mappings().all()
        if len(raw_spot)>1440:raise ValueError("archive spot session exceeds minute bound")
        spot_rows=[(r["minute"],*(str(r[k]) for k in ("open","high","low","close")),r["volume"]) for r in raw_spot]
        spot=_lab_sample(spot_rows,calendar,INDEX_SEGMENTS[code],session_day)
        items=[];receipts=set()
        for sid in selected:
            i=_load_series(c,sid)
            if i["archive"]!="upstox_option" or i["identity_kind"]!="expired_option" or i["underlying"]!=code or i["expiry"]!=expiry:
                raise ValueError("archive contract scope mismatch")
            scope=dict(series_id=sid,first=session_day,last=session_day,as_of=None)
            bars=_rows(c,i,scope,1441)
            if len(bars)>1440:raise ValueError("archive contract session exceeds minute bound")
            sample=[];source_by_minute={}
            for r in bars:
                local=datetime.fromtimestamp(r["ts"],IST)
                if local.second or local.microsecond:raise ValueError("archive timestamp not minute aligned")
                m=base+local.hour*60+local.minute
                sample.append((m,*(r[k] for k in ("open","high","low","close")),
                               actual_count(r,"volume"),actual_count(r,"oi")))
                receipts.add(r["batch_digest"])
                if include_source_evidence:source_by_minute[str(m)]=dict(batch_digest=r["batch_digest"],observed_at=r["observed_at"],revision_epoch=r["revision_epoch"])
            contract=dict(symbol=sid,label=i["metadata"]["trading_symbol"] or i["source_key"],
                          expiry=expiry,strike=i["strike"],option_type=i["option_type"],exchange=i["segment"].split("_")[0],
                          lot_size=i["lot_size"],tick_size=None,provider_key=i["source_key"],series_id=sid,
                          metadata_digest=i["metadata_digest"],identity_certified=False)
            retained=_lab_sample(sample,calendar,i["segment"],session_day)
            if include_source_evidence:retained["source_evidence"]={str(row[0]):source_by_minute[str(row[0])] for row in retained["rows"]}
            items.append(dict(contract=contract,sample=retained))
        acquired=q(c,"SELECT now()").scalar_one().isoformat()
    return dict(underlying=underlying,day=session_day,expiry=expiry,spot=spot,items=items,
                source="central_upstox_option_archive",calendar_verified=False,
                archive_session=True,expiry_end_minute=expiry_end,expiry_calendar=expiry_cal,
                spot_source=SOURCE,contract_source="upstox_option",
                source_acquisition_available=False,read_at=acquired,batch_digests=sorted(receipts),
                source_note="Stored legacy spot and exact archived option identities; independent spot provider certification unavailable. Unknown acquisition times and legacy substituted zero counts remain unavailable.")
