"""Join the published owner-scoped GB AI memory and integrated runtime lines."""
revision = "core_086"
down_revision = ("core_096", "core_077")
branch_labels = None
depends_on = None


def upgrade():
    # Both parent histories independently apply their own schema changes.
    return None


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
