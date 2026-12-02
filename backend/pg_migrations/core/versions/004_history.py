"""Immutable legacy history attached to the existing one-to-one profile mapping."""
from alembic import op
revision="core_004"
down_revision="core_003"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE gb_private.legacy_imports ADD CONSTRAINT legacy_mapping_unique UNIQUE(source_id,legacy_user,owner_id)")
    op.execute("""CREATE TABLE gb_private.legacy_history(
      source_id uuid NOT NULL, legacy_user text NOT NULL, owner_id uuid NOT NULL,
      category text NOT NULL CHECK(category IN ('app_history','paper_history')),
      snapshot_hash text NOT NULL CHECK(snapshot_hash ~ '^[0-9a-f]{64}$'),
      payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object'),
      created_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY(source_id,legacy_user,category),
      FOREIGN KEY(source_id,legacy_user,owner_id)
        REFERENCES gb_private.legacy_imports(source_id,legacy_user,owner_id)
    )""")
    op.execute("REVOKE ALL ON gb_private.legacy_history FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.legacy_history TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.legacy_history ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.legacy_history FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY history_owner ON gb_private.legacy_history TO gb_core_runtime
      USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
