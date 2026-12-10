"""Explicit recipient-bound, expiring read-only grants for immutable research."""
from alembic import op
revision="core_035"
down_revision="core_034"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.research_shares(
        share_id uuid PRIMARY KEY,
        owner_id uuid NOT NULL,
        report_id uuid NOT NULL,
        recipient_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        expires_at timestamptz NOT NULL,
        revoked_at timestamptz,
        FOREIGN KEY(owner_id,report_id) REFERENCES gb_private.research_library(owner_id,report_id),
        CHECK(owner_id<>recipient_id),
        CHECK(expires_at>created_at AND expires_at<=created_at+interval '24 hours')
    )""")
    op.execute("CREATE INDEX research_shares_owner ON gb_private.research_shares(owner_id,created_at)")
    op.execute("CREATE INDEX research_shares_recipient ON gb_private.research_shares(recipient_id,expires_at)")
    op.execute("REVOKE ALL ON gb_private.research_shares FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.research_shares TO gb_core_runtime")
    op.execute("GRANT UPDATE(revoked_at) ON gb_private.research_shares TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.research_shares ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.research_shares FORCE ROW LEVEL SECURITY")
    actor="nullif(current_setting('gb.user_id',true),'')::uuid"
    op.execute(f"""CREATE POLICY research_grant_read ON gb_private.research_shares FOR SELECT TO gb_core_runtime
        USING(owner_id={actor} OR recipient_id={actor})""")
    op.execute(f"""CREATE POLICY research_grant_create ON gb_private.research_shares FOR INSERT TO gb_core_runtime
        WITH CHECK(owner_id={actor} AND revoked_at IS NULL)""")
    op.execute(f"""CREATE POLICY research_grant_revoke ON gb_private.research_shares FOR UPDATE TO gb_core_runtime
        USING(owner_id={actor} AND revoked_at IS NULL)
        WITH CHECK(owner_id={actor} AND revoked_at IS NOT NULL)""")
    op.execute(f"""CREATE POLICY research_recipient_read ON gb_private.research_library FOR SELECT TO gb_core_runtime
        USING(EXISTS(SELECT 1 FROM gb_private.research_shares s
          WHERE s.owner_id=research_library.owner_id AND s.report_id=research_library.report_id
          AND s.recipient_id={actor} AND s.revoked_at IS NULL AND s.expires_at>statement_timestamp()))""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
