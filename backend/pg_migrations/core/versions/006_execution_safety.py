"""Account-scoped risk preview policy and sticky emergency latch."""
from alembic import op
revision="core_006"
down_revision="core_005"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.execution_safety(
      owner_id uuid NOT NULL, account_id uuid NOT NULL,
      max_quantity integer CHECK(max_quantity BETWEEN 1 AND 999999999),
      max_gross numeric(20,6) CHECK(max_gross>0 AND max_gross<'Infinity'::numeric),
      emergency_latched boolean NOT NULL DEFAULT false,
      updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      PRIMARY KEY(owner_id,account_id),
      FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id),
      CHECK((max_quantity IS NULL)=(max_gross IS NULL))
    )""")
    op.execute("REVOKE ALL ON gb_private.execution_safety FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE(max_quantity,max_gross,emergency_latched,updated_at) ON gb_private.execution_safety TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.execution_safety ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.execution_safety FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.execution_safety TO gb_core_runtime
      USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("""CREATE FUNCTION gb_private.keep_emergency_latched() RETURNS trigger LANGUAGE plpgsql
      SET search_path=pg_catalog AS $$
      BEGIN
        IF OLD.emergency_latched AND NOT NEW.emergency_latched THEN
          RAISE EXCEPTION 'Emergency latch cannot be cleared by runtime';
        END IF;
        RETURN NEW;
      END;
      $$""")
    op.execute("""CREATE TRIGGER keep_emergency_latched BEFORE UPDATE ON gb_private.execution_safety
      FOR EACH ROW EXECUTE FUNCTION gb_private.keep_emergency_latched()""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
