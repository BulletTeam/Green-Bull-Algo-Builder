"""Allow redacted owner-only Guardian bounded chart reconnect audit."""
from alembic import op
revision = "core_104"
down_revision = "core_103"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE gb_identity.guardian_actions DROP CONSTRAINT guardian_action_scope")
    op.execute("""ALTER TABLE gb_identity.guardian_actions ADD CONSTRAINT guardian_action_scope CHECK (
          (action IN ('acknowledge','assign','resolve') AND incident_id IS NOT NULL
             AND playbook IS NULL AND actor IS NOT NULL AND (action='assign' OR assignee IS NULL))
          OR (action IN ('enable','disable') AND incident_id IS NULL
             AND playbook IS NOT NULL AND actor IS NOT NULL AND assignee IS NULL)
          OR (action='restart_started' AND actor IS NULL AND playbook IS NOT DISTINCT FROM 'restart_worker'
             AND incident_id IS NULL AND assignee IS NULL)
          OR (action IN ('cache_recovered','cache_busy') AND actor IS NOT NULL
             AND playbook IS NOT DISTINCT FROM 'invalidate_cache' AND incident_id IS NULL AND assignee IS NULL)
          OR (action='checkpoint_claimed' AND actor IS NOT NULL
             AND playbook IS NOT DISTINCT FROM 'recover_checkpoint' AND incident_id IS NULL AND assignee IS NULL)
          OR (action='reconnect_started' AND actor IS NOT NULL
             AND playbook IS NOT DISTINCT FROM 'reconnect_feed' AND incident_id IS NULL AND assignee IS NULL))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
