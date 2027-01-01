"""Private durable long Backtest job/lease authority (disabled by default).

No worker, public route, provider, market schema, Live or production enablement.
Only an actual completed historical report can succeed a job. No deletion.
"""
from alembic import op

revision = "core_111"
down_revision = "core_110"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.long_backtest_job_policy(
        singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
        enabled boolean NOT NULL DEFAULT false,
        global_bytes bigint NOT NULL CHECK(global_bytes>=0 AND global_bytes<=67108864),
        owner_bytes bigint NOT NULL CHECK(owner_bytes>=0 AND owner_bytes<=global_bytes),
        global_jobs integer NOT NULL CHECK(global_jobs>=0 AND global_jobs<=512),
        owner_jobs integer NOT NULL CHECK(owner_jobs>=0 AND owner_jobs<=global_jobs),
        global_pending integer NOT NULL CHECK(global_pending>=0 AND global_pending<=32),
        owner_pending integer NOT NULL CHECK(owner_pending>=0 AND owner_pending<=global_pending),
        max_attempts integer NOT NULL CHECK(max_attempts>=0 AND max_attempts<=8),
        max_lease_seconds integer NOT NULL CHECK(max_lease_seconds>=0 AND max_lease_seconds<=300),
        used_bytes bigint NOT NULL DEFAULT 0 CHECK(used_bytes>=0),
        used_jobs bigint NOT NULL DEFAULT 0 CHECK(used_jobs>=0),
        used_pending bigint NOT NULL DEFAULT 0 CHECK(used_pending>=0)
    )""")
    op.execute("INSERT INTO gb_private.long_backtest_job_policy VALUES(true,false,0,0,0,0,0,0,0,0,0,0,0)")
    op.execute("""CREATE TABLE gb_private.long_backtest_job_usage(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        used_bytes bigint NOT NULL CHECK(used_bytes>=0),
        used_jobs bigint NOT NULL CHECK(used_jobs>=0),
        used_pending bigint NOT NULL CHECK(used_pending>=0)
    )""")
    op.execute("""CREATE TABLE gb_private.long_backtest_jobs(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        run_id uuid NOT NULL,
        strategy_id uuid NOT NULL REFERENCES gb_private.strategy_library(strategy_id),
        revision_hash text NOT NULL CHECK(revision_hash ~ '^[0-9a-f]{64}$'),
        instrument text NOT NULL CHECK(instrument IN ('N50','BN','FIN','SEN')),
        first_day date NOT NULL,
        last_day date NOT NULL CHECK(last_day-first_day BETWEEN 0 AND 731),
        request_json bytea NOT NULL CHECK(octet_length(request_json) BETWEEN 2 AND 131072),
        request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$' AND encode(sha256(request_json),'hex')=request_hash),
        scope_json bytea NOT NULL CHECK(octet_length(scope_json) BETWEEN 2 AND 4096),
        scope_hash text NOT NULL CHECK(scope_hash ~ '^[0-9a-f]{64}$' AND encode(sha256(scope_json),'hex')=scope_hash),
        policy_json bytea NOT NULL CHECK(octet_length(policy_json) BETWEEN 2 AND 131072),
        policy_hash text NOT NULL CHECK(policy_hash ~ '^[0-9a-f]{64}$' AND encode(sha256(policy_json),'hex')=policy_hash),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,run_id)
    )""")
    # State and accounting are private to the narrow trigger/functions.
    # Terminal metadata stays charged; only a pending slot is returned.
    op.execute("""CREATE TABLE gb_private.long_backtest_job_state(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        created_at timestamptz NOT NULL,
        state text NOT NULL CHECK(state IN ('queued','running','interrupted','cancelled','failed','succeeded')),
        lease_epoch integer NOT NULL DEFAULT 0 CHECK(lease_epoch>=0),
        lease_id uuid,
        lease_until timestamptz,
        attempt_limit integer NOT NULL CHECK(attempt_limit BETWEEN 1 AND 8),
        lease_limit integer NOT NULL CHECK(lease_limit BETWEEN 1 AND 300),
        reason text,
        changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,run_id),
        FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.long_backtest_jobs(owner_id,run_id),
        CHECK(lease_epoch<=attempt_limit),
        CHECK((state='running' AND lease_id IS NOT NULL AND lease_until IS NOT NULL)
           OR (state<>'running' AND lease_id IS NULL AND lease_until IS NULL)),
        CHECK(reason IS NULL OR reason IN ('source_changed','revision_unavailable','invalid_input',
               'storage_quota','engine_failed','lease_expired','attempt_limit','user_cancelled'))
    )""")
    op.execute("""CREATE INDEX long_backtest_queue_owner ON gb_private.long_backtest_job_state
        (owner_id,created_at,run_id) WHERE state='queued'""")
    op.execute("""CREATE TABLE gb_private.long_backtest_job_sources(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        source_json bytea NOT NULL CHECK(octet_length(source_json) BETWEEN 2 AND 262144),
        source_hash text NOT NULL CHECK(source_hash ~ '^[0-9a-f]{64}$' AND encode(sha256(source_json),'hex')=source_hash),
        dataset_hash text NOT NULL CHECK(dataset_hash ~ '^[0-9a-f]{64}$'),
        model_hash text NOT NULL CHECK(model_hash ~ '^[0-9a-f]{64}$'),
        seal_hash text NOT NULL CHECK(seal_hash ~ '^[0-9a-f]{64}$'),
        receipt_hash text NOT NULL CHECK(receipt_hash ~ '^[0-9a-f]{64}$'),
        binding_hash text NOT NULL CHECK(binding_hash ~ '^[0-9a-f]{64}$'),
        engine_hash text NOT NULL CHECK(engine_hash ~ '^[0-9a-f]{64}$'),
        generation_hash text NOT NULL CHECK(generation_hash ~ '^[0-9a-f]{64}$'),
        calendar_hash text NOT NULL CHECK(calendar_hash ~ '^[0-9a-f]{64}$'),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,run_id),
        FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.long_backtest_jobs(owner_id,run_id)
    )""")

    scope = "owner_id=nullif(current_setting('gb.user_id',true),'')::uuid"
    for name in ("long_backtest_jobs", "long_backtest_job_sources"):
        table = "gb_private."+name
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
        op.execute(f"GRANT SELECT,INSERT ON {table} TO gb_core_runtime")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_read ON {table} FOR SELECT TO gb_core_runtime USING({scope})")
        extra = ""
        if name == "long_backtest_jobs":
            extra = """ AND EXISTS(SELECT 1 FROM gb_private.strategy_library s
                WHERE s.owner_id=long_backtest_jobs.owner_id AND s.strategy_id=long_backtest_jobs.strategy_id
                AND s.revision_hash=long_backtest_jobs.revision_hash AND s.instrument=long_backtest_jobs.instrument
                AND s.archived_at IS NULL)"""
        op.execute(f"CREATE POLICY owner_insert ON {table} FOR INSERT TO gb_core_runtime WITH CHECK({scope}{extra})")

    # Shared owner/run advisory lock fixes the registration/report race.
    # Only completed historical report insertion participates, never a
    # Paper/Live execution or strategy run table.
    op.execute("""CREATE FUNCTION gb_private.long_backtest_run_lock(p_owner uuid,p_run uuid)
        RETURNS void LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $lock$
        BEGIN
            IF p_owner IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid OR p_owner IS NULL
            THEN RAISE EXCEPTION 'invalid long Backtest owner' USING ERRCODE='42501'; END IF;
            IF current_setting('transaction_isolation')<>'read committed' THEN
                RAISE EXCEPTION 'long Backtest requires read committed' USING ERRCODE='22023';
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(p_owner::text || '/' || p_run::text,111));
        END;
        $lock$""")
    op.execute("""CREATE FUNCTION gb_private.long_backtest_job_insert_guard()
        RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $insert$
        DECLARE req jsonb; scoped jsonb; pol jsonb;
        BEGIN
            PERFORM gb_private.long_backtest_run_lock(NEW.owner_id,NEW.run_id);
            req:=convert_from(NEW.request_json,'UTF8')::jsonb;
            scoped:=convert_from(NEW.scope_json,'UTF8')::jsonb;
            pol:=convert_from(NEW.policy_json,'UTF8')::jsonb;
            IF jsonb_typeof(req) IS DISTINCT FROM 'object'
               OR req->>'strategy_id' IS DISTINCT FROM NEW.strategy_id::text
               OR req->>'snapshot_hash' IS DISTINCT FROM NEW.revision_hash
               OR req ? 'run_id'
               OR scoped IS DISTINCT FROM jsonb_build_object('instrument',NEW.instrument,
                    'first',NEW.first_day::text,'last',NEW.last_day::text)
               OR jsonb_typeof(pol) IS DISTINCT FROM 'object'
            THEN RAISE EXCEPTION 'long Backtest immutable binding mismatch' USING ERRCODE='GB014'; END IF;
            IF EXISTS(SELECT 1 FROM gb_private.completed_backtest_reports p
                WHERE (p.owner_id,p.run_id)=(NEW.owner_id,NEW.run_id))
                AND NOT EXISTS(SELECT 1 FROM gb_private.long_backtest_jobs j
                WHERE (j.owner_id,j.run_id)=(NEW.owner_id,NEW.run_id))
            THEN RAISE EXCEPTION 'completed Backtest run cannot become a job' USING ERRCODE='GB014'; END IF;
            RETURN NEW;
        END;
        $insert$""")
    op.execute("""CREATE TRIGGER long_backtest_insert_guard BEFORE INSERT ON gb_private.long_backtest_jobs
        FOR EACH ROW EXECUTE FUNCTION gb_private.long_backtest_job_insert_guard()""")

    # Reserve source allowance + bounded metadata once; no source is invented
    # at submission. Job and source records remain immutable after terminal.
    op.execute("""CREATE FUNCTION gb_private.long_backtest_reserve()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $reserve$
        DECLARE cfg record; owned record; n bigint;
        BEGIN
            IF NEW.owner_id IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
            THEN RAISE EXCEPTION 'invalid long Backtest owner' USING ERRCODE='42501'; END IF;
            PERFORM 1 FROM gb_identity.users u WHERE u.uid=NEW.owner_id AND u.active FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'inactive long Backtest owner' USING ERRCODE='GB012'; END IF;
            n:=octet_length(NEW.request_json)+octet_length(NEW.scope_json)+octet_length(NEW.policy_json)
                +262144::bigint+16384;
            SELECT * INTO STRICT cfg FROM gb_private.long_backtest_job_policy WHERE singleton FOR UPDATE;
            IF NOT cfg.enabled OR cfg.max_attempts<1 OR cfg.max_lease_seconds<1
              OR cfg.used_bytes+n>cfg.global_bytes OR cfg.used_jobs+1>cfg.global_jobs
              OR cfg.used_pending+1>cfg.global_pending
            THEN RAISE EXCEPTION 'long Backtest admission unavailable' USING ERRCODE='GB013'; END IF;
            INSERT INTO gb_private.long_backtest_job_usage VALUES(NEW.owner_id,0,0,0)
                ON CONFLICT(owner_id) DO NOTHING;
            SELECT * INTO STRICT owned FROM gb_private.long_backtest_job_usage WHERE owner_id=NEW.owner_id FOR UPDATE;
            IF owned.used_bytes+n>cfg.owner_bytes OR owned.used_jobs+1>cfg.owner_jobs
               OR owned.used_pending+1>cfg.owner_pending
            THEN RAISE EXCEPTION 'long Backtest admission unavailable' USING ERRCODE='GB013'; END IF;
            UPDATE gb_private.long_backtest_job_policy SET used_bytes=used_bytes+n,used_jobs=used_jobs+1,
                used_pending=used_pending+1 WHERE singleton;
            UPDATE gb_private.long_backtest_job_usage SET used_bytes=used_bytes+n,used_jobs=used_jobs+1,
                used_pending=used_pending+1 WHERE owner_id=NEW.owner_id;
            INSERT INTO gb_private.long_backtest_job_state(owner_id,run_id,created_at,state,attempt_limit,lease_limit)
                VALUES(NEW.owner_id,NEW.run_id,NEW.created_at,'queued',cfg.max_attempts,cfg.max_lease_seconds);
            RETURN NEW;
        END;
        $reserve$""")
    op.execute("""CREATE TRIGGER long_backtest_reserve AFTER INSERT ON gb_private.long_backtest_jobs
        FOR EACH ROW EXECUTE FUNCTION gb_private.long_backtest_reserve()""")

    # Exact lease row lock and DB wall clock, not caller-supplied time.
    op.execute("""CREATE FUNCTION gb_private.long_backtest_require_lease(p_owner uuid,p_run uuid,p_epoch integer,p_lease uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $lease$
        DECLARE current_state record;
        BEGIN
            IF p_owner IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid OR p_owner IS NULL
            THEN RAISE EXCEPTION 'invalid long Backtest owner' USING ERRCODE='42501'; END IF;
            PERFORM 1 FROM gb_identity.users u WHERE u.uid=p_owner AND u.active FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'inactive long Backtest owner' USING ERRCODE='GB012'; END IF;
            IF NOT EXISTS(SELECT 1 FROM gb_private.long_backtest_job_policy WHERE singleton AND enabled)
            THEN RAISE EXCEPTION 'long Backtest admission unavailable' USING ERRCODE='GB013'; END IF;
            SELECT * INTO current_state FROM gb_private.long_backtest_job_state
                WHERE (owner_id,run_id)=(p_owner,p_run) FOR UPDATE;
            IF NOT FOUND OR current_state.state<>'running' OR current_state.lease_epoch IS DISTINCT FROM p_epoch
              OR current_state.lease_id IS DISTINCT FROM p_lease OR p_lease IS NULL
              OR current_state.lease_until<=clock_timestamp()
            THEN RAISE EXCEPTION 'long Backtest lease unavailable' USING ERRCODE='GB012'; END IF;
        END;
        $lease$""")
    op.execute("""CREATE FUNCTION gb_private.long_backtest_claim(p_owner uuid,p_seconds integer)
        RETURNS TABLE(run_id uuid,lease_epoch integer,lease_id uuid,lease_until timestamptz)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $claim$
        DECLARE candidate record; token uuid; expiry timestamptz;
        BEGIN
            IF p_owner IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid OR p_owner IS NULL
            THEN RAISE EXCEPTION 'invalid long Backtest owner' USING ERRCODE='42501'; END IF;
            PERFORM 1 FROM gb_identity.users u WHERE u.uid=p_owner AND u.active FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'inactive long Backtest owner' USING ERRCODE='GB012'; END IF;
            IF NOT EXISTS(SELECT 1 FROM gb_private.long_backtest_job_policy WHERE singleton AND enabled)
            THEN RAISE EXCEPTION 'long Backtest admission unavailable' USING ERRCODE='GB013'; END IF;
            SELECT s.* INTO candidate FROM gb_private.long_backtest_job_state s
              WHERE s.owner_id=p_owner AND s.state='queued' AND s.lease_epoch<s.attempt_limit
              ORDER BY s.created_at,s.run_id LIMIT 1 FOR UPDATE SKIP LOCKED;
            IF NOT FOUND THEN RETURN; END IF;
            IF p_seconds IS NULL OR p_seconds<1 OR p_seconds>candidate.lease_limit
            THEN RAISE EXCEPTION 'invalid long Backtest lease duration' USING ERRCODE='22023'; END IF;
            token:=gen_random_uuid(); expiry:=clock_timestamp()+make_interval(secs=>p_seconds);
            RETURN QUERY UPDATE gb_private.long_backtest_job_state s
                SET state='running',lease_epoch=s.lease_epoch+1,lease_id=token,lease_until=expiry,
                    reason=NULL,changed_at=clock_timestamp()
                WHERE (s.owner_id,s.run_id)=(p_owner,candidate.run_id)
                RETURNING s.run_id,s.lease_epoch,s.lease_id,s.lease_until;
        END;
        $claim$""")
    op.execute("""CREATE FUNCTION gb_private.long_backtest_status(p_owner uuid,p_run uuid)
        RETURNS TABLE(state text,lease_epoch integer,lease_until timestamptz,reason text,attempt_limit integer,changed_at timestamptz)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $status$
        BEGIN
            IF p_owner IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid OR p_owner IS NULL
            THEN RAISE EXCEPTION 'invalid long Backtest owner' USING ERRCODE='42501'; END IF;
            RETURN QUERY SELECT s.state,s.lease_epoch,s.lease_until,s.reason,s.attempt_limit,s.changed_at
                FROM gb_private.long_backtest_job_state s WHERE (s.owner_id,s.run_id)=(p_owner,p_run);
        END;
        $status$""")
    # Called only from constrained state transitions/publication trigger.
    op.execute("""CREATE FUNCTION gb_private.long_backtest_release_pending(p_owner uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $release$
        BEGIN
            UPDATE gb_private.long_backtest_job_policy SET used_pending=used_pending-1 WHERE singleton;
            UPDATE gb_private.long_backtest_job_usage SET used_pending=used_pending-1 WHERE owner_id=p_owner;
        END;
        $release$""")
    op.execute("""CREATE FUNCTION gb_private.long_backtest_transition(
        p_owner uuid,p_run uuid,p_action text,p_epoch integer,p_lease uuid,p_seconds integer,p_reason text)
        RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $transition$
        DECLARE s record; next_state text; next_reason text;
        BEGIN
            IF p_owner IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid OR p_owner IS NULL
            THEN RAISE EXCEPTION 'invalid long Backtest owner' USING ERRCODE='42501'; END IF;
            SELECT * INTO s FROM gb_private.long_backtest_job_state
                WHERE (owner_id,run_id)=(p_owner,p_run) FOR UPDATE;
            IF NOT FOUND THEN RAISE EXCEPTION 'long Backtest job unavailable' USING ERRCODE='GB012'; END IF;
            IF p_action='renew' OR p_action='fail' THEN
                PERFORM gb_private.long_backtest_require_lease(p_owner,p_run,p_epoch,p_lease);
                IF p_action='renew' THEN
                    IF p_seconds IS NULL OR p_seconds<1 OR p_seconds>s.lease_limit
                    THEN RAISE EXCEPTION 'invalid long Backtest lease duration' USING ERRCODE='22023'; END IF;
                    UPDATE gb_private.long_backtest_job_state
                        SET lease_until=clock_timestamp()+make_interval(secs=>p_seconds),changed_at=clock_timestamp()
                        WHERE (owner_id,run_id)=(p_owner,p_run);
                    RETURN 'running';
                END IF;
                IF p_reason IS NULL OR p_reason NOT IN ('source_changed','revision_unavailable','invalid_input','storage_quota','engine_failed')
                THEN RAISE EXCEPTION 'invalid long Backtest failure reason' USING ERRCODE='22023'; END IF;
                next_state:='failed'; next_reason:=p_reason;
            ELSIF p_action='cancel' THEN
                IF s.state IN ('cancelled','failed','succeeded') THEN RETURN s.state; END IF;
                next_state:='cancelled'; next_reason:='user_cancelled';
            ELSIF p_action='expire' THEN
                IF s.state<>'running' OR s.lease_until>clock_timestamp() THEN RETURN s.state; END IF;
                next_state:=CASE WHEN s.lease_epoch>=s.attempt_limit THEN 'failed' ELSE 'interrupted' END;
                next_reason:=CASE WHEN next_state='failed' THEN 'attempt_limit' ELSE 'lease_expired' END;
            ELSIF p_action='requeue' THEN
                PERFORM 1 FROM gb_identity.users u WHERE u.uid=p_owner AND u.active FOR SHARE;
                IF NOT FOUND THEN RAISE EXCEPTION 'inactive long Backtest owner' USING ERRCODE='GB012'; END IF;
                IF NOT EXISTS(SELECT 1 FROM gb_private.long_backtest_job_policy WHERE singleton AND enabled)
                THEN RAISE EXCEPTION 'long Backtest admission unavailable' USING ERRCODE='GB013'; END IF;
                IF s.state<>'interrupted' OR s.lease_epoch>=s.attempt_limit
                THEN RAISE EXCEPTION 'long Backtest job cannot restart' USING ERRCODE='GB012'; END IF;
                next_state:='queued'; next_reason:=NULL;
            ELSE RAISE EXCEPTION 'invalid long Backtest transition' USING ERRCODE='22023';
            END IF;
            UPDATE gb_private.long_backtest_job_state
                SET state=next_state,reason=next_reason,lease_id=NULL,lease_until=NULL,changed_at=clock_timestamp()
                WHERE (owner_id,run_id)=(p_owner,p_run);
            IF next_state IN ('failed','cancelled') THEN PERFORM gb_private.long_backtest_release_pending(p_owner); END IF;
            RETURN next_state;
        END;
        $transition$""")

    # Source binding established exactly once under a current owned lease,
    # AFTER real preparation. Separate hashes remain distinct.
    op.execute("""CREATE FUNCTION gb_private.long_backtest_source_guard()
        RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $source$
        DECLARE job record; b jsonb; gen jsonb; snap jsonb;
        BEGIN
            IF NEW.run_id::text IS DISTINCT FROM nullif(current_setting('gb.long_backtest_run_id',true),'')
            THEN RAISE EXCEPTION 'long Backtest lease scope mismatch' USING ERRCODE='GB012'; END IF;
            PERFORM gb_private.long_backtest_require_lease(NEW.owner_id,NEW.run_id,
                nullif(current_setting('gb.long_backtest_lease_epoch',true),'')::integer,
                nullif(current_setting('gb.long_backtest_lease_id',true),'')::uuid);
            SELECT * INTO STRICT job FROM gb_private.long_backtest_jobs
                WHERE (owner_id,run_id)=(NEW.owner_id,NEW.run_id);
            b:=convert_from(NEW.source_json,'UTF8')::jsonb;
            snap:=b->'snapshot'; gen:=snap->'generation';
            IF b->>'source' IS DISTINCT FROM 'existing_archive' OR b->'routing' IS DISTINCT FROM 'null'::jsonb
              OR b->>'strategy_id' IS DISTINCT FROM job.strategy_id::text
              OR b->>'revision_hash' IS DISTINCT FROM job.revision_hash
              OR b->'scope'->>'instrument' IS DISTINCT FROM job.instrument
              OR b->'scope'->>'first' IS DISTINCT FROM job.first_day::text
              OR b->'scope'->>'last' IS DISTINCT FROM job.last_day::text
              OR b->>'dataset_sha256' IS DISTINCT FROM NEW.dataset_hash
              OR snap->>'model_sha256' IS DISTINCT FROM NEW.model_hash
              OR snap->>'seal_sha256' IS DISTINCT FROM NEW.seal_hash
              OR snap->>'receipt_sha256' IS DISTINCT FROM NEW.receipt_hash
              OR snap->>'binding_sha256' IS DISTINCT FROM NEW.binding_hash
              OR snap->>'engine_sha256' IS DISTINCT FROM NEW.engine_hash
              OR gen->>'generation_sha256' IS DISTINCT FROM NEW.generation_hash
              OR gen->>'calendar_sha256' IS DISTINCT FROM NEW.calendar_hash
              OR gen->>'instrument' IS DISTINCT FROM job.instrument
              OR gen->>'first' IS DISTINCT FROM job.first_day::text
              OR gen->>'last' IS DISTINCT FROM job.last_day::text
            THEN RAISE EXCEPTION 'long Backtest source witness mismatch' USING ERRCODE='GB014'; END IF;
            RETURN NEW;
        END;
        $source$""")
    op.execute("""CREATE TRIGGER long_backtest_source_guard BEFORE INSERT ON gb_private.long_backtest_job_sources
        FOR EACH ROW EXECUTE FUNCTION gb_private.long_backtest_source_guard()""")

    # Existing parent insert is protected only if an owner/run job exists.
    # Its existing core101 active owner/revision RLS and core108 paged freeze
    # guard remain intact. Actual source authority recheck is the eventual
    # worker's short market publication guard, not invented by the registry.
    op.execute("""CREATE FUNCTION gb_private.long_backtest_parent_guard()
        RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $parent$
        DECLARE job record; bound record;
        BEGIN
            PERFORM gb_private.long_backtest_run_lock(NEW.owner_id,NEW.run_id);
            SELECT * INTO job FROM gb_private.long_backtest_jobs WHERE (owner_id,run_id)=(NEW.owner_id,NEW.run_id);
            IF NOT FOUND THEN RETURN NEW; END IF;
            IF NEW.run_id::text IS DISTINCT FROM nullif(current_setting('gb.long_backtest_run_id',true),'')
            THEN RAISE EXCEPTION 'long Backtest lease scope mismatch' USING ERRCODE='GB012'; END IF;
            PERFORM gb_private.long_backtest_require_lease(NEW.owner_id,NEW.run_id,
                nullif(current_setting('gb.long_backtest_lease_epoch',true),'')::integer,
                nullif(current_setting('gb.long_backtest_lease_id',true),'')::uuid);
            SELECT * INTO bound FROM gb_private.long_backtest_job_sources
                WHERE (owner_id,run_id)=(NEW.owner_id,NEW.run_id);
            IF NOT FOUND OR NEW.storage_format IS DISTINCT FROM 'paged_v1'
              OR NEW.strategy_id IS DISTINCT FROM job.strategy_id OR NEW.revision_hash IS DISTINCT FROM job.revision_hash
              OR NEW.request_hash IS DISTINCT FROM job.request_hash
              OR NEW.report->'dataset'->>'dataset_sha256' IS DISTINCT FROM bound.dataset_hash
              OR NEW.report->>'strategy_id' IS DISTINCT FROM job.strategy_id::text
              OR NEW.report->>'snapshot_hash' IS DISTINCT FROM job.revision_hash
              OR NOT EXISTS(SELECT 1 FROM gb_private.backtest_paged_attempts a
                  WHERE (a.owner_id,a.run_id,a.attempt_id)=(NEW.owner_id,NEW.run_id,NEW.attempt_id)
                  AND a.source_hash=bound.source_hash)
            THEN RAISE EXCEPTION 'long Backtest publication binding mismatch' USING ERRCODE='GB014'; END IF;
            PERFORM 1 FROM gb_private.strategy_library s
              WHERE s.owner_id=NEW.owner_id AND s.strategy_id=job.strategy_id
              AND s.revision_hash=job.revision_hash AND s.instrument=job.instrument AND s.archived_at IS NULL FOR SHARE;
            IF NOT FOUND THEN RAISE EXCEPTION 'long Backtest active revision unavailable' USING ERRCODE='GB014'; END IF;
            RETURN NEW;
        END;
        $parent$""")
    op.execute("""CREATE TRIGGER cbr_long_backtest_guard BEFORE INSERT ON gb_private.completed_backtest_reports
        FOR EACH ROW EXECUTE FUNCTION gb_private.long_backtest_parent_guard()""")
    # AFTER a true insert only; never a conflict loser. Recheck expiry after
    # all parent BEFORE guards and atomically settle success, release slot.
    op.execute("""CREATE FUNCTION gb_private.long_backtest_parent_success()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $success$
        BEGIN
            IF NOT EXISTS(SELECT 1 FROM gb_private.long_backtest_job_state
                WHERE (owner_id,run_id)=(NEW.owner_id,NEW.run_id)) THEN RETURN NEW; END IF;
            IF NEW.run_id::text IS DISTINCT FROM nullif(current_setting('gb.long_backtest_run_id',true),'')
            THEN RAISE EXCEPTION 'long Backtest lease scope mismatch' USING ERRCODE='GB012'; END IF;
            PERFORM gb_private.long_backtest_require_lease(NEW.owner_id,NEW.run_id,
                nullif(current_setting('gb.long_backtest_lease_epoch',true),'')::integer,
                nullif(current_setting('gb.long_backtest_lease_id',true),'')::uuid);
            UPDATE gb_private.long_backtest_job_state SET state='succeeded',lease_id=NULL,
                lease_until=NULL,reason=NULL,changed_at=clock_timestamp()
                WHERE (owner_id,run_id)=(NEW.owner_id,NEW.run_id);
            PERFORM gb_private.long_backtest_release_pending(NEW.owner_id);
            RETURN NEW;
        END;
        $success$""")
    op.execute("""CREATE TRIGGER cbr_long_backtest_success AFTER INSERT ON gb_private.completed_backtest_reports
        FOR EACH ROW EXECUTE FUNCTION gb_private.long_backtest_parent_success()""")

    # Private quota/state tables keep owner-only NULL ACL for strict dump/
    # restore fingerprint equality; no broad service roles are introduced.
    op.execute("""DO $acl$
        DECLARE t text; runtime_role text;
        BEGIN
            FOREACH t IN ARRAY ARRAY['long_backtest_job_policy','long_backtest_job_usage','long_backtest_job_state'] LOOP
                IF EXISTS(SELECT 1 FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='gb_private' AND c.relname=t AND c.relacl IS NOT NULL)
                THEN RAISE EXCEPTION 'unexpected long Backtest state ACL'; END IF;
                FOREACH runtime_role IN ARRAY ARRAY['gb_identity_runtime','gb_account_admin','gb_core_runtime'] LOOP
                    IF pg_catalog.has_table_privilege(runtime_role,pg_catalog.format('gb_private.%I',t),
                        'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                    THEN RAISE EXCEPTION 'unexpected runtime access to long Backtest state'; END IF;
                END LOOP;
            END LOOP;
        END;
        $acl$""")
    public_helpers = ("long_backtest_run_lock(uuid,uuid)",
        "long_backtest_require_lease(uuid,uuid,integer,uuid)","long_backtest_claim(uuid,integer)",
        "long_backtest_status(uuid,uuid)","long_backtest_transition(uuid,uuid,text,integer,uuid,integer,text)")
    hidden = ("long_backtest_job_insert_guard()","long_backtest_reserve()",
        "long_backtest_release_pending(uuid)","long_backtest_source_guard()",
        "long_backtest_parent_guard()","long_backtest_parent_success()")
    for signature in public_helpers + hidden:
        op.execute(f"REVOKE ALL ON FUNCTION gb_private.{signature} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
    for signature in public_helpers:
        op.execute(f"GRANT EXECUTE ON FUNCTION gb_private.{signature} TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
