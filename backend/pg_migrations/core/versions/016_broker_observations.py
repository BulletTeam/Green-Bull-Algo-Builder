"""Durable, owner-scoped actual order observation evidence. No dispatch authority."""
from alembic import op
revision="core_016"
down_revision="core_015"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.broker_order_bindings(
        owner_id uuid NOT NULL,binding_id uuid NOT NULL,account_id uuid NOT NULL,
        provider text NOT NULL CHECK(provider='groww'),session_day date NOT NULL,
        broker_order_id text NOT NULL CHECK(broker_order_id ~ '^[A-Za-z0-9_-]{1,128}$'),
        order_reference text NOT NULL CHECK(length(order_reference) BETWEEN 8 AND 20),
        terms jsonb NOT NULL CHECK(jsonb_typeof(terms)='object'
            AND COALESCE(terms->>'order_id'=broker_order_id,false)
            AND COALESCE(terms->>'reference'=order_reference,false)
            AND COALESCE(terms->>'session_day'=session_day::text,false)),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,binding_id),
        UNIQUE(owner_id,account_id,provider,session_day,broker_order_id),
        UNIQUE(owner_id,account_id,provider,session_day,order_reference),
        FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
    )""")
    op.execute("""CREATE TABLE gb_private.broker_order_observations(
        owner_id uuid NOT NULL,binding_id uuid NOT NULL,
        version integer NOT NULL CHECK(version BETWEEN 1 AND 2048),
        observation jsonb NOT NULL CHECK(jsonb_typeof(observation)='object'
            AND COALESCE(observation->>'source'='groww_order_trade_observation',false)
            AND COALESCE(observation->'account_ucc_matched'='true'::jsonb,false)
            AND COALESCE(observation->'execution_eligible'='false'::jsonb,false)
            AND COALESCE(observation->'live_orders_enabled'='false'::jsonb,false)
            AND octet_length(observation::text)<=1048576),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,binding_id,version),
        FOREIGN KEY(owner_id,binding_id) REFERENCES gb_private.broker_order_bindings(owner_id,binding_id)
    )""")
    for table in ("broker_order_bindings","broker_order_observations"):
        op.execute("REVOKE ALL ON gb_private."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_private."+table+" TO gb_core_runtime")
        op.execute("ALTER TABLE gb_private."+table+" ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE gb_private."+table+" FORCE ROW LEVEL SECURITY")
        op.execute("CREATE POLICY scoped_owner ON gb_private."+table+
          " TO gb_core_runtime USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)"+
          " WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
