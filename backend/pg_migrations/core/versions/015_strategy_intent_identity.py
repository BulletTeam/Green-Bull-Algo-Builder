"""Bind strategy option model orders to the existing intent/event journal."""
from alembic import op
revision="core_015"
down_revision="core_014"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""ALTER TABLE gb_private.order_intents
       ADD COLUMN segment text NOT NULL DEFAULT 'CASH',
       ADD COLUMN strategy_run_id uuid,
       ADD COLUMN contract_identity jsonb,
       ADD COLUMN model_event jsonb,
       ADD CONSTRAINT intent_strategy_run_fk FOREIGN KEY(owner_id,strategy_run_id)
          REFERENCES gb_private.strategy_runs(owner_id,run_id),
       ADD CONSTRAINT intent_exact_segment CHECK(
          (segment='CASH' AND strategy_run_id IS NULL AND contract_identity IS NULL AND model_event IS NULL)
          OR (segment='FNO' AND strategy_run_id IS NOT NULL
              AND COALESCE(jsonb_typeof(contract_identity)='object',false)
              AND COALESCE(contract_identity->>'segment'='FNO',false)
              AND COALESCE(contract_identity->>'data_provider'='groww',false)
              AND COALESCE(jsonb_typeof(model_event)='object',false)
              AND COALESCE(model_event->>'source'='paper_model',false)))""")
    op.execute("CREATE INDEX order_intents_strategy_run_idx ON gb_private.order_intents(owner_id,strategy_run_id) WHERE strategy_run_id IS NOT NULL")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
