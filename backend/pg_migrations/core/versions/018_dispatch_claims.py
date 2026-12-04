"""Append-only one-shot submission evidence, independent of actual fills.

No permission to activate Live runs or send broker mutations.
"""
from alembic import op
revision="core_018"
down_revision="core_017"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.broker_dispatch_claims(
        owner_id uuid NOT NULL,attempt_id uuid NOT NULL,
        claim_id uuid NOT NULL,claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,attempt_id),
        UNIQUE(owner_id,attempt_id,claim_id),
        UNIQUE(owner_id,claim_id),
        FOREIGN KEY(owner_id,attempt_id) REFERENCES gb_private.broker_run_attempts(owner_id,attempt_id)
    )""")
    op.execute("""CREATE TABLE gb_private.broker_dispatch_outcomes(
        owner_id uuid NOT NULL,attempt_id uuid NOT NULL,claim_id uuid NOT NULL,
        outcome text NOT NULL CHECK(outcome IN ('acknowledged','unknown')),
        acknowledgement jsonb,
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,attempt_id),
        FOREIGN KEY(owner_id,attempt_id,claim_id)
            REFERENCES gb_private.broker_dispatch_claims(owner_id,attempt_id,claim_id),
        CHECK((outcome='unknown' AND acknowledgement IS NULL) OR
              (outcome='acknowledged' AND acknowledgement IS NOT NULL
               AND jsonb_typeof(acknowledgement)='object'
               AND COALESCE(acknowledgement->>'confirmed_fill'='false',false)
               AND COALESCE(acknowledgement->>'execution_eligible'='false',false)))
    )""")
    for table in ("broker_dispatch_claims","broker_dispatch_outcomes"):
        op.execute("REVOKE ALL ON gb_private."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_private."+table+" TO gb_core_runtime")
        op.execute("ALTER TABLE gb_private."+table+" ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE gb_private."+table+" FORCE ROW LEVEL SECURITY")
        op.execute("CREATE POLICY scoped_owner ON gb_private."+table+""" TO gb_core_runtime
          USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
          WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
