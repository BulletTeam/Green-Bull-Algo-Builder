"""Private immutable scan revisions, no strategy execution permission."""
from alembic import op
revision="core_031"
down_revision="core_030"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.saved_scans(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        scan_id uuid NOT NULL, name text NOT NULL CHECK(length(name) BETWEEN 1 AND 100),
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        criteria jsonb NOT NULL CHECK(jsonb_typeof(criteria)='object' AND octet_length(criteria::text)<=8192),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        archived_at timestamptz,
        PRIMARY KEY(owner_id,scan_id), UNIQUE(owner_id,digest)
    )""")
    op.execute("REVOKE ALL ON gb_private.saved_scans FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.saved_scans TO gb_core_runtime")
    op.execute("GRANT UPDATE(archived_at) ON gb_private.saved_scans TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.saved_scans ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.saved_scans FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.saved_scans TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
