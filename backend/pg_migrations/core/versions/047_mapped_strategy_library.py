"""Allow immutable historical instrument drafts in the existing private Library."""
from alembic import op

revision = "core_047"
down_revision = "core_036"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.strategy_library
        DROP CONSTRAINT strategy_library_instrument_check,
        ADD CONSTRAINT strategy_library_instrument_check
        CHECK (instrument IN ('N50','BN','SEN','FIN','MAPPED')),
        ADD CONSTRAINT mapped_library_binding CHECK (instrument <> 'MAPPED' OR
            COALESCE(jsonb_typeof(settings #> '{general,mapped_series}') = 'object'
            AND (settings #>> '{general,mapped_series,source}') = 'dhan_intraday'
            AND (settings #>> '{general,mapped_series,series_id}') ~ '^[0-9a-f]{64}$', false))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
