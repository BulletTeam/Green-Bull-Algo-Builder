"""Extend account provider allowlist without changing existing rows."""
from alembic import op
revision="core_008"
down_revision="core_007"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE gb_private.broker_accounts DROP CONSTRAINT broker_accounts_provider_check")
    op.execute("""ALTER TABLE gb_private.broker_accounts ADD CONSTRAINT broker_accounts_provider_check
      CHECK(provider IN ('upstox','dhan','angel','fyers','breeze','shoonya','kotak','zerodha','flattrade','groww'))""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
