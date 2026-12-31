"""Explicit owner-bound stored daily scan alerts and immutable notice receipts."""
from alembic import op
revision="core_105"
down_revision="core_104"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.saved_scan_alerts(
        owner_id uuid NOT NULL, scan_id uuid NOT NULL,
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        enabled boolean NOT NULL, revision bigint NOT NULL CHECK(revision>0),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        checked_at timestamptz, latest jsonb,
        PRIMARY KEY(owner_id,scan_id),
        FOREIGN KEY(owner_id,scan_id) REFERENCES gb_private.saved_scans(owner_id,scan_id),
        CHECK(latest IS NULL OR (jsonb_typeof(latest)='object' AND octet_length(latest::text)<=32768))
    )""")
    op.execute("""CREATE TABLE gb_private.saved_scan_alert_receipts(
        owner_id uuid NOT NULL, scan_id uuid NOT NULL, event_id text NOT NULL,
        trade_day date NOT NULL, receipt jsonb NOT NULL CHECK(jsonb_typeof(receipt)='object' AND octet_length(receipt::text)<=32768),
        PRIMARY KEY(owner_id,scan_id,trade_day),
        FOREIGN KEY(owner_id,scan_id) REFERENCES gb_private.saved_scan_alerts(owner_id,scan_id),
        FOREIGN KEY(owner_id,event_id) REFERENCES gb_private.notifications(owner_id,event_id)
    )""")
    for table in ("saved_scan_alerts","saved_scan_alert_receipts"):
        op.execute("REVOKE ALL ON gb_private."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_private."+table+" TO gb_core_runtime")
        op.execute("ALTER TABLE gb_private."+table+" ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE gb_private."+table+" FORCE ROW LEVEL SECURITY")
        op.execute("""CREATE POLICY scoped_owner ON gb_private."""+table+""" TO gb_core_runtime
            USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
            WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("GRANT UPDATE(enabled,revision,updated_at,checked_at,latest) ON gb_private.saved_scan_alerts TO gb_core_runtime")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
