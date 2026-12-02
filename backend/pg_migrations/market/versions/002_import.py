"""Append-only batch receipts and index for daily history reads."""
from alembic import op
revision="market_002"
down_revision="market_001"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_market.import_batches(
        digest text PRIMARY KEY CHECK(digest ~ '^[0-9a-f]{64}$'),
        kind text NOT NULL CHECK(kind IN ('catalog','daily')),
        instrument_count integer NOT NULL CHECK(instrument_count>0),
        observation_count integer NOT NULL CHECK(observation_count>=0),
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("REVOKE ALL ON gb_market.import_batches FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_market.import_batches TO gb_market_ingest")
    op.execute("GRANT SELECT ON gb_market.import_batches TO gb_market_reader")
    op.execute("CREATE INDEX daily_latest ON gb_market.daily_observations(instrument_id,provider,trade_day DESC,observed_at DESC)")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
