"""Durable owner-scoped notices from committed strategy and broker evidence."""
from alembic import op

revision="core_027"
down_revision="core_026"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.notifications(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        event_id text NOT NULL CHECK(length(event_id) BETWEEN 1 AND 160),
        category text NOT NULL CHECK(category IN ('strategy','order')),
        severity text NOT NULL CHECK(severity IN ('info','warning','critical')),
        execution_mode text NOT NULL CHECK(execution_mode IN ('paper','live')),
        run_id uuid,
        message text NOT NULL CHECK(length(message) BETWEEN 1 AND 256),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        read_at timestamptz,
        PRIMARY KEY(owner_id,event_id)
    )""")
    op.execute("CREATE INDEX notification_recent ON gb_private.notifications(owner_id,recorded_at DESC,event_id DESC)")
    op.execute("CREATE INDEX notification_unread ON gb_private.notifications(owner_id) WHERE read_at IS NULL")
    op.execute("REVOKE ALL ON gb_private.notifications FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.notifications TO gb_core_runtime")
    op.execute("GRANT UPDATE(read_at) ON gb_private.notifications TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.notifications ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.notifications FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.notifications TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("""CREATE FUNCTION gb_private.notify_strategy_state() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF TG_OP='UPDATE' THEN
          IF (OLD.status,OLD.stop_requested) IS NOT DISTINCT FROM (NEW.status,NEW.stop_requested) THEN
            RETURN NEW;
          END IF;
        END IF;
        INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,run_id,message)
        VALUES(NEW.owner_id,'run:'||NEW.run_id::text||':'||NEW.version::text||':'||NEW.status||':'||NEW.stop_requested::text,
          'strategy',CASE WHEN NEW.status='error' THEN 'critical' WHEN NEW.status='interrupted' THEN 'warning' ELSE 'info' END,
          NEW.execution_mode,NEW.run_id,'Strategy checkpoint: '||NEW.status||
          CASE WHEN NEW.stop_requested THEN ' (stop requested)' ELSE '' END)
        ON CONFLICT DO NOTHING;
        RETURN NEW;
      END $$""")
    op.execute("""CREATE TRIGGER notify_strategy_state AFTER INSERT OR UPDATE OF status,stop_requested
      ON gb_private.strategy_runs FOR EACH ROW EXECUTE FUNCTION gb_private.notify_strategy_state()""")
    op.execute("""CREATE FUNCTION gb_private.notify_broker_observation() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      DECLARE prior jsonb; linked_run uuid; observed_state text;
      BEGIN
        observed_state:=NEW.observation->>'state';
        IF observed_state IS NULL OR observed_state NOT IN ('accepted','partially_filled','partial','filled','cancelled','rejected','unknown') THEN
          RETURN NEW;
        END IF;
        SELECT observation INTO prior FROM gb_private.broker_order_observations
          WHERE owner_id=NEW.owner_id AND binding_id=NEW.binding_id AND version<NEW.version
          ORDER BY version DESC LIMIT 1;
        IF prior IS NOT NULL AND (prior->'state',prior->'filled_quantity') IS NOT DISTINCT FROM
          (NEW.observation->'state',NEW.observation->'filled_quantity') THEN RETURN NEW; END IF;
        SELECT run_id INTO linked_run FROM gb_private.broker_run_attempts
          WHERE owner_id=NEW.owner_id AND attempt_id=NEW.binding_id;
        INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,run_id,message,recorded_at)
        VALUES(NEW.owner_id,'order:'||NEW.binding_id::text||':'||NEW.version::text,'order',
          CASE WHEN observed_state='unknown' THEN 'critical' WHEN observed_state='rejected' THEN 'warning' ELSE 'info' END,
          'live',linked_run,'Verified broker observation: '||observed_state,NEW.recorded_at)
        ON CONFLICT DO NOTHING;
        RETURN NEW;
      END $$""")
    op.execute("""CREATE TRIGGER notify_broker_observation AFTER INSERT ON gb_private.broker_order_observations
      FOR EACH ROW EXECUTE FUNCTION gb_private.notify_broker_observation()""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
