"""Immutable, owner-scoped previous revisions of named research projects."""
from alembic import op
revision="core_034"
down_revision="core_033"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.lab_project_revisions(
        owner_id uuid NOT NULL,
        project_id uuid NOT NULL,
        revision bigint NOT NULL CHECK(revision>0),
        name text NOT NULL CHECK(char_length(name) BETWEEN 1 AND 60),
        layout jsonb NOT NULL CHECK(jsonb_typeof(layout)='object' AND octet_length(layout::text)<=32768),
        saved_at timestamptz NOT NULL,
        PRIMARY KEY(owner_id,project_id,revision),
        FOREIGN KEY(owner_id,project_id) REFERENCES gb_private.lab_projects(owner_id,project_id)
    )""")
    op.execute("REVOKE ALL ON gb_private.lab_project_revisions FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.lab_project_revisions TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.lab_project_revisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.lab_project_revisions FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.lab_project_revisions TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
