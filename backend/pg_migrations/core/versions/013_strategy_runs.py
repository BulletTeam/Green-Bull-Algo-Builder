"""Add authoritative owner-scoped checkpoints for bound strategy workers.
Existing legacy archives are untouched. Paper only until live is certified.
"""
from alembic import op
revision="core_013"
down_revision="core_012"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.strategy_runs(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        run_id uuid NOT NULL,
        strategy_id uuid NOT NULL,
        strategy_revision text NOT NULL CHECK(strategy_revision ~ '^[0-9a-f]{64}$'),
        execution_mode text NOT NULL CHECK(execution_mode='paper'),
        instrument text NOT NULL CHECK(instrument IN ('N50','BN','SEN')),
        data_account_id uuid NOT NULL,
        backup_account_id uuid,
        execution_account_id uuid NOT NULL,
        route_binding jsonb NOT NULL CHECK(jsonb_typeof(route_binding)='object'),
        dataset_digest text NOT NULL CHECK(dataset_digest ~ '^[0-9a-f]{64}$'),
        snapshot jsonb NOT NULL CHECK(jsonb_typeof(snapshot)='object' AND
            COALESCE(snapshot->'live_orders_enabled'='false'::jsonb,false)),
        status text NOT NULL CHECK(status IN ('running','done','stopped','interrupted','error')),
        version bigint NOT NULL DEFAULT 1 CHECK(version>0),
        stop_requested boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,run_id),
        FOREIGN KEY(owner_id,data_account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id),
        FOREIGN KEY(owner_id,backup_account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id),
        FOREIGN KEY(owner_id,execution_account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
    )""")
    op.execute("CREATE UNIQUE INDEX strategy_one_active_paper ON gb_private.strategy_runs(owner_id) WHERE status='running'")
    op.execute("REVOKE ALL ON gb_private.strategy_runs FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.strategy_runs TO gb_core_runtime")
    op.execute("GRANT UPDATE(snapshot,status,version,stop_requested,updated_at) ON gb_private.strategy_runs TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.strategy_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.strategy_runs FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.strategy_runs TO gb_core_runtime
      USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
