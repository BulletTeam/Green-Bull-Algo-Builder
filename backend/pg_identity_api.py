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
    # Transitional historical input only; never use a browser supplied path.
    if os.environ.get("GB_PAPER_WARMUP_DIR"):
        from pg_paper_start import HistoricalWarmup
        auth.paper_warmup=HistoricalWarmup(os.environ["GB_PAPER_WARMUP_DIR"])
    @asynccontextmanager
    async def lifespan(app):
        try:yield
        finally:auth.dispose()
    return create_app(None,origin,auth=auth,lifespan=lifespan)
