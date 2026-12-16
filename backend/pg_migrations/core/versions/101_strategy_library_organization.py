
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
        name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80 AND name=btrim(name)),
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
    for short in ("strategy_library_folders","strategy_library_organization"):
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
