"""Owner-scoped kotak workspace operations."""
from . import shared
from .shared import (
    Denied,
    decrypt_token,
    decrypt_profile,
    time,
    NeoError,
    login_inputs,
    portfolio_totals,
    q,
    uid,
)


class KotakMixin:
    def review_bound_kotak_candidate(self,owner,account_id,*,observations,terms,policy,catalog=None,
                                     canonical_contract=None,canonical_contracts=None,allow_position_risk=False,
                                     require_certified_executor=False,clock=None):
        """Trusted worker only: read-only review for an exact saved Kotak account.

        No browser credentials, no silent login or renewal, and no order
        permission. Persisted account ownership and the leased session must
        remain unchanged throughout the broker reads.
        """
        from contextlib import nullcontext
        from datetime import datetime,timezone
        from uuid import UUID
        import requests
        from gb_backend.brokers.kotak.kotak_egress import ExecutorSession,recheck_bound_account_egress
        from gb_backend.execution.kotak_readiness import IST,review_flat_limit_candidate
        from gb_backend.brokers.kotak.kotak_instruments import (
            read_strategy_contract_mapping,read_strategy_contract_mappings,
        )
        if not isinstance(owner,UUID) or not isinstance(account_id,UUID):
            raise ValueError("trusted Kotak execution account required")
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        if (catalog is None)==(canonical_contract is None):
            raise ValueError("select exactly one Kotak contract evidence source")
        if (type(allow_position_risk) is not bool or type(require_certified_executor) is not bool
                or require_certified_executor and canonical_contract is None
                or (canonical_contracts is not None and (canonical_contract is None
                    or not isinstance(canonical_contracts,list) or len(canonical_contracts)>8))):
            raise Denied("invalid_kotak_position_evidence")
        current=clock or (lambda:datetime.now(timezone.utc))
        if canonical_contract is not None:
            if (not isinstance(canonical_contract,dict) or not isinstance(terms,dict)
                    or canonical_contract.get("exchange")!=terms.get("exchange")
                    or canonical_contract.get("trading_symbol")!=terms.get("symbol")
                    or not isinstance(terms.get("symbol"),str)):
                raise Denied("kotak_strategy_contract_mismatch")

        def binding():
            with self.paper_worker_workspace(owner) as c:
                row=q(c,"""SELECT a.canonical_account_id,v.envelope
                    FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                    ON a.owner_id=v.owner_id AND a.account_id=v.account_id
                    WHERE a.owner_id=:u AND a.account_id=:a AND a.provider='kotak'""",
                    u=owner,a=account_id).mappings().first()
                if row is None or row["envelope"] is None:raise Denied("connect_saved_broker_first")
                return row["canonical_account_id"],bytes(row["envelope"])

        if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            ucc,envelope=binding()
            get_context=getattr(self,"certified_kotak_executor_context",None)
            def executor():
                ctx=get_context(owner,account_id) if callable(get_context) else None
                lease=ctx.get("lease") if isinstance(ctx,dict) else None
                if (not isinstance(lease,ExecutorSession) or ctx.get("owner_id")!=owner
                        or ctx.get("account_id")!=account_id or ctx.get("lease")._session is not ctx.get("session")
                        or ctx.get("operator_approved") is not True or ctx.get("broker_whitelist_verified") is not True
                        or not isinstance(ctx.get("registered_ip"),str)):
                    raise Denied("kotak_executor_not_certified")
                return ctx
            if require_certified_executor:
                from ..execution.live_dispatch import live_runtime_available
                if not live_runtime_available(self,provider="kotak"):
                    raise Denied("kotak_executor_not_certified")
                ctx=executor()
                lease=ctx["lease"]
                session_context=nullcontext(ctx["session"])
            else:
                lease=self.kotak_sessions.borrow_verified_worker(owner,account_id,envelope)
                session_context=requests.Session()
            try:consumer=decrypt_token(self.broker_key,owner,account_id,"kotak",envelope)
            except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
            with session_context as session:
                if not require_certified_executor:session.trust_env=False
                def verify(client,base,headers,account):
                    if (client is not session or base!=lease.base or account!=ucc
                            or not all(headers.get(k)==lease.headers.get(k) for k in ("Auth","Sid"))
                            or binding()!=(ucc,envelope)):
                        return False
                    if require_certified_executor:
                        latest=executor()
                        return (latest["lease"] is lease and latest["session"] is session
                                and latest["registered_ip"]==ctx["registered_ip"])
                    return self.kotak_sessions.verified_worker_valid(owner,account_id,envelope,lease)

                if require_certified_executor:
                    initial_egress=recheck_bound_account_egress(
                        lease,session,consumer,ctx["registered_ip"],ucc,clock=current)

                if canonical_contract is not None:
                    stamp=current()
                    if (not isinstance(stamp,datetime) or stamp.utcoffset() is None
                            or stamp.astimezone(IST).date().isoformat()!=terms.get("session_day")):
                        raise Denied("kotak_strategy_session_changed")
                    if not verify(session,lease.base,lease.headers,ucc):
                        raise Denied("stale_or_missing")
                    today=stamp.astimezone(IST).date()
                    if canonical_contracts:
                        candidate_key=(terms["exchange"],terms["symbol"])
                        contracts={candidate_key:canonical_contract}
                        for item in canonical_contracts:
                            if not isinstance(item,dict):
                                raise Denied("invalid_kotak_position_evidence")
                            key=(item.get("exchange"),item.get("trading_symbol"))
                            if any(not isinstance(part,str) for part in key) or (key in contracts and contracts[key]!=item):
                                raise Denied("invalid_kotak_position_evidence")
                            contracts[key]=item
                        catalog=read_strategy_contract_mappings(session,lease.base,consumer,
                            list(contracts.values()),today=today)
                        if set(catalog)!=set(contracts):
                            raise Denied("invalid_kotak_position_evidence")
                    else:
                        native=read_strategy_contract_mapping(session,lease.base,consumer,canonical_contract,today=today)
                        catalog={(terms["exchange"],terms["symbol"]):native}
                    if not verify(session,lease.base,lease.headers,ucc):
                        raise Denied("stale_or_missing")
                result=review_flat_limit_candidate(session,lease.base,consumer,dict(lease.headers),
                    account_id=account_id,account_ucc=ucc,observations=observations,catalog=catalog,
                    terms=terms,policy=policy,verify_account=verify,clock=current,
                    **({"select_bounded_limit":True} if canonical_contract is not None else {}),
                    **({"allow_position_risk":True} if allow_position_risk else {}))
                if require_certified_executor:
                    latest_egress=recheck_bound_account_egress(
                        lease,session,consumer,ctx["registered_ip"],ucc,clock=current)
                    if initial_egress!=latest_egress:raise Denied("kotak_executor_egress_changed")
                if not verify(session,lease.base,lease.headers,ucc):raise Denied("stale_or_missing")
            return dict(result,broker_whitelist_verified=False,execution_eligible=False,live_orders_enabled=False)
        except NeoError as exc:
            raise Denied("kotak_"+str(exc)) from None
        finally:
            shared.KOTAK_FETCH_LOCK.release()

    def kotak_snapshot(self,token,b):
        return self._kotak_snapshot(token,b,"once")


    def kotak_session_start(self,token,b):
        return self._kotak_snapshot(token,b,"start")


    def kotak_session_refresh(self,token,b):
        return self._kotak_snapshot(token,b,"refresh")


    def kotak_session_stop(self,token,b):
        mid=uid(b["id"])
        if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            with self.workspace(token) as (c,owner):
                self.kotak_sessions.discard(account=mid,owner=owner)
            return {"ok":True,"live_orders_enabled":False}
        finally:shared.KOTAK_FETCH_LOCK.release()


    def _kotak_snapshot(self,token,b,mode):
        """Owner-scoped read-only fetch, optional short memory-only reuse."""
        mid=uid(b["id"])
        if self.broker_key is None:raise Denied("broker_vault_unavailable")

        def account(c,owner):
            return q(c,"""SELECT a.canonical_account_id,v.envelope
                FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                ON v.owner_id=a.owner_id AND v.account_id=a.account_id
                WHERE a.account_id=:i AND a.owner_id=:u AND a.provider='kotak'""",
                i=mid,u=owner).mappings().first()

        with self.workspace(token) as (c,owner):
            row=account(c,owner)
            if row is None:raise Denied("not_found")
            ucc=row["canonical_account_id"]
            envelope=bytes(row["envelope"])
        # Never hold database transactions during broker network I/O.
        if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            entry=None
            renewed=False
            if mode=="auto":
                # Check retained status under the same fetch lock as authentication.
                with self.workspace(token) as (c,after):
                    current=account(c,after)
                    if (after!=owner or current is None or
                        current["canonical_account_id"]!=ucc or bytes(current["envelope"])!=envelope):
                        raise Denied("stale_or_missing")
                    retained=self.kotak_sessions.auto_status(owner,mid,envelope)
                    if retained is not None:
                        remaining,verified=retained
                        return {"session_retained":True,"remaining_seconds":remaining,"refresh_available":True,
                                "account_independently_verified":verified}
            if mode=="refresh":
                try:entry=self.kotak_sessions.take(token,mid,owner,envelope)
                except Denied as exc:
                    if exc.code!="kotak_session_required":
                        raise
                    # Recheck the authenticated account under the fetch lock
                    # before consuming the marker or attempting a broker login.
                    with self.workspace(token) as (c,after):
                        current=account(c,after)
                        if (after!=owner or current is None or
                            current["canonical_account_id"]!=ucc or bytes(current["envelope"])!=envelope):
                            raise Denied("stale_or_missing")
                        if not self.kotak_sessions.claim_expired_auto(owner,mid,envelope):
                            raise Denied("kotak_session_required")
                    # Only a naturally expired, previously opted-in automatic
                    # session gets one reauthentication attempt. No blind retry.
                    mode="auto"
                    renewed=True
            if mode=="refresh":
                try:consumer=decrypt_token(self.broker_key,owner,mid,"kotak",envelope)
                except (ValueError,KeyError):
                    self.kotak_sessions.discard(owner=owner,account=mid)
                    raise Denied("broker_vault_unavailable") from None
            else:
                self.kotak_sessions.discard(owner=owner,account=mid)
                try:
                    profile=decrypt_profile(self.broker_key,owner,mid,"kotak",envelope)
                    consumer=profile["access_token"]
                    if mode=="auto":
                        if not profile.get("auto_connect"):raise Denied("broker_setup_required")
                        args=login_inputs(consumer,profile["mobile"],ucc,shared.totp_code(profile["totp_secret"],time.time()),profile["mpin"])
                    else:args=login_inputs(consumer,b["mobile"],ucc,b["totp"],b["mpin"])
                except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
                except NeoError as exc:raise Denied(str(exc)) from None
            try:
                if mode in ("start","auto"):base,headers,report=shared.kotak_open_read_session(*args)
                elif mode=="refresh":report=shared.kotak_refresh_read_session(entry.base,entry.headers,consumer)
                else:report=shared.kotak_fetch_once(*args)
            except NeoError as exc:
                self.kotak_sessions.discard(owner=owner,account=mid)
                if str(exc)=="rate_limited":raise Denied("rate_limited") from None
                raise Denied("kotak_"+str(exc)) from None
            session_ok=not any(not item["ok"] and item.get("error") in
                ("authentication_denied","rate_limited","transport_or_response_failure","broker_http_failure","response_timeout")
                for item in report["reports"].values())
            if report.get("market_quotes",{}).get("error") in ("authentication_denied","rate_limited"):
                session_ok=False
            if mode=="auto" and report.get("complete") is not True:session_ok=False
            try:
                with self.workspace(token) as (c,owner_after):
                    current=account(c,owner_after)
                    if (owner_after!=owner or current is None or
                        current["canonical_account_id"]!=ucc or bytes(current["envelope"])!=envelope):
                        raise Denied("stale_or_missing")
                    if mode=="refresh" and not self.kotak_sessions.valid(token,mid,entry):
                        raise Denied("kotak_session_required")
                    verified=(entry.account_verified if mode=="refresh" else
                              report.get("account_independently_verified") is True) and session_ok
                    if mode in ("start","auto") and session_ok:
                        self.kotak_sessions.put(token,mid,owner,envelope,base,headers,auto=mode=="auto",
                                               account_verified=verified)
            except Exception:
                self.kotak_sessions.discard(owner=owner,account=mid)
                raise
            if not session_ok:self.kotak_sessions.discard(owner=owner,account=mid)
            report["account_independently_verified"]=verified
            report["refresh_available"]=mode in ("start","refresh","auto") and session_ok
            report["session_renewed"]=renewed and session_ok
            report["account_id"]=str(mid)
            report["portfolio_totals"]=portfolio_totals(report)
            for kind,item in report["reports"].items():
                if item["ok"] and kind!="limits":
                    item["count"]=len(item["data"])
                    item["truncated"]=item["count"]>200
                    item["data"]=item["data"][:200]
            return report
        finally:
            shared.KOTAK_FETCH_LOCK.release()


def submit_claimed_kotak_order(auth,owner,run_id,attempt_id,account,terms,report,claim_id,*,
                               session,lease,registered_ip,clock):
    """Host-only transport for a newly claimed, separately certified Kotak order.

    Never use this function for recovery or as a browser endpoint. It is not
    registered for production execution. The shared coordinator owns the
    single claim and persists the returned acknowledgement/unknown outcome.
    """
    from copy import deepcopy
    from datetime import datetime
    from decimal import Decimal,InvalidOperation
    from hmac import compare_digest
    from uuid import UUID
    from gb_backend.brokers.common.native_execution import NativeExecution,native_contract
    from gb_backend.brokers.kotak.kotak_egress import ExecutorSession,recheck_bound_account_egress
    from gb_backend.execution.live_dispatch import live_runtime_available,_authorize_entry_stress
    from gb_backend.execution.live_reconciliation import _active_execution_provider
    from gb_backend.execution.pg_order_lifecycle import (live_account_risk_scope,read_live_attempt,
        require_active_live_run,read_live_run_state)
    from gb_backend.execution.kotak_readiness import IST
    from gb_backend.execution.kotak_runtime import _quote_reference

    certify=getattr(auth,"certify_kotak_live_attempt",None)
    if (not live_runtime_available(auth,provider="kotak") or getattr(auth,"kotak_live_execution_enabled",False) is not True
            or not callable(certify)):
        raise Denied("kotak_live_mutations_disabled")
    if not all(isinstance(v,UUID) for v in (owner,run_id,attempt_id,account,claim_id)):
        raise ValueError("trusted Kotak claim scope required")
    if auth.broker_key is None:raise Denied("broker_vault_unavailable")
    if not isinstance(terms,dict) or not isinstance(report,dict) or not isinstance(lease,ExecutorSession):
        raise Denied("kotak_execution_evidence_required")
    terms=deepcopy(terms);report=deepcopy(report)
    evidence=report.get("preflight");mapping=report.get("contract");risk=report.get("risk")
    try:valid_references=(terms["reference"],_quote_reference(run_id,terms))
    except (TypeError,KeyError,ValueError):
        raise Denied("kotak_execution_evidence_mismatch") from None
    if (report.get("run_id")!=str(run_id) or report.get("account_id")!=str(account)
            or report.get("session_day")!=terms.get("session_day") or report.get("state")!="review_passed"
            or report.get("execution_eligible") is not False or not isinstance(risk,dict)
            or risk.get("blockers")!=[] or not isinstance(mapping,dict)
            or mapping.get("tick_size_verified") is not True or mapping.get("master_day")!=terms.get("session_day")
            or not isinstance(evidence,dict) or evidence.get("reference") not in valid_references
            or evidence.get("side")!=terms.get("side") or type(evidence.get("quantity")) is not int
            or evidence.get("quantity")!=terms.get("quantity")
            or evidence.get("instrument_key")!=mapping.get("instrument_key")):
        raise Denied("kotak_execution_evidence_mismatch")
    try:
        stamp=datetime.fromisoformat(report["observed_at"])
        if Decimal(evidence["limit_price"])!=Decimal(terms["limit_price"]):raise ValueError()
    except (TypeError,ValueError,KeyError,InvalidOperation):
        raise Denied("kotak_execution_evidence_mismatch") from None
    if stamp.utcoffset() is None:raise Denied("kotak_execution_evidence_stale")

    def fresh(now):
        return (isinstance(now,datetime) and now.utcoffset() is not None
            and now.astimezone(IST).date().isoformat()==terms["session_day"]
            and 0<=(now-stamp).total_seconds()<=5)

    def binding():
        now=clock()
        if not fresh(now):raise Denied("kotak_execution_evidence_stale")
        with auth.paper_worker_workspace(owner) as c:
            attempt=read_live_attempt(c,owner,attempt_id)
            if attempt["run_id"]!=run_id or attempt["account_id"]!=account or attempt["terms"]!=terms:
                raise Denied("kotak_execution_claim_scope_changed")
            run=require_active_live_run(c,owner,run_id,entry=attempt["event_index"]==0)
            if _active_execution_provider(c,owner,run)!="kotak":
                raise Denied("kotak_execution_claim_scope_changed")
            if read_live_run_state(c,owner,run_id)["pending_bindings"]!=[str(attempt_id)]:
                raise Denied("pending_reconciliation")
            _authorize_entry_stress(c,owner,attempt,report,now)
            claim=q(c,"""SELECT d.claimed_at FROM gb_private.broker_dispatch_claims d
                LEFT JOIN gb_private.broker_dispatch_outcomes o ON o.owner_id=d.owner_id
                  AND o.attempt_id=d.attempt_id AND o.claim_id=d.claim_id
                WHERE d.owner_id=:u AND d.attempt_id=:a AND d.claim_id=:claim
                  AND o.outcome IS NULL""",u=owner,a=attempt_id,claim=claim_id).scalar()
            if (not isinstance(claim,datetime) or claim.utcoffset() is None or not 0<=(now-claim).total_seconds()<=5):
                raise Denied("kotak_execution_claim_not_current")
            scope=live_account_risk_scope(c,owner,account,run_id,terms["session_day"],ignore_attempt=attempt_id)
            if scope["digest"]!=report.get("account_risk_digest") or scope["policy"].get("emergency_latched") is not False:
                raise Denied("kotak_execution_risk_changed")
            ucc,envelope=_saved_execution_identity(c,owner,account)
            return ucc,envelope,deepcopy(attempt["contract"])

    ucc,envelope,canonical=binding()
    try:
        consumer=decrypt_token(auth.broker_key,owner,account,"kotak",envelope)
        if not isinstance(consumer,str):raise ValueError()
    except (ValueError,TypeError,KeyError):raise Denied("broker_vault_unavailable") from None
    contract=native_contract("kotak",canonical,mapping)

    def verify(client,base,headers,identity):
        return (client is session and base==lease.base and identity==ucc and
            all(isinstance(headers.get(k),str) and isinstance(lease.headers.get(k),str)
                and compare_digest(headers[k],lease.headers[k]) for k in ("Auth","Sid"))
            and binding()==(ucc,envelope,canonical))

    used=False
    def permit(provider,identity,action,requested,option,order_id,now):
        nonlocal used
        if (used or provider!="kotak" or identity!=ucc or action!="submit" or order_id is not None
                or requested!=terms or option!=contract or not fresh(now)
                or not live_runtime_available(auth,provider="kotak") or getattr(auth,"kotak_live_execution_enabled",False) is not True):
            return False
        egress=recheck_bound_account_egress(lease,session,consumer,registered_ip,ucc,clock=clock)
        if binding()!=(ucc,envelope,canonical):
            return False
        # The independent host verifier must attest broker-side allowlisting
        # and operator approval. Two matching egress probes do not attest either.
        certified=certify(owner=owner,account=account,run_id=run_id,attempt_id=attempt_id,
            claim_id=claim_id,action="submit",terms=deepcopy(terms),contract=deepcopy(contract),
            evidence=deepcopy(report),egress=dict(egress),now=clock())
        if (not isinstance(certified,dict) or certified.get("broker_whitelist_verified") is not True
                or certified.get("operator_approved") is not True or certified.get("claim_id")!=claim_id
                or not fresh(clock()) or binding()!=(ucc,envelope,canonical)):
            return False
        used=True
        return True

    adapter=NativeExecution("kotak",session,ucc,kotak_base=lease.base,kotak_headers=dict(lease.headers),
        kotak_account_proof=verify,authorize=permit,clock=clock)
    return adapter.submit(terms,contract)


def _saved_execution_identity(c,owner,account):
    """Return only the immutable owner-scoped Kotak account binding."""
    row=q(c,"""SELECT a.canonical_account_id,v.envelope FROM gb_private.broker_accounts a
        JOIN gb_private.broker_credentials v ON a.owner_id=v.owner_id AND a.account_id=v.account_id
        WHERE a.owner_id=:u AND a.account_id=:a AND a.provider='kotak'""",
        u=owner,a=account).mappings().first()
    if row is None or row["envelope"] is None:raise Denied("connect_saved_broker_first")
    return row["canonical_account_id"],bytes(row["envelope"])


def cancel_claimed_kotak_order(auth,owner,run_id,attempt_id,account,terms,claim_id,*,
                               session,lease,registered_ip,mapping,clock):
    """Use the same direct executor for one durable cancellation claim.

    Acknowledgement never means terminal cancellation. Open or ambiguous
    cancellation remains in the shared reconciliation ledger, never retried.
    """
    from copy import deepcopy
    from datetime import datetime
    from uuid import UUID
    from gb_backend.brokers.common.native_execution import NativeExecution,native_contract
    from gb_backend.brokers.kotak.kotak_egress import ExecutorSession,recheck_bound_account_egress
    from gb_backend.execution.live_dispatch import live_runtime_available
    from gb_backend.execution.live_reconciliation import _active_execution_provider
    from gb_backend.execution.pg_order_lifecycle import read_live_attempt,read_observed_order,require_active_live_run
    from gb_backend.execution.kotak_readiness import IST

    certify=getattr(auth,"certify_kotak_live_attempt",None)
    if (not live_runtime_available(auth,provider="kotak") or getattr(auth,"kotak_live_execution_enabled",False) is not True
            or not callable(certify)):
        raise Denied("kotak_live_mutations_disabled")
    if not all(isinstance(v,UUID) for v in (owner,run_id,attempt_id,account,claim_id)):
        raise ValueError("trusted Kotak cancellation claim required")
    if auth.broker_key is None:raise Denied("broker_vault_unavailable")
    if not isinstance(lease,ExecutorSession) or not isinstance(terms,dict) or not isinstance(mapping,dict):
        raise Denied("kotak_execution_evidence_required")
    bound_terms=deepcopy(terms)
    order_id=bound_terms.pop("order_id",None)
    day=bound_terms.get("session_day")
    if (not isinstance(order_id,str) or not order_id or mapping.get("tick_size_verified") is not True
            or mapping.get("master_day")!=day):
        raise Denied("kotak_cancel_binding_unverified")

    def binding():
        now=clock()
        if (not isinstance(now,datetime) or now.utcoffset() is None or now.astimezone(IST).date().isoformat()!=day):
            raise Denied("kotak_execution_evidence_stale")
        with auth.paper_worker_workspace(owner) as c:
            attempt=read_live_attempt(c,owner,attempt_id)
            if attempt["run_id"]!=run_id or attempt["account_id"]!=account or attempt["terms"]!=bound_terms:
                raise Denied("kotak_execution_claim_scope_changed")
            run=require_active_live_run(c,owner,run_id)
            if _active_execution_provider(c,owner,run)!="kotak":
                raise Denied("kotak_execution_claim_scope_changed")
            claim=run["snapshot"].get("_live_cancel_journal",{}).get(str(attempt_id))
            if (not isinstance(claim,dict) or claim.get("claim_id")!=str(claim_id)
                    or claim.get("outcome") is not None or claim.get("acknowledgement") is not None):
                raise Denied("kotak_cancel_claim_not_current")
            try:stamp=datetime.fromisoformat(claim["claimed_at"])
            except (KeyError,TypeError,ValueError):raise Denied("kotak_cancel_claim_not_current") from None
            if stamp.utcoffset() is None or not 0<=(now-stamp).total_seconds()<=5:
                raise Denied("kotak_cancel_claim_not_current")
            bound=read_observed_order(c,owner,attempt_id)
            observed=bound["observation"]
            if (bound["account_id"]!=account or bound["provider"]!="kotak"
                    or bound["terms"]!=terms or bound["version"]!=claim.get("observed_version")
                    or not isinstance(observed,dict) or observed.get("state") not in ("accepted","partially_filled")
                    or type(observed.get("remaining_quantity")) is not int or observed["remaining_quantity"]<=0):
                raise Denied("kotak_cancel_binding_unverified")
            ucc,envelope=_saved_execution_identity(c,owner,account)
            return ucc,envelope,deepcopy(attempt["contract"]),deepcopy(claim)

    original=binding()
    ucc,envelope,canonical,_=original
    try:consumer=decrypt_token(auth.broker_key,owner,account,"kotak",envelope)
    except (ValueError,TypeError,KeyError):raise Denied("broker_vault_unavailable") from None
    contract=native_contract("kotak",canonical,mapping)

    def verify(client,base,headers,identity):
        return (client is session and base==lease.base and identity==ucc
            and all(headers.get(k)==lease.headers.get(k) for k in ("Auth","Sid"))
            and binding()==original)

    used=False
    def permit(provider,identity,action,requested,option,oid,now):
        nonlocal used
        if (used or provider!="kotak" or identity!=ucc or action!="cancel" or oid!=order_id
                or requested!=bound_terms or option!=contract or not live_runtime_available(auth,provider="kotak")
                or getattr(auth,"kotak_live_execution_enabled",False) is not True or binding()!=original):
            return False
        egress=recheck_bound_account_egress(lease,session,consumer,registered_ip,ucc,clock=clock)
        proof=certify(owner=owner,account=account,run_id=run_id,attempt_id=attempt_id,
            claim_id=claim_id,action="cancel",terms=deepcopy(terms),contract=deepcopy(contract),
            evidence={"cancel_claim":deepcopy(original[3])},egress=dict(egress),now=clock())
        if (not isinstance(proof,dict) or proof.get("broker_whitelist_verified") is not True
                or proof.get("operator_approved") is not True or proof.get("claim_id")!=claim_id
                or binding()!=original):
            return False
        used=True
        return True

    adapter=NativeExecution("kotak",session,ucc,kotak_base=lease.base,kotak_headers=dict(lease.headers),
        kotak_account_proof=verify,authorize=permit,clock=clock)
    return adapter.cancel(bound_terms,contract,order_id)


def recover_kotak_saved_strategy_attempt(auth,owner,run_id,attempt_id,*,clock):
    """Rebuild the current broker mapping before observing an already claimed order."""
    from datetime import datetime
    from uuid import UUID
    import requests
    from gb_backend.brokers.kotak.kotak_instruments import read_strategy_contract_mapping
    from gb_backend.execution.kotak_readiness import IST
    from gb_backend.execution.kotak_recovery import recover_saved_kotak_attempt
    from gb_backend.execution.live_dispatch import dispatch_state
    from gb_backend.execution.live_reconciliation import _active_execution_provider
    from gb_backend.execution.pg_order_lifecycle import _live_run,read_live_attempt,read_live_run_state

    if not all(isinstance(v,UUID) for v in (owner,run_id,attempt_id)):
        raise ValueError("trusted Kotak recovery scope required")
    if auth.broker_key is None:raise Denied("broker_vault_unavailable")

    def scope():
        now=clock()
        if not isinstance(now,datetime) or now.utcoffset() is None:
            raise ValueError("aware Kotak recovery clock required")
        current_day=now.astimezone(IST).date()
        with auth.paper_worker_workspace(owner) as c:
            attempt=read_live_attempt(c,owner,attempt_id)
            run=_live_run(c,owner,run_id)
            if (attempt["run_id"]!=run_id or attempt["account_id"]!=run["execution_account_id"]
                    or _active_execution_provider(c,owner,run)!="kotak"
                    or attempt["terms"]["session_day"]!=current_day.isoformat()
                    or str(attempt_id) not in read_live_run_state(c,owner,run_id)["pending_bindings"]
                    or dispatch_state(c,owner,attempt_id)["state"] not in ("unknown","acknowledged")):
                raise Denied("kotak_recovery_scope_changed")
            ucc,envelope=_saved_execution_identity(c,owner,attempt["account_id"])
            return attempt["account_id"],ucc,envelope,dict(attempt["contract"]),current_day

    if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
    try:
        original=scope();account,_,envelope,canonical,day=original
        lease=auth.kotak_sessions.borrow_verified_worker(owner,account,envelope)
        try:consumer=decrypt_token(auth.broker_key,owner,account,"kotak",envelope)
        except (ValueError,TypeError,KeyError):raise Denied("broker_vault_unavailable") from None
        with requests.Session() as session:
            session.trust_env=False
            mapping=read_strategy_contract_mapping(session,lease.base,consumer,canonical,today=day)
        if scope()!=original or not auth.kotak_sessions.verified_worker_valid(owner,account,envelope,lease):
            raise Denied("stale_or_missing")
    except NeoError as exc:
        raise Denied("kotak_"+str(exc)) from None
    finally:
        shared.KOTAK_FETCH_LOCK.release()
    return recover_saved_kotak_attempt(auth,owner,run_id,attempt_id,mapping,clock=clock)
