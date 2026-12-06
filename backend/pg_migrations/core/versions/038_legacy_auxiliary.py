"""Retain remaining legacy runtime records without activating old state."""
from alembic import op

revision = "core_038"
down_revision = "core_037"
branch_labels = None
depends_on = None


def upgrade():
    # Existing immutable archives and their owner mapping remain unchanged.
    # New categories prevent rewriting a previously imported v1 snapshot.
    op.execute("ALTER TABLE gb_private.legacy_history DROP CONSTRAINT legacy_history_category_check")
    op.execute("""ALTER TABLE gb_private.legacy_history
        ADD CONSTRAINT legacy_history_category_check
        CHECK(category IN ('app_history','paper_history','app_auxiliary','paper_auxiliary','alerts_history'))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
