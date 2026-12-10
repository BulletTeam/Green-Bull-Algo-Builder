"""Operator-configured per-account market-stress protection policy (GB-15-04).

Default is alert-only: an account without a row, or with authorized=false, is
never blocked. Blocking of NEW orders needs an explicit mode and an explicit
operator authorization flag. The policy cannot place, cancel or modify orders.
"""
from alembic import op

revision = "core_089"
down_revision = "core_047"  # chain on the current head when created; numbers are labels only
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.stress_policy(
      owner_id uuid NOT NULL, account_id uuid NOT NULL,
      mode text NOT NULL DEFAULT 'alert_only' CHECK(mode IN ('alert_only','block_new_orders')),
      authorized boolean NOT NULL DEFAULT false,
      updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      PRIMARY KEY(owner_id,account_id),
      FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id),
      CHECK(mode='alert_only' OR authorized)
    )""")
    op.execute("REVOKE ALL ON gb_private.stress_policy FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE(mode,authorized,updated_at) ON gb_private.stress_policy TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.stress_policy ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.stress_policy FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.stress_policy TO gb_core_runtime
      USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
