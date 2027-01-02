"""Strict owner-ledger checks for known risk-reducing Kotak recovery candidates.

No broker call, order or strategy decision here. Trusted host must separately
check the persisted recovery grant and fresh independent account evidence.
"""
from datetime import datetime,timedelta,time
import json,re
from hashlib import sha256
from .kotak_runtime import IST
from uuid import UUID
from dataclasses import dataclass
from desk_auth import Denied
from .pg_order_lifecycle import require_active_live_run,read_live_run_state,read_live_attempt,read_observed_order,q
from .execution_safety import valid_contract_size


def exact_recovery_candidate(c,owner,run_id,candidate,*,attempt_id=None):
    run=require_active_live_run(c,owner,run_id)
    if (run["snapshot"].get("_certified_execution_provider")!="kotak"
            or run["route_binding"].get("providers",{}).get("execution_account_id")!="kotak"
            or not isinstance(candidate,dict)):
        raise Denied("kotak_recovery_scope_changed")
    try:
        leg_id=UUID(candidate["leg_id"])
        if str(leg_id)!=candidate["leg_id"]:raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError):
        raise Denied("kotak_recovery_leg_required") from None
    state=read_live_run_state(c,owner,run_id)
    if (state["pending_bindings"]!=([str(attempt_id)] if attempt_id is not None else [])):
        raise Denied("pending_reconciliation")
    legs=[leg for leg in state["legs"] if leg["leg_id"]==str(leg_id)]
    if len(legs)!=1:raise Denied("kotak_recovery_leg_required")
    leg=legs[0];quantity=candidate.get("quantity")
    contract=candidate.get("contract");side=candidate.get("side")
    if (not isinstance(contract,dict) or contract!=leg["contract_identity"] or leg["entry_side"] not in ("buy","sell")
            or side!=("sell" if leg["entry_side"]=="buy" else "buy")
            or type(quantity) is not int or not valid_contract_size(quantity,contract.get("lot_size"))
            or type(leg["remaining_quantity"]) is not int
            or not 0<quantity<=leg["remaining_quantity"]):
        raise Denied("kotak_recovery_not_confirmed_residual")
    # Existing recovery evaluator orders shorts before longs; independently
    # preserve that order when the run is latched stopping.
    if run["stop_requested"]:
        active=sorted((item for item in state["legs"] if item["remaining_quantity"]),
                      key=lambda item:(item["entry_side"]!="sell",item["leg_id"]))
        if not active or active[0]["leg_id"]!=str(leg_id):
            raise Denied("kotak_recovery_leg_sequence_changed")
    if attempt_id is not None:
        reserved=read_live_attempt(c,owner,attempt_id)
        if (reserved["run_id"]!=run_id or reserved["account_id"]!=run["execution_account_id"]
                or reserved["event_index"]<=0 or reserved["leg_id"]!=leg_id
                or reserved["contract"]!=contract or reserved["terms"]["side"]!=side
                or reserved["terms"]["quantity"]!=quantity):
            raise Denied("kotak_recovery_attempt_scope_changed")
    return dict(account=run["execution_account_id"],leg_id=leg_id,contract=contract,
                side=side,quantity=quantity)


def exact_cancel_order(c,owner,run_id,attempt_id,now,*,claim_id=None):
    run=require_active_live_run(c,owner,run_id)
    attempt=read_live_attempt(c,owner,attempt_id)
    bound=read_observed_order(c,owner,attempt_id)
    obs=bound["observation"]
    if (run["snapshot"].get("_certified_execution_provider")!="kotak"
            or run["route_binding"].get("providers",{}).get("execution_account_id")!="kotak"
            or attempt["run_id"]!=run_id or attempt["account_id"]!=run["execution_account_id"]
            or bound["account_id"]!=attempt["account_id"] or bound["provider"]!="kotak"
            or {k:v for k,v in bound["terms"].items() if k!="order_id"}!=attempt["terms"]
            or not isinstance(obs,dict) or obs.get("state") not in ("accepted","partially_filled")
            or type(obs.get("remaining_quantity")) is not int or obs["remaining_quantity"]<=0):
        raise Denied("kotak_cancel_binding_unverified")
    try:stamp=datetime.fromisoformat(obs["observed_at"])
    except (KeyError,TypeError,ValueError):raise Denied("cancel_observation_stale") from None
    if stamp.utcoffset() is None or not 0<=(now-stamp).total_seconds()<=5:
        raise Denied("cancel_observation_stale")
    if claim_id is not None:
        record=run["snapshot"].get("_live_cancel_journal",{}).get(str(attempt_id))
        if (not isinstance(claim_id,UUID) or not isinstance(record,dict)
                or record.get("claim_id")!=str(claim_id) or record.get("observed_version")!=bound["version"]
                or record.get("outcome") is not None or record.get("acknowledgement") is not None):
            raise Denied("kotak_cancel_claim_not_current")
        try:claimed=datetime.fromisoformat(record["claimed_at"])
        except (ValueError,TypeError,KeyError):raise Denied("kotak_cancel_claim_not_current") from None
        if claimed.utcoffset() is None or not 0<=(now-claimed).total_seconds()<=5:
            raise Denied("kotak_cancel_claim_not_current")
    return dict(account=attempt["account_id"],contract=attempt["contract"],terms=bound["terms"])

# The existing coordinator uses one-minute decisions, with separate phases
# for claim, uncertain transport and terminal reconciliation. Five minutes is
# a minimum admission reserve, not a promise that the broker will be flat.
MIN_RECOVERY_MINUTES=5


def _canonical_hash(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _reviewed_span(reader,day):
    from gb_backend.database.market_inspector import calendar_rows
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day
    label=day.isoformat()
    with reader.transaction() as conn:
        row=reviewed_calendar_day(calendar_rows(conn,label,label),"NSE_FNO",label)
    if (row["status"]!="open" or row["spans"] not in ([[555,930]],[[555,945]])
            or not isinstance(row.get("source_review"),dict)
            or not isinstance(row.get("evidence_digest"),str)
            or not re.fullmatch(r"[0-9a-f]{64}", row["evidence_digest"])):
        raise Denied("kotak_recovery_session_not_reviewed_supported")
    return dict(day=day,session_digest=row["evidence_digest"],source_digest=_canonical_hash(row["source_review"]),
                first_minute=555,last_minute=row["spans"][0][1])


def pin_reviewed_horizon(c,reader,owner,run_id,grant,template,contracts,now):
    """Bind exact reviewed regular F&O day, owner squareoff and recovery margin."""
    day=now.astimezone(IST).date()
    proof=_reviewed_span(reader,day)
    try:
        label=template["settings"]["general"]["sqoff"]
        if not isinstance(label,str) or not re.fullmatch(r"\d{2}:\d{2}",label):raise ValueError()
        hh,mm=map(int,label.split(":"))
        if not 0<=hh<=23 or not 0<=mm<=59:raise ValueError()
        sq=hh*60+mm
    except (ValueError,KeyError,TypeError,AttributeError):
        raise Denied("kotak_recovery_squareoff_unavailable") from None
    open_at=datetime.combine(day,time(9,15),tzinfo=IST)
    if not isinstance(contracts,list) or not contracts:raise Denied("kotak_recovery_contract_horizon_unavailable")
    from datetime import date
    try:
        expiries=[date.fromisoformat(item["expiry"]) for item in contracts]
        if any(expiry<day for expiry in expiries):raise ValueError()
    except (ValueError,TypeError,KeyError):raise Denied("kotak_recovery_contract_horizon_unavailable") from None
    if grant.broker_cutoff is None or not grant.broker_cutoff_digest or grant.broker_verified_at is None:
        raise Denied("kotak_recovery_broker_cutoff_unverified")
    broker_local=grant.broker_cutoff.astimezone(IST)
    exchange_last=min(proof["last_minute"],930) if day in expiries else proof["last_minute"]
    recovery_last=min(exchange_last,broker_local.hour*60+broker_local.minute)
    close_at=datetime.combine(day,time(recovery_last//60,recovery_last%60),tzinfo=IST)
    squareoff=datetime.combine(day,time(hh,mm),tzinfo=IST)
    # Existing strategy/entry engine remains regular 9:15–15:30; only
    # recovery may use a separately reviewed longer nonexpiring session.
    if (not open_at<grant.entry_until<=squareoff<=close_at-timedelta(minutes=MIN_RECOVERY_MINUTES)
            or sq>=930 or grant.recover_until!=close_at or now>=grant.entry_until):
        raise Denied("kotak_recovery_horizon_insufficient")
    run=require_active_live_run(c,owner,run_id,entry=True)
    if run["snapshot"].get("session_day")!=day.isoformat():raise Denied("kotak_recovery_horizon_insufficient")
    result=q(c,"""INSERT INTO gb_private.kotak_recovery_horizons(owner_id,run_id,trade_day,
        session_digest,source_digest,first_minute,last_minute,recovery_last_minute,broker_cutoff_at,broker_cutoff_digest,
        squareoff_minute,margin_minutes,pinned_at)
        VALUES(:u,:r,:d,:session,:source,555,:last,:recovery,:broker,:broker_digest,:sq,:margin,:now)
        ON CONFLICT DO NOTHING RETURNING run_id""",u=owner,r=run_id,d=day,session=proof["session_digest"],
        source=proof["source_digest"],last=proof["last_minute"],recovery=recovery_last,broker=grant.broker_cutoff,
        broker_digest=grant.broker_cutoff_digest,sq=sq,margin=MIN_RECOVERY_MINUTES,now=now).scalar()
    if result!=run_id:raise Denied("kotak_recovery_horizon_already_bound")


def require_current_horizon(c,reader,owner,run_id,grant,now,*,entry):
    day=now.astimezone(IST).date();proof=_reviewed_span(reader,day)
    row=q(c,"""SELECT trade_day,session_digest,source_digest,first_minute,last_minute,recovery_last_minute,broker_cutoff_at,broker_cutoff_digest,squareoff_minute,margin_minutes
        FROM gb_private.kotak_recovery_horizons WHERE owner_id=:u AND run_id=:r""",
        u=owner,r=run_id).mappings().first()
    if (row is None or row["trade_day"]!=day
            or row["first_minute"]!=proof["first_minute"] or row["last_minute"]!=proof["last_minute"]
            or row["broker_cutoff_at"]!=grant.broker_cutoff or row["broker_cutoff_digest"]!=grant.broker_cutoff_digest):
        raise Denied("kotak_recovery_horizon_unavailable")
    local=now.astimezone(IST);minute=local.hour*60+local.minute
    if entry:
        if (row["session_digest"]!=proof["session_digest"] or row["source_digest"]!=proof["source_digest"]
                or not 555<=minute<row["squareoff_minute"] or now>=grant.entry_until):
            raise Denied("kotak_entry_horizon_unavailable")
    elif (row["session_digest"]!=proof["session_digest"] or row["source_digest"]!=proof["source_digest"]
            or not 555<=minute<row["recovery_last_minute"] or now>=grant.recover_until):
        raise Denied("kotak_recovery_horizon_unavailable")
    return row

@dataclass(frozen=True)
class RecoveryClaimProof:
    owner_id: UUID
    account_id: UUID
    run_id: UUID
    attempt_id: UUID
    permit_hash: str
    basis_digest: str
    broker_observed_at: datetime


def verify_recovery_claim_proof(c,owner,attempt,attempt_id,proof,now):
    """Require exact durable run/attempt and current reconciled risk basis.

    This is not a send permit. The independent host grant and actual broker
    evidence are rechecked again at the native mutation boundary.
    """
    from .pg_order_lifecycle import live_account_risk_scope
    if not isinstance(proof,RecoveryClaimProof) or (proof.owner_id,proof.account_id,proof.run_id,proof.attempt_id)!=(
            owner,attempt["account_id"],attempt["run_id"],attempt_id):
        raise Denied("kotak_recovery_claim_proof_invalid")
    if (not isinstance(proof.broker_observed_at,datetime) or proof.broker_observed_at.utcoffset() is None
            or not 0<=(now-proof.broker_observed_at).total_seconds()<=5):
        raise Denied("kotak_recovery_claim_proof_stale")
    row=q(c,"""SELECT g.permit_hash,g.recover_until,t.reason FROM gb_private.kotak_recovery_grants g
        LEFT JOIN gb_private.kotak_recovery_grant_terminal t USING(owner_id,run_id)
        WHERE g.owner_id=:u AND g.run_id=:r AND g.account_id=:a""",
        u=owner,r=attempt["run_id"],a=attempt["account_id"]).mappings().first()
    if row is None or row["reason"] is not None or row["permit_hash"]!=proof.permit_hash or now>=row["recover_until"]:
        raise Denied("kotak_recovery_grant_unavailable")
    candidate=dict(leg_id=str(attempt["leg_id"]),contract=attempt["contract"],side=attempt["terms"]["side"],quantity=attempt["terms"]["quantity"])
    exact_recovery_candidate(c,owner,attempt["run_id"],candidate,attempt_id=attempt_id)
    scope=live_account_risk_scope(c,owner,attempt["account_id"],attempt["run_id"],
        attempt["terms"]["session_day"],ignore_attempt=attempt_id)
    if scope["digest"]!=proof.basis_digest:raise Denied("kotak_recovery_claim_basis_changed")
    return scope

def commit_verified_flat(c,owner,run_id,proof,now):
    """Atomic terminal publication after independent direct broker book review."""
    from .pg_order_lifecycle import live_account_risk_scope
    from .kotak_recovery_grant import close_recovery_grant
    run=require_active_live_run(c,owner,run_id)
    state=read_live_run_state(c,owner,run_id)
    if (run["snapshot"].get("_certified_execution_provider")!="kotak"
            or not run["stop_requested"] or state["pending_bindings"]
            or any(leg["remaining_quantity"] for leg in state["legs"])):
        raise Denied("kotak_recovery_grant_not_flat")
    if (not isinstance(proof,dict) or proof.get("broker_flat") is not True
            or proof.get("account_id")!=str(run["execution_account_id"]) or proof.get("run_id")!=str(run_id)
            or proof.get("session_day")!=state["session_day"]
            or proof.get("execution_eligible") is not False or proof.get("live_orders_enabled") is not False
            or not isinstance(proof.get("books_digest"),str) or not re.fullmatch(r"[0-9a-f]{64}",proof["books_digest"])):
        raise Denied("kotak_broker_flat_evidence_required")
    try:stamp=datetime.fromisoformat(proof["observed_at"])
    except (ValueError,TypeError,KeyError):raise Denied("kotak_broker_flat_evidence_stale") from None
    if stamp.utcoffset() is None or not 0<=(now-stamp).total_seconds()<=5:
        raise Denied("kotak_broker_flat_evidence_stale")
    scope=live_account_risk_scope(c,owner,run["execution_account_id"],run_id,state["session_day"])
    if scope["digest"]!=proof.get("basis_digest"):raise Denied("kotak_broker_flat_evidence_changed")
    inserted=q(c,"""INSERT INTO gb_private.kotak_recovery_flat_evidence(
        owner_id,run_id,basis_digest,books_digest,observed_at,verified_at)
        VALUES(:u,:r,:basis,:books,:stamp,:now) ON CONFLICT DO NOTHING RETURNING run_id""",
        u=owner,r=run_id,basis=scope["digest"],books=proof["books_digest"],stamp=stamp,now=now).scalar()
    if inserted!=run_id:raise Denied("kotak_broker_flat_evidence_already_recorded")
    updated=q(c,"""UPDATE gb_private.strategy_runs SET status='stopped',version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND status='running' AND stop_requested RETURNING run_id""",
        u=owner,r=run_id).scalar()
    if updated!=run_id:raise Denied("kotak_recovery_grant_scope_changed")
    close_recovery_grant(c,owner,run_id,now,reason="verified_flat")
    return True

def durable_recovery_window(c,owner,run_id,now):
    """Reservation-only bound beyond 15:30; actual current grant/source proof
    is still required by recovery quote, claim and final native certification."""
    run=require_active_live_run(c,owner,run_id)
    if not run["stop_requested"] or run["snapshot"].get("_certified_execution_provider")!="kotak":
        return False
    local=now.astimezone(IST);minute=local.hour*60+local.minute
    row=q(c,"""SELECT h.trade_day,h.recovery_last_minute,g.recover_until,t.reason
        FROM gb_private.kotak_recovery_horizons h JOIN gb_private.kotak_recovery_grants g USING(owner_id,run_id)
        LEFT JOIN gb_private.kotak_recovery_grant_terminal t USING(owner_id,run_id)
        WHERE h.owner_id=:u AND h.run_id=:r""",u=owner,r=run_id).mappings().first()
    return bool(row and row["reason"] is None and row["trade_day"]==local.date()
                and 555<=minute<row["recovery_last_minute"] and now<row["recover_until"])
