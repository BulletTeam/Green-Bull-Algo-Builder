"""One-shot reserved-order submission coordination.

A claim is a durable fence against retry, NOT live authorization. Current
Live runs are stopped observation-only; the production submit entry remains
closed. The coordination path is exercised with a fixture adapter in CI.
It does not create orders, infer fills, bind an unverified broker ID or
accept browser credentials. An independent active-run authorization and
broker certification must precede any future real dispatch.
"""
from datetime import datetime
from decimal import Decimal, localcontext
from uuid import UUID,uuid4
from desk_auth import Denied
from groww_paper_candles import IST
from groww_readonly import execution_binding
from .execution_safety import describe,policy_blockers
from .pg_order_lifecycle import q,read_live_attempt


def claim_dispatch(c,owner,attempt_id,claim_id,now):
    """Commit BEFORE transport; an existing claim is never a send permit."""
    if not isinstance(claim_id,UUID) or not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid dispatch claim")
    attempt=read_live_attempt(c,owner,attempt_id)
    if now.astimezone(IST).date().isoformat()!=attempt["terms"]["session_day"]:
        raise Denied("dispatch_session_changed")
    if q(c,"""SELECT 1 FROM gb_private.broker_dispatch_claims
         WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt_id).scalar():
        raise Denied("dispatch_already_claimed")
    if q(c,"""SELECT 1 FROM gb_private.broker_order_bindings
         WHERE owner_id=:u AND binding_id=:a""",u=owner,a=attempt_id).scalar():
        raise Denied("dispatch_already_observed")
    terms=attempt["terms"]
    from .pg_order_lifecycle import _live_run
    if attempt.get("event_index")==0 and _live_run(c,owner,attempt["run_id"])["snapshot"].get("_basket_abort"):
        raise Denied("basket_recovery_required")
    row=q(c,"""SELECT max_quantity,max_gross,emergency_latched FROM gb_private.execution_safety
        WHERE owner_id=:u AND account_id=:a FOR SHARE""",u=owner,a=attempt["account_id"]).mappings().first()
    with localcontext() as ctx:
        ctx.prec=40
        blockers=policy_blockers(describe(row),terms["quantity"],Decimal(terms["limit_price"])*terms["quantity"])
    if blockers:raise Denied(blockers[0])
    q(c,"""INSERT INTO gb_private.broker_dispatch_claims(owner_id,attempt_id,claim_id)
        VALUES(:u,:a,:c)""",u=owner,a=attempt_id,c=claim_id)
    return attempt


def normalize_ack(terms,ack):
    import re
    if (not isinstance(ack,dict)
            or set(ack)!={"reference","order_id","broker_status","state","confirmed_fill","execution_eligible"}
            or ack["reference"]!=terms["reference"]
            or ack["state"]!="awaiting_reconciliation" or ack["confirmed_fill"] is not False
            or ack["execution_eligible"] is not False or not isinstance(ack["broker_status"],str)
            or not re.fullmatch(r"[A-Z_]{1,40}",ack["broker_status"])):
        raise ValueError("invalid submission acknowledgement")
    checked=execution_binding(dict(terms,order_id=ack["order_id"]))
    if checked["order_id"]!=ack["order_id"]:raise ValueError("invalid acknowledgement identity")
    return dict(ack)


def record_dispatch_outcome(c,owner,attempt_id,claim_id,ack=None):
    import json
    attempt=read_live_attempt(c,owner,attempt_id)
    claim=q(c,"""SELECT claim_id FROM gb_private.broker_dispatch_claims
        WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt_id).scalar()
    if claim!=claim_id or not isinstance(claim_id,UUID):raise Denied("dispatch_claim_mismatch")
    ack=normalize_ack(attempt["terms"],ack) if ack is not None else None
    outcome="unknown" if ack is None else "acknowledged"
    if ack is not None:
        bound=q(c,"""SELECT terms FROM gb_private.broker_order_bindings
          WHERE owner_id=:u AND binding_id=:a""",u=owner,a=attempt_id).scalar()
        if bound is not None and (bound["reference"]!=ack["reference"] or bound["order_id"]!=ack["order_id"]):
            raise ValueError("dispatch acknowledgement identity conflict")
    prior=q(c,"""SELECT outcome,acknowledgement FROM gb_private.broker_dispatch_outcomes
        WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt_id).mappings().first()
    result=dict(outcome=outcome,acknowledgement=ack)
    if prior is not None:
        if dict(prior)!=result:raise ValueError("dispatch outcome immutable")
        return result
    q(c,"""INSERT INTO gb_private.broker_dispatch_outcomes(owner_id,attempt_id,claim_id,outcome,acknowledgement)
        VALUES(:u,:a,:c,:o,CAST(:ack AS jsonb))""",u=owner,a=attempt_id,c=claim_id,o=outcome,
        ack=json.dumps(ack,allow_nan=False) if ack is not None else None)
    return result


def dispatch_state(c,owner,attempt_id):
    """Claim without a recorded outcome is ambiguous, never safe to resend."""
    read_live_attempt(c,owner,attempt_id)
    row=q(c,"""SELECT d.claim_id,o.outcome,o.acknowledgement
        FROM gb_private.broker_dispatch_claims d LEFT JOIN gb_private.broker_dispatch_outcomes o
          ON o.owner_id=d.owner_id AND o.attempt_id=d.attempt_id
        WHERE d.owner_id=:u AND d.attempt_id=:a""",u=owner,a=attempt_id).mappings().first()
    return dict(state="not_claimed" if row is None else row["outcome"] or "unknown",
                acknowledgement=None if row is None else row["acknowledgement"],
                execution_eligible=False,live_orders_enabled=False)


def _dispatch_once(workspace,owner,attempt_id,submit,clock):
    """Trusted coordinator, caller must independently authorize any transport.

    The database transaction commits the claim before the single adapter call.
    Exceptions or process death after claim are ambiguous forever. A subsequent
    read-only reconciliation may resolve actual fills; never retry the POST.
    No callback receives a database transaction or browser-controlled terms.
    """
    claim_id=uuid4()
    with workspace(owner) as c:
        attempt=claim_dispatch(c,owner,attempt_id,claim_id,clock())
    try:
        ack=normalize_ack(attempt["terms"],submit(owner,attempt["account_id"],attempt["terms"]))
    except Exception:
        ack=None
    with workspace(owner) as c:
        record_dispatch_outcome(c,owner,attempt_id,claim_id,ack)
        return dispatch_state(c,owner,attempt_id)


def submit_reserved_live_attempt(*args,**kwargs):
    """Production entry deliberately closed; stopped observation runs never send."""
    raise Denied("live_mutations_disabled")


def _write_cancel_journal(c,owner,run_id,prior,updated):
    """Owner-locked compare-and-set of run-local immutable cancellation claims."""
    import json
    version=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=jsonb_set(snapshot,'{_live_cancel_journal}',CAST(:p AS jsonb)),
            version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
          AND status='interrupted' AND stop_requested
          AND COALESCE(snapshot->'_live_cancel_journal','{}'::jsonb)=CAST(:prior AS jsonb)
        RETURNING version""",u=owner,r=run_id,p=json.dumps(updated,allow_nan=False),
        prior=json.dumps(prior,allow_nan=False)).scalar()
    if version is None:raise ValueError("cancel journal conflict")


def cancel_projection(record,version,observation):
    """A cancel acknowledgement is not a terminal order observation."""
    base=dict(execution_eligible=False,live_orders_enabled=False)
    if record is None:return dict(base,state="not_requested",replacement_review_allowed=False)
    status=record["outcome"] or "unknown"
    if (observation is not None and type(version) is int and version>record["observed_version"]
            and observation["state"] in ("filled","cancelled","rejected")):
        status=observation["state"]+"_confirmed"
    return dict(base,state=status,purpose=record["purpose"],
        replacement_review_allowed=status=="cancelled_confirmed" and record["purpose"]=="replace_exit")


def claim_cancel(c,owner,attempt_id,claim_id,now,*,purpose="cancel"):
    """Durable one-shot cancellation fence; no send authority.

    The caller must already have a fresh independently reconciled exact
    broker order. Replacement is permitted only for a closing order.
    """
    from .pg_order_lifecycle import _live_run,read_observed_order
    if (not isinstance(claim_id,UUID) or not isinstance(now,datetime) or now.utcoffset() is None
            or purpose not in ("cancel","replace_exit")):
        raise ValueError("invalid cancel claim")
    attempt=read_live_attempt(c,owner,attempt_id);run_id=attempt["run_id"]
    run=_live_run(c,owner,run_id);prior=run["snapshot"].get("_live_cancel_journal",{})
    key=str(attempt_id)
    if key in prior:raise Denied("cancel_already_claimed")
    if len(prior)>=512:raise Denied("cancel_journal_capacity")
    if purpose=="replace_exit" and attempt["event_index"]==0:raise Denied("entry_replacement_not_supported")
    if now.astimezone(IST).date().isoformat()!=attempt["terms"]["session_day"]:
        raise Denied("cancel_session_changed")
    bound=read_observed_order(c,owner,attempt_id)
    terms=bound["terms"];obs=bound["observation"]
    if (bound["account_id"]!=attempt["account_id"]
            or {k:v for k,v in terms.items() if k!="order_id"}!=attempt["terms"]):
        raise ValueError("cancel binding scope mismatch")
    if (obs is None or type(bound["version"]) is not int or obs["state"] not in ("accepted","partially_filled")
            or obs["remaining_quantity"]<=0):
        raise Denied("cancel_order_not_open")
    observed=datetime.fromisoformat(obs["observed_at"])
    if not 0<=(now-observed).total_seconds()<=5:
        raise Denied("cancel_observation_stale")
    record=dict(claim_id=str(claim_id),purpose=purpose,claimed_at=now.isoformat(),
        observed_version=bound["version"],outcome=None,acknowledgement=None)
    _write_cancel_journal(c,owner,run_id,prior,dict(prior,**{key:record}))
    return dict(run_id=run_id,account_id=attempt["account_id"],terms=terms)


def record_cancel_outcome(c,owner,attempt_id,claim_id,ack=None):
    """Persist the response, not a cancellation or a synthetic fill."""
    from .pg_order_lifecycle import _live_run,read_observed_order
    attempt=read_live_attempt(c,owner,attempt_id);run_id=attempt["run_id"]
    run=_live_run(c,owner,run_id);prior=run["snapshot"].get("_live_cancel_journal",{})
    key=str(attempt_id);record=prior.get(key)
    if record is None or not isinstance(claim_id,UUID) or record["claim_id"]!=str(claim_id):
        raise Denied("cancel_claim_mismatch")
    if ack is not None:
        terms=read_observed_order(c,owner,attempt_id)["terms"]
        ack=normalize_ack(terms,ack)
        if ack["order_id"]!=terms["order_id"]:raise ValueError("cancel acknowledgement identity conflict")
    outcome="unknown" if ack is None else "acknowledged"
    updated=dict(record,outcome=outcome,acknowledgement=ack)
    if record["outcome"] is not None:
        if updated!=record:raise ValueError("cancel outcome immutable")
        return updated
    _write_cancel_journal(c,owner,run_id,prior,dict(prior,**{key:updated}))
    return updated


def read_cancel_state(c,owner,attempt_id):
    from .pg_order_lifecycle import _live_run,read_observed_order
    attempt=read_live_attempt(c,owner,attempt_id)
    record=_live_run(c,owner,attempt["run_id"])["snapshot"].get("_live_cancel_journal",{}).get(str(attempt_id))
    if record is None:return cancel_projection(None,None,None)
    bound=read_observed_order(c,owner,attempt_id)
    return cancel_projection(record,bound["version"],bound["observation"])


def _cancel_once(workspace,owner,attempt_id,cancel,clock,*,purpose="cancel"):
    """Commit the cancellation claim before one adapter call; never resend."""
    claim_id=uuid4()
    with workspace(owner) as c:
        bound=claim_cancel(c,owner,attempt_id,claim_id,clock(),purpose=purpose)
    try:
        ack=normalize_ack(bound["terms"],cancel(owner,bound["account_id"],bound["terms"]))
        if ack["order_id"]!=bound["terms"]["order_id"]:raise ValueError("wrong cancellation order")
    except Exception:
        ack=None
    with workspace(owner) as c:
        record_cancel_outcome(c,owner,attempt_id,claim_id,ack)
        return read_cancel_state(c,owner,attempt_id)


def cancel_reserved_live_attempt(*args,**kwargs):
    """Production cancellation entry is closed pending broker certification."""
    raise Denied("live_mutations_disabled")
