"""Allow exact owner-private active derivatives without changing archive isolation."""
from alembic import op

revision = "core_101"
down_revision = "core_100"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.upstox_minute_batches
        DROP CONSTRAINT upx_batch_kind,
        ADD CONSTRAINT upx_batch_kind CHECK(kind IN
            ('spot','expired_option','expired_future','active_option','active_future'))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
