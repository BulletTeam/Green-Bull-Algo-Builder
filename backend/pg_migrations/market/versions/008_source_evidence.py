"""Retain explicitly observed daily OHLC basis; older archives remain unknown."""
from alembic import op

revision = "market_008"
down_revision = "market_007"
branch_labels = None
depends_on = None


def upgrade():
    # Optional evidence, keyed by the exact immutable observation.  This allows
    # supplementing an existing observation without granting UPDATE on prices.
    op.execute("""CREATE TABLE gb_market.daily_price_basis (
        instrument_id uuid NOT NULL,
        trade_day date NOT NULL,
        provider text NOT NULL CHECK(provider='yahoo'),
        observed_at timestamptz NOT NULL,
        basis text NOT NULL CHECK(basis='auto_adjust_false'),
        PRIMARY KEY(instrument_id,trade_day,provider,observed_at),
        FOREIGN KEY(instrument_id,trade_day,provider,observed_at)
          REFERENCES gb_market.daily_observations
    )""")
    op.execute("REVOKE ALL ON gb_market.daily_price_basis FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_market.daily_price_basis TO gb_market_ingest")
    op.execute("GRANT SELECT ON gb_market.daily_price_basis TO gb_market_reader")
    # Historical observations are not rewritten or silently certified.
    op.execute("""ALTER TABLE gb_market.financial_facts ADD CONSTRAINT financial_filing_order
        CHECK(published_day IS NULL OR published_day>=period) NOT VALID""")
    op.execute("""CREATE INDEX financial_fact_latest ON gb_market.financial_facts
        (instrument_id,dataset,metric,period DESC,observed_at DESC)""")
    op.execute("REVOKE ALL ON public.alembic_version FROM PUBLIC,gb_market_ingest,gb_market_reader")
    op.execute("GRANT SELECT ON public.alembic_version TO gb_market_ingest,gb_market_reader")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
