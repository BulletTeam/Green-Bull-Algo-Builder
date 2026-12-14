"""Optional one-row private navigation checkpoint; not a browsing history."""
from alembic import op

revision = "core_097"
down_revision = "core_069"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.quant_view_state(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid) ON DELETE CASCADE,
        view_key uuid NOT NULL,
        revision bigint NOT NULL CONSTRAINT quant_view_state_revision_check CHECK(revision BETWEEN 1 AND 9007199254740991),
        state jsonb NOT NULL CONSTRAINT quant_view_state_state_check CHECK(
            jsonb_typeof(state)='object' AND octet_length(state::text)<=512
            AND state ?& ARRAY['page','chart']
            AND state - ARRAY['page','chart'] = '{}'::jsonb),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,view_key)
    )""")
    op.execute("REVOKE ALL ON gb_private.quant_view_state FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE ON gb_private.quant_view_state TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.quant_view_state ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.quant_view_state FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.quant_view_state TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
