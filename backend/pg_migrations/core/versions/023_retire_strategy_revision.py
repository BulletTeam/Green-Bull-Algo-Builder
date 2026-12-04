"""Retire saved revisions without losing the settings pinned to run history."""
from alembic import op

revision = "core_023"
down_revision = "core_022"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.strategy_library
        ADD COLUMN retired_at timestamptz,
        ADD CONSTRAINT retired_strategy_is_private CHECK (retired_at IS NULL OR NOT is_public)""")
    op.execute("GRANT UPDATE(retired_at) ON gb_private.strategy_library TO gb_core_runtime")
    op.execute("""ALTER POLICY library_visibility ON gb_private.strategy_library
        USING (owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND retired_at IS NULL)""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
