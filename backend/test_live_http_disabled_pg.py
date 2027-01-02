"""Actual immutable saved revision HTTP tests with Live unconditionally disabled.

Invoked only by the disposable PG workspace suite, using its existing real
owner identity, saved strategy and pinned synthetic Groww/Kotak route.
No Live enablement, account credentials, real broker call or order is used.
"""
import os
from uuid import UUID
from unittest.mock import patch
from sqlalchemy import text
from desk_identity_api import COOKIE


def exercise_disabled_live_http(auth, client, body, other_uid, origin):
    """Fail closed through authenticated HTTPS; preserve actual ledger bytes."""
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable CI cluster required")
    if getattr(auth,"live_execution_enabled",False) is not False:
        raise RuntimeError("Live must stay disabled")
    from gb_backend.execution.live_dispatch import live_runtime_available
    owner=client.get("/api/auth/me").json()["uid"]
    assert owner!=other_uid
    headers={"X-GB-Principal":owner,"Origin":origin}
    preflight="/api/workspace/trading/live-preflight"
    start="/api/workspace/trading/live-start"

    # Confirm the exact strategy selected through the existing owner Library
    # flow, and exact saved primary data account + Kotak execution account.
    with auth.workspace(client.cookies[COOKIE]) as (c,principal):
        assert principal==UUID(owner)
        revision=c.execute(text("""SELECT revision_hash FROM gb_private.strategy_library
            WHERE owner_id=:u AND strategy_id=:s AND archived_at IS NULL"""),
            dict(u=principal,s=UUID(body["strategy_id"]))).scalar_one()
        assert revision==body["snapshot_hash"] and body["source_id"]==body["strategy_id"]
        route=c.execute(text("""SELECT r.revision,r.data_account_id,e.provider
            FROM gb_private.routing_preferences r JOIN gb_private.broker_accounts e
              ON e.owner_id=r.owner_id AND e.account_id=r.execution_account_id
            WHERE r.owner_id=:u AND r.data_mode='own'"""),dict(u=principal)).one()
        assert tuple(route)==(body["route"]["routing_revision"],UUID(body["route"]["id"]),"kotak")

    def journal():
        with auth.workspace(client.cookies[COOKIE]) as (c,principal):
            # These are the exact immutable production ledger rows owned by
            # this synthetic principal; compare their exact aggregated rows.
            tables=("strategy_runs","broker_run_attempts","broker_dispatch_claims",
                    "broker_dispatch_outcomes","broker_order_observations","order_execution_events")
            values={}
            for table in tables:
                # Identifiers are the fixed allowlist above, never client input.
                values[table]=c.execute(text(f"""SELECT count(*),
                    coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text),'[]'::jsonb)
                    FROM gb_private.{table} t WHERE owner_id=:u"""),dict(u=principal)).one()
            return values

    before=journal()
    forbidden=AssertionError("Live warmup, supervisor and transport forbidden in disabled HTTP fixture")
    # A callable warmup means the disabled gate is tested independently of
    # missing warmup. Each sentinel raises if reached; we also assert that
    # none was called (including errors compressed into HTTP 503).
    with patch.object(auth,"paper_warmup",create=True,side_effect=forbidden) as warmup, \
         patch("gb_backend.execution.live_reconciliation.register_saved_live_supervisor",
               side_effect=forbidden) as supervisor, \
         patch("gb_backend.execution.live_dispatch.active_execution_adapter",
               side_effect=forbidden) as adapter, \
         patch("requests.sessions.Session.request",side_effect=forbidden) as network:
        assert not live_runtime_available(auth)
        assert not live_runtime_available(auth,provider="kotak")
        # The read-only route already binds the displayed browser principal.
        r=client.post(preflight,json=body,headers={"X-GB-Principal":other_uid})
        assert r.status_code==409 and r.json()["error"]=="profile_session_changed",r.text
        r=client.post(preflight,json=body,headers=headers)
        assert r.status_code==200,r.text
        receipt=r.json()
        assert receipt["state"]=="blocked" and "live_mutations_disabled" in receipt["blockers"],receipt
        assert receipt["strategy_id"]==body["strategy_id"] and receipt["snapshot_hash"]==body["snapshot_hash"]
        assert receipt["execution_eligible"] is False and receipt["broker_sampled"] is False
        assert receipt["live_orders_enabled"] is False
        # The POST route exists on the backend but may never start while off.
        def denied(value,code,extra_headers=None,status=400):
            r=client.post(start,json=value,headers={**headers,**(extra_headers or {})})
            assert r.status_code==status and r.json()["error"]==code,r.text
        denied(body,"invalid_request")
        denied(dict(body,confirm_live=False),"explicit_live_confirmation_required")
        denied(dict(body,confirm_live="yes"),"explicit_live_confirmation_required")
        confirmed=dict(body,confirm_live=True)
        denied(confirmed,"live_mutations_disabled")
        denied(dict(confirmed,owner_id=other_uid),"invalid_request")
        denied(confirmed,"same_origin_required",{"Origin":"https://foreign.invalid"},403)
        # Replay also remains disabled, with no new attempt or supervisor.
        denied(confirmed,"live_mutations_disabled")
        for sentinel in (warmup,supervisor,adapter,network):sentinel.assert_not_called()

    assert journal()==before
    print("LIVE HTTP DISABLED PG PASS: exact saved revision and Groww/Kotak route, "
          "read-only principal/origin checks, explicit confirmation and disabled start, "
          "no broker/warmup/supervisor or ledger mutations",flush=True)
