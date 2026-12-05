"""Bounded read-only provider archive queries for the existing Data Centre."""
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import re
from zoneinfo import ZoneInfo

from sqlalchemy import text
from .derivative_identity import ARCHIVES,INDICES,INSTRUMENTS,integer
from .derivative_plans import completed_range,epoch_bounds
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
        cal=calendar_rows(c,scope["first"],scope["last"])
        jobs=_job_rows(c,identity,scope)
        read_at=q(c,"SELECT now()").scalar_one().isoformat()
    quality=summarize(identity,dates,rows,cal)
    return seal(dict(scope=scope,identity=identity,quality=quality,jobs=jobs,read_at=read_at,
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
