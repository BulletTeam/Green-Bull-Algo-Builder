"""Immutable per-user legacy portfolio/watchlist snapshots, owner admin audit."""
from alembic import op

revision="core_003"
down_revision="core_002"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.legacy_imports (
        source_id uuid NOT NULL,
        legacy_user text NOT NULL CHECK(length(legacy_user) BETWEEN 1 AND 128),
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        snapshot_hash text NOT NULL CHECK(snapshot_hash ~ '^[0-9a-f]{64}$'),
        payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object'),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(source_id,legacy_user),
        UNIQUE(source_id,owner_id)
    )""")
    op.execute("REVOKE ALL ON gb_private.legacy_imports FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.legacy_imports TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.legacy_imports ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.legacy_imports FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY legacy_owner ON gb_private.legacy_imports TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("ALTER TABLE gb_identity.audit DROP CONSTRAINT audit_action_check")
    op.execute("""ALTER TABLE gb_identity.audit ADD CONSTRAINT audit_action_check CHECK(action IN
        ('owner_created','invite_created','signup','login','logout','logout_all','deactivate','reactivate'))""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
