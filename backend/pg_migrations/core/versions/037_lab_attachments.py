"""Owner-private bounded notebook attachment storage."""
from alembic import op

revision="core_037"
down_revision="core_036"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE gb_private.lab_attachments(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        attachment_id uuid NOT NULL,
        project_id uuid,
        default_layout_owner uuid GENERATED ALWAYS AS
            (CASE WHEN project_id IS NULL THEN owner_id ELSE NULL END) STORED,
        lab_id uuid NOT NULL,
        panel_id uuid NOT NULL,
        layout_revision bigint NOT NULL CHECK(layout_revision>0 AND layout_revision<9007199254740991),
        filename text NOT NULL CHECK(char_length(filename)>=1 AND char_length(filename)<=120
            AND filename=trim(filename) AND filename NOT IN ('.','..')
            AND filename !~ '[[:cntrl:]/]' AND position(chr(92) in filename)=0),
        content_type text NOT NULL CHECK(content_type IN
            ('text/plain','text/csv','application/pdf','image/png','image/jpeg')),
        content bytea NOT NULL CHECK(octet_length(content) BETWEEN 1 AND 262144),
        size_bytes integer GENERATED ALWAYS AS (octet_length(content)) STORED,
        sha256 text GENERATED ALWAYS AS (encode(sha256(content),'hex')) STORED,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,attachment_id),
        FOREIGN KEY(owner_id,project_id) REFERENCES gb_private.lab_projects(owner_id,project_id),
        FOREIGN KEY(default_layout_owner) REFERENCES gb_private.lab_layout(owner_id)
    )""")
    op.execute("""CREATE INDEX lab_attachments_scope ON gb_private.lab_attachments
        (owner_id,project_id,lab_id,panel_id,created_at DESC,attachment_id)""")
    op.execute("REVOKE ALL ON gb_private.lab_attachments FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,DELETE ON gb_private.lab_attachments TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.lab_attachments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.lab_attachments FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.lab_attachments TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
