"""Owner-scoped, single-use Kotak recovery authority ledger. No execution hook."""
from alembic import op

revision = "core_112"
down_revision = "core_111"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.kotak_recovery_grants(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        account_id uuid NOT NULL,
        execution_mode text NOT NULL DEFAULT 'live' CHECK(execution_mode='live'),
        strategy_id uuid NOT NULL,
        strategy_revision text NOT NULL CHECK(strategy_revision ~ '^[0-9a-f]{64}$'),
        grant_id uuid NOT NULL UNIQUE,
        build_revision text NOT NULL CHECK(build_revision ~ '^[0-9a-f]{40}$'),
        permit_hash text NOT NULL CHECK(permit_hash ~ '^[0-9a-f]{64}$'),
        entry_hash text NOT NULL CHECK(entry_hash ~ '^[0-9a-f]{64}$'),
        mapping_hash text NOT NULL CHECK(mapping_hash ~ '^[0-9a-f]{64}$'),
        issued_at timestamptz NOT NULL,
        entry_until timestamptz NOT NULL,
        recover_until timestamptz NOT NULL,
        CHECK(issued_at < entry_until AND entry_until < recover_until),
        CHECK(entry_until-issued_at <= interval '15 minutes'),
        CHECK(recover_until-issued_at <= interval '8 hours'),
        PRIMARY KEY(owner_id,run_id),
        FOREIGN KEY(owner_id,run_id,account_id,execution_mode)
            REFERENCES gb_private.strategy_runs(owner_id,run_id,execution_account_id,execution_mode)
    )""")
    op.execute("""CREATE TABLE gb_private.kotak_recovery_grant_terminal(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        reason text NOT NULL CHECK(reason IN ('revoked','verified_flat')),
        closed_at timestamptz NOT NULL,
        PRIMARY KEY(owner_id,run_id),
        FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.kotak_recovery_grants(owner_id,run_id)
    )""")
    owner="owner_id=nullif(current_setting('gb.user_id',true),'')::uuid"
    for name in ("kotak_recovery_grants","kotak_recovery_grant_terminal"):
        table="gb_private."+name
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
        op.execute(f"GRANT SELECT, INSERT ON {table} TO gb_core_runtime")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_read ON {table} FOR SELECT TO gb_core_runtime USING ({owner})")
        scope=owner
        if name=="kotak_recovery_grants":
            scope+=""" AND EXISTS(SELECT 1 FROM gb_private.strategy_runs r
                WHERE r.owner_id=kotak_recovery_grants.owner_id
                    AND r.run_id=kotak_recovery_grants.run_id
                    AND r.strategy_id=kotak_recovery_grants.strategy_id
                    AND r.strategy_revision=kotak_recovery_grants.strategy_revision
                    AND r.execution_mode='live' AND r.status='running' AND NOT r.stop_requested
                    AND r.snapshot->>'source'='live_supervisor'
                    AND r.snapshot->>'_certified_execution_provider'='kotak')
                AND NOT EXISTS(SELECT 1 FROM gb_private.broker_run_attempts a
                  WHERE a.owner_id=kotak_recovery_grants.owner_id
                    AND a.run_id=kotak_recovery_grants.run_id)"""
        op.execute(f"CREATE POLICY owner_insert ON {table} FOR INSERT TO gb_core_runtime WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
