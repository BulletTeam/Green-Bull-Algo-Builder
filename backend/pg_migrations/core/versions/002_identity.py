"""Persistent login throttling, identity audit and invite lookup."""
from alembic import op

revision="core_002"
down_revision="core_001"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_identity.attempts (
        key text PRIMARY KEY CHECK (length(key)=64),
        bucket bigint NOT NULL,
        count integer NOT NULL CHECK (count>0)
    )""")
    op.execute("""CREATE TABLE gb_identity.audit (
        event_id uuid PRIMARY KEY,
        actor uuid REFERENCES gb_identity.users(uid),
        action text NOT NULL CHECK(action IN ('owner_created','invite_created','signup','login','logout','logout_all','deactivate')),
        target text,
        created_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("CREATE INDEX identity_audit_time ON gb_identity.audit(created_at DESC)")
    op.execute("CREATE INDEX invites_username ON gb_identity.invites(username)")
    op.execute("REVOKE ALL ON gb_identity.attempts, gb_identity.audit FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON gb_identity.attempts TO gb_identity_runtime")
    op.execute("GRANT INSERT,SELECT ON gb_identity.audit TO gb_identity_runtime")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
