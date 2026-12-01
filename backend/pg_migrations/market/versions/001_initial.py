"""Schema 001; DDL verified by rollback-only PostgreSQL acceptance test."""
from alembic import op

revision = "market_001"
down_revision = None
branch_labels = None
depends_on = None

DDL = """
CREATE ROLE gb_market_ingest NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE gb_market_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE SCHEMA gb_market;
REVOKE ALL ON SCHEMA gb_market FROM PUBLIC;
CREATE TABLE gb_market.instruments (
    instrument_id uuid PRIMARY KEY,
    exchange text NOT NULL CHECK (exchange IN ('NSE','BSE')),
    canonical_key text NOT NULL CHECK (length(canonical_key)>0),
    symbol text NOT NULL CHECK (length(symbol)>0),
    isin text CHECK (isin ~ '^[A-Z0-9]{12}$'),
    UNIQUE(exchange, canonical_key)
);
CREATE TABLE gb_market.daily_observations (
    instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
    trade_day date NOT NULL,
    provider text NOT NULL CHECK (length(provider)>0),
    observed_at timestamptz NOT NULL,
    open numeric(20,8) NOT NULL,
    high numeric(20,8) NOT NULL,
    low numeric(20,8) NOT NULL,
    close numeric(20,8) NOT NULL,
    volume bigint CHECK (volume>=0),
    PRIMARY KEY(instrument_id, trade_day, provider, observed_at),
    CHECK (low>0 AND high<'Infinity'::numeric AND low<=least(open,close) AND high>=greatest(open,close))
);
CREATE INDEX daily_day ON gb_market.daily_observations(trade_day);
REVOKE ALL ON ALL TABLES IN SCHEMA gb_market FROM PUBLIC;
GRANT USAGE ON SCHEMA gb_market TO gb_market_ingest, gb_market_reader;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA gb_market TO gb_market_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA gb_market TO gb_market_reader;
"""


def upgrade():
    for statement in DDL.split(";"):
        if statement.strip():
            op.execute(statement.strip())


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
