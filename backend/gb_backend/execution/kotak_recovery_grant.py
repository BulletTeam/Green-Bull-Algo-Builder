"""Host recovery-grant intake and owner ledger pinning (no transport or gate hooks).

A grant is independent of the short entry approval, cannot renew that approval,
and is not evidence that any order should be sent. The actual run ID is bound
in PostgreSQL before the first attempt; neither a browser nor this module
generates the operator's private file.
"""
from dataclasses import dataclass
import datetime as dt
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import UUID

from desk_auth import Denied
from .kotak_runtime import IST, _read_private, _json_object, _reject_json_constant
from .pg_order_lifecycle import _live_run, _observed_scope, q, read_live_run_state

FILENAME = "kotak-recovery-grant.json"
KEYS = frozenset(("grant_id", "owner_id", "account_id", "strategy_id",
    "strategy_revision", "build_revision", "entry_hash", "mapping_hash",
    "issued_at", "entry_until", "recover_until", "source"))
SOURCE = "operator_verified_exit_cancel_only"


@dataclass(frozen=True)
class RecoveryGrant:
    grant_id: UUID
    owner_id: UUID
    account_id: UUID
    strategy_id: UUID
    strategy_revision: str
    build_revision: str
    entry_hash: str
    mapping_hash: str
    issued_at: dt.datetime
    entry_until: dt.datetime
    recover_until: dt.datetime
    permit_hash: str
    broker_cutoff: dt.datetime | None = None
    broker_cutoff_digest: str | None = None
    broker_verified_at: dt.datetime | None = None


def _aware(now):
    if not isinstance(now, dt.datetime) or now.utcoffset() is None:
        raise ValueError("aware clock required")
    return now


def _hex(value, size):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{"+str(size)+"}",value):
        raise ValueError("invalid recovery digest")
    return value


def _uid(value):
    ident=UUID(value)
    if str(ident)!=value:raise ValueError("noncanonical UUID")
    return ident


def read_recovery_grant(runtime_dir, now):
    """Read the independent operator-owned file; no session or broker access."""
    now=_aware(now)
    raw=_read_private(Path(runtime_dir)/FILENAME)
    try:
        doc=json.loads(raw,object_pairs_hook=_json_object,parse_constant=_reject_json_constant)
        if not isinstance(doc,dict) or set(doc) not in (KEYS,KEYS|{"broker_session"}) or doc["source"]!=SOURCE:
            raise ValueError("invalid scope")
        issued,entry,end=(_aware(dt.datetime.fromisoformat(doc[k]))
                         for k in ("issued_at","entry_until","recover_until"))
        local=now.astimezone(IST)
        if (not issued<=now<end or not 0<(entry-issued).total_seconds()<=900
                or not entry<end or not 0<(end-issued).total_seconds()<=28800
                or any(t.astimezone(IST).date()!=local.date() for t in (issued,entry,end))):
            # Exact supported session cutoff is pinned independently before entry.
            raise ValueError("invalid recovery window")
        cutoff=proof_hash=verified=None
        if "broker_session" in doc:
            session=doc["broker_session"]
            if (not isinstance(session,dict) or set(session)!={"source","cutoff","evidence_sha256","verified_at"}
                    or session["source"]!="operator_verified_same_account_session"):
                raise ValueError("invalid broker session proof")
            cutoff=_aware(dt.datetime.fromisoformat(session["cutoff"]))
            verified=_aware(dt.datetime.fromisoformat(session["verified_at"]))
            proof_hash=_hex(session["evidence_sha256"],64)
            if (not end<=cutoff or cutoff.astimezone(IST).date()!=local.date()
                    or verified.astimezone(IST).date()!=local.date() or not verified<=issued
                    or cutoff.second!=0 or cutoff.microsecond!=0):
                raise ValueError("invalid reviewed broker cutoff")
        return RecoveryGrant(*(_uid(doc[k]) for k in ("grant_id","owner_id","account_id","strategy_id")),
            _hex(doc["strategy_revision"],64),_hex(doc["build_revision"],40),
            _hex(doc["entry_hash"],64),_hex(doc["mapping_hash"],64),issued,entry,end,
            sha256(raw).hexdigest(),cutoff,proof_hash,verified)
    except (ValueError,TypeError,KeyError,ArithmeticError,UnicodeError,AttributeError):
        raise Denied("kotak_recovery_grant_invalid") from None


def mapping_fingerprint(mapping):
    """Fingerprint exact canonical/native mapping, including all integrity fields."""
    if not isinstance(mapping,dict) or not mapping:
        raise ValueError("missing mapping")
    rows=[]
    for key,value in mapping.items():
        if (not isinstance(key,tuple) or len(key)!=2
                or not all(isinstance(k,str) and k for k in key)
                or not isinstance(value,dict) or value.get("provider")!="kotak"):
            raise ValueError("invalid mapping")
        rows.append([list(key),value])
    encoded=json.dumps(sorted(rows,key=lambda row:row[0]),sort_keys=True,separators=(",",":"),
                       ensure_ascii=True,allow_nan=False).encode()
    return sha256(encoded).hexdigest()


def _check_scope(c, owner, run_id, grant):
    _observed_scope(c,owner,run_id)
    if not isinstance(grant,RecoveryGrant) or grant.owner_id!=owner:
        raise Denied("kotak_recovery_grant_scope_changed")
    run=_live_run(c,owner,run_id)
    if (run["snapshot"].get("source")!="live_supervisor"
            or run["snapshot"].get("_certified_execution_provider")!="kotak"
            or run["execution_account_id"]!=grant.account_id
            or run["strategy_id"]!=grant.strategy_id or run["strategy_revision"]!=grant.strategy_revision
            or run["snapshot"].get("session_day")!=grant.issued_at.astimezone(IST).date().isoformat()):
        raise Denied("kotak_recovery_grant_scope_changed")
    return run


def _row(c,owner,run_id):
    return q(c,"""SELECT g.owner_id,g.account_id,g.strategy_id,g.strategy_revision,g.grant_id,
        g.build_revision,g.permit_hash,g.entry_hash,g.mapping_hash,g.issued_at,g.entry_until,g.recover_until,
        t.reason FROM gb_private.kotak_recovery_grants g LEFT JOIN gb_private.kotak_recovery_grant_terminal t
        USING(owner_id,run_id) WHERE g.owner_id=:u AND g.run_id=:r""",u=owner,r=run_id).mappings().first()


def _matches(row,grant):
    return row is not None and all(row[k]==getattr(grant,k) for k in (
        "owner_id","account_id","strategy_id","strategy_revision","grant_id","build_revision",
        "permit_hash","entry_hash","mapping_hash","issued_at","entry_until","recover_until"))


def pin_recovery_grant(c,owner,run_id,grant,now,*,entry_hash,mapping_hash,build_revision):
    """Bind exactly once before a first reservation; no grant registration after expiry."""
    now=_aware(now)
    run=_check_scope(c,owner,run_id,grant)
    if (run["status"]!="running" or run["stop_requested"]
            or not grant.issued_at<=now<grant.entry_until
            or (entry_hash,mapping_hash,build_revision)!=(grant.entry_hash,grant.mapping_hash,grant.build_revision)):
        raise Denied("kotak_recovery_grant_scope_changed")
    prior=_row(c,owner,run_id)
    if prior is not None:
        if not _matches(prior,grant) or prior["reason"] is not None:
            raise Denied("kotak_recovery_grant_conflict")
        return
    if q(c,"SELECT 1 FROM gb_private.broker_run_attempts WHERE owner_id=:u AND run_id=:r LIMIT 1",
         u=owner,r=run_id).scalar():
        raise Denied("kotak_recovery_grant_late")
    # Unique grant_id prevents replay, even for another run or principal.
    result=q(c,"""INSERT INTO gb_private.kotak_recovery_grants(
        owner_id,run_id,account_id,strategy_id,strategy_revision,grant_id,build_revision,
        permit_hash,entry_hash,mapping_hash,issued_at,entry_until,recover_until)
        VALUES(:u,:r,:a,:s,:v,:g,:b,:h,:e,:m,:i,:n,:z)
        ON CONFLICT DO NOTHING RETURNING run_id""",
        u=owner,r=run_id,a=grant.account_id,s=grant.strategy_id,v=grant.strategy_revision,
        g=grant.grant_id,b=grant.build_revision,h=grant.permit_hash,e=entry_hash,m=mapping_hash,
        i=grant.issued_at,n=grant.entry_until,z=grant.recover_until).scalar()
    if result!=run_id:raise Denied("kotak_recovery_grant_conflict")


def read_bound_recovery_grant(c,owner,run_id,grant,now,*,entry_hash,mapping_hash,build_revision):
    """Read exact durable grant, not an order permit. Entry expiry is independent."""
    now=_aware(now)
    run=_check_scope(c,owner,run_id,grant)
    row=_row(c,owner,run_id)
    if (not _matches(row,grant) or row["reason"] is not None or run["status"]!="running"
            or not grant.issued_at<=now<grant.recover_until
            or (entry_hash,mapping_hash,build_revision)!=(grant.entry_hash,grant.mapping_hash,grant.build_revision)):
        raise Denied("kotak_recovery_grant_unavailable")
    return {"entry_window_open":now<grant.entry_until and not run["stop_requested"],
            "recovery_window_open":True,"execution_eligible":False,"live_orders_enabled":False}


def close_recovery_grant(c,owner,run_id,now,*,reason):
    """Append terminal state only; a revoked/flat grant may never become active again."""
    now=_aware(now)
    _observed_scope(c,owner,run_id)
    row=_row(c,owner,run_id)
    if row is None or row["reason"] is not None or now<row["issued_at"]:
        raise Denied("kotak_recovery_grant_unavailable")
    if reason=="verified_flat":
        run=_live_run(c,owner,run_id)
        state=read_live_run_state(c,owner,run_id)
        if (run["status"]!="stopped" or not run["stop_requested"] or state["pending_bindings"]
                or any(leg["remaining_quantity"] for leg in state["legs"])):
            raise Denied("kotak_recovery_grant_not_flat")
        proof=q(c,"""SELECT observed_at,verified_at FROM gb_private.kotak_recovery_flat_evidence
            WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id).mappings().first()
        if (proof is None or not proof["observed_at"]<=proof["verified_at"]<=now
                or not 0<=(now-proof["observed_at"]).total_seconds()<=5):
            raise Denied("kotak_recovery_flat_broker_evidence_required")
    elif reason!="revoked":
        raise ValueError("invalid terminal reason")
    result=q(c,"""INSERT INTO gb_private.kotak_recovery_grant_terminal(owner_id,run_id,reason,closed_at)
        VALUES(:u,:r,:why,:t) ON CONFLICT DO NOTHING RETURNING run_id""",u=owner,r=run_id,why=reason,t=now).scalar()
    if result!=run_id:raise Denied("kotak_recovery_grant_conflict")
