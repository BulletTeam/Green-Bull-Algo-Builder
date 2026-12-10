"""Append-only reviewed exchange reference evidence and durable sync receipts."""
from alembic import op

revision="market_005"
down_revision="market_004"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE gb_market.reference_batches(
        digest text PRIMARY KEY CHECK(digest ~ '^[0-9a-f]{64}$'),
        kind text NOT NULL CHECK(kind IN ('calendar','actions','universe')),
        source text NOT NULL CHECK(length(source) BETWEEN 1 AND 100),
        observation_count integer NOT NULL CHECK(observation_count BETWEEN 1 AND 10000),
        imported_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE gb_market.reviewed_session_days(
        segment text NOT NULL CHECK(segment IN ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO')),
        trade_day date NOT NULL,
        status text NOT NULL CHECK(status IN ('open','closed')),
        source_url text NOT NULL CHECK(length(source_url) BETWEEN 1 AND 2048),
        spans jsonb NOT NULL CHECK(jsonb_typeof(spans)='array'),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        batch_digest text NOT NULL REFERENCES gb_market.reference_batches,
        PRIMARY KEY(segment,trade_day)
    )""")
    op.execute("""CREATE TABLE gb_market.action_report_observations(
        report_digest text NOT NULL CHECK(report_digest ~ '^[0-9a-f]{64}$'),
        event_digest text NOT NULL CHECK(event_digest ~ '^[0-9a-f]{64}$'),
        source_url text NOT NULL CHECK(length(source_url) BETWEEN 1 AND 2048),
        observed_at timestamptz NOT NULL,
        symbol text NOT NULL CHECK(length(symbol) BETWEEN 1 AND 40),
        series text NOT NULL CHECK(length(series) BETWEEN 1 AND 12),
        ex_day date,
        record_day date,
        purpose text NOT NULL CHECK(length(purpose) BETWEEN 1 AND 4096),
        categories jsonb NOT NULL CHECK(jsonb_typeof(categories)='array'),
        raw_payload text NOT NULL CHECK(length(raw_payload) BETWEEN 1 AND 16384),
        batch_digest text NOT NULL REFERENCES gb_market.reference_batches,
        PRIMARY KEY(report_digest,event_digest)
    )""")
    op.execute("""CREATE INDEX action_reference_lookup ON gb_market.action_report_observations
        (symbol,ex_day DESC,observed_at DESC,event_digest,report_digest)""")
    op.execute("""CREATE TABLE gb_market.universe_observations(
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments,
        observed_day date NOT NULL,
        symbol text NOT NULL CHECK(length(symbol) BETWEEN 1 AND 40),
        series text NOT NULL CHECK(length(series) BETWEEN 1 AND 12),
        name text,
        listed_on date,
        active boolean NOT NULL,
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        batch_digest text NOT NULL REFERENCES gb_market.reference_batches,
        PRIMARY KEY(instrument_id,observed_day)
    )""")
    op.execute("""CREATE INDEX universe_reference_latest ON gb_market.universe_observations
        (instrument_id,observed_day DESC)""")
    op.execute("""CREATE TABLE gb_market.sync_run_receipts(
        run_id uuid NOT NULL,
        sequence integer NOT NULL CHECK(sequence BETWEEN 0 AND 128),
        dataset text NOT NULL CHECK(dataset IN ('catalog','daily','financial','index_minute','calendar','actions','universe')),
        scope jsonb NOT NULL CHECK(jsonb_typeof(scope)='object'),
        state text NOT NULL CHECK(state IN ('imported','already_imported','source_empty','source_unavailable','failed','paused','low_storage')),
        observations integer NOT NULL CHECK(observations>=0),
        source_digest text CHECK(source_digest ~ '^[0-9a-f]{64}$'),
        error_code text CHECK(error_code ~ '^[a-zA-Z0-9_]{1,80}$'),
        started_at timestamptz NOT NULL,
        finished_at timestamptz NOT NULL CHECK(finished_at>=started_at),
        PRIMARY KEY(run_id,sequence)
    )""")
    op.execute("CREATE INDEX sync_receipts_latest ON gb_market.sync_run_receipts(finished_at DESC,run_id,sequence)")
    for table in ("reference_batches","reviewed_session_days","action_report_observations",
                  "universe_observations","sync_run_receipts"):
        op.execute("REVOKE ALL ON gb_market."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_market."+table+" TO gb_market_ingest")
        op.execute("GRANT SELECT ON gb_market."+table+" TO gb_market_reader")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
