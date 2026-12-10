"""Nullable timing evidence for existing append-only dispatch outcomes."""
from alembic import op

revision = "core_085"
down_revision = "core_096"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.broker_dispatch_outcomes
        ADD COLUMN adapter_started_at timestamptz,
        ADD COLUMN adapter_returned_at timestamptz,
        ADD COLUMN adapter_elapsed_us bigint,
        ADD CONSTRAINT dispatch_transport_timing_complete CHECK (
          (adapter_started_at IS NULL AND adapter_returned_at IS NULL AND adapter_elapsed_us IS NULL)
          OR (adapter_started_at IS NOT NULL AND adapter_returned_at IS NOT NULL
              AND adapter_elapsed_us IS NOT NULL AND adapter_elapsed_us BETWEEN 0 AND 3600000000)
        )""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
