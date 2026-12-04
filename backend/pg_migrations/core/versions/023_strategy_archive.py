"""Archive immutable saved strategy revisions without erasing run evidence."""
from alembic import op
revision="core_023"
down_revision="core_022"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE gb_private.strategy_library ADD COLUMN archived_at timestamptz")
    op.execute("ALTER TABLE gb_private.strategy_library ADD CONSTRAINT archived_library_private CHECK (archived_at IS NULL OR NOT is_public)")
    op.execute("GRANT UPDATE(archived_at) ON gb_private.strategy_library TO gb_core_runtime")
    op.execute("""ALTER POLICY library_insert ON gb_private.strategy_library
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid
                   AND NOT is_public AND visibility_revision=1 AND archived_at IS NULL)""")
    op.execute("""CREATE FUNCTION gb_private.guard_archived_strategy() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
            IF OLD.archived_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'archived strategy revision is immutable';
            END IF;
            RETURN NEW;
        END;
        $$""")
    op.execute("""CREATE TRIGGER guard_archived_strategy BEFORE UPDATE ON gb_private.strategy_library
        FOR EACH ROW EXECUTE FUNCTION gb_private.guard_archived_strategy()""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
