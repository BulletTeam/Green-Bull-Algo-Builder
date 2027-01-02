"""Owner-only immutable historical active Upstox exact contracts; separate archive."""
from alembic import op

revision="core_116"
down_revision="core_115"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.upstox_active_minute_batches(
        owner_id uuid NOT NULL,
        account_id uuid NOT NULL,
        instrument text NOT NULL CHECK(instrument IN ('BN','N50','FIN','SEN')),
        kind text NOT NULL CHECK(kind IN ('active_future','active_option')),
        series_key text NOT NULL CHECK(series_key ~ '^[0-9a-f]{64}$'),
        trade_day date NOT NULL,
        content_digest text NOT NULL CHECK(content_digest ~ '^[0-9a-f]{64}$'),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND octet_length(payload::text)<=262144),
        stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,account_id,instrument,kind,series_key,trade_day),
        UNIQUE(owner_id,account_id,series_key,trade_day),
        FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id) ON DELETE CASCADE
    )""")
    name="gb_private.upstox_active_minute_batches"
    op.execute("REVOKE ALL ON "+name+" FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON "+name+" TO gb_core_runtime")
    op.execute("ALTER TABLE "+name+" ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE "+name+" FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.upstox_active_minute_batches TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
