"""Retain Yahoo optional source fields and the full archived IST minute clock."""
from alembic import op

revision="market_007"
down_revision="market_006"
branch_labels=None
depends_on=None


def upgrade():
    # A sidecar supplements exact original OHLCV revisions without mutating
    # existing append-only rows or inventing adjustments for older imports.
    op.execute("""CREATE TABLE gb_market.daily_source_fields(
        instrument_id uuid NOT NULL,
        trade_day date NOT NULL,
        provider text NOT NULL CHECK(provider='yahoo'),
        observed_at timestamptz NOT NULL,
        adjusted_close numeric(20,8) CHECK(adjusted_close>0 AND adjusted_close<'Infinity'::numeric),
        dividends numeric(20,8) CHECK(dividends>=0 AND dividends<'Infinity'::numeric),
        stock_splits numeric(20,8) CHECK(stock_splits>=0 AND stock_splits<'Infinity'::numeric),
        PRIMARY KEY(instrument_id,trade_day,provider,observed_at),
        FOREIGN KEY(instrument_id,trade_day,provider,observed_at)
            REFERENCES gb_market.daily_observations,
        CHECK(adjusted_close IS NOT NULL OR dividends IS NOT NULL OR stock_splits IS NOT NULL)
    )""")
    op.execute("REVOKE ALL ON gb_market.daily_source_fields FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_market.daily_source_fields TO gb_market_ingest")
    op.execute("GRANT SELECT ON gb_market.daily_source_fields TO gb_market_reader")
    # Preserve actual archive timestamps, including late/exceptional sessions.
    # Calendar/strategy consumers independently enforce their session scope.
    op.execute("ALTER TABLE gb_market.index_minute_bars DROP CONSTRAINT index_minute_bars_minute_check")
    op.execute("ALTER TABLE gb_market.index_minute_bars ADD CONSTRAINT index_minute_bars_minute_check CHECK(minute>=0)")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
