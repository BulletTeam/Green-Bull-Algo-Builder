"""Keep directly acquired Upstox minutes distinct from legacy archive rows."""
from alembic import op

revision="market_009"
down_revision="market_008"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE gb_market.index_minute_bars DROP CONSTRAINT index_minute_bars_source_check")
    op.execute("ALTER TABLE gb_market.index_minute_bars ADD CONSTRAINT index_minute_bars_source_check CHECK(source IN ('legacy_gb_spot','upstox_spot'))")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
