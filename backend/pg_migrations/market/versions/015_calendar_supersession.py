"""Immutable reviewed calendar versions and exact BSE Muhurat correction admission.

Migration itself preserves existing rows and publishes no correction. Only the
migration administrator may execute the separately confirmed two-date operation.
Existing Market014 generation triggers on the canonical projection and source
rows cover every admitted correction; old versions and provenance remain intact.
"""
from alembic import op

revision = "market_015"
down_revision = "market_014"
branch_labels = None
depends_on = None

PLAN = "f582a232a1272f67430579f0f7f656ee0f22aaf1681cee51ae9fb9f7bd84f29b"
SOURCE = "reviewed_calendar_supersession_v1"
FETCHED = "2027-01-02T16:59:47+00:00"
# Frozen independently reviewed #827 evidence. No arbitrary caller row or URL.
ROWS = """(date '2024-11-01',
 'https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20241101_F_0000.CSV',
 '7fa8512af8dcad292b01bc0125e17ff42cd11f71e0bb1ef9931a1fb667597a48',
 'https://www.bseindia.com/markets/MarketInfo/DispNewNoticesCirculars.aspx?page=20241019-1',
 'ec37d58cfdd6cf6676f40d2d44aad21596abf06720c1bbc50572d88c21f6fbb5',
 '[[1080,1140]]'::jsonb),
 (date '2025-10-21',
 'https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20251021_F_0000.CSV',
 '0cd9d0cba55d58986fb03634115eb486878e3e9f76ead076a0e4d452f724fe8e',
 'https://www.bseindia.com/markets/MarketInfo/DispNewNoticesCirculars.aspx?page=20250922-21',
 '60a12e87ef359e2f8e95ec946a723124178e0edda9840fa7e5c92e797171febd',
 '[[825,885]]'::jsonb)"""


def upgrade():
    op.execute("SELECT pg_catalog.pg_advisory_xact_lock(573418684)")
    op.execute("""CREATE TABLE gb_market.reviewed_session_versions (
        segment text NOT NULL CONSTRAINT calendar_version_segment_check
            CHECK(segment IN ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO')),
        trade_day date NOT NULL CONSTRAINT calendar_version_day_check CHECK(isfinite(trade_day)),
        status text NOT NULL CONSTRAINT calendar_version_status_check CHECK(status IN ('open','closed')),
        source_url text NOT NULL CONSTRAINT calendar_version_url_check CHECK(length(source_url) BETWEEN 1 AND 2048),
        spans jsonb NOT NULL CONSTRAINT calendar_version_spans_check CHECK(jsonb_typeof(spans)='array'),
        evidence_digest text NOT NULL CONSTRAINT calendar_version_digest_check
            CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        batch_digest text NOT NULL CONSTRAINT calendar_version_batch_check
            CHECK(batch_digest ~ '^[0-9a-f]{64}$'),
        previous_evidence_digest text CONSTRAINT calendar_version_previous_check
            CHECK(previous_evidence_digest ~ '^[0-9a-f]{64}$' AND previous_evidence_digest<>evidence_digest),
        accepted_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT calendar_version_pk PRIMARY KEY(segment,trade_day,source_url,evidence_digest),
        CONSTRAINT calendar_version_digest_identity UNIQUE(segment,trade_day,evidence_digest),
        CONSTRAINT calendar_version_no_branch UNIQUE(segment,trade_day,previous_evidence_digest),
        CONSTRAINT calendar_version_predecessor FOREIGN KEY(segment,trade_day,previous_evidence_digest)
            REFERENCES gb_market.reviewed_session_versions(segment,trade_day,evidence_digest)
    )""")
    # Preserve all existing canonical observations, including their original batch
    # digest. Historical digest is retained, not tied to mutable runtime projection.
    op.execute("""INSERT INTO gb_market.reviewed_session_versions
        (segment,trade_day,status,source_url,spans,evidence_digest,batch_digest)
        SELECT segment,trade_day,status,source_url,spans,evidence_digest,batch_digest
        FROM gb_market.reviewed_session_days""")
    op.execute("""REVOKE ALL ON gb_market.reviewed_session_versions
        FROM PUBLIC,gb_market_reader,gb_market_ingest""")
    op.execute("GRANT SELECT ON gb_market.reviewed_session_versions TO gb_market_reader")
    # Repoint only the source-row FK. Its existing rows are never rewritten,
    # removed, or reattributed. Use catalog identity, not an auto-truncated name.
    op.execute("""DO $$ DECLARE old_fk text; BEGIN
        SELECT conname INTO STRICT old_fk FROM pg_catalog.pg_constraint
        WHERE conrelid='gb_market.reviewed_session_sources'::regclass
          AND confrelid='gb_market.reviewed_session_days'::regclass AND contype='f';
        EXECUTE pg_catalog.format('ALTER TABLE gb_market.reviewed_session_sources DROP CONSTRAINT %I',old_fk);
    END $$""")
    op.execute("""ALTER TABLE gb_market.reviewed_session_sources
        ADD CONSTRAINT reviewed_session_source_version_fk
        FOREIGN KEY(segment,trade_day,source_url,evidence_digest)
        REFERENCES gb_market.reviewed_session_versions(segment,trade_day,source_url,evidence_digest)""")

    # Ordinary calendar imports still insert canonical day exactly once. Mirror
    # each into immutable history before the independent source metadata insert.
    op.execute("""CREATE FUNCTION gb_market.calendar_record_initial_version() RETURNS trigger
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
      BEGIN
        INSERT INTO gb_market.reviewed_session_versions
          (segment,trade_day,status,source_url,spans,evidence_digest,batch_digest)
        VALUES(NEW.segment,NEW.trade_day,NEW.status,NEW.source_url,NEW.spans,NEW.evidence_digest,NEW.batch_digest);
        RETURN NEW;
      END $$""")
    op.execute("REVOKE ALL ON FUNCTION gb_market.calendar_record_initial_version() FROM PUBLIC")
    op.execute("""CREATE TRIGGER calendar_initial_version AFTER INSERT ON gb_market.reviewed_session_days
        FOR EACH ROW EXECUTE FUNCTION gb_market.calendar_record_initial_version()""")
    op.execute("ALTER TABLE gb_market.reviewed_session_days ENABLE ALWAYS TRIGGER calendar_initial_version")

    # Only a version with an explicit old digest may become canonical. The
    # historical table is not writable by ingest/reader, and the trusted
    # correction function below accepts just the two reviewed identities.
    op.execute("""CREATE FUNCTION gb_market.calendar_projection_version_guard() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF NEW IS NOT DISTINCT FROM OLD THEN RETURN NEW; END IF;
        IF (NEW.segment,NEW.trade_day) IS DISTINCT FROM (OLD.segment,OLD.trade_day)
           OR NOT EXISTS(SELECT 1 FROM gb_market.reviewed_session_versions v
             WHERE (v.segment,v.trade_day,v.status,v.source_url,v.spans,v.evidence_digest,v.batch_digest,
                    v.previous_evidence_digest) =
                   (NEW.segment,NEW.trade_day,NEW.status,NEW.source_url,NEW.spans,NEW.evidence_digest,
                    NEW.batch_digest,OLD.evidence_digest)) THEN
          RAISE EXCEPTION 'Canonical calendar update requires an exact appended predecessor-bound version';
        END IF;
        RETURN NEW;
      END $$""")
    op.execute("REVOKE ALL ON FUNCTION gb_market.calendar_projection_version_guard() FROM PUBLIC")
    op.execute("""CREATE TRIGGER calendar_projection_version_guard BEFORE UPDATE ON gb_market.reviewed_session_days
        FOR EACH ROW EXECUTE FUNCTION gb_market.calendar_projection_version_guard()""")
    op.execute("ALTER TABLE gb_market.reviewed_session_days ENABLE ALWAYS TRIGGER calendar_projection_version_guard")

    op.execute("""CREATE FUNCTION gb_market.calendar_immutable_version_guard() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN RAISE EXCEPTION 'Reviewed calendar versions are immutable'; END $$""")
    op.execute("REVOKE ALL ON FUNCTION gb_market.calendar_immutable_version_guard() FROM PUBLIC")
    op.execute("""CREATE TRIGGER calendar_immutable_versions BEFORE UPDATE OR DELETE OR TRUNCATE
      ON gb_market.reviewed_session_versions FOR EACH STATEMENT
      EXECUTE FUNCTION gb_market.calendar_immutable_version_guard()""")
    op.execute("ALTER TABLE gb_market.reviewed_session_versions ENABLE ALWAYS TRIGGER calendar_immutable_versions")

    # SECURITY INVOKER: no privilege elevation. Runtime roles have no execute
    # grant and cannot write any revision. The caller is the migration admin in
    # an independently approved transaction. Plan digest is necessary, not an
    # assertion of user approval. Correct both candidates atomically or neither.
    op.execute(f"""CREATE FUNCTION gb_market.supersede_bse_muhurat_v1(expected_plan text) RETURNS text
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      DECLARE item record; current_row gb_market.reviewed_session_days%ROWTYPE;
              old_count integer := 0; corrected_count integer := 0; updated integer;
      BEGIN
        IF expected_plan IS DISTINCT FROM '{PLAN}' THEN
          RAISE EXCEPTION 'Reviewed calendar correction digest mismatch';
        END IF;
        IF timestamptz '{FETCHED}' > pg_catalog.transaction_timestamp() THEN
          RAISE EXCEPTION 'Reviewed calendar source is future-dated';
        END IF;
        PERFORM pg_catalog.pg_advisory_xact_lock(573418684);
        FOR item IN SELECT * FROM (VALUES {ROWS}) v(d,old_url,old_sha,new_url,new_sha,new_spans) LOOP
          SELECT * INTO STRICT current_row FROM gb_market.reviewed_session_days
          WHERE segment='BSE_EQ' AND trade_day=item.d FOR UPDATE;
          IF NOT EXISTS(SELECT 1 FROM gb_market.reviewed_session_versions h
             WHERE (h.segment,h.trade_day,h.status,h.source_url,h.spans,h.evidence_digest)=
                   ('BSE_EQ',item.d,'open',item.old_url,'[[555,930]]'::jsonb,item.old_sha)
               AND h.previous_evidence_digest IS NULL)
             OR NOT EXISTS(SELECT 1 FROM gb_market.reviewed_session_sources s
               WHERE (s.segment,s.trade_day,s.source_url,s.evidence_digest)=
                     ('BSE_EQ',item.d,item.old_url,item.old_sha)
                 AND s.fetched_at<=pg_catalog.transaction_timestamp()) THEN
            RAISE EXCEPTION 'Original reviewed calendar witness unavailable';
          END IF;
          IF (current_row.status,current_row.source_url,current_row.spans,current_row.evidence_digest)=
             ('open',item.old_url,'[[555,930]]'::jsonb,item.old_sha) THEN
            IF NOT EXISTS(SELECT 1 FROM gb_market.reviewed_session_versions h
                WHERE (h.segment,h.trade_day,h.evidence_digest,h.batch_digest)=
                    ('BSE_EQ',item.d,item.old_sha,current_row.batch_digest)) THEN
              RAISE EXCEPTION 'Canonical calendar original batch mismatch';
            END IF;
            old_count := old_count+1;
          ELSIF (current_row.status,current_row.source_url,current_row.spans,current_row.evidence_digest,
                 current_row.batch_digest)=('open',item.new_url,item.new_spans,item.new_sha,'{PLAN}')
             AND EXISTS(SELECT 1 FROM gb_market.reviewed_session_versions h
                WHERE (h.segment,h.trade_day,h.status,h.source_url,h.spans,h.evidence_digest,
                       h.batch_digest,h.previous_evidence_digest)=
                   ('BSE_EQ',item.d,'open',item.new_url,item.new_spans,item.new_sha,'{PLAN}',item.old_sha))
             AND EXISTS(SELECT 1 FROM gb_market.reviewed_session_sources s
                WHERE (s.segment,s.trade_day,s.source_url,s.evidence_digest,s.fetched_at,
                       s.valid_from,s.valid_through,s.batch_digest)=
                   ('BSE_EQ',item.d,item.new_url,item.new_sha,timestamptz '{FETCHED}',
                    item.d,item.d,'{PLAN}')) THEN
            corrected_count := corrected_count+1;
          ELSE
            RAISE EXCEPTION 'Canonical calendar old row changed; correction refused';
          END IF;
        END LOOP;
        IF corrected_count=2 THEN
          IF NOT EXISTS(SELECT 1 FROM gb_market.reference_batches
              WHERE (digest,kind,source,observation_count)=('{PLAN}','calendar','{SOURCE}',2)) THEN
            RAISE EXCEPTION 'Reviewed calendar correction receipt mismatch';
          END IF;
          RETURN 'already_applied';
        END IF;
        IF old_count<>2 THEN RAISE EXCEPTION 'Partial calendar correction state; refused'; END IF;
        INSERT INTO gb_market.reference_batches(digest,kind,source,observation_count)
        VALUES('{PLAN}','calendar','{SOURCE}',2);
        FOR item IN SELECT * FROM (VALUES {ROWS}) v(d,old_url,old_sha,new_url,new_sha,new_spans) LOOP
          INSERT INTO gb_market.reviewed_session_versions
            (segment,trade_day,status,source_url,spans,evidence_digest,batch_digest,previous_evidence_digest)
          VALUES('BSE_EQ',item.d,'open',item.new_url,item.new_spans,item.new_sha,'{PLAN}',item.old_sha);
          INSERT INTO gb_market.reviewed_session_sources
            (segment,trade_day,fetched_at,valid_from,valid_through,source_url,evidence_digest,batch_digest)
          VALUES('BSE_EQ',item.d,timestamptz '{FETCHED}',item.d,item.d,item.new_url,item.new_sha,'{PLAN}');
          UPDATE gb_market.reviewed_session_days
            SET status='open',source_url=item.new_url,spans=item.new_spans,
                evidence_digest=item.new_sha,batch_digest='{PLAN}'
            WHERE segment='BSE_EQ' AND trade_day=item.d AND evidence_digest=item.old_sha;
          GET DIAGNOSTICS updated = ROW_COUNT;
          IF updated<>1 THEN RAISE EXCEPTION 'Reviewed calendar correction lost canonical row'; END IF;
        END LOOP;
        RETURN 'applied';
      END $$""")
    op.execute("""REVOKE ALL ON FUNCTION gb_market.supersede_bse_muhurat_v1(text)
        FROM PUBLIC,gb_market_ingest,gb_market_reader""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
