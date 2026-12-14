"""Trusted saved Kotak order recovery using the existing ledger; never resend."""
from uuid import UUID

from desk_auth import Denied
from kotak_readonly import NeoError
from gb_backend.brokers.common.native_execution import NativeExecution,native_contract


def recover_saved_kotak_attempt(auth,owner,run_id,attempt_id,mapping,*,clock):
    """Read back one already-claimed order, bound to its original owner and account.

    Mapping is backend-verified, never a browser token or trading symbol.
    No reauthentication, order submission, market-order fallback or gate change.
    """
    if not all(isinstance(value,UUID) for value in (owner,run_id,attempt_id)):
        raise ValueError("trusted Kotak attempt required")
    if auth.broker_key is None:raise Denied("broker_vault_unavailable")
    import requests
    from gb_backend.workspace import shared
    from .live_dispatch import dispatch_state
    from .pg_order_lifecycle import (q,read_live_attempt,read_live_run_state,read_observed_order,
                                     bind_observed_order,record_observed_order)

    def scope(c):
        attempt=read_live_attempt(c,owner,attempt_id)
        if attempt["run_id"]!=run_id:raise Denied("not_found")
        if str(attempt_id) not in read_live_run_state(c,owner,run_id)["pending_bindings"]:
            raise Denied("attempt_not_pending")
        dispatch=dispatch_state(c,owner,attempt_id)
        if dispatch["state"] not in ("acknowledged","unknown"):
            raise Denied("kotak_attempt_not_dispatched")
        account=attempt["account_id"]
        row=q(c,"""SELECT a.canonical_account_id,v.envelope
            FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
            ON a.owner_id=v.owner_id AND a.account_id=v.account_id
            WHERE a.owner_id=:u AND a.account_id=:a AND a.provider='kotak'""",
            u=owner,a=account).mappings().first()
        if row is None or row["envelope"] is None:raise Denied("connect_saved_broker_first")
        try:bound=read_observed_order(c,owner,attempt_id)
        except Denied as exc:
            if exc.code!="not_found":raise
            bound=None
        known=None
        if bound is not None:
            if (bound["account_id"]!=account or bound["provider"]!="kotak"
                    or {k:v for k,v in bound["terms"].items() if k!="order_id"}!=attempt["terms"]):
                raise Denied("kotak_bound_order_scope_changed")
            known=bound["terms"]["order_id"]
        ack=dispatch["acknowledgement"]
        if ack is not None:
            if ack["reference"]!=attempt["terms"]["reference"] or (known is not None and known!=ack["order_id"]):
                raise Denied("kotak_bound_order_scope_changed")
            known=ack["order_id"]
        return attempt,row["canonical_account_id"],bytes(row["envelope"]),known

    if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
    try:
        with auth.paper_worker_workspace(owner) as c:
            original=scope(c)
        attempt,ucc,envelope,known=original
        account=attempt["account_id"]
        terms=attempt["terms"]
        if (not isinstance(mapping,dict) or mapping.get("master_day")!=terms["session_day"]
                or mapping.get("tick_size_verified") is not True):
            raise Denied("kotak_execution_contract_unverified")
        contract=native_contract("kotak",attempt["contract"],mapping)
        lease=auth.kotak_sessions.borrow_verified_worker(owner,account,envelope)

        with requests.Session() as session:
            session.trust_env=False

            def valid(client,base,headers,identity):
                if (client is not session or base!=lease.base or identity!=ucc
                        or any(headers.get(k)!=lease.headers.get(k) for k in ("Auth","Sid"))):
                    return False
                with auth.paper_worker_workspace(owner) as c:
                    return scope(c)==original and auth.kotak_sessions.verified_worker_valid(
                        owner,account,envelope,lease)

            adapter=NativeExecution("kotak",session,ucc,kotak_base=lease.base,kotak_headers=dict(lease.headers),
                kotak_account_proof=valid,clock=clock)
            evidence=adapter.recover(terms,contract,known)
        attached=evidence["order_binding"]
        if ({k:v for k,v in attached.items() if k!="order_id"}!=terms
                or (known is not None and attached["order_id"]!=known)):
            raise Denied("kotak_recovered_order_identity_changed")
        with auth.paper_worker_workspace(owner) as c:
            if scope(c)!=original or not auth.kotak_sessions.verified_worker_valid(owner,account,envelope,lease):
                raise Denied("stale_or_missing")
            bind_observed_order(c,owner,account,attempt_id,attached,expected_provider="kotak")
            saved=record_observed_order(c,owner,attempt_id,account,{**evidence,"account_id":str(account)})
        return dict(attempt_id=str(attempt_id),version=saved["version"],observation=saved["observation"],
                    execution_eligible=False,live_orders_enabled=False)
    except NeoError as exc:
        raise Denied("kotak_"+str(exc)) from None
    finally:
        shared.KOTAK_FETCH_LOCK.release()
