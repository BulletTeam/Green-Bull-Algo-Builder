"""Extend structural historical date storage; not runtime capacity approval."""
from alembic import op

revision = "core_117"
down_revision = "core_116"
branch_labels = None
depends_on = None


def upgrade():
    # Original constraint names were PostgreSQL-generated. Match the exact
    # old expression, table and date columns instead of guessing a name or
    # touching any ownership, lease, quota or source fence.
    for table in ("long_backtest_jobs", "model_snapshot_attempts"):
        op.execute(f"""DO $window$
        DECLARE old_name text;
        BEGIN
          SELECT conname INTO STRICT old_name FROM pg_catalog.pg_constraint
             WHERE conrelid='gb_private.{table}'::regclass AND contype='c'
               AND convalidated
               AND regexp_replace(pg_get_expr(conbin,conrelid),
                   '[[:space:]()]','','g')='last_day-first_day>=0ANDlast_day-first_day<=731';
          EXECUTE 'ALTER TABLE gb_private.{table} DROP CONSTRAINT ' || quote_ident(old_name);
        END $window$""")
        op.execute(f"""ALTER TABLE gb_private.{table}
            ADD CONSTRAINT {table}_historical_window_check
            CHECK(last_day-first_day BETWEEN 0 AND 821)""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
