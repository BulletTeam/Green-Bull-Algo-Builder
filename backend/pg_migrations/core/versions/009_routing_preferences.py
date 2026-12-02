"""Owner-scoped, non-executable routing preferences."""
from alembic import op
revision="core_009"
down_revision="core_008"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.routing_preferences(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        data_mode text NOT NULL CHECK(data_mode IN ('own','central_groww')),
        data_account_id uuid,
        backup_account_id uuid,
        execution_account_id uuid NOT NULL,
        revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
        CHECK((data_mode='own')=(data_account_id IS NOT NULL)),
        CHECK(data_account_id IS NULL OR backup_account_id IS NULL OR data_account_id<>backup_account_id),
        FOREIGN KEY(owner_id,data_account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id),
        FOREIGN KEY(owner_id,backup_account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id),
        FOREIGN KEY(owner_id,execution_account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
    )""")
    op.execute("REVOKE ALL ON gb_private.routing_preferences FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE ON gb_private.routing_preferences TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.routing_preferences ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.routing_preferences FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.routing_preferences TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
