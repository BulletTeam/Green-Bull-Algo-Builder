"""Existing gb_market: bounded imported index-minute evidence, never live ticks."""
from alembic import op
revision="market_003"
down_revision="market_002"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_market.index_minute_bars(
        instrument text NOT NULL CHECK(instrument IN ('N50','BN','SEN','FIN')),
        minute bigint NOT NULL CHECK(minute>=0 AND minute%1440 BETWEEN 555 AND 929),
        source text NOT NULL CHECK(source='legacy_gb_spot'),
        open numeric(20,8) NOT NULL,
        high numeric(20,8) NOT NULL,
        low numeric(20,8) NOT NULL,
        close numeric(20,8) NOT NULL,
        volume bigint CHECK(volume>=0),
        PRIMARY KEY(instrument,source,minute),
        CHECK(low>0 AND high<'Infinity'::numeric AND low<=least(open,close) AND high>=greatest(open,close))
    )""")
    op.execute("REVOKE ALL ON gb_market.index_minute_bars FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_market.index_minute_bars TO gb_market_ingest")
    op.execute("GRANT SELECT ON gb_market.index_minute_bars TO gb_market_reader")
    op.execute("ALTER TABLE gb_market.import_batches DROP CONSTRAINT import_batches_kind_check")
    op.execute("ALTER TABLE gb_market.import_batches ADD CONSTRAINT import_batches_kind_check CHECK(kind IN ('catalog','daily','index_minute'))")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
