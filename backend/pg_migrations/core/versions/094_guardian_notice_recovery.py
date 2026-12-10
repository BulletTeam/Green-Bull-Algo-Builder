"""Append-only receipts for one policy-authorized Guardian notice retry."""
from alembic import op

revision = "core_094"
down_revision = "core_092"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_identity.guardian_notice_recovery(
        run_id uuid PRIMARY KEY,
        incident_id uuid NOT NULL REFERENCES gb_identity.guardian_incidents(incident_id),
        phase text NOT NULL,
        incident_version timestamptz NOT NULL,
        policy_version timestamptz NOT NULL,
        started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CONSTRAINT guardian_notice_recovery_phase CHECK(phase IN ('opened','critical','resolved')),
        CONSTRAINT guardian_notice_recovery_once UNIQUE(incident_id,phase)
    )""")
    op.execute("""CREATE TABLE gb_identity.guardian_notice_recovery_result(
        run_id uuid PRIMARY KEY REFERENCES gb_identity.guardian_notice_recovery(run_id),
        outcome text NOT NULL,
        finished_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CONSTRAINT guardian_notice_recovery_outcome CHECK(outcome IN ('recovered','superseded','failed'))
    )""")
    op.execute("CREATE INDEX guardian_notice_recovery_recent ON gb_identity.guardian_notice_recovery(started_at DESC,run_id)")
    op.execute("CREATE INDEX guardian_notice_result_recent ON gb_identity.guardian_notice_recovery_result(finished_at DESC,run_id)")
    for table in ("guardian_notice_recovery","guardian_notice_recovery_result"):
        op.execute("REVOKE ALL ON gb_identity." + table + " FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_identity." + table + " TO gb_identity_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
