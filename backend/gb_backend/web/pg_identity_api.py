"""Separate HTTPS identity + private notes app. No legacy route mounting."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from desk_identity_api import create_app
from pg_identity import from_vault
from pg_provision import DEFAULT_DIR

def _prepare_kotak_runtime(auth,runtime_dir,environment):
    """Install the local executor only when the operator opts in explicitly.

    Verify-only runs never enable trading. The real release still needs the
    position-aware risk capability; a startup flag cannot substitute for it.
    """
    auth.kotak_live_execution_enabled=False
    auth.kotak_execution_certified=False
    mode=environment.get("GB_KOTAK_EXECUTOR_MODE","off")
    if mode=="off":return None
    if mode not in ("verify_only","authorized"):
        raise RuntimeError("invalid Kotak executor mode")
    if environment.get("GB_KOTAK_MUTATION_CERTIFICATION")!="operator_verified":
        raise RuntimeError("Kotak executor requires independent operator broker confirmation")
    build_revision=environment.get("GB_EXECUTOR_BUILD_REVISION")
    if mode=="authorized" and auth.live_execution_enabled is not True:
        raise RuntimeError("Kotak Live requires an explicit Live setting")
    from gb_backend.execution.kotak_runtime import KotakExecutorRuntime
    runtime=KotakExecutorRuntime(auth,runtime_dir)
    try:
        if mode=="authorized":
            runtime.configure_recovery_authority(build_revision)
            runtime.require_position_release_proof(build_revision)
        runtime.prime()
        if mode=="authorized":
            runtime.require_position_release_proof(build_revision,primed=True)
    except BaseException:
        from contextlib import suppress
        with suppress(Exception):runtime.close()
        raise
    auth.certified_kotak_executor_context=runtime.context
    auth.read_approved_kotak_strategy_terms=runtime.approved_terms
    auth.read_certified_kotak_exit_catalog=runtime.canonical_exit_catalog
    auth.certify_kotak_live_attempt=runtime.certify
    if mode=="authorized":
        auth.pin_kotak_recovery_grant=runtime.pin_entry_grant
        auth.check_kotak_recovery_grant=runtime.check_bound_grant
        auth.certified_kotak_recovery_context=runtime.recovery_context
        auth.read_kotak_recovery_terms=runtime.recovery_terms
        auth.read_certified_kotak_recovery_exit_catalog=runtime.recovery_exit_catalog
        auth.permit_kotak_recovery_claim=runtime.permit_recovery_claim
        auth.permit_kotak_recovery_cancel=runtime.permit_recovery_cancel
        auth.finish_kotak_verified_flat=runtime.finish_verified_flat
        auth.kotak_execution_certified=True
        auth.kotak_live_execution_enabled=True
    return runtime


def app_factory():
    origin=os.environ["GB_AUTH_ORIGIN"]
    quant_mode=os.environ.get("GB_QUANT_LAB_MODE","off")
    if quant_mode not in ("off","browser_test"):
        raise ValueError("Invalid Quant Lab mode")
    if quant_mode=="browser_test" and os.environ.get("GB_LIVE_EXECUTION")=="authorized":
        raise ValueError("The browser test cannot run with Live execution enabled")
    port=int(os.environ.get("GB_PG_PORT","5433"))
    long_mode=os.environ.get("GB_LONG_BACKTEST_HTTP","off")
    if long_mode not in ("off","supervisor"):
        raise ValueError("Invalid long Backtest HTTP mode")
    long_api=None
    if long_mode=="supervisor":
        from .desk.long_backtest import SupervisorLongBacktestHttp
        long_api=SupervisorLongBacktestHttp(os.environ.get("GB_LONG_BACKTEST_SOCKET",""),port)
    auth=from_vault(Path(os.environ.get("GB_RUNTIME_DIR",DEFAULT_DIR)),port)
    auth.guardian_runtime_dir=Path(os.environ.get("GB_RUNTIME_DIR",DEFAULT_DIR))
    if quant_mode=="browser_test" and os.environ.get("GB_UPSTOX_CALLBACK_QUERY_LOGGING")=="disabled_verified":
        from gb_backend.brokers.upstox.hosted_oauth import HostedOAuth, OAuthDenied, load_config
        from credential_vault import LocalVault
        try:
            auth.upstox_hosted_oauth=HostedOAuth(load_config(LocalVault(auth.guardian_runtime_dir)),origin)
        except (OAuthDenied, ValueError, OSError):
            auth.upstox_hosted_oauth=None
    # Operator assertion only after independent provider/exchange entitlement verification.
    auth.diagnostic_feed_sharing_authorized=os.environ.get("GB_RUN_DIAGNOSTIC_FEED_SHARE")=="authorized"
    auth.live_execution_preflight=os.environ.get("GB_LIVE_EXECUTION_PREFLIGHT")=="readonly"
    auth.live_account_risk_check=os.environ.get("GB_LIVE_ACCOUNT_RISK")=="readonly"
    if auth.live_account_risk_check:auth.live_execution_preflight=True
    auth.live_execution_enabled=os.environ.get("GB_LIVE_EXECUTION")=="authorized"
    auth.live_depth_check=os.environ.get("GB_LIVE_DEPTH")=="readonly" or auth.live_execution_enabled
    if auth.live_depth_check:auth.live_execution_preflight=True
    # An operator must independently certify the real provider/account and
    # exchange permission; no default mutation activation or fake certification.
    import groww_readonly
    groww_readonly.LIVE_MUTATIONS_CERTIFIED=(auth.live_execution_enabled and
        os.environ.get("GB_GROWW_MUTATION_CERTIFICATION")=="operator_verified")
    # Explicit enablement; runtime reads only PostgreSQL, never local archives.
    if os.environ.get("GB_PAPER_WARMUP")=="postgresql":
        from pg_paper_start import PostgresWarmup
        auth.paper_warmup=PostgresWarmup(auth.market_reader)
    @asynccontextmanager
    async def lifespan(app):
        worker=None;stress=None;research=None;scan_alerts=None;kotak_runtime=None
        try:
            # Fail before accepting traffic or starting workers if any required
            # canonical DB login or migration head is unavailable. No SQLite fallback.
            import asyncio
            await asyncio.to_thread(auth.check_database_ready)
            # Optional pure public numerical restart cache. Canonical PostgreSQL
            # authorization and source reads remain mandatory before each use.
            disk_mode=os.environ.get("GB_PREPARED_PUBLIC_DISK","off")
            if disk_mode not in ("off","enabled"):raise ValueError("invalid public prepared cache mode")
            from gb_backend.ai.prepared_math import PUBLIC_MATH
            store=None
            if disk_mode=="enabled":
                from gb_backend.ai.prepared_public_store import PublicPreparedStore
                try:
                    store=PublicPreparedStore(auth.guardian_runtime_dir/"public-prepared-v1")
                except (OSError,ValueError):
                    pass  # optional cache must never take the canonical service down
            PUBLIC_MATH.set_public_store(store)
            kotak_runtime=await asyncio.to_thread(_prepare_kotak_runtime,auth,auth.guardian_runtime_dir,os.environ)
            review_mode=os.environ.get("GB_LIVE_STRATEGY_REVIEW")
            from gb_backend.execution.live_dispatch import live_runtime_available
            active=live_runtime_available(auth)
            if auth.live_execution_enabled and not active:
                raise RuntimeError("Live execution requested without certified provider and account risk authority")
            full=review_mode=="full_readonly" or active
            live=os.environ.get("GB_LIVE_RECONCILIATION")=="readonly" or full
            paper=os.environ.get("GB_PAPER_RECOVERY")=="auto"
            review=review_mode in ("readonly","full_readonly") or active
            if (paper or full) and not callable(getattr(auth,"paper_warmup",None)):
                raise RuntimeError("Automatic recovery and full strategy review require PostgreSQL warmup")
            if live or paper or review:
                from gb_backend.execution.live_reconciliation import LiveReconciliation
                worker=LiveReconciliation(auth,reconcile_live=live,recover_paper=paper,review_live=review,full_review=full,active_execution=active)
                worker.start()
                auth.reconciliation_monitor=worker
            if os.environ.get("GB_STRESS_OBSERVER")=="alert_only":
                from gb_backend.reliability.stress import StressObserver,DEFAULT_WARNING,DEFAULT_CRITICAL
                stress=StressObserver(auth,warning=os.environ.get("GB_STRESS_WARNING_PCT",DEFAULT_WARNING),
                                      critical=os.environ.get("GB_STRESS_CRITICAL_PCT",DEFAULT_CRITICAL),retained_index_alerts=True)
                auth.stress_thresholds=(stress.warning,stress.critical)
                stress.start()
                auth.stress_observer=stress
            # Public stored-market research is server-owned, independent of
            # the browser and logout. An operator can explicitly pause it.
            mode=os.environ.get("GB_RESEARCH_MONITOR","stored")
            if mode not in ("stored","off"):raise ValueError("invalid research monitor mode")
            if mode=="stored":
                research=auth.make_research_monitor(
                    interval=int(os.environ.get("GB_RESEARCH_INTERVAL","5")),
                    batch=int(os.environ.get("GB_RESEARCH_BATCH","4")))
                auth.research_monitor=research
                research.start()
            # Rules are individually disabled/absent by default. This worker
            # only reads stored market evidence and owner-scoped opt-in rules.
            alert_mode=os.environ.get("GB_SAVED_SCAN_ALERTS","stored")
            if alert_mode not in ("stored","off"):raise ValueError("invalid saved scan alert mode")
            if alert_mode=="stored":
                from gb_backend.database.saved_scan_alerts import SavedScanAlertWorker
                scan_alerts=SavedScanAlertWorker(auth)
                scan_alerts.start()
            yield
        finally:
            # Drain a bounded provider read before disposing its pools.
            try:
                import asyncio
                try:
                    try:
                        if scan_alerts is not None:await asyncio.to_thread(scan_alerts.close)
                    finally:
                        if research is not None:await asyncio.to_thread(research.close)
                finally:
                    try:
                        if stress is not None:await asyncio.to_thread(stress.close)
                    finally:
                        if worker is not None:await asyncio.to_thread(worker.close)
            finally:
                import asyncio
                from pg_paper_checkpoints import shutdown_bound_paper_workers
                try:
                    try:await asyncio.to_thread(shutdown_bound_paper_workers,auth)
                    finally:
                        auth.kotak_live_execution_enabled=False
                        auth.kotak_execution_certified=False
                        if kotak_runtime is not None:await asyncio.to_thread(kotak_runtime.close)
                finally:auth.dispose()
    return create_app(None,origin,auth=auth,lifespan=lifespan,
                      quant_test_build=quant_mode=="browser_test",
                      long_backtest_supervisor_api=long_api)
