"""Separate active Live run state from stopped observation-only evidence."""
from alembic import op
revision="core_024"
down_revision="core_023"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""ALTER TABLE gb_private.strategy_runs
        DROP CONSTRAINT strategy_runs_execution_mode_check,
        ADD CONSTRAINT strategy_runs_execution_mode_check CHECK(
            execution_mode='paper' OR (execution_mode='live'
                AND COALESCE(snapshot->>'execution_mode'='live',false)
                AND (COALESCE(snapshot->>'source'='live_observation_only',false)
                       AND status='interrupted' AND stop_requested
                     OR COALESCE(snapshot->>'source'='live_supervisor',false)
                       AND (status='running' OR (status='stopped' AND stop_requested)))))""")
    op.execute("""ALTER TABLE gb_private.execution_safety
        ADD COLUMN max_account_gross numeric(20,6) CHECK(max_account_gross>0 AND max_account_gross<'Infinity'::numeric),
        ADD COLUMN max_daily_loss numeric(20,6) CHECK(max_daily_loss>0 AND max_daily_loss<'Infinity'::numeric),
        ADD COLUMN daily_cost_reserve numeric(20,6) CHECK(daily_cost_reserve>0 AND daily_cost_reserve<'Infinity'::numeric),
        ADD COLUMN max_spread_bps numeric(12,6) CHECK(max_spread_bps>0 AND max_spread_bps<=10000),
        ADD CONSTRAINT live_risk_policy_complete CHECK(
           num_nonnulls(max_account_gross,max_daily_loss,daily_cost_reserve,max_spread_bps) IN (0,4)
           AND (daily_cost_reserve IS NULL OR daily_cost_reserve<max_daily_loss))""")
    op.execute("""GRANT UPDATE(max_account_gross,max_daily_loss,daily_cost_reserve,max_spread_bps)
        ON gb_private.execution_safety TO gb_core_runtime""")
    op.execute("DROP INDEX gb_private.strategy_active_paper_slot")
    op.execute("""CREATE UNIQUE INDEX strategy_active_paper_slot
        ON gb_private.strategy_runs(owner_id,paper_slot)
        WHERE status='running' AND execution_mode='paper'""")
    op.execute("""CREATE UNIQUE INDEX strategy_active_live_account
        ON gb_private.strategy_runs(owner_id,execution_account_id)
        WHERE status='running' AND execution_mode='live'""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
