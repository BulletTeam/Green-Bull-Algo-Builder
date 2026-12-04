"""Recipient-bound, expiring, read-only Live run diagnostic grants."""
from alembic import op
revision="core_021"
down_revision="core_020"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.run_diagnostic_shares(
        share_id uuid PRIMARY KEY,
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        recipient_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        code_digest bytea NOT NULL UNIQUE CHECK(octet_length(code_digest)=32),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        expires_at timestamptz NOT NULL,
        revoked_at timestamptz,
        UNIQUE(share_id,recipient_id),
        FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.strategy_runs(owner_id,run_id),
        CHECK(owner_id<>recipient_id),
        CHECK(expires_at>created_at AND expires_at<=created_at+interval '24 hours')
    )""")
    op.execute("CREATE INDEX run_diagnostic_owner ON gb_private.run_diagnostic_shares(owner_id,run_id)")
    op.execute("CREATE INDEX run_diagnostic_recipient ON gb_private.run_diagnostic_shares(recipient_id,expires_at)")
    op.execute("""CREATE TABLE gb_private.run_diagnostic_imports(
        share_id uuid NOT NULL, recipient_id uuid NOT NULL,
        imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(share_id,recipient_id),
        FOREIGN KEY(share_id,recipient_id) REFERENCES gb_private.run_diagnostic_shares(share_id,recipient_id)
    )""")
    for table in ("run_diagnostic_shares","run_diagnostic_imports"):
        op.execute(f"REVOKE ALL ON gb_private.{table} FROM PUBLIC")
        op.execute(f"GRANT SELECT,INSERT ON gb_private.{table} TO gb_core_runtime")
        op.execute(f"ALTER TABLE gb_private.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE gb_private.{table} FORCE ROW LEVEL SECURITY")
    op.execute("GRANT UPDATE(revoked_at) ON gb_private.run_diagnostic_shares TO gb_core_runtime")
    actor="nullif(current_setting('gb.user_id',true),'')::uuid"
    op.execute(f"""CREATE POLICY share_read ON gb_private.run_diagnostic_shares FOR SELECT TO gb_core_runtime
        USING(owner_id={actor} OR recipient_id={actor})""")
    op.execute(f"""CREATE POLICY share_create ON gb_private.run_diagnostic_shares FOR INSERT TO gb_core_runtime
        WITH CHECK(owner_id={actor} AND revoked_at IS NULL)""")
    op.execute(f"""CREATE POLICY share_revoke ON gb_private.run_diagnostic_shares FOR UPDATE TO gb_core_runtime
        USING(owner_id={actor} AND revoked_at IS NULL)
        WITH CHECK(owner_id={actor} AND revoked_at IS NOT NULL)""")
    op.execute(f"""CREATE POLICY imports_recipient ON gb_private.run_diagnostic_imports TO gb_core_runtime
        USING(recipient_id={actor}) WITH CHECK(recipient_id={actor})""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
