"""Append-only private chart annotations; revisions before deployment are not invented."""
from alembic import op
revision="core_106"
down_revision="core_105"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.chart_drawing_revisions(
        owner_id uuid NOT NULL, instrument_id uuid NOT NULL,
        revision bigint NOT NULL CHECK(revision>0 AND revision<9007199254740992),
        drawings jsonb NOT NULL CHECK(jsonb_typeof(drawings)='array'
            AND jsonb_array_length(drawings)<=32 AND octet_length(drawings::text)<=16384),
        updated_at timestamptz NOT NULL,
        PRIMARY KEY(owner_id,instrument_id,revision)
    )""")
    op.execute("CREATE INDEX chart_drawing_history_recent ON gb_private.chart_drawing_revisions(owner_id,updated_at DESC)")
    op.execute("REVOKE ALL ON gb_private.chart_drawing_revisions FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.chart_drawing_revisions TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.chart_drawing_revisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.chart_drawing_revisions FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.chart_drawing_revisions TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
