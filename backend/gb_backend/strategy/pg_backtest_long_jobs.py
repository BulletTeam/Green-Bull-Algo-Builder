"""Internal durable long Backtest job and lease registry.

No worker, public endpoint, market scan, provider request or trading authority.
Source binding is admitted only after actual preparation by a future worker.
"""
from datetime import date
from functools import wraps
from hashlib import sha256
import json
from uuid import UUID

from sqlalchemy.exc import DBAPIError
from desk_auth import Denied
from . import pg_backtest_reports as reports
from .pg_strategy_library import lock_active_revision, revision_hash_valid
from ..database import backtest_source_generation as generation

from .backtest_long_input_policy import MAX_LONG_BACKTEST_CALENDAR_DAYS
MAX_WINDOW_DAYS=MAX_LONG_BACKTEST_CALENDAR_DAYS


def _q(c,sql,**kwargs):
    return reports._q(c,sql,**kwargs)


def _errors(fn):
    @wraps(fn)
    def call(*args,**kwargs):
        try:
            return fn(*args,**kwargs)
        except DBAPIError as exc:
            code=getattr(exc.orig,"sqlstate",getattr(exc.orig,"pgcode",None))
            message={"GB012":"long_backtest_lease_unavailable",
                     "GB013":"long_backtest_admission_unavailable",
                     "GB014":"long_backtest_binding_conflict"}.get(code)
            if message:
                raise Denied(message) from None
            raise
    return call


def _id(value):
    if type(value) is UUID:
        return value
    return reports.parse_run_id(value)


def _blob(value,limit):
    if type(value) is not dict or any(type(k) is not str for k in value):
        raise ValueError("invalid long Backtest witness")
    raw=reports.canonical(value).encode("utf-8")
    if not 2<=len(raw)<=limit:
        raise ValueError("long Backtest witness exceeds bound")
    return raw,sha256(raw).hexdigest()


def _decode(raw,digest,limit):
    raw=bytes(raw)
    value=json.loads(raw)
    witness,actual=_blob(value,limit)
    if witness!=raw or actual!=digest:
        raise Denied("long_backtest_binding_conflict")
    return value


def _hash(value):
    if not revision_hash_valid(value):
        raise ValueError("invalid long Backtest digest")
    return value


def _scope(scope,saved):
    if type(scope) is not dict or set(scope)!={"instrument","first","last"} or scope["instrument"]!=saved["instrument"]:
        raise ValueError("invalid long Backtest central scope")
    first,last=generation._scope(scope["instrument"],scope["first"],scope["last"])
    if not 0<=(last-first).days<MAX_WINDOW_DAYS:
        raise ValueError("long Backtest scope exceeds structural date bound")
    return first,last


def _job(c,owner,rid):
    row=_q(c,"""SELECT strategy_id,revision_hash,instrument,first_day,last_day,
        request_json,request_hash,scope_json,scope_hash,policy_json,policy_hash
        FROM gb_private.long_backtest_jobs WHERE owner_id=:u AND run_id=:r""",
        u=owner,r=rid).mappings().first()
    if row is None:
        return None
    return row


def _source(c,owner,rid):
    return _q(c,"""SELECT source_json,source_hash,dataset_hash,model_hash,seal_hash,
        receipt_hash,binding_hash,engine_hash,generation_hash,calendar_hash
        FROM gb_private.long_backtest_job_sources WHERE owner_id=:u AND run_id=:r""",
        u=owner,r=rid).mappings().first()


def _status(c,owner,rid):
    row=_q(c,"SELECT * FROM gb_private.long_backtest_status(:u,:r)",u=owner,r=rid).mappings().first()
    if row is None:
        raise Denied("not_found")
    return dict(row)


def _response(c,owner,rid,row):
    source=_source(c,owner,rid)
    return dict(run_id=str(rid),strategy_id=str(row["strategy_id"]),snapshot_hash=row["revision_hash"],
        instrument=row["instrument"],first=row["first_day"].isoformat(),last=row["last_day"].isoformat(),
        request=_decode(row["request_json"],row["request_hash"],131072),request_hash=row["request_hash"],
        scope=_decode(row["scope_json"],row["scope_hash"],4096),scope_hash=row["scope_hash"],
        policy=_decode(row["policy_json"],row["policy_hash"],131072),policy_hash=row["policy_hash"],
        source=None if source is None else _decode(source["source_json"],source["source_hash"],262144),
        source_hash=None if source is None else source["source_hash"],**_status(c,owner,rid))


@_errors
def submit(c,owner,run_id,saved,request,scope,policy):
    """Immutable idempotent admission; no source witness at submission."""
    rid=_id(run_id)
    sid=_id(saved["strategy_id"])
    revision=_hash(saved["snapshot_hash"])
    first,last=_scope(scope,saved)
    if type(request) is not dict or request.get("strategy_id")!=str(sid) or request.get("snapshot_hash")!=revision:
        raise Denied("long_backtest_binding_conflict")
    if "run_id" in request and request["run_id"]!=str(rid):
        raise Denied("long_backtest_binding_conflict")
    request={k:v for k,v in request.items() if k!="run_id"}
    if any(k in request and request[k]!=scope[k] for k in ("instrument","first","last")):
        raise Denied("long_backtest_binding_conflict")
    if "source" in request and request["source"]!="existing_archive":
        raise Denied("long_backtest_binding_conflict")
    if type(policy) is not dict or not policy or any(policy.get(k,False) is not False for k in
            ("execution_eligible","live_orders_enabled","live")):
        raise Denied("long_backtest_binding_conflict")
    request_raw,request_hash=_blob(request,131072)
    scope_raw,scope_hash=_blob(scope,4096)
    policy_raw,policy_hash=_blob(policy,131072)
    def same(row):
        return (row["strategy_id"]==sid and row["revision_hash"]==revision
            and row["instrument"]==scope["instrument"] and row["first_day"]==first and row["last_day"]==last
            and bytes(row["request_json"])==request_raw and row["request_hash"]==request_hash
            and bytes(row["scope_json"])==scope_raw and row["scope_hash"]==scope_hash
            and bytes(row["policy_json"])==policy_raw and row["policy_hash"]==policy_hash)
    row=_job(c,owner,rid)
    if row is None:
        lock_active_revision(c,owner,sid,revision,instrument=scope["instrument"])
        _q(c,"""INSERT INTO gb_private.long_backtest_jobs
           (owner_id,run_id,strategy_id,revision_hash,instrument,first_day,last_day,
            request_json,request_hash,scope_json,scope_hash,policy_json,policy_hash)
           VALUES(:u,:r,:s,:h,:inst,:first,:last,:rq,:rh,:sq,:sh,:pq,:ph)
           ON CONFLICT(owner_id,run_id) DO NOTHING""",u=owner,r=rid,s=sid,h=revision,
           inst=scope["instrument"],first=first,last=last,rq=request_raw,rh=request_hash,
           sq=scope_raw,sh=scope_hash,pq=policy_raw,ph=policy_hash)
        row=_job(c,owner,rid)
    if row is None or not same(row):
        raise Denied("long_backtest_binding_conflict")
    return _response(c,owner,rid,row)


@_errors
def inspect(c,owner,run_id):
    rid=_id(run_id)
    row=_job(c,owner,rid)
    if row is None:
        raise Denied("not_found")
    return _response(c,owner,rid,row)


def _transition(c,owner,rid,action,epoch=None,lease_id=None,seconds=None,reason=None):
    return _q(c,"""SELECT gb_private.long_backtest_transition(:u,:r,:act,:epoch,:token,:seconds,:reason)""",
        u=owner,r=rid,act=action,epoch=epoch,token=lease_id,seconds=seconds,reason=reason).scalar_one()


@_errors
def claim_next(c,owner,lease_seconds):
    """At most one owned queued job under a real bounded DB lease."""
    if type(lease_seconds) is not int or not 1<=lease_seconds<=300:
        raise ValueError("invalid long Backtest lease")
    row=_q(c,"SELECT * FROM gb_private.long_backtest_claim(:u,:secs)",u=owner,secs=lease_seconds).mappings().first()
    if row is None:
        return None
    rid=row["run_id"]
    job=_job(c,owner,rid)
    if job is None:
        raise Denied("long_backtest_binding_conflict")
    try:
        lock_active_revision(c,owner,job["strategy_id"],job["revision_hash"],instrument=job["instrument"])
    except Denied:
        _transition(c,owner,rid,"fail",row["lease_epoch"],row["lease_id"],reason="revision_unavailable")
        return None
    return dict(job=_response(c,owner,rid,job),lease_epoch=row["lease_epoch"],
                lease_id=row["lease_id"],lease_until=row["lease_until"])


def _authorize(c,owner,rid,epoch,lease_id):
    if type(epoch) is not int or epoch<1 or type(lease_id) is not UUID:
        raise Denied("long_backtest_lease_unavailable")
    job=_job(c,owner,rid)
    if job is None:
        raise Denied("not_found")
    # Same short transaction: owner/run lock before revision/lease locks,
    # matching the parent guard. Recheck current expiry inside publication.
    _q(c,"SELECT gb_private.long_backtest_run_lock(:u,:r)",u=owner,r=rid)
    lock_active_revision(c,owner,job["strategy_id"],job["revision_hash"],instrument=job["instrument"])
    _q(c,"SELECT gb_private.long_backtest_require_lease(:u,:r,:e,:l)",u=owner,r=rid,e=epoch,l=lease_id)
    for key,value in (("gb.long_backtest_run_id",str(rid)),("gb.long_backtest_lease_epoch",str(epoch)),
                      ("gb.long_backtest_lease_id",str(lease_id))):
        _q(c,"SELECT set_config(:key,:value,true)",key=key,value=value)
    return job


def _validate_binding(binding,job):
    # This proves exact witness shape/scope, not the actual archive. The
    # future worker must obtain and recheck authoritative source generation.
    if (type(binding) is not dict or set(binding)!={"source","routing","coverage_token","dataset_sha256",
            "strategy_id","revision_hash","scope","snapshot"} or binding["source"]!="existing_archive"
            or binding["routing"] is not None or binding["strategy_id"]!=str(job["strategy_id"])
            or binding["revision_hash"]!=job["revision_hash"]):
        raise Denied("long_backtest_binding_conflict")
    scope=binding["scope"]
    expected=dict(instrument=job["instrument"],first=job["first_day"].isoformat(),
                  last=job["last_day"].isoformat())
    if (type(scope) is not dict or any(scope.get(k)!=v for k,v in expected.items())
            or scope.get("option_archive")!="upstox_option"
            or scope.get("spot_source") not in ("upstox_spot","legacy_gb_spot")):
        raise Denied("long_backtest_binding_conflict")
    snapshot=binding["snapshot"]
    if type(snapshot) is not dict or set(snapshot)!={"generation","model_sha256","seal_sha256",
            "receipt_sha256","binding_sha256","engine_sha256"}:
        raise Denied("long_backtest_binding_conflict")
    g=snapshot["generation"]
    generation._validate_expected(g)
    if any(g.get(k)!=v for k,v in expected.items()):
        raise Denied("long_backtest_binding_conflict")
    _hash(binding["coverage_token"])
    return dict(dataset=_hash(binding["dataset_sha256"]),model=_hash(snapshot["model_sha256"]),
        seal=_hash(snapshot["seal_sha256"]),receipt=_hash(snapshot["receipt_sha256"]),
        binding=_hash(snapshot["binding_sha256"]),engine=_hash(snapshot["engine_sha256"]),
        generation=_hash(g["generation_sha256"]),calendar=_hash(g["calendar_sha256"]))


@_errors
def bind_source(c,owner,run_id,lease_epoch,lease_id,binding):
    """Bind exact actual source/model witness once; exact retry only."""
    rid=_id(run_id)
    job=_authorize(c,owner,rid,lease_epoch,lease_id)
    evidence=_validate_binding(binding,job)
    raw,digest=_blob(binding,262144)
    _q(c,"""INSERT INTO gb_private.long_backtest_job_sources
       (owner_id,run_id,source_json,source_hash,dataset_hash,model_hash,seal_hash,receipt_hash,
        binding_hash,engine_hash,generation_hash,calendar_hash)
       VALUES(:u,:r,:raw,:digest,:dataset,:model,:seal,:receipt,:binding,:engine,:generation,:calendar)
       ON CONFLICT(owner_id,run_id) DO NOTHING""",u=owner,r=rid,raw=raw,digest=digest,**evidence)
    row=_source(c,owner,rid)
    if row is None or bytes(row["source_json"])!=raw or row["source_hash"]!=digest:
        raise Denied("long_backtest_binding_conflict")
    return digest


@_errors
def authorize_publication(c,owner,run_id,lease_epoch,lease_id,expected_source_hash):
    """Caller must hold actual market publication guard outside this tx.

    Use in the same final workspace transaction as existing paged report
    insertion; parent DB triggers enforce lease and source hash then mark
    success only on a true parent insertion.
    """
    rid=_id(run_id)
    job=_authorize(c,owner,rid,lease_epoch,lease_id)
    row=_source(c,owner,rid)
    if row is None or row["source_hash"]!=_hash(expected_source_hash):
        raise Denied("long_backtest_binding_conflict")
    binding=_decode(row["source_json"],row["source_hash"],262144)
    _validate_binding(binding,job)
    return binding


@_errors
def renew(c,owner,run_id,lease_epoch,lease_id,lease_seconds):
    if type(lease_seconds) is not int or not 1<=lease_seconds<=300:
        raise ValueError("invalid long Backtest lease")
    return _transition(c,owner,_id(run_id),"renew",lease_epoch,lease_id,seconds=lease_seconds)


@_errors
def fail(c,owner,run_id,lease_epoch,lease_id,reason):
    return _transition(c,owner,_id(run_id),"fail",lease_epoch,lease_id,reason=reason)


@_errors
def cancel(c,owner,run_id):
    return _transition(c,owner,_id(run_id),"cancel")


@_errors
def interrupt_expired(c,owner,run_id):
    return _transition(c,owner,_id(run_id),"expire")


@_errors
def requeue(c,owner,run_id,expected_source_hash=None):
    rid=_id(run_id)
    job=_job(c,owner,rid)
    if job is None:
        raise Denied("not_found")
    lock_active_revision(c,owner,job["strategy_id"],job["revision_hash"],instrument=job["instrument"])
    bound=_source(c,owner,rid)
    if (None if bound is None else bound["source_hash"])!=expected_source_hash:
        raise Denied("long_backtest_binding_conflict")
    return _transition(c,owner,rid,"requeue")
