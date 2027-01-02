"""Durable local-never-dispatched entry retirement; no broker terminal fabrication."""
from alembic import op

revision = "core_113"
down_revision = "core_112"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.broker_unsubmitted_attempts(
        owner_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        reason text NOT NULL CHECK(reason='stopped_before_dispatch'),
        retired_at timestamptz NOT NULL,
        PRIMARY KEY(owner_id,attempt_id),
        FOREIGN KEY(owner_id,attempt_id) REFERENCES gb_private.broker_run_attempts(owner_id,attempt_id)
    )""")
    table="gb_private.broker_unsubmitted_attempts"
    op.execute(f"REVOKE ALL ON {table} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
    op.execute(f"GRANT SELECT, INSERT ON {table} TO gb_core_runtime")
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    scope="owner_id=nullif(current_setting('gb.user_id',true),'')::uuid"
    op.execute(f"CREATE POLICY owner_read ON {table} FOR SELECT TO gb_core_runtime USING ({scope})")
    op.execute(f"CREATE POLICY owner_insert ON {table} FOR INSERT TO gb_core_runtime WITH CHECK ({scope})")
    # The same lock key is used by _observed_scope in every existing lifecycle
    # read/claim. The database enforces the race even for direct SQL on the
    # core role; read-committed is mandatory for fresh post-lock visibility.
    op.execute("""CREATE FUNCTION gb_private.kotak_unsubmitted_entry_lock(p_owner uuid)
      RETURNS void LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $lock$
      BEGIN
        IF p_owner IS NULL OR p_owner IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
        THEN RAISE EXCEPTION 'invalid unsubmitted attempt owner' USING ERRCODE='42501'; END IF;
        IF current_setting('transaction_isolation')<>'read committed'
        THEN RAISE EXCEPTION 'unsubmitted retirement requires read committed' USING ERRCODE='22023'; END IF;
        PERFORM pg_advisory_xact_lock(hashtextextended('intent:'||p_owner::text,0));
      END;
      $lock$""")
    op.execute("""CREATE FUNCTION gb_private.kotak_unsubmitted_insert_guard()
      RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $guard$
      BEGIN
        PERFORM gb_private.kotak_unsubmitted_entry_lock(NEW.owner_id);
        IF NOT EXISTS(SELECT 1 FROM gb_private.broker_run_attempts a
              JOIN gb_private.strategy_runs r ON r.owner_id=a.owner_id AND r.run_id=a.run_id
              WHERE a.owner_id=NEW.owner_id AND a.attempt_id=NEW.attempt_id AND a.event_index=0
                AND r.execution_mode='live' AND r.status='running' AND r.stop_requested
                AND r.snapshot->>'source'='live_supervisor'
                AND r.snapshot->>'_certified_execution_provider'='kotak'
                AND r.route_binding->'providers'->>'execution_account_id'='kotak')
          OR EXISTS(SELECT 1 FROM gb_private.broker_dispatch_claims d
              WHERE d.owner_id=NEW.owner_id AND d.attempt_id=NEW.attempt_id)
          OR EXISTS(SELECT 1 FROM gb_private.broker_dispatch_outcomes d
              WHERE d.owner_id=NEW.owner_id AND d.attempt_id=NEW.attempt_id)
          OR EXISTS(SELECT 1 FROM gb_private.broker_order_bindings b
              JOIN gb_private.broker_run_attempts a ON a.owner_id=b.owner_id AND a.attempt_id=NEW.attempt_id
              WHERE b.owner_id=NEW.owner_id AND (b.binding_id=NEW.attempt_id OR
                (b.account_id=a.account_id AND b.session_day=a.session_day AND b.order_reference=a.order_reference)))
          OR EXISTS(SELECT 1 FROM gb_private.broker_order_observations o
              WHERE o.owner_id=NEW.owner_id AND o.binding_id=NEW.attempt_id)
        THEN RAISE EXCEPTION 'unsubmitted retirement not proven' USING ERRCODE='GB015'; END IF;
        RETURN NEW;
      END;
      $guard$""")
    op.execute("""CREATE TRIGGER kotak_unsubmitted_insert_guard BEFORE INSERT ON gb_private.broker_unsubmitted_attempts
      FOR EACH ROW EXECUTE FUNCTION gb_private.kotak_unsubmitted_insert_guard()""")
    # Only rows belonging to an actual, immutable Kotak run route need this
    # additional check. Existing Paper/non-Kotak and observation binding paths
    # preserve their existing semantics. Never give this trigger send authority.
    op.execute("""CREATE FUNCTION gb_private.kotak_no_retired_attempt(p_owner uuid,p_attempt uuid)
      RETURNS void LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $fence$
      BEGIN
        IF EXISTS(SELECT 1 FROM gb_private.broker_run_attempts a
            JOIN gb_private.strategy_runs r ON r.owner_id=a.owner_id AND r.run_id=a.run_id
            WHERE a.owner_id=p_owner AND a.attempt_id=p_attempt
              AND r.route_binding->'providers'->>'execution_account_id'='kotak')
        THEN
          PERFORM gb_private.kotak_unsubmitted_entry_lock(p_owner);
          IF EXISTS(SELECT 1 FROM gb_private.broker_unsubmitted_attempts t
              WHERE t.owner_id=p_owner AND t.attempt_id=p_attempt)
          THEN RAISE EXCEPTION 'local attempt retired before dispatch' USING ERRCODE='GB015'; END IF;
        END IF;
      END;
      $fence$""")
    op.execute("""CREATE FUNCTION gb_private.kotak_claim_not_retired()
      RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $claim$
      BEGIN
        PERFORM gb_private.kotak_no_retired_attempt(NEW.owner_id,NEW.attempt_id);
        RETURN NEW;
      END;
      $claim$""")
    op.execute("""CREATE FUNCTION gb_private.kotak_binding_not_retired()
      RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $binding$
      DECLARE original_attempt uuid;
      BEGIN
        PERFORM gb_private.kotak_no_retired_attempt(NEW.owner_id,NEW.binding_id);
        SELECT a.attempt_id INTO original_attempt FROM gb_private.broker_run_attempts a
            WHERE a.owner_id=NEW.owner_id AND a.account_id=NEW.account_id
                AND a.session_day=NEW.session_day AND a.order_reference=NEW.order_reference;
        IF FOUND AND original_attempt<>NEW.binding_id THEN
            PERFORM gb_private.kotak_no_retired_attempt(NEW.owner_id,original_attempt);
        END IF;
        RETURN NEW;
      END;
      $binding$""")
    op.execute("""CREATE TRIGGER kotak_claim_not_retired BEFORE INSERT ON gb_private.broker_dispatch_claims
      FOR EACH ROW EXECUTE FUNCTION gb_private.kotak_claim_not_retired()""")
    op.execute("""CREATE TRIGGER kotak_binding_not_retired BEFORE INSERT ON gb_private.broker_order_bindings
      FOR EACH ROW EXECUTE FUNCTION gb_private.kotak_binding_not_retired()""")
    for name,args in (("kotak_unsubmitted_entry_lock","uuid"),("kotak_no_retired_attempt","uuid,uuid"),
                      ("kotak_unsubmitted_insert_guard",""),("kotak_claim_not_retired",""),("kotak_binding_not_retired","")):
        op.execute(f"REVOKE ALL ON FUNCTION gb_private.{name}({args}) FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION gb_private.{name}({args}) TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
