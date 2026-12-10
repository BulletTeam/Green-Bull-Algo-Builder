"""Preserve published chart preference and execution receipt upgrade paths."""
revision = "core_082"
down_revision = ("core_083", "core_084")
branch_labels = None
depends_on = None


def upgrade():
    return None


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
