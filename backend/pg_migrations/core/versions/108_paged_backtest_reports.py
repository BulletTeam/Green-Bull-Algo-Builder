"""Owner-private, append-only staged Backtest pages and atomic publication."""
from alembic import op

revision = "core_108"
down_revision = "core_107"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.backtest_paged_attempts(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        run_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        strategy_id uuid NOT NULL REFERENCES gb_private.strategy_library(strategy_id),
        revision_hash text NOT NULL CHECK(revision_hash ~ '^[0-9a-f]{64}$'),
        request_hash text NOT NULL CHECK(request_hash ~ '^[0-9a-f]{64}$'),
        source_hash text NOT NULL CHECK(source_hash ~ '^[0-9a-f]{64}$'),
        input_snapshot jsonb NOT NULL CHECK(jsonb_typeof(input_snapshot)='object'),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,run_id,attempt_id)
    )""")
    op.execute("""CREATE TABLE gb_private.backtest_paged_pages(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        kind text NOT NULL CHECK(kind IN ('chart','trade')),
        ordinal integer NOT NULL CHECK(ordinal>=0),
        descriptor jsonb NOT NULL CHECK(jsonb_typeof(descriptor)='object'),
        raw_bytes integer NOT NULL CHECK(raw_bytes BETWEEN 2 AND 4194304),
        compressed_bytes integer NOT NULL CHECK(compressed_bytes BETWEEN 1 AND 4259840),
        raw_sha256 text NOT NULL CHECK(raw_sha256 ~ '^[0-9a-f]{64}$'),
        compressed_sha256 text NOT NULL CHECK(compressed_sha256 ~ '^[0-9a-f]{64}$'),
        payload bytea NOT NULL,
        PRIMARY KEY(owner_id,run_id,attempt_id,kind,ordinal),
        FOREIGN KEY(owner_id,run_id,attempt_id)
            REFERENCES gb_private.backtest_paged_attempts(owner_id,run_id,attempt_id),
        CONSTRAINT bpp_payload_size CHECK(octet_length(payload)=compressed_bytes),
        CONSTRAINT bpp_payload_hash CHECK(encode(sha256(payload),'hex')=compressed_sha256),
        CONSTRAINT bpp_descriptor_binding CHECK(descriptor @> jsonb_build_object(
            'ordinal',ordinal,'raw_bytes',raw_bytes,'compressed_bytes',compressed_bytes,
            'raw_sha256',raw_sha256,'compressed_sha256',compressed_sha256)),
        CONSTRAINT bpp_descriptor_kind CHECK(
            CASE WHEN kind='chart' THEN
                coalesce(jsonb_typeof(descriptor->'keys')='array',false)
                AND NOT (descriptor ? 'first_trade' OR descriptor ? 'trade_count')
            ELSE
                coalesce(jsonb_typeof(descriptor->'first_trade')='number',false)
                AND coalesce(jsonb_typeof(descriptor->'trade_count')='number',false)
                AND NOT (descriptor ? 'keys')
            END)
    )""")
    op.execute("""CREATE TABLE gb_private.backtest_paged_freezes(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        report_sha256 text NOT NULL CHECK(report_sha256 ~ '^[0-9a-f]{64}$'),
        report_bytes integer NOT NULL CHECK(report_bytes BETWEEN 2 AND 16777216),
        summary_json bytea NOT NULL CHECK(octet_length(summary_json) BETWEEN 2 AND 4000000),
        trade_manifest jsonb NOT NULL CHECK(jsonb_typeof(trade_manifest)='object'),
        chart_manifest jsonb NOT NULL CHECK(jsonb_typeof(chart_manifest)='object'),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,run_id,attempt_id),
        FOREIGN KEY(owner_id,run_id,attempt_id)
            REFERENCES gb_private.backtest_paged_attempts(owner_id,run_id,attempt_id)
    )""")

    # Existing rows remain legacy and their immutable report/archives are unchanged.
    op.execute("""ALTER TABLE gb_private.completed_backtest_reports
        ADD COLUMN storage_format text NOT NULL DEFAULT 'legacy_v1',
        ADD COLUMN attempt_id uuid,
        ADD CONSTRAINT cbr_storage_format CHECK(
            (storage_format='legacy_v1' AND attempt_id IS NULL)
            OR (storage_format='paged_v1' AND attempt_id IS NOT NULL AND octet_length(charts)=0)),
        ADD CONSTRAINT cbr_paged_freeze_fk FOREIGN KEY(owner_id,run_id,attempt_id)
            REFERENCES gb_private.backtest_paged_freezes(owner_id,run_id,attempt_id)""")

    # Only the existing server-controlled workspace role may stage. Private
    # attempts are visible solely with their transaction-local attempt scope;
    # ordinary owner reads may see only the attempt selected by publication.
    for name in ("backtest_paged_attempts", "backtest_paged_pages", "backtest_paged_freezes"):
        table = "gb_private." + name
        owner = "owner_id=nullif(current_setting('gb.user_id',true),'')::uuid"
        attempt = "attempt_id::text=nullif(current_setting('gb.backtest_attempt_id',true),'')"
        published = ("EXISTS(SELECT 1 FROM gb_private.completed_backtest_reports p "
                     f"WHERE p.owner_id={name}.owner_id AND p.run_id={name}.run_id "
                     f"AND p.attempt_id={name}.attempt_id AND p.storage_format='paged_v1')")
        write_scope = f"{owner} AND {attempt}"
        if name == "backtest_paged_attempts":
            write_scope += (
                " AND EXISTS(SELECT 1 FROM gb_private.strategy_library s "
                "WHERE s.owner_id=backtest_paged_attempts.owner_id "
                "AND s.strategy_id=backtest_paged_attempts.strategy_id "
                "AND s.revision_hash=backtest_paged_attempts.revision_hash "
                "AND s.archived_at IS NULL)")
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
        op.execute(f"GRANT SELECT,INSERT ON {table} TO gb_core_runtime")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY bpr_read ON {table} FOR SELECT TO gb_core_runtime
            USING({owner} AND ({attempt} OR {published}))""")
        op.execute(f"""CREATE POLICY bpr_stage ON {table} FOR INSERT TO gb_core_runtime
            WITH CHECK({write_scope})""")

    # The same per-attempt advisory transaction lock serializes every append
    # and freeze (including concurrent statements). Locks are held only
    # across individual short DB transactions, never across rendering.
    # Reject stale-snapshot isolation levels: a read-committed VOLATILE
    # trigger query after acquiring the lock sees a concurrent prior freeze.
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_lock(p_owner uuid,p_run uuid,p_attempt uuid)
        RETURNS void LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $lock$
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Paged Backtest requires read committed' USING ERRCODE='22023';
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(
                p_owner::text || '/' || p_run::text || '/' || p_attempt::text,108));
        END;
        $lock$""")
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_guard_append()
        RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $append$
        BEGIN
            PERFORM gb_private.backtest_paged_lock(NEW.owner_id,NEW.run_id,NEW.attempt_id);
            IF EXISTS(SELECT 1 FROM gb_private.backtest_paged_freezes f
                WHERE (f.owner_id,f.run_id,f.attempt_id)=(NEW.owner_id,NEW.run_id,NEW.attempt_id)) THEN
                RAISE EXCEPTION 'Backtest attempt already frozen' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END;
        $append$""")
    op.execute("""CREATE TRIGGER bpp_guard_append BEFORE INSERT ON gb_private.backtest_paged_pages
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_paged_guard_append()""")

    # Freeze witnesses the exact descriptor list and canonical summary bytes.
    # The application independently checks every frozen compressed AND raw
    # payload plus the reconstructed canonical original report before publish.
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_guard_freeze()
        RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $freeze$
        DECLARE
            expected_kind text;
            manifest jsonb;
            actual_pages jsonb;
            n bigint;
            last_ordinal integer;
            summary_obj jsonb;
        BEGIN
            PERFORM gb_private.backtest_paged_lock(NEW.owner_id,NEW.run_id,NEW.attempt_id);
            summary_obj := convert_from(NEW.summary_json,'UTF8')::jsonb;
            IF jsonb_typeof(summary_obj) IS DISTINCT FROM 'object'
                OR jsonb_typeof(summary_obj->'result') IS DISTINCT FROM 'object'
                OR (summary_obj->'result') ? 'trades'
                OR summary_obj->'backtest_performed' IS DISTINCT FROM 'true'::jsonb
                OR summary_obj->'execution_eligible' IS DISTINCT FROM 'false'::jsonb
                OR summary_obj->'live_orders_enabled' IS DISTINCT FROM 'false'::jsonb
                OR NEW.trade_manifest->'summary_bytes' IS DISTINCT FROM to_jsonb(octet_length(NEW.summary_json))
                OR NEW.trade_manifest->>'summary_sha256' IS DISTINCT FROM encode(sha256(NEW.summary_json),'hex')
            THEN
                RAISE EXCEPTION 'Backtest frozen summary evidence mismatch' USING ERRCODE='23514';
            END IF;
            FOREACH expected_kind IN ARRAY ARRAY['chart'::text,'trade'::text] LOOP
                manifest := CASE WHEN expected_kind='chart' THEN NEW.chart_manifest ELSE NEW.trade_manifest END;
                IF manifest->>'report_sha256' IS DISTINCT FROM NEW.report_sha256
                    OR manifest->'report_bytes' IS DISTINCT FROM to_jsonb(NEW.report_bytes)
                    OR jsonb_typeof(manifest->'pages') IS DISTINCT FROM 'array' THEN
                    RAISE EXCEPTION 'Backtest report witness differs between manifests' USING ERRCODE='23514';
                END IF;
                SELECT coalesce(jsonb_agg(p.descriptor ORDER BY p.ordinal),'[]'::jsonb), count(*), max(p.ordinal)
                    INTO actual_pages,n,last_ordinal
                    FROM gb_private.backtest_paged_pages p
                    WHERE (p.owner_id,p.run_id,p.attempt_id,p.kind) =
                        (NEW.owner_id,NEW.run_id,NEW.attempt_id,expected_kind);
                IF (n>0 AND last_ordinal<>n-1) OR actual_pages IS DISTINCT FROM manifest->'pages' THEN
                    RAISE EXCEPTION 'Backtest staged descriptors do not match manifest' USING ERRCODE='23514';
                END IF;
            END LOOP;
            RETURN NEW;
        END;
        $freeze$""")
    op.execute("""CREATE TRIGGER bpf_guard_freeze BEFORE INSERT ON gb_private.backtest_paged_freezes
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_paged_guard_freeze()""")

    # Existing core_101 INSERT policy still requires the active same-owner
    # Library revision. Restrictive binding additionally prevents publication
    # of a summary with the wrong attempt, request or input snapshot.
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_guard_publish()
        RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $publish$
        BEGIN
            IF NEW.storage_format='legacy_v1' THEN
                RETURN NEW;
            END IF;
            IF NEW.storage_format IS DISTINCT FROM 'paged_v1'
                OR NEW.attempt_id IS NULL THEN
                RAISE EXCEPTION 'Invalid completed Backtest format' USING ERRCODE='23514';
            END IF;
            PERFORM gb_private.backtest_paged_lock(NEW.owner_id,NEW.run_id,NEW.attempt_id);
            IF NOT EXISTS(
                SELECT 1 FROM gb_private.backtest_paged_attempts a
                JOIN gb_private.backtest_paged_freezes f USING(owner_id,run_id,attempt_id)
                WHERE (a.owner_id,a.run_id,a.attempt_id,a.strategy_id,a.revision_hash,a.request_hash)
                    =(NEW.owner_id,NEW.run_id,NEW.attempt_id,NEW.strategy_id,NEW.revision_hash,NEW.request_hash)
                AND a.input_snapshot=NEW.input_snapshot
                AND convert_from(f.summary_json,'UTF8')::jsonb=NEW.report
            ) THEN
                RAISE EXCEPTION 'Backtest publication binding differs from frozen attempt' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END;
        $publish$""")
    op.execute("""CREATE TRIGGER cbr_paged_guard_publish BEFORE INSERT ON gb_private.completed_backtest_reports
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_paged_guard_publish()""")

    for signature in ("backtest_paged_lock(uuid,uuid,uuid)", "backtest_paged_guard_append()",
                      "backtest_paged_guard_freeze()", "backtest_paged_guard_publish()"):
        op.execute(f"REVOKE ALL ON FUNCTION gb_private.{signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION gb_private.{signature} TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
