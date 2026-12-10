"""Append-only source retrieval evidence for exact reviewed trading dates."""
from alembic import op

revision="market_010"
down_revision="market_009"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("ALTER TABLE gb_market.reviewed_session_days ADD CONSTRAINT reviewed_session_source_identity UNIQUE(segment,trade_day,source_url,evidence_digest)")
    op.execute("""CREATE TABLE gb_market.reviewed_session_sources(
        segment text NOT NULL,
        trade_day date NOT NULL,
        fetched_at timestamptz NOT NULL,
        valid_from date NOT NULL,
        valid_through date NOT NULL,
        source_url text NOT NULL CHECK(length(source_url) BETWEEN 1 AND 2048),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        batch_digest text NOT NULL REFERENCES gb_market.reference_batches,
        PRIMARY KEY(segment,trade_day,fetched_at),
        FOREIGN KEY(segment,trade_day,source_url,evidence_digest)
            REFERENCES gb_market.reviewed_session_days(segment,trade_day,source_url,evidence_digest),
        CHECK(valid_from<=trade_day AND trade_day<=valid_through)
    )""")
    op.execute("REVOKE ALL ON gb_market.reviewed_session_sources FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_market.reviewed_session_sources TO gb_market_ingest")
    op.execute("GRANT SELECT ON gb_market.reviewed_session_sources TO gb_market_reader")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
