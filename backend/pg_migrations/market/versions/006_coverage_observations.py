"""Explicit coverage and durable ingestion receipts; append-only market evidence, not live execution."""
from alembic import op
revision="market_006"
down_revision="market_005"
branch_labels=None
depends_on=None

def _append_only(table):
    name="gb_market."+table
    op.execute("REVOKE ALL ON "+name+" FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON "+name+" TO gb_market_ingest")
    op.execute("GRANT SELECT ON "+name+" TO gb_market_reader")

def upgrade():
    op.execute("""CREATE TABLE gb_market.coverage_receipts(
        digest text PRIMARY KEY CHECK(digest ~ '^[0-9a-f]{64}$'),
        dataset text NOT NULL CHECK(dataset IN ('catalog','daily','index_minute','financial','derivative','calendar','event')),
        provider text NOT NULL CHECK(char_length(provider) BETWEEN 1 AND 40),
        scope_key text NOT NULL CHECK(char_length(scope_key) BETWEEN 1 AND 160),
        from_day date NOT NULL,
        through_day date NOT NULL,
        observed_count bigint NOT NULL CHECK(observed_count>=0),
        expected_count bigint CHECK(expected_count>=0),
        missing_count bigint CHECK(missing_count>=0),
        calendar_digest text CHECK(calendar_digest ~ '^[0-9a-f]{64}$'),
        import_digest text REFERENCES gb_market.import_batches(digest),
        observed_at timestamptz NOT NULL,
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=16384),
        CHECK(through_day>=from_day),
        CHECK((expected_count IS NULL AND missing_count IS NULL) OR
          (expected_count IS NOT NULL AND missing_count IS NOT NULL AND
           calendar_digest IS NOT NULL AND observed_count+missing_count=expected_count))
    )""")
    _append_only("coverage_receipts")
    op.execute("CREATE INDEX coverage_latest ON gb_market.coverage_receipts(dataset,provider,scope_key,observed_at DESC)")
    op.execute("""CREATE TABLE gb_market.ingestion_jobs(
        job_id uuid PRIMARY KEY,
        request_digest text NOT NULL UNIQUE CHECK(request_digest ~ '^[0-9a-f]{64}$'),
        dataset text NOT NULL CHECK(dataset IN ('catalog','daily','index_minute','financial','derivative','calendar','event')),
        provider text NOT NULL CHECK(char_length(provider) BETWEEN 1 AND 40),
        scope_key text NOT NULL CHECK(char_length(scope_key) BETWEEN 1 AND 160),
        from_day date NOT NULL,
        through_day date NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CHECK(through_day>=from_day)
    )""")
    _append_only("ingestion_jobs")
    op.execute("""CREATE TABLE gb_market.ingestion_attempts(
        job_id uuid NOT NULL REFERENCES gb_market.ingestion_jobs(job_id),
        attempt integer NOT NULL CHECK(attempt BETWEEN 1 AND 1000),
        sequence integer NOT NULL CHECK(sequence BETWEEN 1 AND 10000),
        state text NOT NULL CHECK(state IN ('claimed','running','paused','retry','completed','failed')),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        retry_at timestamptz,
        coverage_digest text REFERENCES gb_market.coverage_receipts(digest),
        reason_code text CHECK(reason_code ~ '^[a-z0-9_]{1,64}$'),
        PRIMARY KEY(job_id,attempt,sequence),
        CHECK((state='retry' AND retry_at IS NOT NULL AND retry_at>recorded_at)
          OR (state<>'retry' AND retry_at IS NULL)),
        CHECK(state<>'completed' OR coverage_digest IS NOT NULL)
    )""")
    _append_only("ingestion_attempts")
    op.execute("CREATE INDEX ingest_attempt_latest ON gb_market.ingestion_attempts(job_id,attempt DESC,sequence DESC)")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
