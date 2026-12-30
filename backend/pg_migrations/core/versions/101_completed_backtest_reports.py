"""Immutable owner-only completed historical results and replay chart archives."""
from alembic import op

revision = "core_101"
down_revision = "core_100"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.completed_backtest_reports(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        run_id uuid NOT NULL,
        strategy_id uuid NOT NULL REFERENCES gb_private.strategy_library(strategy_id),
        revision_hash text NOT NULL CONSTRAINT cbr_revision_hash CHECK(revision_hash ~ '^[0-9a-f]{64}$'),
        request_hash text NOT NULL CONSTRAINT cbr_request_hash CHECK(request_hash ~ '^[0-9a-f]{64}$'),
        input_snapshot jsonb NOT NULL CONSTRAINT cbr_input_object CHECK(jsonb_typeof(input_snapshot)='object'),
        report jsonb NOT NULL CONSTRAINT cbr_report_object CHECK(jsonb_typeof(report)='object' AND octet_length(report::text)<=16777216),
        charts bytea NOT NULL CONSTRAINT cbr_charts_size CHECK(octet_length(charts)<=67108864),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,run_id)
    )""")
    op.execute("CREATE INDEX cbr_owner_revision ON gb_private.completed_backtest_reports(owner_id,strategy_id,revision_hash,created_at DESC,run_id)")
    op.execute("REVOKE ALL ON gb_private.completed_backtest_reports FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.completed_backtest_reports TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.completed_backtest_reports ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.completed_backtest_reports FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY cbr_owner_read ON gb_private.completed_backtest_reports FOR SELECT TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("""CREATE POLICY cbr_owner_insert ON gb_private.completed_backtest_reports FOR INSERT TO gb_core_runtime
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND EXISTS(
            SELECT 1 FROM gb_private.strategy_library s
            WHERE s.owner_id=completed_backtest_reports.owner_id
            AND s.strategy_id=completed_backtest_reports.strategy_id
            AND s.revision_hash=completed_backtest_reports.revision_hash
            AND s.archived_at IS NULL))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
