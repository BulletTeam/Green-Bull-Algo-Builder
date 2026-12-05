"""Local runtime configuration; credentials remain in the existing encrypted vault.

Legacy downloader constants are retained for compatibility, not verified exchange
calendar evidence. Runtime settings cannot grant execution or deployment authority.
"""
import os
import re
from dataclasses import dataclass
from pathlib import Path


def _integer(env, name, default, lower, upper):
    raw = env.get(name, str(default))
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,16}", raw):
        raise ValueError("Invalid " + name)
    value = int(raw)
    if not lower <= value <= upper:
        raise ValueError("Out of range " + name)
    return value


def _path(env, name, default):
    raw = env.get(name, str(default))
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise ValueError("Invalid " + name)
    return Path(raw).expanduser().absolute()


@dataclass(frozen=True)
class RuntimeSettings:
    data_dir: Path
    runtime_dir: Path
    pg_port: int
    market_port: int
    builder_port: int
    desk_port: int
    pool_size: int
    read_budget_ms: int
    disk_reserve_bytes: int
    ingest_batch_rows: int
    prepared_cache_bytes: int

    @property
    def market_url(self):
        return f"http://127.0.0.1:{self.market_port}"

    @property
    def builder_url(self):
        return f"http://127.0.0.1:{self.builder_port}"

    @property
    def desk_url(self):
        return f"https://127.0.0.1:{self.desk_port}"

    @property
    def live_orders_enabled(self):
        # This configuration never enables orders; certification and authorization
        # remain exclusively in the existing execution safety service.
        return False

    def database_target(self, service):
        from pg_runtime import SERVICES
        if service not in SERVICES:
            raise ValueError("Unknown PostgreSQL service")
        database, login, group = SERVICES[service]
        return dict(database=database, login=login, group=group,
                    host="127.0.0.1", port=self.pg_port, pool_size=self.pool_size)


def load_settings(env=None):
    """Parse only explicit non-secret settings; do not create files or connect."""
    env = os.environ if env is None else env
    settings = RuntimeSettings(
        data_dir=_path(env, "GB_HOME", Path.home() / "greenbull-data"),
        runtime_dir=_path(env, "GB_RUNTIME_DIR", Path.home() / "greenbull-private" / "runtime"),
        pg_port=_integer(env, "GB_PG_PORT", 5433, 1, 65535),
        market_port=_integer(env, "GB_MARKET_PORT", 8000, 1, 65535),
        builder_port=_integer(env, "GB_BUILDER_PORT", 8001, 1, 65535),
        desk_port=_integer(env, "GB_DESK_PORT", 8443, 1, 65535),
        pool_size=_integer(env, "GB_DB_POOL_SIZE", 2, 1, 4),
        read_budget_ms=_integer(env, "GB_DB_READ_BUDGET_MS", 15000, 100, 15000),
        disk_reserve_bytes=_integer(env, "GB_DISK_RESERVE_BYTES", 5000000000, 100000000, 1000000000000),
        ingest_batch_rows=_integer(env, "GB_INGEST_BATCH_ROWS", 5000, 1, 10000),
        prepared_cache_bytes=_integer(env, "GB_PREPARED_CACHE_BYTES", 16777216, 1048576, 67108864),
    )
    ports = (settings.pg_port, settings.market_port, settings.builder_port, settings.desk_port)
    if len(set(ports)) != len(ports):
        raise ValueError("Local service port collision")
    if settings.data_dir == settings.runtime_dir:
        raise ValueError("Separate data and credential directories required")
    return settings


SETTINGS = load_settings()
HOME = SETTINGS.data_dir
# Existing legacy downloaders rely on this directory being available.
HOME.mkdir(parents=True, exist_ok=True)
TOKEN_FILE = HOME / "upstox_token.txt"
DB_FILE = HOME / "gb.db"
OPT_DB_FILE = HOME / "gb_opt.db"

V2 = "https://api.upstox.com/v2/expired-instruments"
V3 = "https://api.upstox.com/v3/historical-candle"

INSTR = {
    "BN": {"name": "BankNifty", "key": "NSE_INDEX|Nifty Bank"},
    "N50": {"name": "Nifty 50", "key": "NSE_INDEX|Nifty 50"},
    "FIN": {"name": "FinNifty", "key": "NSE_INDEX|Nifty Fin Service"},
    "SEN": {"name": "Sensex", "key": "BSE_INDEX|SENSEX"},
}

# Historical downloader compatibility defaults only. Do not infer that a session
# occurred or use these as verified live exchange-calendar eligibility.
START_DAY = "2022-01-03"
CHUNK_DAYS = 28
SESSION_START = 9 * 60 + 15
SESSION_END = 15 * 60 + 39
CLOSE_AFTER = "15:50"
OPT_START = "2024-10-01"
OPT_BAND = 5
WEEKLY_WINDOW = 14
MONTHLY_WINDOW = 35
OPT_SESSION_END = 15 * 60 + 39
