"""Store only the owner's display preference beside each named project."""
from alembic import op

revision = "core_083"
down_revision = "core_090"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.lab_projects ADD COLUMN chart_preferences jsonb
        NOT NULL DEFAULT jsonb_build_object('mode','independent','crosshair',false,'timeframe',false)""")
    op.execute("""ALTER TABLE gb_private.lab_projects ADD CONSTRAINT valid_chart_preferences
        CHECK (jsonb_typeof(chart_preferences)='object'
          AND chart_preferences ?& ARRAY['mode','crosshair','timeframe']
          AND chart_preferences - ARRAY['mode','crosshair','timeframe'] = '{}'::jsonb
          AND chart_preferences->>'mode' IN ('independent','linked')
          AND jsonb_typeof(chart_preferences->'mode')='string'
          AND jsonb_typeof(chart_preferences->'crosshair')='boolean'
          AND jsonb_typeof(chart_preferences->'timeframe')='boolean')""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
