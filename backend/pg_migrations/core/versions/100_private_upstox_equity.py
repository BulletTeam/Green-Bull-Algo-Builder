"""Private daily equity snapshots; never queryable via shared market roles."""
from alembic import op

revision = "core_100"
down_revision = "core_099"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.upstox_equity_daily(
       owner_id uuid NOT NULL, account_id uuid NOT NULL, isin text NOT NULL,
       trade_day date NOT NULL, open numeric NOT NULL, high numeric NOT NULL,
       low numeric NOT NULL, close numeric NOT NULL, volume bigint NOT NULL,
       universe_day date NOT NULL, universe_digest text NOT NULL,
       stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
       CONSTRAINT upx_stock_isin CHECK (isin ~ '^IN[A-Z0-9]{9}[0-9]$'),
       CONSTRAINT upx_stock_prices CHECK(low>0 AND low<=LEAST(open,close)
                                        AND GREATEST(open,close)<=high AND high<1e20),
       CONSTRAINT upx_stock_volume CHECK(volume>=0),
       CONSTRAINT upx_stock_digest CHECK(universe_digest ~ '^[0-9a-f]{64}$'),
       PRIMARY KEY(owner_id,account_id,isin,trade_day),
       FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
       ON DELETE CASCADE)""")
    op.execute("REVOKE ALL ON gb_private.upstox_equity_daily FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.upstox_equity_daily TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.upstox_equity_daily ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.upstox_equity_daily FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.upstox_equity_daily TO gb_core_runtime
       USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
       WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
