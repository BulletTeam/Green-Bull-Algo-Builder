"""Separate HTTPS identity + private notes app. No legacy route mounting."""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from desk_identity_api import create_app
from pg_identity import from_vault
from pg_provision import DEFAULT_DIR

def app_factory():
    origin=os.environ["GB_AUTH_ORIGIN"]
    auth=from_vault(Path(os.environ.get("GB_RUNTIME_DIR",DEFAULT_DIR)),int(os.environ.get("GB_PG_PORT","5433")))
    # Operator assertion only after independent provider/exchange entitlement verification.
    auth.diagnostic_feed_sharing_authorized=os.environ.get("GB_RUN_DIAGNOSTIC_FEED_SHARE")=="authorized"
    # Explicit enablement; runtime reads only PostgreSQL, never local archives.
    if os.environ.get("GB_PAPER_WARMUP")=="postgresql":
        from pg_paper_start import PostgresWarmup
        auth.paper_warmup=PostgresWarmup(auth.market_reader)
    @asynccontextmanager
    async def lifespan(app):
        worker=None
        try:
            live=os.environ.get("GB_LIVE_RECONCILIATION")=="readonly"
            paper=os.environ.get("GB_PAPER_RECOVERY")=="auto"
            review=os.environ.get("GB_LIVE_STRATEGY_REVIEW")=="readonly"
            if paper and not callable(getattr(auth,"paper_warmup",None)):
                raise RuntimeError("Automatic Paper recovery requires PostgreSQL warmup")
            if live or paper or review:
                from gb_backend.execution.live_reconciliation import LiveReconciliation
                worker=LiveReconciliation(auth,reconcile_live=live,recover_paper=paper,review_live=review)
                worker.start()
            yield
        finally:
            # Drain a bounded provider read before disposing its pools.
            try:
                if worker is not None:
                    import asyncio
                    await asyncio.to_thread(worker.close)
            finally:
                import asyncio
                from pg_paper_checkpoints import shutdown_bound_paper_workers
                try:await asyncio.to_thread(shutdown_bound_paper_workers,auth)
                finally:auth.dispose()
    return create_app(None,origin,auth=auth,lifespan=lifespan)
