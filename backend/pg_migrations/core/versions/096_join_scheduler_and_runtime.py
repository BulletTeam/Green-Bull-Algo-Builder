"""Join the published scheduler audit revision to the integrated runtime line."""
revision = "core_096"
down_revision = ("core_093", "core_095")
branch_labels = None
depends_on = None


def upgrade():
    # The two migrations already apply the DDL in their own histories.
    return None


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
