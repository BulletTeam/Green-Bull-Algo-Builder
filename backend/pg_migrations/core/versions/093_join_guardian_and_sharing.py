"""Join the published notification/Guardian and broker/sharing histories."""
revision = "core_093"
down_revision = ("core_091", "core_092")
branch_labels = None
depends_on = None


def upgrade():
    # Each parent applies its own DDL. This revision only joins their heads.
    return None


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
