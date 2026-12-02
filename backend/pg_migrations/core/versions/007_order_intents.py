"""Immutable non-executable order intent journal."""
from alembic import op
revision="core_007"
down_revision="core_006"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.order_intents(
      owner_id uuid NOT NULL, request_id uuid NOT NULL, account_id uuid NOT NULL,
      symbol text NOT NULL CHECK(symbol ~ '^[A-Z0-9][A-Z0-9&._-]{0,39}$'),
      exchange text NOT NULL CHECK(exchange IN ('NSE','BSE')),
      side text NOT NULL CHECK(side IN ('buy','sell')),
      quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 999999999),
      limit_price numeric(20,6) NOT NULL CHECK(limit_price>0 AND limit_price<'Infinity'::numeric),
      safety_at_record jsonb NOT NULL CHECK(jsonb_typeof(safety_at_record)='object'
          AND COALESCE(safety_at_record->'execution_eligible' = 'false'::jsonb,false)),
      created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      PRIMARY KEY(owner_id,request_id),
      FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
    )""")
    op.execute("REVOKE ALL ON gb_private.order_intents FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.order_intents TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.order_intents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.order_intents FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.order_intents TO gb_core_runtime
      USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
