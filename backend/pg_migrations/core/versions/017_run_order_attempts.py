"""Bind original broker references and actual fills to immutable Live run identity.

Live rows are deliberately stopped observation-only records until certification.
No permission to submit, activate or resume real trading.
"""
from alembic import op
revision="core_017"
down_revision="core_016"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""ALTER TABLE gb_private.strategy_runs
        DROP CONSTRAINT strategy_runs_execution_mode_check,
        ADD CONSTRAINT strategy_runs_execution_mode_check CHECK(
            execution_mode='paper' OR (execution_mode='live' AND status='interrupted'
                AND stop_requested AND COALESCE(snapshot->>'source'='live_observation_only',false)
                AND COALESCE(snapshot->>'execution_mode'='live',false))),
        ADD CONSTRAINT strategy_runs_execution_scope UNIQUE(owner_id,run_id,execution_account_id,execution_mode)
    """)
    op.execute("""CREATE TABLE gb_private.broker_run_attempts(
        owner_id uuid NOT NULL,run_id uuid NOT NULL,account_id uuid NOT NULL,
        execution_mode text NOT NULL DEFAULT 'live' CHECK(execution_mode='live'),
        attempt_id uuid NOT NULL,leg_id uuid NOT NULL,
        event_index integer NOT NULL CHECK(event_index BETWEEN 0 AND 128),
        session_day date NOT NULL,order_reference text NOT NULL CHECK(length(order_reference) BETWEEN 8 AND 20),
        terms jsonb NOT NULL CHECK(jsonb_typeof(terms)='object' AND NOT (terms ? 'order_id')
            AND COALESCE(terms->>'reference'=order_reference,false)
            AND COALESCE(terms->>'session_day'=session_day::text,false)),
        contract jsonb NOT NULL CHECK(jsonb_typeof(contract)='object'),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,attempt_id),
        UNIQUE(owner_id,run_id,leg_id,event_index),
        UNIQUE(owner_id,account_id,session_day,order_reference),
        FOREIGN KEY(owner_id,run_id,account_id,execution_mode)
            REFERENCES gb_private.strategy_runs(owner_id,run_id,execution_account_id,execution_mode)
    )""")
    op.execute("REVOKE ALL ON gb_private.broker_run_attempts FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.broker_run_attempts TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.broker_run_attempts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.broker_run_attempts FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.broker_run_attempts TO gb_core_runtime
      USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
