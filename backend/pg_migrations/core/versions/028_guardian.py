"""Redacted system health journal and informational notifications."""
from alembic import op

revision="core_028"
down_revision="core_027"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_identity.guardian_health(
        check_id text PRIMARY KEY CHECK(check_id IN
          ('market_port','builder_port','desk_port','identity_db','market_db','disk','memory','load')),
        state text NOT NULL CHECK(state IN ('healthy','warning','critical','unavailable')),
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=2048),
        sampled_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )""")
    op.execute("""CREATE TABLE gb_identity.guardian_incidents(
        incident_id uuid PRIMARY KEY, check_id text NOT NULL REFERENCES gb_identity.guardian_health(check_id),
        severity text NOT NULL CHECK(severity IN ('warning','critical','unavailable')),
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=2048),
        first_seen timestamptz NOT NULL DEFAULT clock_timestamp(),
        last_seen timestamptz NOT NULL DEFAULT clock_timestamp(),
        occurrences bigint NOT NULL DEFAULT 1 CHECK(occurrences>0),
        acknowledged_at timestamptz,
        resolved_at timestamptz,
        critical_seen boolean NOT NULL DEFAULT false,
        critical_delivery boolean NOT NULL DEFAULT false,
        opened_delivery boolean NOT NULL DEFAULT false,
        resolved_delivery boolean NOT NULL DEFAULT false
    )""")
    op.execute("CREATE UNIQUE INDEX guardian_one_open ON gb_identity.guardian_incidents(check_id) WHERE resolved_at IS NULL")
    op.execute("CREATE INDEX guardian_recent ON gb_identity.guardian_incidents(last_seen DESC)")
    for table in ("guardian_health","guardian_incidents"):
        op.execute("REVOKE ALL ON gb_identity."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT,UPDATE ON gb_identity."+table+" TO gb_identity_runtime")
    op.execute("""ALTER TABLE gb_private.notifications
        DROP CONSTRAINT notifications_category_check,
        ADD CONSTRAINT notifications_category_check CHECK(category IN ('strategy','order','system','market')),
        DROP CONSTRAINT notifications_execution_mode_check,
        ADD CONSTRAINT notifications_execution_mode_check CHECK(execution_mode IN ('paper','live','informational'))""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
