"""Keep one encrypted, bounded Groww session per existing credential row."""
from alembic import op

revision = "core_012"
down_revision = "core_011"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.broker_credentials
        ADD COLUMN groww_session bytea CHECK(octet_length(groww_session) BETWEEN 32 AND 65536)""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
