"""Independent incident workflow and persisted recovery opt-outs."""
from alembic import op

revision = "core_092"
down_revision = "core_088"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_identity.guardian_incidents
        ADD COLUMN assigned_to uuid REFERENCES gb_identity.users(uid),
        ADD COLUMN workflow_resolved_at timestamptz,
        ADD COLUMN workflow_resolved_by uuid REFERENCES gb_identity.users(uid),
        ADD CONSTRAINT guardian_workflow_resolution_actor
          CHECK ((workflow_resolved_at IS NULL) = (workflow_resolved_by IS NULL))""")
    op.execute("""CREATE TABLE gb_identity.guardian_playbook_policy (
        playbook text PRIMARY KEY,
        enabled boolean NOT NULL DEFAULT false,
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        updated_by uuid REFERENCES gb_identity.users(uid),
        CONSTRAINT guardian_approved_playbook CHECK (playbook IN (
          'restart_worker','reconnect_feed','retry_idempotent_job',
          'resume_missing_data_fetch','invalidate_cache','recover_checkpoint'))
    )""")
    op.execute("""INSERT INTO gb_identity.guardian_playbook_policy (playbook)
                 VALUES ('restart_worker'),('reconnect_feed'),('retry_idempotent_job'),
                        ('resume_missing_data_fetch'),('invalidate_cache'),('recover_checkpoint')""")
    op.execute("""CREATE TABLE gb_identity.guardian_actions (
        event_id uuid PRIMARY KEY,
        actor uuid REFERENCES gb_identity.users(uid),
        action text NOT NULL,
        incident_id uuid REFERENCES gb_identity.guardian_incidents(incident_id),
        assignee uuid REFERENCES gb_identity.users(uid),
        playbook text REFERENCES gb_identity.guardian_playbook_policy(playbook),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CONSTRAINT guardian_action_scope CHECK (
          (action IN ('acknowledge','assign','resolve') AND incident_id IS NOT NULL
             AND playbook IS NULL AND actor IS NOT NULL AND (action='assign' OR assignee IS NULL))
          OR (action IN ('enable','disable') AND incident_id IS NULL
             AND playbook IS NOT NULL AND actor IS NOT NULL AND assignee IS NULL)
          OR (action='restart_started' AND actor IS NULL AND playbook IS NOT DISTINCT FROM 'restart_worker'
             AND incident_id IS NULL AND assignee IS NULL))
    )""")
    op.execute("CREATE INDEX guardian_action_recent ON gb_identity.guardian_actions(created_at DESC,event_id)")
    op.execute("REVOKE ALL ON gb_identity.guardian_actions FROM PUBLIC")
    op.execute("GRANT SELECT, INSERT ON gb_identity.guardian_actions TO gb_identity_runtime")
    op.execute("REVOKE ALL ON gb_identity.guardian_playbook_policy FROM PUBLIC")
    op.execute("GRANT SELECT, UPDATE(enabled,updated_at,updated_by) ON gb_identity.guardian_playbook_policy TO gb_identity_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
