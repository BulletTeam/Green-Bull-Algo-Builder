"""Bounded host telemetry history and durable reliability reports."""
from alembic import op
revision="core_029"
down_revision="core_028"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_identity.guardian_samples(
        check_id text NOT NULL REFERENCES gb_identity.guardian_health(check_id),
        bucket timestamptz NOT NULL,
        state text NOT NULL CHECK(state IN ('healthy','warning','critical','unavailable')),
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=2048),
        PRIMARY KEY(check_id,bucket)
    )""")
    op.execute("REVOKE ALL ON gb_identity.guardian_samples FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON gb_identity.guardian_samples TO gb_identity_runtime")
    op.execute("CREATE INDEX guardian_samples_age ON gb_identity.guardian_samples(bucket)")
    op.execute("""CREATE TABLE gb_identity.guardian_daily_reports(
        report_day date PRIMARY KEY,
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=4096),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        delivered boolean NOT NULL DEFAULT false
    )""")
    op.execute("REVOKE ALL ON gb_identity.guardian_daily_reports FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE ON gb_identity.guardian_daily_reports TO gb_identity_runtime")
    op.execute("ALTER TABLE gb_identity.guardian_incidents ADD COLUMN last_reminder_day date")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
