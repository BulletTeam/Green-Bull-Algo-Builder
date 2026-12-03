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
    # Explicit enablement; runtime reads only PostgreSQL, never local archives.
    if os.environ.get("GB_PAPER_WARMUP")=="postgresql":
        from pg_paper_start import PostgresWarmup
        auth.paper_warmup=PostgresWarmup(auth.market_reader)
    @asynccontextmanager
    async def lifespan(app):
        try:yield
        finally:auth.dispose()
    return create_app(None,origin,auth=auth,lifespan=lifespan)
