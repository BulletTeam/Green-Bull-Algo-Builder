"""Immutable project artifact revisions and exact recipient grants; additive schema, not execution authorization."""
from alembic import op
revision="core_036"
down_revision="core_035"
branch_labels=None
depends_on=None

def _scope(table,update=()):
    name="gb_private."+table
    actor="nullif(current_setting('gb.user_id',true),'')::uuid"
    op.execute("REVOKE ALL ON "+name+" FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON "+name+" TO gb_core_runtime")
    if update:op.execute("GRANT UPDATE("+",".join(update)+") ON "+name+" TO gb_core_runtime")
    op.execute("ALTER TABLE "+name+" ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE "+name+" FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY scoped_owner ON "+name+" TO gb_core_runtime "
               +f"USING(owner_id={actor}) WITH CHECK(owner_id={actor})")

def upgrade():
    op.execute("""CREATE TABLE gb_private.research_artifacts(
        owner_id uuid NOT NULL,
        project_id uuid NOT NULL,
        artifact_id uuid NOT NULL,
        revision bigint NOT NULL CHECK(revision>0),
        kind text NOT NULL CHECK(kind IN ('notebook','sheet','dataset','scenario','checkpoint')),
        name text NOT NULL CHECK(char_length(name) BETWEEN 1 AND 100),
        project_revision bigint NOT NULL CHECK(project_revision>0),
        source_report_id uuid,
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object' AND octet_length(payload::text)<=524288),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,project_id,artifact_id,revision),
        FOREIGN KEY(owner_id,project_id) REFERENCES gb_private.lab_projects(owner_id,project_id),
        FOREIGN KEY(owner_id,source_report_id) REFERENCES gb_private.research_library(owner_id,report_id)
    )""")
    _scope("research_artifacts")
    op.execute("CREATE INDEX research_artifacts_recent ON gb_private.research_artifacts(owner_id,project_id,created_at DESC)")
    op.execute("""CREATE TABLE gb_private.research_artifact_grants(
        grant_id uuid PRIMARY KEY,
        owner_id uuid NOT NULL,
        project_id uuid NOT NULL,
        artifact_id uuid NOT NULL,
        revision bigint NOT NULL,
        recipient_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        expires_at timestamptz NOT NULL,
        revoked_at timestamptz,
        FOREIGN KEY(owner_id,project_id,artifact_id,revision)
          REFERENCES gb_private.research_artifacts(owner_id,project_id,artifact_id,revision),
        CHECK(owner_id<>recipient_id),
        CHECK(expires_at>created_at AND expires_at<=created_at+interval '24 hours')
    )""")
    op.execute("REVOKE ALL ON gb_private.research_artifact_grants FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.research_artifact_grants TO gb_core_runtime")
    op.execute("GRANT UPDATE(revoked_at) ON gb_private.research_artifact_grants TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.research_artifact_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.research_artifact_grants FORCE ROW LEVEL SECURITY")
    actor="nullif(current_setting('gb.user_id',true),'')::uuid"
    op.execute(f"""CREATE POLICY artifact_grant_read ON gb_private.research_artifact_grants
        FOR SELECT TO gb_core_runtime USING(owner_id={actor} OR recipient_id={actor})""")
    op.execute(f"""CREATE POLICY artifact_grant_create ON gb_private.research_artifact_grants
        FOR INSERT TO gb_core_runtime WITH CHECK(owner_id={actor} AND revoked_at IS NULL)""")
    op.execute(f"""CREATE POLICY artifact_grant_revoke ON gb_private.research_artifact_grants
        FOR UPDATE TO gb_core_runtime USING(owner_id={actor} AND revoked_at IS NULL)
        WITH CHECK(owner_id={actor} AND revoked_at IS NOT NULL)""")
    op.execute("CREATE INDEX artifact_grant_recipient ON gb_private.research_artifact_grants(recipient_id,expires_at) WHERE revoked_at IS NULL")
    op.execute(f"""CREATE POLICY artifact_recipient_read ON gb_private.research_artifacts
        FOR SELECT TO gb_core_runtime USING(EXISTS(
            SELECT 1 FROM gb_private.research_artifact_grants g
            WHERE g.owner_id=research_artifacts.owner_id AND g.project_id=research_artifacts.project_id
              AND g.artifact_id=research_artifacts.artifact_id AND g.revision=research_artifacts.revision
              AND g.recipient_id={actor} AND g.revoked_at IS NULL AND g.expires_at>statement_timestamp()
        ))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
