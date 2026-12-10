"""Join the independent runtime/AI and Guardian notice-recovery schema lines."""
revision = "core_090"
down_revision = ("core_086", "core_094")
branch_labels = None
depends_on = None


def upgrade():
    # Both parent histories independently apply their own schema changes.
    return None


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
