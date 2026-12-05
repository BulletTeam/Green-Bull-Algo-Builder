"""Named private research projects. Preserve the existing default layout."""
from alembic import op
revision="core_033"
down_revision="core_032"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.lab_projects(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        project_id uuid NOT NULL,
        name text NOT NULL CHECK(char_length(name) BETWEEN 1 AND 60),
        revision bigint NOT NULL CHECK(revision>0),
        layout jsonb NOT NULL CHECK(jsonb_typeof(layout)='object' AND octet_length(layout::text)<=32768),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,project_id), UNIQUE(owner_id,name)
    )""")
    op.execute("REVOKE ALL ON gb_private.lab_projects FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE ON gb_private.lab_projects TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.lab_projects ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.lab_projects FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.lab_projects TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
