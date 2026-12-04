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
