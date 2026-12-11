"""Separate HTTPS identity + private notes app. No legacy route mounting."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from desk_identity_api import create_app
from pg_identity import from_vault
from pg_provision import DEFAULT_DIR

def app_factory():
    origin=os.environ["GB_AUTH_ORIGIN"]
    quant_mode=os.environ.get("GB_QUANT_LAB_MODE","off")
    if quant_mode not in ("off","browser_test"):
        raise ValueError("Invalid Quant Lab mode")
    if quant_mode=="browser_test" and os.environ.get("GB_LIVE_EXECUTION")=="authorized":
        raise ValueError("The browser test cannot run with Live execution enabled")
    auth=from_vault(Path(os.environ.get("GB_RUNTIME_DIR",DEFAULT_DIR)),int(os.environ.get("GB_PG_PORT","5433")))
    auth.guardian_runtime_dir=Path(os.environ.get("GB_RUNTIME_DIR",DEFAULT_DIR))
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
        worker=None;stress=None;research=None
        try:
            # Fail before accepting traffic or starting workers if any required
            # canonical DB login or migration head is unavailable. No SQLite fallback.
            import asyncio
            await asyncio.to_thread(auth.check_database_ready)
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
            if os.environ.get("GB_STRESS_OBSERVER")=="alert_only":
                from gb_backend.reliability.stress import StressObserver,DEFAULT_WARNING,DEFAULT_CRITICAL
                stress=StressObserver(auth,warning=os.environ.get("GB_STRESS_WARNING_PCT",DEFAULT_WARNING),
                                      critical=os.environ.get("GB_STRESS_CRITICAL_PCT",DEFAULT_CRITICAL))
                auth.stress_thresholds=(stress.warning,stress.critical)
                stress.start()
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
            yield
        finally:
            # Drain a bounded provider read before disposing its pools.
            try:
                import asyncio
                try:
                    if research is not None:await asyncio.to_thread(research.close)
                finally:
                    try:
                        if stress is not None:await asyncio.to_thread(stress.close)
                    finally:
                        if worker is not None:await asyncio.to_thread(worker.close)
            finally:
                import asyncio
                from pg_paper_checkpoints import shutdown_bound_paper_workers
                try:await asyncio.to_thread(shutdown_bound_paper_workers,auth)
                finally:auth.dispose()
    return create_app(None,origin,auth=auth,lifespan=lifespan,
                      quant_test_build=quant_mode=="browser_test")
