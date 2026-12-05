"""Immutable, private server-computed research snapshots."""
from alembic import op

revision="core_030"
down_revision="core_029"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.research_library(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        report_id uuid NOT NULL,
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        report text NOT NULL CHECK(octet_length(report)<=524288 AND jsonb_typeof(report::jsonb)='object'),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,report_id), UNIQUE(owner_id,digest)
    )""")
    op.execute("REVOKE ALL ON gb_private.research_library FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.research_library TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.research_library ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.research_library FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.research_library TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
