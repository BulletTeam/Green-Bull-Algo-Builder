"""One immutable Kotak wire-consumption fence, separate from broker outcomes."""
from alembic import op

revision="core_115"
down_revision="core_114"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE gb_private.kotak_wire_consumptions(
      owner_id uuid NOT NULL,run_id uuid NOT NULL,account_id uuid NOT NULL,
      attempt_id uuid NOT NULL,claim_id uuid NOT NULL,
      action text NOT NULL CHECK(action IN ('submit','cancel')),
      recovery_only boolean NOT NULL,consumed_at timestamptz NOT NULL,
      CHECK(action='submit' OR recovery_only),
      PRIMARY KEY(owner_id,attempt_id,action),
      UNIQUE(owner_id,claim_id,action),
      FOREIGN KEY(owner_id,attempt_id) REFERENCES gb_private.broker_run_attempts(owner_id,attempt_id),
      FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.kotak_recovery_grants(owner_id,run_id)
    )""")
    table="gb_private.kotak_wire_consumptions"
    scope="owner_id=nullif(current_setting('gb.user_id',true),'')::uuid"
    op.execute(f"REVOKE ALL ON {table} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
    op.execute(f"GRANT SELECT,INSERT ON {table} TO gb_core_runtime")
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY owner_read ON {table} FOR SELECT TO gb_core_runtime USING ({scope})")
    op.execute(f"CREATE POLICY owner_insert ON {table} FOR INSERT TO gb_core_runtime WITH CHECK ({scope})")
    op.execute("""CREATE FUNCTION gb_private.kotak_wire_consumption_guard()
    RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $f$
    DECLARE claimed timestamptz; cancel_record jsonb; event_no integer;
    BEGIN
      PERFORM gb_private.kotak_unsubmitted_entry_lock(NEW.owner_id);
      SELECT a.event_index,r.snapshot->'_live_cancel_journal'->(NEW.attempt_id::text)
        INTO event_no,cancel_record
        FROM gb_private.broker_run_attempts a
        JOIN gb_private.strategy_runs r ON r.owner_id=a.owner_id AND r.run_id=a.run_id
        JOIN gb_private.kotak_recovery_grants g ON g.owner_id=r.owner_id AND g.run_id=r.run_id
        JOIN gb_private.kotak_recovery_horizons h ON h.owner_id=g.owner_id AND h.run_id=g.run_id
        WHERE a.owner_id=NEW.owner_id AND a.attempt_id=NEW.attempt_id
          AND a.account_id=NEW.account_id AND a.run_id=NEW.run_id
          AND r.execution_account_id=NEW.account_id AND g.account_id=NEW.account_id
          AND r.status='running' AND r.execution_mode='live'
          AND r.snapshot->>'source'='live_supervisor'
          AND r.snapshot->>'_certified_execution_provider'='kotak'
          AND r.route_binding->'providers'->>'execution_account_id'='kotak'
          AND NEW.consumed_at>=g.issued_at
          AND NEW.consumed_at+interval '5 seconds'<g.recover_until
          AND NEW.consumed_at+interval '5 seconds'<h.broker_cutoff_at
          AND NOT EXISTS(SELECT 1 FROM gb_private.kotak_recovery_grant_terminal x
              WHERE x.owner_id=g.owner_id AND x.run_id=g.run_id)
          AND ((NEW.recovery_only AND (NEW.action='cancel' OR r.stop_requested
              OR NEW.consumed_at+interval '5 seconds'<g.entry_until))
            OR (NOT NEW.recovery_only AND NOT r.stop_requested
              AND NEW.consumed_at+interval '5 seconds'<g.entry_until));
      IF NOT FOUND THEN RAISE EXCEPTION 'wire claim scope unavailable' USING ERRCODE='GB017'; END IF;
      IF NEW.action='submit' THEN
        IF NEW.recovery_only AND event_no=0 THEN
          RAISE EXCEPTION 'wire claim is not recovery' USING ERRCODE='GB017';
        END IF;
        SELECT d.claimed_at INTO claimed
          FROM gb_private.broker_dispatch_claims d
          WHERE d.owner_id=NEW.owner_id AND d.attempt_id=NEW.attempt_id AND d.claim_id=NEW.claim_id
          AND NOT EXISTS(SELECT 1 FROM gb_private.broker_dispatch_outcomes o
            WHERE o.owner_id=d.owner_id AND o.attempt_id=d.attempt_id);
      ELSE
        IF cancel_record IS NULL OR cancel_record->>'claim_id' IS DISTINCT FROM NEW.claim_id::text
          OR cancel_record->>'outcome' IS NOT NULL OR cancel_record->>'acknowledgement' IS NOT NULL THEN
          RAISE EXCEPTION 'wire cancel claim unavailable' USING ERRCODE='GB017';
        END IF;
        claimed=(cancel_record->>'claimed_at')::timestamptz;
      END IF;
      IF claimed IS NULL OR NEW.consumed_at<claimed OR NEW.consumed_at-claimed>interval '5 seconds' THEN
        RAISE EXCEPTION 'wire claim expired or unavailable' USING ERRCODE='GB017';
      END IF;
      RETURN NEW;
    END;
    $f$""")
    op.execute("""CREATE TRIGGER kotak_wire_consumption_guard BEFORE INSERT ON gb_private.kotak_wire_consumptions
      FOR EACH ROW EXECUTE FUNCTION gb_private.kotak_wire_consumption_guard()""")
    op.execute("REVOKE ALL ON FUNCTION gb_private.kotak_wire_consumption_guard() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION gb_private.kotak_wire_consumption_guard() TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
