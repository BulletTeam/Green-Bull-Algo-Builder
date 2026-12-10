"""Join exact order timing evidence without rewriting existing ancestry."""
revision = "core_084"
down_revision = ("core_085", "core_090")
branch_labels = None
depends_on = None


def upgrade():
    # Parent revisions install the actual data contracts.
    return None


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
