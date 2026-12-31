"""Immutable fixed diagnostic StressObserver recovery claim and result."""
from alembic import op
revision = "core_107"
down_revision = "core_106"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_identity.guardian_stress_restart(
        generation uuid PRIMARY KEY,
        actor uuid NOT NULL REFERENCES gb_identity.users(uid),
        policy_version timestamptz NOT NULL,
        claimed_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )""")
    op.execute("""CREATE TABLE gb_identity.guardian_stress_restart_result(
        generation uuid PRIMARY KEY REFERENCES gb_identity.guardian_stress_restart(generation),
        outcome text NOT NULL CHECK(outcome IN ('started','failed','fenced','start_uncertain')),
        finished_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )""")
    op.execute("CREATE INDEX guardian_stress_restart_recent ON gb_identity.guardian_stress_restart(claimed_at DESC,generation DESC)")
    op.execute("CREATE INDEX guardian_stress_restart_result_recent ON gb_identity.guardian_stress_restart_result(finished_at DESC,generation DESC)")
    for table in ("guardian_stress_restart","guardian_stress_restart_result"):
        op.execute("REVOKE ALL ON gb_identity."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_identity."+table+" TO gb_identity_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
