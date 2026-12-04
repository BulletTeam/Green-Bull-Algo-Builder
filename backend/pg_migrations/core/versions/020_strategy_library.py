"""Owner-scoped saved strategy snapshots and explicit public-code sharing."""
from alembic import op
revision="core_020"
down_revision="core_019"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.strategy_library(
        strategy_id uuid PRIMARY KEY,
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        code text NOT NULL UNIQUE CHECK(code ~ '^[1-9][0-9]{23}$'),
        name text NOT NULL CHECK(length(name) BETWEEN 1 AND 100),
        instrument text NOT NULL CHECK(instrument IN ('N50','BN','SEN','FIN')),
        revision_hash text NOT NULL CHECK(revision_hash ~ '^[0-9a-f]{64}$'),
        settings jsonb NOT NULL CHECK(jsonb_typeof(settings)='object' AND octet_length(settings::text)<=262144),
        is_public boolean NOT NULL DEFAULT false,
        visibility_revision integer NOT NULL DEFAULT 1 CHECK(visibility_revision>0),
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE INDEX strategy_library_owner ON gb_private.strategy_library(owner_id,created_at DESC)")
    op.execute("REVOKE ALL ON gb_private.strategy_library FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.strategy_library TO gb_core_runtime")
    op.execute("GRANT UPDATE(is_public,visibility_revision) ON gb_private.strategy_library TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.strategy_library ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.strategy_library FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY library_read ON gb_private.strategy_library FOR SELECT TO gb_core_runtime
        USING (owner_id=nullif(current_setting('gb.user_id',true),'')::uuid OR
            (is_public AND nullif(current_setting('gb.user_id',true),'')::uuid IS NOT NULL))""")
    op.execute("""CREATE POLICY library_insert ON gb_private.strategy_library FOR INSERT TO gb_core_runtime
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND NOT is_public AND visibility_revision=1)""")
    op.execute("""CREATE POLICY library_visibility ON gb_private.strategy_library FOR UPDATE TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
