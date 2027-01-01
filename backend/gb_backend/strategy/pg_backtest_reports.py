"""Private completed historical runs; no provider, execution or strategy mutation."""
import hashlib
import json
import zlib
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from .backtest_chart_archive import read_archived_chart

MAX_REPORT = 16 * 1024 * 1024
MAX_CHARTS = 64 * 1024 * 1024


def _q(c, sql, **params):
    return c.execute(text(sql),params)


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)


def request_digest(body):
    return hashlib.sha256(canonical({k:v for k,v in body.items() if k!="run_id"}).encode("utf-8")).hexdigest()


def parse_run_id(value):
    try:
        parsed=UUID(value)
        if str(parsed)!=value:raise ValueError()
        return parsed
    except (ValueError,TypeError,AttributeError):
        raise Denied("invalid_backtest_run") from None


def _record(c,owner,run_id):
    return _q(c,"""SELECT strategy_id,revision_hash,request_hash,input_snapshot,report,storage_format,attempt_id
        FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r""",
        u=owner,r=run_id).mappings().first()


def _response(row,run_id,*,c=None,owner=None):
    fmt=row["storage_format"]
    if fmt=="paged_v1":
        from .pg_backtest_paged import read_paged_report
        if c is None or owner is None:raise Denied("backtest_persistence_unavailable")
        report=read_paged_report(c,owner,run_id,row=row)
    elif fmt=="legacy_v1":
        report=row["report"]
    else:
        raise Denied("backtest_persistence_unavailable")
    snapshot=row["input_snapshot"]
    raw=canonical(snapshot)
    # Old records remain readable even if exact original JSON number spelling
    # is unavailable. Never imply a matching immutable revision in that case.
    witness=raw if hashlib.sha256(raw.encode("utf-8")).hexdigest()==row["revision_hash"] else None
    return dict(report,run_id=str(run_id),input_snapshot=snapshot,input_snapshot_canonical_json=witness)


def previous(c,owner,run_id,digest,strategy_id,revision):
    row=_record(c,owner,run_id)
    if row is None:return None
    if row["request_hash"]!=digest or str(row["strategy_id"])!=str(strategy_id) or row["revision_hash"]!=revision:
        raise Denied("backtest_run_conflict")
    return _response(row,run_id,c=c,owner=owner)


def retain(c,owner,run_id,digest,saved,result,charts):
    """First successful commit wins; same request replay returns original bytes."""
    from .pg_strategy_library import lock_active_revision
    sid=UUID(saved["strategy_id"])
    revision=saved["snapshot_hash"]
    existing=previous(c,owner,run_id,digest,sid,revision)
    if existing is not None:return existing
    # Serialize with archive; never attach an artifact to another revision.
    lock_active_revision(c,owner,sid,revision,instrument=saved["instrument"])
    snapshot=saved["settings"]
    if result.get("backtest_performed") is not True or result.get("live_orders_enabled") is not False:
        raise Denied("backtest_report_scope_mismatch")
    if result.get("strategy_id")!=str(sid) or result.get("snapshot_hash")!=revision or result.get("execution_eligible") is not False:
        raise Denied("backtest_report_scope_mismatch")
    body=canonical(result)
    chart_data=canonical(charts).encode("utf-8")
    if len(body.encode("utf-8"))>MAX_REPORT or len(chart_data)>MAX_CHARTS:
        raise ValueError("Completed report exceeds storage limit; narrow the date range")
    _q(c,"""INSERT INTO gb_private.completed_backtest_reports
        (owner_id,run_id,strategy_id,revision_hash,request_hash,input_snapshot,report,charts)
        VALUES(:u,:r,:s,:h,:d,CAST(:i AS jsonb),CAST(:p AS jsonb),:charts)
        ON CONFLICT (owner_id,run_id) DO NOTHING""",u=owner,r=run_id,s=sid,h=revision,d=digest,
        i=canonical(snapshot),p=body,charts=zlib.compress(chart_data))
    stored=previous(c,owner,run_id,digest,sid,revision)
    if stored is None:raise Denied("backtest_persistence_unavailable")
    return stored


def list_owned(c,owner,strategy_id,revision):
    from .pg_strategy_library import revision_hash_valid
    sid=parse_run_id(strategy_id)
    if not revision_hash_valid(revision):raise Denied("invalid_strategy")
    rows=_q(c,"""SELECT run_id,created_at,report->'result'->'stats'->'all' AS stats,
        report->'result'->'meta' AS meta FROM gb_private.completed_backtest_reports
        WHERE owner_id=:u AND strategy_id=:s AND revision_hash=:h
        ORDER BY created_at DESC,run_id LIMIT 101""",u=owner,s=sid,h=revision).mappings().all()
    return {"items":[{"run_id":str(r["run_id"]),"created_at":r["created_at"].isoformat(),
                     "stats":r["stats"],"meta":r["meta"]} for r in rows[:100]],
            "truncated":len(rows)>100}


def read_owned(c,owner,run_id):
    rid=parse_run_id(run_id)
    row=_record(c,owner,rid)
    if row is None:raise Denied("not_found")
    return _response(row,rid,c=c,owner=owner)


def read_chart(c,owner,run_id,trade_index,leg_index):
    rid=parse_run_id(run_id)
    if type(trade_index) is not int or type(leg_index) is not int or min(trade_index,leg_index)<0:
        raise Denied("invalid_backtest_chart")
    row=_q(c,"""SELECT charts,storage_format FROM gb_private.completed_backtest_reports
        WHERE owner_id=:u AND run_id=:r""",u=owner,r=rid).mappings().first()
    if row is None:raise Denied("not_found")
    if row["storage_format"]=="paged_v1":
        from .pg_backtest_paged import read_paged_chart
        return read_paged_chart(c,owner,rid,trade_index,leg_index)
    if row["storage_format"]!="legacy_v1":raise Denied("backtest_persistence_unavailable")
    chart=read_archived_chart(bytes(row["charts"]),f"{trade_index}:{leg_index}",max_bytes=MAX_CHARTS)
    if chart is None:raise Denied("not_found")
    return chart
