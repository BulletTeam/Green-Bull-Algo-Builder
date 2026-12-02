"""Owner-scoped manual workspace, pending broker assignment and encrypted tokens."""
from alembic import op
revision="core_005"
down_revision="core_004"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.manual_holdings(
      owner_id uuid NOT NULL REFERENCES gb_identity.users(uid), id uuid NOT NULL,
      symbol text NOT NULL CHECK(symbol ~ '^[A-Z0-9][A-Z0-9&._-]{0,39}$'),
      exchange text NOT NULL CHECK(exchange IN ('NSE','BSE')),
      quantity numeric(20,6) NOT NULL CHECK(quantity>0 AND quantity<'Infinity'::numeric),
      average_price numeric(20,6) NOT NULL CHECK(average_price>0 AND average_price<'Infinity'::numeric),
      revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
      updated_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(owner_id,id),
      UNIQUE(owner_id,exchange,symbol)
    )""")
    op.execute("""CREATE TABLE gb_private.watch_items(
      owner_id uuid NOT NULL REFERENCES gb_identity.users(uid), id uuid NOT NULL,
      symbol text NOT NULL CHECK(symbol ~ '^[A-Z0-9][A-Z0-9&._-]{0,39}$'),
      exchange text NOT NULL CHECK(exchange IN ('NSE','BSE')),
      created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(owner_id,id),
      UNIQUE(owner_id,exchange,symbol)
    )""")
    op.execute("ALTER TABLE gb_private.broker_accounts ALTER COLUMN verified_at DROP NOT NULL")
    op.execute("ALTER TABLE gb_private.broker_accounts ADD COLUMN assigned_by uuid REFERENCES gb_identity.users(uid)")
    op.execute("ALTER TABLE gb_private.broker_accounts ADD COLUMN assigned_at timestamptz")
    op.execute("REVOKE INSERT,UPDATE ON gb_private.broker_accounts FROM gb_account_admin")
    op.execute("GRANT INSERT(account_id,owner_id,provider,canonical_account_id,assigned_by,assigned_at) ON gb_private.broker_accounts TO gb_account_admin")
    op.execute("""CREATE TABLE gb_private.broker_credentials(
      owner_id uuid NOT NULL, account_id uuid NOT NULL, envelope bytea NOT NULL CHECK(octet_length(envelope) BETWEEN 32 AND 16384),
      updated_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY(owner_id,account_id),
      FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
    )""")
    for table in ("manual_holdings","watch_items","broker_credentials"):
        op.execute("REVOKE ALL ON gb_private."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON gb_private."+table+" TO gb_core_runtime")
        op.execute("ALTER TABLE gb_private."+table+" ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE gb_private."+table+" FORCE ROW LEVEL SECURITY")
        op.execute("CREATE POLICY scoped_owner ON gb_private."+table+
          " TO gb_core_runtime USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)"+
          " WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
