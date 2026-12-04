"""Immutable explicit target attribution on reserved Live exit attempts."""
from alembic import op

revision = "core_019"
down_revision = "core_018"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.broker_run_attempts
        ADD COLUMN target_tag text,
        ADD COLUMN target_quantity integer,
        ADD CONSTRAINT broker_run_attempts_target_scope CHECK (
            (target_tag IS NULL AND target_quantity IS NULL)
            OR (target_tag IS NOT NULL AND target_tag IN ('T1','T2')
                AND target_quantity IS NOT NULL AND event_index > 0
                AND target_quantity BETWEEN 1 AND 999999999
                AND COALESCE((terms->>'quantity')::integer BETWEEN 1 AND target_quantity,false))
        )""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
