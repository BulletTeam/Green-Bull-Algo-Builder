"""Owner-scoped, instrument-bound stored chart annotations."""
from alembic import op
revision="core_026"
down_revision="core_025"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.chart_drawings(
        owner_id uuid NOT NULL, instrument_id uuid NOT NULL,
        revision bigint NOT NULL DEFAULT 1 CHECK(revision>0),
        drawings jsonb NOT NULL CHECK(jsonb_typeof(drawings)='array'
            AND jsonb_array_length(drawings)<=32 AND octet_length(drawings::text)<=16384),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,instrument_id)
    )""")
    op.execute("REVOKE ALL ON gb_private.chart_drawings FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE ON gb_private.chart_drawings TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.chart_drawings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.chart_drawings FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.chart_drawings TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
