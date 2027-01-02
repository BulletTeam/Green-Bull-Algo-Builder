"""Immutable owner-only paginated Backtest report/chart pages with an atomic seal."""
from alembic import op

revision = "core_108"
down_revision = "core_107"
branch_labels = None
depends_on = None


def upgrade():
    # Private pages are staged by short separate transactions, bound to the exact
    # owner/run/revision/request, and are never readable as a result until sealed.
    op.execute("""CREATE TABLE gb_private.backtest_report_pages(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        run_id uuid NOT NULL,
        kind text NOT NULL CONSTRAINT brp_kind CHECK(kind IN ('trade','chart')),
        ordinal integer NOT NULL CONSTRAINT brp_ordinal CHECK(ordinal>=0 AND ordinal<100000),
        revision_hash text NOT NULL CONSTRAINT brp_revision_hash CHECK(revision_hash ~ '^[0-9a-f]{64}$'),
        request_hash text NOT NULL CONSTRAINT brp_request_hash CHECK(request_hash ~ '^[0-9a-f]{64}$'),
        raw_bytes integer NOT NULL CONSTRAINT brp_raw_bytes CHECK(raw_bytes BETWEEN 2 AND 4194304),
        raw_sha256 text NOT NULL CONSTRAINT brp_raw_sha CHECK(raw_sha256 ~ '^[0-9a-f]{64}$'),
        compressed_sha256 text NOT NULL CONSTRAINT brp_comp_sha CHECK(compressed_sha256 ~ '^[0-9a-f]{64}$'),
        payload bytea NOT NULL CONSTRAINT brp_payload_size CHECK(octet_length(payload) BETWEEN 1 AND 4259840),
        staged_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT brp_payload_hash CHECK(encode(sha256(payload),'hex')=compressed_sha256),
        PRIMARY KEY(owner_id,run_id,kind,ordinal)
    )""")
    op.execute("CREATE INDEX brp_unsealed_age ON gb_private.backtest_report_pages(owner_id,staged_at)")
    op.execute("""CREATE TABLE gb_private.backtest_report_seals(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        run_id uuid NOT NULL,
        strategy_id uuid NOT NULL REFERENCES gb_private.strategy_library(strategy_id),
        revision_hash text NOT NULL CONSTRAINT brs_revision_hash CHECK(revision_hash ~ '^[0-9a-f]{64}$'),
        request_hash text NOT NULL CONSTRAINT brs_request_hash CHECK(request_hash ~ '^[0-9a-f]{64}$'),
        input_snapshot jsonb NOT NULL CONSTRAINT brs_input_object CHECK(jsonb_typeof(input_snapshot)='object'),
        input_snapshot_json text NOT NULL,
        dataset_sha256 text NOT NULL CONSTRAINT brs_dataset_sha CHECK(dataset_sha256 ~ '^[0-9a-f]{64}$'),
        source_binding jsonb NOT NULL CONSTRAINT brs_source_object CHECK(jsonb_typeof(source_binding)='object'),
        summary jsonb NOT NULL CONSTRAINT brs_summary_object CHECK(jsonb_typeof(summary)='object'),
        summary_json bytea NOT NULL CONSTRAINT brs_summary_size CHECK(octet_length(summary_json) BETWEEN 2 AND 4000000),
        report_sha256 text NOT NULL CONSTRAINT brs_report_sha CHECK(report_sha256 ~ '^[0-9a-f]{64}$'),
        report_bytes integer NOT NULL CONSTRAINT brs_report_bytes CHECK(report_bytes BETWEEN 2 AND 16777216),
        trade_manifest jsonb NOT NULL CONSTRAINT brs_trade_manifest CHECK(jsonb_typeof(trade_manifest)='object'),
        chart_manifest jsonb NOT NULL CONSTRAINT brs_chart_manifest CHECK(jsonb_typeof(chart_manifest)='object'),
        stored_bytes bigint NOT NULL CONSTRAINT brs_stored_bytes CHECK(stored_bytes>=0),
        sealed_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT brs_snapshot_witness CHECK(encode(sha256(convert_to(input_snapshot_json,'UTF8')),'hex')=revision_hash),
        CONSTRAINT brs_summary_witness CHECK(encode(sha256(summary_json),'hex')=trade_manifest->>'summary_sha256'),
        PRIMARY KEY(owner_id,run_id)
    )""")
    op.execute("CREATE INDEX brs_owner_revision ON gb_private.backtest_report_seals(owner_id,strategy_id,revision_hash,sealed_at DESC,run_id)")
    # A seal cannot exist unless every manifest page is already staged for the
    # same owner/run/revision/request with the exact compressed digest.
    op.execute("""CREATE FUNCTION gb_private.backtest_report_seal_check() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE k text; m jsonb; expected integer; found integer; bytes bigint := 0; total bigint;
        BEGIN
            IF EXISTS(SELECT 1 FROM gb_private.completed_backtest_reports
                      WHERE owner_id=NEW.owner_id AND run_id=NEW.run_id) THEN
                RAISE EXCEPTION 'run already sealed by legacy report' USING ERRCODE='23505';
            END IF;
            FOREACH k IN ARRAY ARRAY['trade','chart'] LOOP
                m := CASE k WHEN 'trade' THEN NEW.trade_manifest ELSE NEW.chart_manifest END;
                IF jsonb_typeof(m->'pages')<>'array' THEN RAISE EXCEPTION 'invalid % manifest',k USING ERRCODE='23514'; END IF;
                expected := jsonb_array_length(m->'pages');
                SELECT count(*), coalesce(sum(octet_length(p.payload)),0) INTO found, total
                  FROM gb_private.backtest_report_pages p
                 WHERE p.owner_id=NEW.owner_id AND p.run_id=NEW.run_id AND p.kind=k
                   AND p.revision_hash=NEW.revision_hash AND p.request_hash=NEW.request_hash;
                IF found<>expected THEN RAISE EXCEPTION 'staged % page count mismatch',k USING ERRCODE='23514'; END IF;
                IF EXISTS(
                    SELECT 1 FROM jsonb_array_elements(m->'pages') WITH ORDINALITY e(page,n)
                    LEFT JOIN gb_private.backtest_report_pages p
                      ON p.owner_id=NEW.owner_id AND p.run_id=NEW.run_id AND p.kind=k AND p.ordinal=n-1
                     AND p.revision_hash=NEW.revision_hash AND p.request_hash=NEW.request_hash
                    WHERE p.ordinal IS NULL
                       OR p.compressed_sha256<>e.page->>'compressed_sha256'
                       OR p.raw_sha256<>e.page->>'raw_sha256'
                       OR p.raw_bytes<>(e.page->>'raw_bytes')::integer
                       OR octet_length(p.payload)<>(e.page->>'compressed_bytes')::integer) THEN
                    RAISE EXCEPTION 'staged % page evidence mismatch',k USING ERRCODE='23514';
                END IF;
                bytes := bytes + total;
            END LOOP;
            IF NEW.stored_bytes<>bytes+octet_length(NEW.summary_json) THEN
                RAISE EXCEPTION 'stored byte count mismatch' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER backtest_report_seal_check BEFORE INSERT ON gb_private.backtest_report_seals
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_report_seal_check()""")
    for table in ("backtest_report_pages", "backtest_report_seals"):
        op.execute(f"REVOKE ALL ON gb_private.{table} FROM PUBLIC")
        op.execute(f"ALTER TABLE gb_private.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE gb_private.{table} FORCE ROW LEVEL SECURITY")
    op.execute("GRANT SELECT,INSERT,DELETE ON gb_private.backtest_report_pages TO gb_core_runtime")
    op.execute("GRANT SELECT,INSERT ON gb_private.backtest_report_seals TO gb_core_runtime")
    op.execute("""CREATE POLICY brp_owner_read ON gb_private.backtest_report_pages FOR SELECT TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("""CREATE POLICY brp_owner_insert ON gb_private.backtest_report_pages FOR INSERT TO gb_core_runtime
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND NOT EXISTS(
            SELECT 1 FROM gb_private.backtest_report_seals s
             WHERE s.owner_id=backtest_report_pages.owner_id AND s.run_id=backtest_report_pages.run_id))""")
    # Only never-sealed staging may be discarded; sealed pages are immutable.
    op.execute("""CREATE POLICY brp_owner_discard ON gb_private.backtest_report_pages FOR DELETE TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND NOT EXISTS(
            SELECT 1 FROM gb_private.backtest_report_seals s
             WHERE s.owner_id=backtest_report_pages.owner_id AND s.run_id=backtest_report_pages.run_id))""")
    op.execute("""CREATE POLICY brs_owner_read ON gb_private.backtest_report_seals FOR SELECT TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("""CREATE POLICY brs_owner_insert ON gb_private.backtest_report_seals FOR INSERT TO gb_core_runtime
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND EXISTS(
            SELECT 1 FROM gb_private.strategy_library s
             WHERE s.owner_id=backtest_report_seals.owner_id
               AND s.strategy_id=backtest_report_seals.strategy_id
               AND s.revision_hash=backtest_report_seals.revision_hash
               AND s.archived_at IS NULL))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
