
"""Owner-private Strategy Library folders and reversible archive restore."""
from alembic import op

revision = "core_101"
down_revision = "core_100"
branch_labels = None
depends_on = None

OWNER = "nullif(current_setting('gb.user_id',true),'')::uuid"

def upgrade():
    op.execute("""ALTER TABLE gb_private.strategy_library
        ADD CONSTRAINT strategy_library_owner_strategy UNIQUE(owner_id,strategy_id)""")
    op.execute("""CREATE TABLE gb_private.strategy_library_folders (
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        folder_id uuid NOT NULL,
        name text NOT NULL CHECK (length(name) >= 1 AND length(name) <= 80 AND name=btrim(name)),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,folder_id)
    )""")
    op.execute("""CREATE UNIQUE INDEX strategy_library_folder_names
        ON gb_private.strategy_library_folders(owner_id,lower(name))""")
    op.execute("""CREATE TABLE gb_private.strategy_library_organization (
        owner_id uuid NOT NULL,
        strategy_id uuid NOT NULL,
        folder_id uuid,
        pinned boolean NOT NULL DEFAULT false,
        note text NOT NULL DEFAULT '' CHECK (length(note)<=500),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,strategy_id),
        FOREIGN KEY(owner_id,strategy_id) REFERENCES gb_private.strategy_library(owner_id,strategy_id),
        FOREIGN KEY(owner_id,folder_id) REFERENCES gb_private.strategy_library_folders(owner_id,folder_id)
    )""")
    op.execute("""CREATE INDEX strategy_library_organization_folder
        ON gb_private.strategy_library_organization(owner_id,folder_id) WHERE folder_id IS NOT NULL""")
    op.execute("""ALTER TABLE gb_private.strategy_library
        ADD CONSTRAINT strategy_library_owner_revision UNIQUE(owner_id,strategy_id,revision_hash)""")
    op.execute("""CREATE TABLE gb_private.strategy_library_backtest_summary (
        owner_id uuid NOT NULL,
        strategy_id uuid NOT NULL,
        revision_hash text NOT NULL,
        dataset_hash text NOT NULL CHECK (dataset_hash ~ '^[0-9a-f]{64}$'),
        first_day date NOT NULL,
        last_day date NOT NULL CHECK (last_day>=first_day),
        net_pnl numeric(24,4) NOT NULL,
        max_drawdown numeric(24,4) NOT NULL CHECK (max_drawdown>=0),
        win_rate numeric(8,4) CHECK (win_rate BETWEEN 0 AND 100),
        trades integer NOT NULL CHECK (trades BETWEEN 0 AND 10000000),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,strategy_id),
        FOREIGN KEY(owner_id,strategy_id,revision_hash)
            REFERENCES gb_private.strategy_library(owner_id,strategy_id,revision_hash),
        CHECK ((trades=0)=(win_rate IS NULL))
    )""")
    for short in ("strategy_library_folders","strategy_library_organization","strategy_library_backtest_summary"):
        table = "gb_private."+short
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {short}_scope ON {table} FOR ALL TO gb_core_runtime
            USING(owner_id={OWNER}) WITH CHECK(owner_id={OWNER})""")
        op.execute(f"GRANT SELECT,INSERT ON {table} TO gb_core_runtime")
    op.execute("""GRANT UPDATE(name,updated_at),DELETE
        ON gb_private.strategy_library_folders TO gb_core_runtime""")
    op.execute("""GRANT UPDATE(folder_id,pinned,note,updated_at)
        ON gb_private.strategy_library_organization TO gb_core_runtime""")
    op.execute("""GRANT UPDATE(dataset_hash,first_day,last_day,net_pnl,max_drawdown,win_rate,trades,recorded_at)
        ON gb_private.strategy_library_backtest_summary TO gb_core_runtime""")
    op.execute("""CREATE OR REPLACE FUNCTION gb_private.guard_archived_strategy() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
            IF OLD.archived_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
                IF NEW.archived_at IS NOT NULL OR NEW.is_public OR
                    NEW.visibility_revision::bigint <> OLD.visibility_revision::bigint + 1 OR
                    (to_jsonb(NEW)-ARRAY['archived_at','visibility_revision']) IS DISTINCT FROM
                    (to_jsonb(OLD)-ARRAY['archived_at','visibility_revision']) THEN
                    RAISE EXCEPTION 'archived strategy revision is immutable';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
