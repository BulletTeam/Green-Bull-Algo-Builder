"""Private, revision-checked research workspace state."""
from alembic import op
revision="core_032"
down_revision="core_031"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.lab_layout(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        revision bigint NOT NULL CHECK(revision>0),
        layout jsonb NOT NULL CHECK(jsonb_typeof(layout)='object' AND octet_length(layout::text)<=8192),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )""")
    op.execute("REVOKE ALL ON gb_private.lab_layout FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE ON gb_private.lab_layout TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.lab_layout ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.lab_layout FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.lab_layout TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
