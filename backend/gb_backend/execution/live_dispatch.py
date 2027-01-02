"""One-shot reserved-order submission coordination.

A claim is a durable fence against retry, NOT live authorization. Current
Live runs are stopped observation-only; the production submit entry remains
closed. The coordination path is exercised with a fixture adapter in CI.
It does not create orders, infer fills, bind an unverified broker ID or
accept browser credentials. An independent active-run authorization and
broker certification must precede any future real dispatch.
"""
from datetime import datetime, timezone
from time import monotonic_ns
from decimal import Decimal, localcontext
from types import MappingProxyType,SimpleNamespace
from uuid import UUID,uuid4
from desk_auth import Denied
from groww_paper_candles import IST
from .order_intents import execution_binding
from .execution_safety import describe,policy_blockers,stress_entry_boundary,valid_contract_size,valid_contract_price
from .pg_order_lifecycle import q,read_live_attempt


def claim_dispatch(c,owner,attempt_id,claim_id,now,*,recovery_proof=None):
    """Commit BEFORE transport; an existing claim is never a send permit."""
    if not isinstance(claim_id,UUID) or not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("invalid dispatch claim")
    attempt=read_live_attempt(c,owner,attempt_id)
    if now.astimezone(IST).date().isoformat()!=attempt["terms"]["session_day"]:
        raise Denied("dispatch_session_changed")
    if q(c,"SELECT 1 FROM gb_private.broker_unsubmitted_attempts WHERE owner_id=:u AND attempt_id=:a",u=owner,a=attempt_id).scalar():
        raise Denied("dispatch_locally_retired")
    if q(c,"""SELECT 1 FROM gb_private.broker_dispatch_claims
         WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt_id).scalar():
        raise Denied("dispatch_already_claimed")
    if q(c,"""SELECT 1 FROM gb_private.broker_order_bindings
         WHERE owner_id=:u AND binding_id=:a""",u=owner,a=attempt_id).scalar():
        raise Denied("dispatch_already_observed")
    terms=attempt["terms"]
    from .pg_order_lifecycle import _live_run
    run=_live_run(c,owner,attempt["run_id"])
    if run["snapshot"].get("_multicase_observation_only") is True:
        raise Denied("multicase_observation_only")
    if attempt.get("event_index")==0 and run["snapshot"].get("_basket_abort"):
        raise Denied("basket_recovery_required")
    row=q(c,"""SELECT max_quantity,max_gross,emergency_latched FROM gb_private.execution_safety
        WHERE owner_id=:u AND account_id=:a FOR SHARE""",u=owner,a=attempt["account_id"]).mappings().first()
    with localcontext() as ctx:
        ctx.prec=40
        blockers=policy_blockers(describe(row),terms["quantity"],Decimal(terms["limit_price"])*terms["quantity"])
    if recovery_proof is not None:
        from .kotak_recovery_policy import verify_recovery_claim_proof
        verify_recovery_claim_proof(c,owner,attempt,attempt_id,recovery_proof,now)
        # Emergency latch is never relaxed for entry/new risk. The dedicated
        # recovery proof independently binds a known existing residual and the
        # fresh actual account basis under this same lock. All other configured
        # quantity/gross/policy blockers remain in force.
        if run["stop_requested"] and attempt["event_index"]>0:
            blockers=[blocker for blocker in blockers if blocker!="emergency_latched"]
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


def _sample_adapter_clock():
    """Timing is best-effort; it can never influence an order or its outcome."""
    try:
        return datetime.now(timezone.utc),monotonic_ns()
    except Exception:
        return None


def _adapter_timing(start,end):
    if start is None or end is None:return None
    started,t0=start
    returned,t1=end
    delta=t1-t0
    if not 0<=delta<=3_600_000_000_000:return None
    # Wall time is for chronology only; use a monotonic clock for elapsed time.
    return dict(adapter_started_at=started,adapter_returned_at=returned,adapter_elapsed_us=delta//1000)


def record_dispatch_outcome(c,owner,attempt_id,claim_id,ack=None,*,transport=None):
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
    prior=q(c,"""SELECT outcome,acknowledgement,adapter_started_at,adapter_returned_at,adapter_elapsed_us
        FROM gb_private.broker_dispatch_outcomes
        WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt_id).mappings().first()
    result=dict(outcome=outcome,acknowledgement=ack)
    timed=transport is not None
    evidence=transport if timed else dict(adapter_started_at=None,adapter_returned_at=None,adapter_elapsed_us=None)
    if prior is not None:
        if any(prior[k]!=v for k,v in result.items()) or timed and any(prior[k]!=v for k,v in evidence.items()):
            raise ValueError("dispatch outcome immutable")
        return result
    q(c,"""INSERT INTO gb_private.broker_dispatch_outcomes(owner_id,attempt_id,claim_id,outcome,acknowledgement,
        adapter_started_at,adapter_returned_at,adapter_elapsed_us)
        VALUES(:u,:a,:c,:o,CAST(:ack AS jsonb),:adapter_started_at,:adapter_returned_at,:adapter_elapsed_us)""",
        u=owner,a=attempt_id,c=claim_id,o=outcome,
        ack=json.dumps(ack,allow_nan=False) if ack is not None else None,**evidence)
    return result


def dispatch_state(c,owner,attempt_id):
    """Claim without a recorded outcome is ambiguous, never safe to resend."""
    read_live_attempt(c,owner,attempt_id)
    if q(c,"SELECT 1 FROM gb_private.broker_unsubmitted_attempts WHERE owner_id=:u AND attempt_id=:a",u=owner,a=attempt_id).scalar():
        if q(c,"""SELECT 1 FROM gb_private.broker_dispatch_claims WHERE owner_id=:u AND attempt_id=:a
            UNION ALL SELECT 1 FROM gb_private.broker_order_bindings WHERE owner_id=:u AND binding_id=:a LIMIT 1""",u=owner,a=attempt_id).scalar():
            raise Denied("retired_entry_evidence_conflict")
        return dict(state="local_never_dispatched",acknowledgement=None,execution_eligible=False,live_orders_enabled=False)
    row=q(c,"""SELECT d.claim_id,o.outcome,o.acknowledgement
        FROM gb_private.broker_dispatch_claims d LEFT JOIN gb_private.broker_dispatch_outcomes o
          ON o.owner_id=d.owner_id AND o.attempt_id=d.attempt_id
        WHERE d.owner_id=:u AND d.attempt_id=:a""",u=owner,a=attempt_id).mappings().first()
    return dict(state="not_claimed" if row is None else row["outcome"] or "unknown",
                acknowledgement=None if row is None else row["acknowledgement"],
                execution_eligible=False,live_orders_enabled=False)


def _dispatch_once(workspace,owner,attempt_id,submit,clock,*,authorize=None,pass_claim=False):
    """Trusted coordinator, caller must independently authorize any transport.

    The database transaction commits the claim before the single adapter call.
    Exceptions or process death after claim are ambiguous forever. A subsequent
    read-only reconciliation may resolve actual fills; never retry the POST.
    No callback receives a database transaction or browser-controlled terms.
    Claim-aware adapters receive only the just-committed claim, not a replay.
    """
    claim_id=uuid4()
    with workspace(owner) as c:
        now=clock()
        decision=authorize(c,now) if authorize is not None else None
        from .kotak_recovery_policy import RecoveryClaimProof
        recovery_proof=decision if isinstance(decision,RecoveryClaimProof) else None
        if recovery_proof is not None:now=clock()
        attempt=claim_dispatch(c,owner,attempt_id,claim_id,now,**({"recovery_proof":recovery_proof} if recovery_proof is not None else {}))
    start=_sample_adapter_clock()
    try:
        args=(owner,attempt["account_id"],attempt["terms"])
        try:raw=submit(*args,claim_id) if pass_claim else submit(*args)
        finally:end=_sample_adapter_clock()
        ack=normalize_ack(attempt["terms"],raw)
    except Exception:
        ack=None
    transport=_adapter_timing(start,end)
    with workspace(owner) as c:
        record_dispatch_outcome(c,owner,attempt_id,claim_id,ack,transport=transport)
        return dispatch_state(c,owner,attempt_id)


def live_runtime_available(auth,*,provider=None):
    """No provider can borrow another provider's real-execution certificate."""
    if (getattr(auth,"live_execution_enabled",False) is not True
            or not callable(getattr(auth,"paper_warmup",None))):
        return False
    if provider not in (None,"groww","kotak"):return False
    if provider in (None,"groww"):
        from groww_readonly import LIVE_MUTATIONS_CERTIFIED
        groww_ok=(LIVE_MUTATIONS_CERTIFIED is True
            and callable(getattr(auth,"certified_live_account_risk",None)))
        if provider=="groww" or groww_ok:return groww_ok
    if provider in (None,"kotak"):
        return (getattr(auth,"kotak_live_execution_enabled",False) is True
            and getattr(auth,"kotak_execution_certified",False) is True
            and all(callable(getattr(auth,name,None)) for name in (
                "certified_kotak_executor_context","read_approved_kotak_strategy_terms",
                "read_certified_kotak_exit_catalog","certify_kotak_live_attempt",
                "pin_kotak_recovery_grant","check_kotak_recovery_grant","certified_kotak_recovery_context",
                "read_kotak_recovery_terms","read_certified_kotak_recovery_exit_catalog",
                "permit_kotak_recovery_claim","permit_kotak_recovery_cancel","finish_kotak_verified_flat",
            )))
    return False


def validate_certified_limit(report,account,candidate,now):
    """Exact execution-account proof; readonly depth is not a send permit."""
    if not isinstance(report,dict):raise Denied("execution_preflight_unavailable")
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise Denied("execution_preflight_stale")
    if (not isinstance(account,UUID) or not isinstance(candidate,dict)
            or not isinstance(candidate.get("contract"),dict)
            or not candidate["contract"] or candidate.get("side") not in ("buy","sell")
            or ("product" in candidate and candidate["product"]!="MIS")
            or type(candidate.get("quantity")) is not int
            or not 1<=candidate["quantity"]<=999999999):
        raise Denied("execution_preflight_not_certified")
    contract={k:v for k,v in candidate["contract"].items() if k!="data_provider"}
    if (report.get("account_id")!=str(account) or report.get("contract")!=contract
            or report.get("side")!=candidate["side"] or type(report.get("quantity")) is not int
            or report.get("quantity")!=candidate["quantity"]
            or report.get("margin_pass") is not True or report.get("account_identity_matched") is not True
            or report.get("depth_timestamp_verified") is not True
            or report.get("account_risk_verified") is not True
            or not isinstance(report.get("credential_binding"),str)
            or not report["credential_binding"].strip()):
        raise Denied("execution_preflight_not_certified")
    try:stamp=datetime.fromisoformat(report["observed_at"])
    except (KeyError,TypeError,ValueError):raise Denied("execution_preflight_stale") from None
    if stamp.utcoffset() is None or not 0<=(now-stamp).total_seconds()<=5:
        raise Denied("execution_preflight_stale")
    if report.get("depth_source") is not None:
        broker=report.get("depth_broker_time_ms");receipt=report.get("depth_received_time_ms")
        if (report["depth_source"]!="groww_sdk_market_depth" or type(broker) is not int or type(receipt) is not int
                or not 0<=receipt-broker<=2000 or not 0<=int(now.timestamp()*1000)-receipt
                or not 0<=int(now.timestamp()*1000)-broker<=2000):
            raise Denied("execution_depth_stale")
    from decimal import InvalidOperation
    try:
        if isinstance(report["limit_price"],bool):raise ValueError("invalid price")
        price=Decimal(report["limit_price"])
    except (KeyError,TypeError,ValueError,InvalidOperation):raise Denied("execution_limit_invalid") from None
    if not price.is_finite() or not 0<price<=Decimal("1e20"):raise Denied("execution_limit_invalid")
    return dict(account_id=str(account),contract=candidate["contract"],side=candidate["side"],
        quantity=candidate["quantity"],limit_price=format(price,"f"),observed_at=stamp,
        **({"product":candidate["product"]} if "product" in candidate else {}))



def _require_submit_claim(c,owner,attempt_id,claim_id):
    if not isinstance(claim_id,UUID) or q(c,"""SELECT claim_id FROM gb_private.broker_dispatch_claims
        WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt_id).scalar()!=claim_id:
        raise Denied("dispatch_claim_mismatch")


def _authorize_entry_stress(c,owner,attempt,report,now):
    if attempt["event_index"]!=0:
        return
    row=q(c,"""SELECT mode,authorized FROM gb_private.stress_policy
        WHERE owner_id=:u AND account_id=:a""",u=owner,a=attempt["account_id"]).mappings().first()
    contract=attempt["contract"]
    decision=stress_entry_boundary(dict(row) if row else None,report.get("stress_evidence"),
        owner=str(owner),account=str(attempt["account_id"]),market=contract.get("exchange"),
        instrument=contract.get("underlying_symbol"),sector=contract.get("sector"),
        now=now,increasing=True)
    if decision["blockers"]:
        raise Denied(decision["blockers"][0])


def _reserved_limit_candidate(attempt):
    """Preflight margin and account-risk evidence currently covers FNO MIS only.

    Reject any other reserved product BEFORE a durable dispatch claim. A valid
    reconciliation binding for NRML/CASH is not evidence of dispatch support.
    """
    terms=attempt["terms"]
    if terms.get("segment")!="FNO" or terms.get("product")!="MIS":
        raise Denied("execution_product_not_certified")
    return dict(contract=attempt["contract"],side=terms["side"],
                quantity=terms["quantity"],product=terms["product"])


def _authorize_reserved_submission(c,owner,attempt_id,report,now):
    from .pg_order_lifecycle import require_active_live_run,read_live_run_state,live_account_risk_scope
    attempt=read_live_attempt(c,owner,attempt_id)
    require_active_live_run(c,owner,attempt["run_id"],entry=attempt["event_index"]==0)
    terms=attempt["terms"];local=now.astimezone(IST)
    if local.date().isoformat()!=terms["session_day"]:
        raise Denied("dispatch_session_changed")
    if not 555<=local.hour*60+local.minute<930:raise Denied("outside_regular_session")
    candidate=_reserved_limit_candidate(attempt)
    if not isinstance(report,dict) or report.get("depth_source")!="groww_sdk_market_depth":
        raise Denied("execution_depth_source_unverified")
    proof=validate_certified_limit(report,attempt["account_id"],candidate,now)
    if Decimal(proof["limit_price"])!=Decimal(terms["limit_price"]):raise Denied("execution_limit_changed")
    contract=attempt["contract"]
    if not valid_contract_size(terms["quantity"],contract.get("lot_size"),freeze_quantity=contract.get("freeze_quantity")):
        raise Denied("execution_quantity_grid_mismatch")
    try:
        tick=Decimal(contract["tick_size"])
    except (TypeError,KeyError,ArithmeticError,ValueError):
        raise Denied("execution_price_grid_mismatch") from None
    if not valid_contract_price(Decimal(terms["limit_price"]),tick):
        raise Denied("execution_price_grid_mismatch")
    _authorize_entry_stress(c,owner,attempt,report,now)
    if read_live_run_state(c,owner,attempt["run_id"])["pending_bindings"]!=[str(attempt_id)]:
        raise Denied("pending_reconciliation")
    risk=report.get("account_risk")
    if not isinstance(risk,dict) or risk.get("blockers")!=[]:raise Denied("account_risk_not_certified")
    try:started=datetime.fromisoformat(risk["started_at"])
    except (KeyError,ValueError,TypeError):raise Denied("account_risk_evidence_stale") from None
    if started.utcoffset() is None or not 0<=(now-started).total_seconds()<=5:
        raise Denied("account_risk_evidence_stale")
    scope=live_account_risk_scope(c,owner,attempt["account_id"],attempt["run_id"],
        terms["session_day"],ignore_attempt=attempt_id)
    if scope["digest"]!=risk.get("digest"):raise Denied("account_risk_evidence_changed")
    row=q(c,"""SELECT max_quantity,max_gross,emergency_latched FROM gb_private.execution_safety
        WHERE owner_id=:u AND account_id=:a FOR SHARE""",u=owner,a=attempt["account_id"]).mappings().first()
    with localcontext() as ctx:
        ctx.prec=40
        blockers=policy_blockers(describe(row),terms["quantity"],Decimal(terms["limit_price"])*terms["quantity"])
    if blockers:raise Denied(blockers[0])
    return attempt


def _active_groww_transport(auth,owner,attempt_id,account,terms,action,report=None,*,claim_id=None):
    """Resolve the saved execution account only after its durable claim.
    Never take broker credentials or order terms from the browser.
    """
    from hashlib import sha256
    from .pg_order_lifecycle import require_active_live_run,read_observed_order
    from gb_backend.workspace import shared
    from groww_readonly import submit_limit_order,cancel_limit_order
    import requests
    if not live_runtime_available(auth,provider="groww"):raise Denied("live_mutations_disabled")
    if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
    try:
        with auth.paper_worker_workspace(owner) as c:
            attempt=read_live_attempt(c,owner,attempt_id)
            if attempt["account_id"]!=account:raise Denied("execution_account_changed")
            require_active_live_run(c,owner,attempt["run_id"],entry=action=="submit" and attempt["event_index"]==0)
            if action=="submit":
                _require_submit_claim(c,owner,attempt_id,claim_id)
                _authorize_reserved_submission(c,owner,attempt_id,report,auth.groww_sessions.clock())
                if attempt["terms"]!=terms or dispatch_state(c,owner,attempt_id)["state"]!="unknown":
                    raise Denied("dispatch_claim_mismatch")
            elif action=="cancel":
                row=q(c,"""SELECT snapshot->'_live_cancel_journal'->:a->>'claim_id' FROM gb_private.strategy_runs
                    WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
                    a=str(attempt_id),u=owner,r=attempt["run_id"]).scalar()
                if not isinstance(claim_id,UUID) or row!=str(claim_id):
                    raise Denied("cancel_claim_mismatch")
                if read_observed_order(c,owner,attempt_id)["terms"]!=terms or read_cancel_state(c,owner,attempt_id)["state"]!="unknown":
                    raise Denied("cancel_claim_mismatch")
            else:raise ValueError("unsupported active mutation")
            row=q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
                FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                 ON a.owner_id=v.owner_id AND a.account_id=v.account_id
                WHERE a.owner_id=:u AND a.account_id=:a AND a.provider='groww'""",u=owner,a=account).mappings().first()
            if row is None or row["groww_session"] is None:raise Denied("connect_saved_broker_first")
            envelope=bytes(row["envelope"]);issued=bytes(row["groww_session"])
            if action=="submit" and report["credential_binding"]!=sha256(envelope+issued).hexdigest():
                raise Denied("execution_credentials_changed")
            status=auth.groww_sessions.read(owner,account,envelope,issued)
            if status is None:raise Denied("connect_saved_broker_first")
            ucc=row["canonical_account_id"]
        def clock():
            now=auth.groww_sessions.clock()
            if action=="submit":
                validate_certified_limit(report,account,_reserved_limit_candidate(attempt),now)
            return now
        with requests.Session() as session:
            session.trust_env=False
            method=submit_limit_order if action=="submit" else cancel_limit_order
            return method(session,status.access,ucc,terms,clock=clock)
    finally:shared.GROWW_FETCH_LOCK.release()


def _saved_execution_route(c,owner,attempt_id):
    """Resolve only the reserved execution account, never the market-data account."""
    attempt=read_live_attempt(c,owner,attempt_id)
    row=q(c,"""SELECT r.execution_account_id,r.route_binding,a.provider
        FROM gb_private.strategy_runs r JOIN gb_private.broker_accounts a
        ON a.owner_id=r.owner_id AND a.account_id=r.execution_account_id
        WHERE r.owner_id=:u AND r.run_id=:r AND r.execution_mode='live'
        """,u=owner,r=attempt["run_id"]).mappings().first()
    if row is None or row["execution_account_id"]!=attempt["account_id"]:
        raise Denied("execution_account_changed")
    binding=row["route_binding"]
    providers=binding.get("providers") if isinstance(binding,dict) else None
    provider=row["provider"]
    if (not isinstance(providers,dict) or not isinstance(provider,str)
            or providers.get("execution_account_id")!=provider
            or binding.get("execution_account_id")!=str(attempt["account_id"])):
        raise Denied("execution_route_changed")
    return attempt["account_id"],provider


def _groww_exit_catalog():
    from groww_instruments import download,parse
    from gb_backend.workspace import shared
    import requests

    if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
    try:
        with requests.Session() as session:
            session.trust_env=False
            catalog,_=parse(download(session))
            return catalog
    finally:shared.GROWW_FETCH_LOCK.release()


def _groww_active_adapter(auth,owner,attempt_id):
    """Wire operations and existing provider-specific proof checks only."""
    from .pg_order_lifecycle import require_active_live_run

    def permit_cancel(c,now):
        attempt=read_live_attempt(c,owner,attempt_id)
        require_active_live_run(c,owner,attempt["run_id"])

    def require_saved_session(c,account):
        row=auth._chart_account(c,owner,account)
        if row is None or row["groww_session"] is None or auth.groww_sessions.read(
                owner,account,bytes(row["envelope"]),row["groww_session"]) is None:
            raise Denied("connect_saved_execution_account_first")

    return SimpleNamespace(clock=auth.groww_sessions.clock,require_saved_session=require_saved_session,
        submit=lambda u,a,t,report:_active_groww_transport(auth,u,attempt_id,a,t,"submit",report),
        cancel=lambda u,a,t:_active_groww_transport(auth,u,attempt_id,a,t,"cancel"),
        submit_after_claim=lambda u,a,t,report,claim:_active_groww_transport(auth,u,attempt_id,a,t,"submit",report,claim_id=claim),
        cancel_after_claim=lambda u,a,t,claim:_active_groww_transport(auth,u,attempt_id,a,t,"cancel",claim_id=claim),
        permit_submit=lambda c,n,report:_authorize_reserved_submission(c,owner,attempt_id,report,n),
        permit_cancel=permit_cancel,
        read_preflight=lambda run,candidate:auth.read_saved_execution_preflight(owner,run,candidate),
        prove_account_risk=lambda account,run,candidate,report:auth.certified_live_account_risk(owner,account,run,candidate,report),
        reconcile=lambda u,run,attempt:auth.reconcile_saved_live_attempt(u,run,attempt),
        validate_limit=validate_certified_limit,exit_catalog=_groww_exit_catalog)


# A read-only integration or a transport implementation is not certification.
# Adding a provider here requires a separately reviewed live adapter; the
# user-selected route provides identity, never a way to modify this registry.
_ACTIVE_EXECUTION_ADAPTERS=MappingProxyType({"groww":_groww_active_adapter})


def _kotak_active_adapter(auth,owner,attempt_id):
    """Composed Kotak port; unavailable without independent host certification.

    No default configuration or public request can provide these services.
    The saved account, exact risk/preflight and a fresh durable claim remain
    mandatory at the actual send/modify boundary.
    """
    from datetime import timezone
    from gb_backend.brokers.kotak.kotak_egress import ExecutorSession
    from gb_backend.workspace.kotak import (cancel_claimed_kotak_order,
        recover_kotak_saved_strategy_attempt,submit_claimed_kotak_order)
    from .kotak_readiness import review_saved_kotak_strategy_candidate,kotak_broker_evidence_fresh
    from .live_reconciliation import _active_execution_provider
    from .pg_order_lifecycle import require_active_live_run

    certified_context=getattr(auth,"certified_kotak_executor_context",None)
    approved_terms=getattr(auth,"read_approved_kotak_strategy_terms",None)
    exit_catalog=getattr(auth,"read_certified_kotak_exit_catalog",None)
    operator_proof=getattr(auth,"certify_kotak_live_attempt",None)
    check_grant=getattr(auth,"check_kotak_recovery_grant",None)
    recovery_context=getattr(auth,"certified_kotak_recovery_context",None)
    recovery_terms=getattr(auth,"read_kotak_recovery_terms",None)
    recovery_catalog=getattr(auth,"read_certified_kotak_recovery_exit_catalog",None)
    recovery_claim=getattr(auth,"permit_kotak_recovery_claim",None)
    recovery_cancel=getattr(auth,"permit_kotak_recovery_cancel",None)
    finish_flat=getattr(auth,"finish_kotak_verified_flat",None)
    if (not live_runtime_available(auth,provider="kotak") or getattr(auth,"kotak_live_execution_enabled",False) is not True
            or not all(callable(port) for port in (certified_context,approved_terms,exit_catalog,operator_proof,
                check_grant,recovery_context,recovery_terms,recovery_catalog,recovery_claim,recovery_cancel,finish_flat))):
        raise Denied("live_provider_not_certified")
    clock=lambda:datetime.now(timezone.utc)

    def checked_context(account,run_id=None,*,recovery=False):
        ctx=recovery_context(owner,account,run_id) if recovery else certified_context(owner,account)
        if (not isinstance(ctx,dict) or ctx.get("owner_id")!=owner or ctx.get("account_id")!=account
                or ctx.get("broker_whitelist_verified") is not True or ctx.get("operator_approved") is not True
                or not isinstance(ctx.get("lease"),ExecutorSession) or ctx["lease"]._session is not ctx.get("session")
                or not isinstance(ctx.get("registered_ip"),str)):
            raise Denied("kotak_executor_not_certified")
        return ctx

    def saved_account(c,run_id,*,entry=False):
        run=require_active_live_run(c,owner,run_id,entry=entry)
        if _active_execution_provider(c,owner,run)!="kotak":
            raise Denied("execution_route_changed")
        return run["execution_account_id"]

    def read_preflight(run_id,candidate):
        with auth.paper_worker_workspace(owner) as c:
            account=saved_account(c,run_id)
        canonical=candidate.get("contract") if isinstance(candidate,dict) else None
        if not isinstance(canonical,dict):raise Denied("kotak_strategy_contract_mismatch")
        recovery="leg_id" in candidate
        terms=(recovery_terms if recovery else approved_terms)(owner,account,run_id,candidate)
        if (not isinstance(terms,dict) or terms.get("side")!=candidate.get("side")
                or type(terms.get("quantity")) is not int or terms.get("quantity")!=candidate.get("quantity")
                or terms.get("symbol")!=canonical.get("trading_symbol")
                or terms.get("exchange")!=canonical.get("exchange") or terms.get("product")!="MIS"):
            raise Denied("kotak_strategy_terms_invalid")
        return review_saved_kotak_strategy_candidate(auth,owner,run_id,canonical_contract=canonical,
            terms=terms,clock=clock,**({"recovery_only":True} if recovery else {}))

    def validate_limit(report,account,candidate,now):
        evidence=report.get("preflight") if isinstance(report,dict) else None
        risk=report.get("risk") if isinstance(report,dict) else None
        if (not isinstance(evidence,dict) or not isinstance(risk,dict) or risk.get("blockers")!=[]
                or report.get("state")!="review_passed" or report.get("account_id")!=str(account)
                or report.get("execution_eligible") is not False
                or report.get("account_risk_verified") is not True
                or evidence.get("side")!=candidate.get("side") or type(evidence.get("quantity")) is not int
                or evidence.get("quantity")!=candidate.get("quantity")):
            raise Denied("execution_preflight_not_certified")
        try:
            stamp=datetime.fromisoformat(report["observed_at"])
            price=Decimal(evidence["limit_price"])
        except (KeyError,TypeError,ValueError,ArithmeticError):
            raise Denied("execution_preflight_stale") from None
        if not kotak_broker_evidence_fresh(report,now):
            raise Denied("execution_preflight_stale")
        if not price.is_finite() or not 0<price<=Decimal("1e20"):raise Denied("execution_limit_invalid")
        return dict(account_id=str(account),contract=candidate["contract"],side=candidate["side"],
            quantity=candidate["quantity"],limit_price=format(price,"f"),observed_at=stamp,
            **({"product":candidate["product"]} if "product" in candidate else {}))

    def prove_account_risk(account,run,candidate,report):
        return (isinstance(report,dict) and report.get("account_id")==str(account)
            and report.get("run_id")==str(run) and report.get("execution_eligible") is False
            and isinstance(report.get("risk"),dict) and report["risk"].get("blockers")==[]
            and ("leg_id" not in candidate or report.get("recovery_only") is True
                and report["risk"].get("risk_reducing") is True and report["risk"].get("new_exposure_quantity")==0)
            and isinstance(report.get("account_risk_digest"),str))

    def lookup_attempt(c,*,entry=False):
        if not isinstance(attempt_id,UUID):raise Denied("execution_attempt_unavailable")
        row=read_live_attempt(c,owner,attempt_id)
        account=saved_account(c,row["run_id"],entry=entry and row["event_index"]==0)
        if row["account_id"]!=account:raise Denied("execution_account_changed")
        return row

    def permit_submit(c,now,report):
        row=lookup_attempt(c,entry=True)
        terms=row["terms"];candidate=_reserved_limit_candidate(row)
        _authorize_entry_stress(c,owner,row,report,now)
        if Decimal(validate_limit(report,row["account_id"],candidate,now)["limit_price"])!=Decimal(terms["limit_price"]):
            raise Denied("execution_limit_changed")
        if row["event_index"]>0:return recovery_claim(c,owner,row["run_id"],attempt_id,report,now)
        check_grant(c,owner,row["run_id"],entry_action=True)

    def submit_after_claim(u,account,terms,report,claim_id):
        if u!=owner:raise Denied("execution_account_changed")
        with auth.paper_worker_workspace(owner) as c:row=lookup_attempt(c,entry=True)
        if row["account_id"]!=account:raise Denied("execution_account_changed")
        ctx=checked_context(account,row["run_id"],recovery=row["event_index"]>0)
        return submit_claimed_kotak_order(auth,owner,row["run_id"],attempt_id,account,terms,report,claim_id,
            session=ctx["session"],lease=ctx["lease"],registered_ip=ctx["registered_ip"],clock=clock)

    def permit_cancel(c,now):
        row=lookup_attempt(c)
        recovery_cancel(c,owner,row["run_id"],attempt_id,now)

    def cancel_after_claim(u,account,terms,claim_id):
        if u!=owner:raise Denied("execution_account_changed")
        with auth.paper_worker_workspace(owner) as c:row=lookup_attempt(c)
        if row["account_id"]!=account:raise Denied("execution_account_changed")
        ctx=checked_context(account,row["run_id"],recovery=True)
        contracts=ctx.get("contract_mappings")
        mapping=(contracts.get((terms.get("exchange"),terms.get("symbol")))
                 if isinstance(contracts,dict) and isinstance(terms,dict) else None)
        if not isinstance(mapping,dict):
            raise Denied("kotak_cancel_binding_unverified")
        return cancel_claimed_kotak_order(auth,owner,row["run_id"],attempt_id,account,terms,claim_id,
            session=ctx["session"],lease=ctx["lease"],registered_ip=ctx["registered_ip"],mapping=mapping,clock=clock)

    def reconcile(u,run,attempt):
        if u!=owner:raise Denied("execution_account_changed")
        return recover_kotak_saved_strategy_attempt(auth,owner,run,attempt,clock=clock)

    return SimpleNamespace(clock=clock,require_saved_session=lambda c,account:checked_context(account),
        read_preflight=read_preflight,validate_limit=validate_limit,prove_account_risk=prove_account_risk,
        permit_submit=permit_submit,permit_cancel=permit_cancel,reconcile=reconcile,
        submit_after_claim=submit_after_claim,cancel_after_claim=cancel_after_claim,
        entry_window_open=lambda c,run_id:check_grant(c,owner,run_id)["entry_window_open"],
        finish_verified_flat=lambda run_id:finish_flat(owner,run_id),
        exit_catalog=lambda run_id:recovery_catalog(owner,run_id))


def active_execution_adapter(auth,owner,provider,*,attempt_id=None):
    """Use the closed registry for both strategy supervision and requests.

    The caller must derive the provider from a validated saved run/attempt,
    never request parameters. Lookup does not itself grant Live permission.
    """
    if not isinstance(provider,str) or not live_runtime_available(auth,provider=provider):
        raise Denied("live_provider_not_certified")
    factory=_ACTIVE_EXECUTION_ADAPTERS.get(provider)
    if factory is None and provider=="kotak":
        factory=_kotak_active_adapter
    if factory is None:raise Denied("live_provider_not_certified")
    return factory(auth,owner,attempt_id)


def _select_active_execution_adapter(auth,owner,attempt_id):
    with auth.paper_worker_workspace(owner) as c:
        route=_saved_execution_route(c,owner,attempt_id)
    return route,active_execution_adapter(auth,owner,route[1],attempt_id=attempt_id)


def _require_same_execution_route(c,owner,attempt_id,route):
    if _saved_execution_route(c,owner,attempt_id)!=route:
        raise Denied("execution_route_changed")


def submit_reserved_live_attempt(auth=None,owner=None,attempt_id=None,*unused,report=None):
    """One durable submit lifecycle for the selected execution adapter."""
    if not live_runtime_available(auth):raise Denied("live_mutations_disabled")
    if unused or not isinstance(owner,UUID) or not isinstance(attempt_id,UUID):raise ValueError("trusted live attempt required")
    route,adapter=_select_active_execution_adapter(auth,owner,attempt_id)

    def authorize(c,now):
        _require_same_execution_route(c,owner,attempt_id,route)
        return adapter.permit_submit(c,now,report)

    def submit(u,a,t):
        if u!=owner or a!=route[0]:raise Denied("execution_account_changed")
        return adapter.submit(u,a,t,report)

    send_claimed=getattr(adapter,"submit_after_claim",None)
    if callable(send_claimed):
        def submit_claimed(u,a,t,claim_id):
            if u!=owner or a!=route[0]:raise Denied("execution_account_changed")
            return send_claimed(u,a,t,report,claim_id)
        return _dispatch_once(auth.paper_worker_workspace,owner,attempt_id,submit_claimed,adapter.clock,
            authorize=authorize,pass_claim=True)
    return _dispatch_once(auth.paper_worker_workspace,owner,attempt_id,submit,adapter.clock,authorize=authorize)


def _write_cancel_journal(c,owner,run_id,prior,updated):
    """Owner-locked compare-and-set of run-local immutable cancellation claims."""
    import json
    version=q(c,"""UPDATE gb_private.strategy_runs
        SET snapshot=jsonb_set(snapshot,'{_live_cancel_journal}',CAST(:p AS jsonb)),
            version=version+1,updated_at=clock_timestamp()
        WHERE owner_id=:u AND run_id=:r AND execution_mode='live'
          AND ((status='interrupted' AND stop_requested AND snapshot->>'source'='live_observation_only') OR (status='running' AND snapshot->>'source'='live_supervisor'))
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
    run=_live_run(c,owner,run_id)
    if run["snapshot"].get("_multicase_observation_only") is True:
        raise Denied("multicase_observation_only")
    prior=run["snapshot"].get("_live_cancel_journal",{})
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


def _cancel_once(workspace,owner,attempt_id,cancel,clock,*,purpose="cancel",authorize=None,pass_claim=False):
    """Commit the cancellation claim before one adapter call; never resend."""
    claim_id=uuid4()
    with workspace(owner) as c:
        now=clock()
        if authorize is not None:authorize(c,now)
        bound=claim_cancel(c,owner,attempt_id,claim_id,now,purpose=purpose)
    try:
        args=(owner,bound["account_id"],bound["terms"])
        ack=normalize_ack(bound["terms"],cancel(*args,claim_id) if pass_claim else cancel(*args))
        if ack["order_id"]!=bound["terms"]["order_id"]:raise ValueError("wrong cancellation order")
    except Exception:
        ack=None
    with workspace(owner) as c:
        record_cancel_outcome(c,owner,attempt_id,claim_id,ack)
        return read_cancel_state(c,owner,attempt_id)


def cancel_reserved_live_attempt(auth=None,owner=None,attempt_id=None,*unused,purpose="cancel"):
    """Cancel only an active run's observed open order."""
    if not live_runtime_available(auth):raise Denied("live_mutations_disabled")
    if unused or not isinstance(owner,UUID) or not isinstance(attempt_id,UUID):raise ValueError("trusted live attempt required")
    route,adapter=_select_active_execution_adapter(auth,owner,attempt_id)

    def authorize(c,now):
        _require_same_execution_route(c,owner,attempt_id,route)
        adapter.permit_cancel(c,now)

    def cancel(u,a,t):
        if u!=owner or a!=route[0]:raise Denied("execution_account_changed")
        return adapter.cancel(u,a,t)

    cancel_claimed=getattr(adapter,"cancel_after_claim",None)
    if callable(cancel_claimed):
        def send_claimed(u,a,t,claim_id):
            if u!=owner or a!=route[0]:raise Denied("execution_account_changed")
            return cancel_claimed(u,a,t,claim_id)
        return _cancel_once(auth.paper_worker_workspace,owner,attempt_id,send_claimed,adapter.clock,
            purpose=purpose,authorize=authorize,pass_claim=True)
    return _cancel_once(auth.paper_worker_workspace,owner,attempt_id,cancel,adapter.clock,
        purpose=purpose,authorize=authorize)
