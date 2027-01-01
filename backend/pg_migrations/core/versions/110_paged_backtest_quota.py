"""Bounded, default-disabled quota for retained paged Backtest reports.

No deletion, production enablement, route expansion or market schema changes.
Reservations for unpublished attempts remain charged until separately reviewed
maintenance. Publication releases only unused capacity, not stored bytes.
"""
from alembic import op

revision = "core_110"
down_revision = "core_109"
branch_labels = None
depends_on = None

# Operational quota ceilings for the current bounded opt-in route, not codec
# or two-year admission limits. Operator policy defaults to zero.
MAX_GLOBAL_BYTES = 512 * 1024 * 1024
MAX_ATTEMPT_BYTES = 128 * 1024 * 1024
ROW_CHARGE = 4096


def upgrade():
    op.execute("""CREATE TABLE gb_private.backtest_paged_quota(
        singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
        global_bytes bigint NOT NULL CHECK(global_bytes BETWEEN 0 AND 536870912),
        owner_bytes bigint NOT NULL CHECK(owner_bytes BETWEEN 0 AND global_bytes),
        attempt_bytes bigint NOT NULL CHECK(attempt_bytes>=0 AND attempt_bytes<=134217728
            AND attempt_bytes<=owner_bytes),
        global_pending integer NOT NULL CHECK(global_pending BETWEEN 0 AND 32),
        owner_pending integer NOT NULL CHECK(owner_pending BETWEEN 0 AND global_pending),
        attempt_pages integer NOT NULL CHECK(attempt_pages BETWEEN 0 AND 8192),
        used_bytes bigint NOT NULL DEFAULT 0 CHECK(used_bytes>=0),
        used_pending bigint NOT NULL DEFAULT 0 CHECK(used_pending>=0)
    )""")
    op.execute("INSERT INTO gb_private.backtest_paged_quota VALUES(true,0,0,0,0,0,0,0,0)")
    op.execute("""CREATE TABLE gb_private.backtest_paged_owner_usage(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        used_bytes bigint NOT NULL CHECK(used_bytes>=0),
        used_pending bigint NOT NULL CHECK(used_pending>=0)
    )""")
    op.execute("""CREATE TABLE gb_private.backtest_paged_attempt_usage(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        reserved_bytes bigint NOT NULL CHECK(reserved_bytes>=0),
        charged_bytes bigint NOT NULL CHECK(charged_bytes>=0 AND charged_bytes<=reserved_bytes),
        pages bigint NOT NULL CHECK(pages>=0),
        page_limit integer NOT NULL CHECK(page_limit BETWEEN 0 AND 8192),
        pending boolean NOT NULL,
        admitted boolean NOT NULL,
        CHECK(pending OR reserved_bytes=charged_bytes),
        PRIMARY KEY(owner_id,run_id,attempt_id),
        FOREIGN KEY(owner_id,run_id,attempt_id)
            REFERENCES gb_private.backtest_paged_attempts(owner_id,run_id,attempt_id)
    )""")
    # Conservative logical accounting: charge at least both JSONB's stored
    # size and textual size, plus compressed bytes and fixed row/index margin.
    # This is not a substitute for physical filesystem/WAL capacity admission.
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_json_charge(value jsonb)
        RETURNS bigint LANGUAGE sql STABLE STRICT SET search_path=pg_catalog
        AS $$ SELECT greatest(pg_column_size(value),octet_length(value::text))::bigint $$""")

    # Audit all previously retained attempts, including private abandoned
    # rows. row_security=off fails rather than silently counting a subset
    # if the migration principal cannot read the forced-RLS tables.
    # No previous staged row or parent is modified. Materialize the charge
    # once: repeated pg_column_size evaluations can differ with physical
    # varlena representations, but settled reservation must equal charge.
    op.execute("SET LOCAL row_security=off")
    op.execute("""INSERT INTO gb_private.backtest_paged_attempt_usage
        (owner_id,run_id,attempt_id,reserved_bytes,charged_bytes,pages,page_limit,pending,admitted)
        WITH page_usage AS (
            SELECT owner_id,run_id,attempt_id,count(*) AS pages,
                sum(4096::bigint+octet_length(payload)+gb_private.backtest_paged_json_charge(descriptor))::bigint AS bytes
            FROM gb_private.backtest_paged_pages GROUP BY owner_id,run_id,attempt_id
        ), actual AS MATERIALIZED (
            SELECT a.owner_id,a.run_id,a.attempt_id,coalesce(p.pages,0) AS pages,
                (c.attempt_id IS NULL) AS pending,
                4096::bigint+gb_private.backtest_paged_json_charge(a.input_snapshot)
                    +coalesce(p.bytes,0)
                    +CASE WHEN f.attempt_id IS NOT NULL THEN
                        4096::bigint+octet_length(f.summary_json)
                        +gb_private.backtest_paged_json_charge(f.trade_manifest)
                        +gb_private.backtest_paged_json_charge(f.chart_manifest) ELSE 0 END
                    +CASE WHEN c.attempt_id IS NOT NULL THEN
                        4096::bigint+gb_private.backtest_paged_json_charge(c.input_snapshot)
                        +gb_private.backtest_paged_json_charge(c.report) ELSE 0 END AS bytes
            FROM gb_private.backtest_paged_attempts a
            LEFT JOIN page_usage p USING(owner_id,run_id,attempt_id)
            LEFT JOIN gb_private.backtest_paged_freezes f USING(owner_id,run_id,attempt_id)
            LEFT JOIN gb_private.completed_backtest_reports c
                ON c.owner_id=a.owner_id AND c.run_id=a.run_id
                AND c.attempt_id=a.attempt_id AND c.storage_format='paged_v1'
        )
        SELECT owner_id,run_id,attempt_id,
            CASE WHEN pending THEN greatest(bytes,134217728::bigint) ELSE bytes END,
            bytes,pages,0,pending,false FROM actual""")
    op.execute("""INSERT INTO gb_private.backtest_paged_owner_usage
        SELECT owner_id,sum(reserved_bytes)::bigint,count(*) FILTER(WHERE pending)
        FROM gb_private.backtest_paged_attempt_usage GROUP BY owner_id""")
    op.execute("""UPDATE gb_private.backtest_paged_quota SET
        used_bytes=(SELECT coalesce(sum(reserved_bytes),0)::bigint FROM gb_private.backtest_paged_attempt_usage),
        used_pending=(SELECT count(*) FROM gb_private.backtest_paged_attempt_usage WHERE pending)
        WHERE singleton""")
    op.execute("SET LOCAL row_security=on")

    # Full configured per-attempt reservation is acquired once before
    # expensive rendering; per-page writes never lock the global counter.
    # AFTER INSERT avoids charging any row skipped by ON CONFLICT.
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_reserve()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE cfg record; owned record; n bigint;
        BEGIN
            IF NEW.owner_id IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
                OR NEW.attempt_id::text IS DISTINCT FROM nullif(current_setting('gb.backtest_attempt_id',true),'')
            THEN RAISE EXCEPTION 'invalid Backtest attempt scope' USING ERRCODE='42501'; END IF;
            n := 4096::bigint+gb_private.backtest_paged_json_charge(NEW.input_snapshot);
            SELECT * INTO STRICT cfg FROM gb_private.backtest_paged_quota WHERE singleton FOR UPDATE;
            IF cfg.attempt_bytes<n OR cfg.attempt_pages=0
                OR cfg.used_bytes+cfg.attempt_bytes>cfg.global_bytes OR cfg.used_pending+1>cfg.global_pending
            THEN RAISE EXCEPTION 'paged Backtest quota unavailable' USING ERRCODE='GB001'; END IF;
            INSERT INTO gb_private.backtest_paged_owner_usage(owner_id,used_bytes,used_pending)
                VALUES(NEW.owner_id,0,0) ON CONFLICT(owner_id) DO NOTHING;
            SELECT * INTO STRICT owned FROM gb_private.backtest_paged_owner_usage
                WHERE owner_id=NEW.owner_id FOR UPDATE;
            IF owned.used_bytes+cfg.attempt_bytes>cfg.owner_bytes OR owned.used_pending+1>cfg.owner_pending
            THEN RAISE EXCEPTION 'paged Backtest quota unavailable' USING ERRCODE='GB001'; END IF;
            UPDATE gb_private.backtest_paged_quota SET used_bytes=used_bytes+cfg.attempt_bytes,
                used_pending=used_pending+1 WHERE singleton;
            UPDATE gb_private.backtest_paged_owner_usage SET used_bytes=used_bytes+cfg.attempt_bytes,
                used_pending=used_pending+1 WHERE owner_id=NEW.owner_id;
            INSERT INTO gb_private.backtest_paged_attempt_usage
                VALUES(NEW.owner_id,NEW.run_id,NEW.attempt_id,cfg.attempt_bytes,n,0,cfg.attempt_pages,true,true);
            RETURN NEW;
        END;
        $$""")
    op.execute("""CREATE TRIGGER bpr_quota_reserve AFTER INSERT ON gb_private.backtest_paged_attempts
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_paged_reserve()""")

    # Existing core108 BEFORE guards serialize stage/freeze by the attempt
    # lock. Charge only successful rows, roll back with the statement.
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_charge()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE usage record; n bigint; additional_pages integer;
        BEGIN
            IF NEW.owner_id IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
                OR NEW.attempt_id::text IS DISTINCT FROM nullif(current_setting('gb.backtest_attempt_id',true),'')
            THEN RAISE EXCEPTION 'invalid Backtest attempt scope' USING ERRCODE='42501'; END IF;
            IF TG_TABLE_NAME='backtest_paged_pages' THEN
                n := 4096::bigint+octet_length(NEW.payload)+gb_private.backtest_paged_json_charge(NEW.descriptor);
                additional_pages := 1;
            ELSIF TG_TABLE_NAME='backtest_paged_freezes' THEN
                n := 4096::bigint+octet_length(NEW.summary_json)
                    +gb_private.backtest_paged_json_charge(NEW.trade_manifest)
                    +gb_private.backtest_paged_json_charge(NEW.chart_manifest);
                additional_pages := 0;
            ELSE RAISE EXCEPTION 'invalid Backtest quota target' USING ERRCODE='42501';
            END IF;
            SELECT * INTO STRICT usage FROM gb_private.backtest_paged_attempt_usage
                WHERE (owner_id,run_id,attempt_id)=(NEW.owner_id,NEW.run_id,NEW.attempt_id) FOR UPDATE;
            IF NOT usage.pending OR NOT usage.admitted
                OR usage.charged_bytes+n>usage.reserved_bytes OR usage.pages+additional_pages>usage.page_limit
            THEN RAISE EXCEPTION 'paged Backtest quota unavailable' USING ERRCODE='GB001'; END IF;
            UPDATE gb_private.backtest_paged_attempt_usage SET charged_bytes=charged_bytes+n,
                pages=pages+additional_pages
                WHERE (owner_id,run_id,attempt_id)=(NEW.owner_id,NEW.run_id,NEW.attempt_id);
            RETURN NEW;
        END;
        $$""")
    op.execute("""CREATE TRIGGER bpr_quota_charge_page AFTER INSERT ON gb_private.backtest_paged_pages
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_paged_charge()""")
    op.execute("""CREATE TRIGGER bpr_quota_charge_freeze AFTER INSERT ON gb_private.backtest_paged_freezes
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_paged_charge()""")

    # Only a true winning parent insertion settles reserved capacity. The
    # core108 BEFORE publication guard already validated the frozen binding.
    op.execute("""CREATE FUNCTION gb_private.backtest_paged_settle()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE usage record; n bigint; refund bigint;
        BEGIN
            IF NEW.storage_format='legacy_v1' THEN RETURN NEW; END IF;
            IF NEW.storage_format<>'paged_v1'
                OR NEW.owner_id IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
                OR NEW.attempt_id::text IS DISTINCT FROM nullif(current_setting('gb.backtest_attempt_id',true),'')
            THEN RAISE EXCEPTION 'invalid Backtest attempt scope' USING ERRCODE='42501'; END IF;
            n := 4096::bigint+gb_private.backtest_paged_json_charge(NEW.input_snapshot)
                +gb_private.backtest_paged_json_charge(NEW.report);
            SELECT * INTO STRICT usage FROM gb_private.backtest_paged_attempt_usage
                WHERE (owner_id,run_id,attempt_id)=(NEW.owner_id,NEW.run_id,NEW.attempt_id) FOR UPDATE;
            IF NOT usage.pending OR NOT usage.admitted OR usage.charged_bytes+n>usage.reserved_bytes
            THEN RAISE EXCEPTION 'paged Backtest quota unavailable' USING ERRCODE='GB001'; END IF;
            refund := usage.reserved_bytes-usage.charged_bytes-n;
            UPDATE gb_private.backtest_paged_quota SET used_bytes=used_bytes-refund,
                used_pending=used_pending-1 WHERE singleton;
            UPDATE gb_private.backtest_paged_owner_usage SET used_bytes=used_bytes-refund,
                used_pending=used_pending-1 WHERE owner_id=NEW.owner_id;
            UPDATE gb_private.backtest_paged_attempt_usage SET charged_bytes=charged_bytes+n,
                reserved_bytes=charged_bytes+n,pending=false
                WHERE (owner_id,run_id,attempt_id)=(NEW.owner_id,NEW.run_id,NEW.attempt_id);
            RETURN NEW;
        END;
        $$""")
    op.execute("""CREATE TRIGGER bpr_quota_settle AFTER INSERT ON gb_private.completed_backtest_reports
        FOR EACH ROW EXECUTE FUNCTION gb_private.backtest_paged_settle()""")

    # Default owner-only relation ACLs must remain NULL for exact pg_dump/
    # restore parity. Abort if site-specific default privileges broaden them.
    op.execute("""DO $quota_acl$
        DECLARE name text; role_name text; relation_oid oid;
        BEGIN
            FOREACH name IN ARRAY ARRAY['backtest_paged_quota','backtest_paged_owner_usage','backtest_paged_attempt_usage'] LOOP
                SELECT c.oid INTO STRICT relation_oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='gb_private' AND c.relname=name AND c.relacl IS NULL;
                FOREACH role_name IN ARRAY ARRAY['gb_identity_runtime','gb_account_admin','gb_core_runtime'] LOOP
                    IF has_table_privilege(role_name,relation_oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                    THEN RAISE EXCEPTION 'Backtest quota table has runtime privilege'; END IF;
                END LOOP;
            END LOOP;
        END;
        $quota_acl$""")
    for signature in ("backtest_paged_json_charge(jsonb)", "backtest_paged_reserve()",
                      "backtest_paged_charge()", "backtest_paged_settle()"):
        op.execute(f"REVOKE ALL ON FUNCTION gb_private.{signature} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
