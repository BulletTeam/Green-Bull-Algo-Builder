"""Append-only stopped multicase reason evidence and immutable observation scope."""
from alembic import op

revision="core_106"
down_revision="core_105"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE gb_private.multicase_observation_review_events(
      owner_id uuid NOT NULL, run_id uuid NOT NULL, strategy_id uuid NOT NULL,
      strategy_revision text NOT NULL CHECK(strategy_revision ~ '^[0-9a-f]{64}$'),
      case_index smallint NOT NULL CHECK(case_index BETWEEN 0 AND 31),
      reviewed_at timestamptz NOT NULL,
      run_evidence_sha256 text NOT NULL CHECK(run_evidence_sha256 ~ '^[0-9a-f]{64}$'),
      case_evidence_sha256 text NOT NULL CHECK(case_evidence_sha256 ~ '^[0-9a-f]{64}$'),
      market_evidence_sha256 text CHECK(market_evidence_sha256 ~ '^[0-9a-f]{64}$'),
      decision_state text NOT NULL CHECK(decision_state ~ '^[a-z_]{1,100}$'),
      reason text CHECK(length(btrim(reason)) BETWEEN 1 AND 100),
      trigger_minute bigint CHECK(trigger_minute>0),
      recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      PRIMARY KEY(owner_id,run_id,case_index,reviewed_at),
      FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.strategy_runs(owner_id,run_id),
      CHECK((decision_state='observed_case_exit_signal' AND reason IS NOT NULL
             AND trigger_minute IS NOT NULL AND market_evidence_sha256 IS NOT NULL)
         OR (decision_state<>'observed_case_exit_signal' AND reason IS NULL AND trigger_minute IS NULL))
    )""")
    op.execute("REVOKE ALL ON gb_private.multicase_observation_review_events FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.multicase_observation_review_events TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.multicase_observation_review_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.multicase_observation_review_events FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY multicase_journal_owner ON gb_private.multicase_observation_review_events
      TO gb_core_runtime USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
      WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    # Even direct runtime-role snapshot updates cannot erase the explicit mode
    # and thereby bypass the application's separate submit/cancel refusals.
    # Existing non-multicase runs and unrelated snapshot fields remain usable.
    op.execute("""CREATE FUNCTION gb_private.guard_multicase_observation_scope()
      RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      DECLARE g jsonb; idx integer; last_idx integer := -1;
      BEGIN
        IF TG_OP='UPDATE' THEN
          IF OLD.snapshot ? '_multicase_observation_only' OR OLD.snapshot ? '_confirmed_case_groups' THEN
            IF OLD.snapshot->'_multicase_observation_only' IS DISTINCT FROM NEW.snapshot->'_multicase_observation_only'
              OR ((OLD.snapshot ? '_confirmed_case_groups') AND
                  OLD.snapshot->'_confirmed_case_groups' IS DISTINCT FROM NEW.snapshot->'_confirmed_case_groups')
              OR OLD.snapshot->'session_day' IS DISTINCT FROM NEW.snapshot->'session_day' THEN
              RAISE EXCEPTION 'multicase observation scope immutable' USING ERRCODE='23514';
            END IF;
          ELSIF NEW.snapshot ? '_multicase_observation_only' OR NEW.snapshot ? '_confirmed_case_groups' THEN
            RAISE EXCEPTION 'existing run cannot become multicase observation scope' USING ERRCODE='23514';
          END IF;
        ELSIF NEW.snapshot ? '_confirmed_case_groups' THEN
          RAISE EXCEPTION 'multicase scope must be pinned separately' USING ERRCODE='23514';
        END IF;
        IF NOT (NEW.snapshot ? '_multicase_observation_only' OR NEW.snapshot ? '_confirmed_case_groups') THEN
          RETURN NEW;
        END IF;
        IF NEW.snapshot->'_multicase_observation_only' IS DISTINCT FROM 'true'::jsonb
          OR NEW.execution_mode<>'live' OR NEW.status<>'interrupted' OR NOT NEW.stop_requested
          OR NEW.snapshot->>'source' IS DISTINCT FROM 'live_observation_only'
          OR coalesce(NEW.snapshot->'chart_only','false'::jsonb) IS DISTINCT FROM 'false'::jsonb
          OR NEW.snapshot->'execution_eligible' IS DISTINCT FROM 'false'::jsonb
          OR NEW.snapshot ?| ARRAY['_confirmed_case_binding','_initial_basket_plan','_first_basket_roll',
             '_basket_roll_history','_basket_reentries','_live_cancel_journal'] THEN
          RAISE EXCEPTION 'invalid multicase observation mode' USING ERRCODE='23514';
        END IF;
        IF NEW.snapshot ? '_confirmed_case_groups' THEN
          IF jsonb_typeof(NEW.snapshot->'_confirmed_case_groups') IS DISTINCT FROM 'array' THEN
            RAISE EXCEPTION 'invalid multicase groups' USING ERRCODE='23514';
          END IF;
          IF jsonb_array_length(NEW.snapshot->'_confirmed_case_groups') NOT BETWEEN 1 AND 32 THEN
            RAISE EXCEPTION 'invalid multicase groups' USING ERRCODE='23514';
          END IF;
          IF NOT (OLD.snapshot ? '_confirmed_case_groups') THEN
            IF EXISTS(SELECT 1 FROM gb_private.broker_run_attempts a
                 WHERE a.owner_id=NEW.owner_id AND a.run_id=NEW.run_id) THEN
              RAISE EXCEPTION 'multicase groups cannot be pinned after attempts' USING ERRCODE='23514';
            END IF;
            FOR g IN SELECT value FROM jsonb_array_elements(NEW.snapshot->'_confirmed_case_groups') LOOP
              IF jsonb_typeof(g) IS DISTINCT FROM 'object' OR g->>'owner_id' IS DISTINCT FROM NEW.owner_id::text
                  OR g->>'run_id' IS DISTINCT FROM NEW.run_id::text
                  OR g->>'strategy_id' IS DISTINCT FROM NEW.strategy_id::text
                  OR g->>'account_id' IS DISTINCT FROM NEW.execution_account_id::text
                  OR g->>'strategy_revision' IS DISTINCT FROM NEW.strategy_revision
                  OR jsonb_typeof(g->'case_index') IS DISTINCT FROM 'number'
                  OR NOT coalesce(g->>'case_index' ~ '^[0-9]{1,2}$',false)
                  OR jsonb_typeof(g->'legs') IS DISTINCT FROM 'object' OR g->'legs'='{}'::jsonb THEN
                RAISE EXCEPTION 'invalid multicase group identity' USING ERRCODE='23514';
              END IF;
              idx := (g->>'case_index')::integer;
              IF idx NOT BETWEEN 0 AND 31 OR idx<=last_idx THEN
                RAISE EXCEPTION 'invalid multicase group order' USING ERRCODE='23514';
              END IF;
              last_idx := idx;
            END LOOP;
          END IF;
        END IF;
        RETURN NEW;
      END $$""")
    op.execute("""CREATE TRIGGER guard_multicase_observation_scope
      BEFORE INSERT OR UPDATE ON gb_private.strategy_runs FOR EACH ROW
      EXECUTE FUNCTION gb_private.guard_multicase_observation_scope()""")
    op.execute("""CREATE FUNCTION gb_private.guard_multicase_journal_identity()
      RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      DECLARE r record;
      BEGIN
        SELECT strategy_id,strategy_revision,execution_mode,status,stop_requested,snapshot INTO r
          FROM gb_private.strategy_runs WHERE owner_id=NEW.owner_id AND run_id=NEW.run_id;
        IF NOT FOUND OR r.strategy_id IS DISTINCT FROM NEW.strategy_id
           OR r.strategy_revision IS DISTINCT FROM NEW.strategy_revision
           OR r.execution_mode<>'live' OR r.status<>'interrupted' OR NOT r.stop_requested
           OR r.snapshot->>'source' IS DISTINCT FROM 'live_observation_only'
           OR r.snapshot->'_multicase_observation_only' IS DISTINCT FROM 'true'::jsonb
           OR (NEW.reviewed_at AT TIME ZONE 'Asia/Kolkata')::date::text IS DISTINCT FROM r.snapshot->>'session_day'
           OR NOT EXISTS(SELECT 1 FROM jsonb_array_elements(r.snapshot->'_confirmed_case_groups') g
                  WHERE g->'case_index'=to_jsonb(NEW.case_index)
                    AND g->>'strategy_id'=NEW.strategy_id::text AND g->>'strategy_revision'=NEW.strategy_revision)
           OR (NEW.trigger_minute IS NOT NULL AND
              (NEW.trigger_minute>=floor(extract(epoch FROM NEW.reviewed_at AT TIME ZONE 'Asia/Kolkata')/60)
              OR NEW.trigger_minute/1440<>((NEW.reviewed_at AT TIME ZONE 'Asia/Kolkata')::date-date '1970-01-01'))) THEN
          RAISE EXCEPTION 'invalid multicase journal identity' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
      END $$""")
    op.execute("""CREATE TRIGGER guard_multicase_journal_identity
      BEFORE INSERT ON gb_private.multicase_observation_review_events FOR EACH ROW
      EXECUTE FUNCTION gb_private.guard_multicase_journal_identity()""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
