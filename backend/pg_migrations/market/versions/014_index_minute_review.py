"""Attested archival index-minute disposition; raw evidence is unchanged."""
from alembic import op

revision = "market_014"
down_revision = "market_013"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_market.index_minute_review_batches(
        digest text PRIMARY KEY,
        instrument text NOT NULL,
        source text NOT NULL,
        trade_day date NOT NULL,
        calendar_digest text NOT NULL,
        raw_digest text NOT NULL,
        canonical_digest text NOT NULL,
        excluded_count integer NOT NULL,
        recorded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        CONSTRAINT ixmr_source CHECK (source='upstox_spot'),
        CONSTRAINT ixmr_instrument CHECK (instrument IN ('N50','BN','SEN','FIN')),
        CONSTRAINT ixmr_hashes CHECK (digest ~ '^[0-9a-f]{64}$' AND calendar_digest ~ '^[0-9a-f]{64}$'
            AND raw_digest ~ '^[0-9a-f]{64}$' AND canonical_digest ~ '^[0-9a-f]{64}$'),
        CONSTRAINT ixmr_exclusion_count CHECK (excluded_count BETWEEN 1 AND 1439),
        CONSTRAINT ixmr_one_review UNIQUE (instrument,source,trade_day),
        CONSTRAINT ixmr_review_identity UNIQUE (digest,instrument,source,trade_day)
    )""")
    op.execute("""CREATE TABLE gb_market.index_minute_review_exclusions(
        instrument text NOT NULL,
        source text NOT NULL,
        minute bigint NOT NULL,
        trade_day date NOT NULL,
        review_digest text NOT NULL,
        PRIMARY KEY (instrument,source,minute),
        CONSTRAINT ixmrx_raw FOREIGN KEY (instrument,source,minute)
            REFERENCES gb_market.index_minute_bars (instrument,source,minute),
        CONSTRAINT ixmrx_review FOREIGN KEY (review_digest,instrument,source,trade_day)
            REFERENCES gb_market.index_minute_review_batches (digest,instrument,source,trade_day),
        CONSTRAINT ixmrx_exact_day CHECK (minute / 1440 = trade_day - DATE '1970-01-01')
    )""")
    op.execute("""CREATE VIEW gb_market.index_minute_canonical AS
        SELECT b.instrument,b.source,b.minute,b.open,b.high,b.low,b.close,b.volume
        FROM gb_market.index_minute_bars b
        WHERE NOT EXISTS (SELECT 1 FROM gb_market.index_minute_review_exclusions x
            WHERE (x.instrument,x.source,x.minute)=(b.instrument,b.source,b.minute))""")
    # Keep native owner-only defaults; a redundant revoke on the private
    # tables creates a non-NULL ACL which pg_dump normalizes on restore.
    op.execute("""DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_class WHERE oid IN (
                'gb_market.index_minute_review_batches'::regclass,
                'gb_market.index_minute_review_exclusions'::regclass)
                AND relacl IS NOT NULL) THEN
                RAISE EXCEPTION 'Archive review tables require owner-only default privileges';
            END IF;
        END $$""")
    op.execute("REVOKE ALL ON gb_market.index_minute_canonical FROM PUBLIC")
    op.execute("GRANT SELECT ON gb_market.index_minute_canonical TO gb_market_reader,gb_market_ingest")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
