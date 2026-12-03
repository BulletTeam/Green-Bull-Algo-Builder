"""Append-only normalized synthetic lifecycle events for existing intents."""
from alembic import op
revision="core_014"
down_revision="core_013"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.order_execution_events(
       owner_id uuid NOT NULL,
       request_id uuid NOT NULL,
       version integer NOT NULL CHECK(version BETWEEN 0 AND 128),
       event_id uuid NOT NULL,
       execution_mode text NOT NULL CHECK(execution_mode='paper'),
       evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object'),
       state jsonb NOT NULL CHECK(jsonb_typeof(state)='object'
           AND COALESCE(state->'live_orders_enabled'='false'::jsonb,false)
           AND COALESCE(state->'synthetic_only'='true'::jsonb,false)),
       recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
       PRIMARY KEY(owner_id,request_id,version),
       UNIQUE(owner_id,request_id,event_id),
       FOREIGN KEY(owner_id,request_id) REFERENCES gb_private.order_intents(owner_id,request_id)
    )""")
    op.execute("REVOKE ALL ON gb_private.order_execution_events FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.order_execution_events TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.order_execution_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.order_execution_events FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.order_execution_events TO gb_core_runtime
      USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
