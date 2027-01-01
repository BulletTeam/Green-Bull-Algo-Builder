"""Private immutable preprocessed central model snapshots (disabled by default).

No market schema or public endpoint changes. Reservations including failed attempts\nremain charged until a separately reviewed maintenance cleanup; no auto-deletion.\nExplicit storage admission must
enable capacity in the private quota configuration before any attempt starts.
"""
from alembic import op

revision = "core_109"
down_revision = "core_108"  # candidate: verify the final merged head first
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.model_snapshot_quota(
        singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
        global_bytes bigint NOT NULL CHECK(global_bytes BETWEEN 0 AND 536870912),
        owner_bytes bigint NOT NULL CHECK(owner_bytes BETWEEN 0 AND global_bytes),
        global_attempts integer NOT NULL CHECK(global_attempts BETWEEN 0 AND 32),
        owner_attempts integer NOT NULL CHECK(owner_attempts BETWEEN 0 AND global_attempts),
        used_bytes bigint NOT NULL DEFAULT 0 CHECK(used_bytes>=0),
        used_attempts integer NOT NULL DEFAULT 0 CHECK(used_attempts>=0)
    )""")
    op.execute("INSERT INTO gb_private.model_snapshot_quota VALUES(true,0,0,0,0,0,0)")
    op.execute("""CREATE TABLE gb_private.model_snapshot_owner_usage(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        used_bytes bigint NOT NULL CHECK(used_bytes>=0),
        used_attempts integer NOT NULL CHECK(used_attempts>=0)
    )""")
    op.execute("""CREATE TABLE gb_private.model_snapshot_attempts(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        attempt_id uuid NOT NULL,
        strategy_id uuid NOT NULL REFERENCES gb_private.strategy_library(strategy_id),
        revision_hash text NOT NULL CHECK(revision_hash ~ '^[0-9a-f]{64}$'),
        engine_hash text NOT NULL CHECK(engine_hash ~ '^[0-9a-f]{64}$'),
        source_hash text NOT NULL CHECK(source_hash ~ '^[0-9a-f]{64}$'),
        receipt_hash text NOT NULL CHECK(receipt_hash ~ '^[0-9a-f]{64}$'),
        binding_hash text NOT NULL CHECK(binding_hash ~ '^[0-9a-f]{64}$'),
        model_hash text NOT NULL CHECK(model_hash ~ '^[0-9a-f]{64}$'),
        codec_version integer NOT NULL CHECK(codec_version=1),
        instrument text NOT NULL CHECK(instrument IN ('N50','BN','SEN','FIN')),
        first_day date NOT NULL,
        last_day date NOT NULL CHECK(last_day-first_day BETWEEN 0 AND 731),
        payload_budget integer NOT NULL CHECK(payload_budget BETWEEN 1 AND 134217728),
        frame_budget integer NOT NULL CHECK(frame_budget BETWEEN 1 AND 8192),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,attempt_id),
        UNIQUE(owner_id,attempt_id,strategy_id,revision_hash,instrument,first_day,last_day,
               source_hash,receipt_hash,engine_hash,codec_version)
    )""")
    # The internal counters reserve full payload, manifest and per-frame
    # metadata budget at admission; they are never exposed to runtime SQL.
    op.execute("""CREATE TABLE gb_private.model_snapshot_attempt_usage(
        owner_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        payload_budget integer NOT NULL,
        frame_budget integer NOT NULL,
        next_ordinal integer NOT NULL DEFAULT 0,
        used_payload bigint NOT NULL DEFAULT 0,
        frozen boolean NOT NULL DEFAULT false,
        PRIMARY KEY(owner_id,attempt_id),
        FOREIGN KEY(owner_id,attempt_id) REFERENCES gb_private.model_snapshot_attempts
    )""")
    op.execute("""CREATE TABLE gb_private.model_snapshot_frames(
        owner_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        ordinal integer NOT NULL CHECK(ordinal>=0),
        payload bytea NOT NULL CHECK(octet_length(payload) BETWEEN 1 AND 115712),
        packed_sha256 text NOT NULL CHECK(packed_sha256 ~ '^[0-9a-f]{64}$'
            AND encode(sha256(payload),'hex')=packed_sha256),
        PRIMARY KEY(owner_id,attempt_id,ordinal),
        FOREIGN KEY(owner_id,attempt_id) REFERENCES gb_private.model_snapshot_attempts
    )""")
    op.execute("""CREATE TABLE gb_private.model_snapshot_frozen(
        owner_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        manifest bytea NOT NULL CHECK(octet_length(manifest) BETWEEN 1 AND 8388608),
        manifest_sha256 text NOT NULL CHECK(manifest_sha256 ~ '^[0-9a-f]{64}$'
            AND encode(sha256(manifest),'hex')=manifest_sha256),
        seal_hash text NOT NULL CHECK(seal_hash ~ '^[0-9a-f]{64}$'),
        payload_bytes integer NOT NULL CHECK(payload_bytes BETWEEN 1 AND 134217728),
        frame_count integer NOT NULL CHECK(frame_count BETWEEN 1 AND 8192),
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,attempt_id),
        UNIQUE(owner_id,attempt_id,seal_hash),
        FOREIGN KEY(owner_id,attempt_id) REFERENCES gb_private.model_snapshot_attempts
    )""")
    op.execute("""CREATE TABLE gb_private.model_snapshot_seals(
        owner_id uuid NOT NULL,
        attempt_id uuid NOT NULL,
        strategy_id uuid NOT NULL,
        revision_hash text NOT NULL,
        instrument text NOT NULL,
        first_day date NOT NULL,
        last_day date NOT NULL,
        source_hash text NOT NULL,
        receipt_hash text NOT NULL,
        engine_hash text NOT NULL,
        codec_version integer NOT NULL,
        seal_hash text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(owner_id,strategy_id,revision_hash,instrument,first_day,last_day,
                    source_hash,receipt_hash,engine_hash,codec_version),
        UNIQUE(owner_id,attempt_id),
        FOREIGN KEY(owner_id,attempt_id,seal_hash) REFERENCES gb_private.model_snapshot_frozen
            (owner_id,attempt_id,seal_hash),
        FOREIGN KEY(owner_id,attempt_id,strategy_id,revision_hash,instrument,first_day,last_day,
                    source_hash,receipt_hash,engine_hash,codec_version)
          REFERENCES gb_private.model_snapshot_attempts(owner_id,attempt_id,strategy_id,revision_hash,
                    instrument,first_day,last_day,source_hash,receipt_hash,engine_hash,codec_version)
    )""")
    op.execute("""CREATE FUNCTION gb_private.reserve_model_snapshot() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE reservation bigint; cfg record; owned record;
        BEGIN
            IF NEW.owner_id IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
                OR NEW.attempt_id::text IS DISTINCT FROM nullif(current_setting('gb.model_snapshot_attempt_id',true),'')
                THEN RAISE EXCEPTION 'invalid snapshot owner/attempt'; END IF;
            reservation := NEW.payload_budget::bigint + 8388608 + NEW.frame_budget::bigint*512;
            SELECT * INTO STRICT cfg FROM gb_private.model_snapshot_quota WHERE singleton FOR UPDATE;
            INSERT INTO gb_private.model_snapshot_owner_usage(owner_id,used_bytes,used_attempts)
                VALUES(NEW.owner_id,0,0) ON CONFLICT(owner_id) DO NOTHING;
            SELECT * INTO STRICT owned FROM gb_private.model_snapshot_owner_usage
                WHERE owner_id=NEW.owner_id FOR UPDATE;
            IF cfg.used_bytes+reservation>cfg.global_bytes OR cfg.used_attempts+1>cfg.global_attempts
                OR owned.used_bytes+reservation>cfg.owner_bytes OR owned.used_attempts+1>cfg.owner_attempts
            THEN RAISE EXCEPTION 'model snapshot quota unavailable'; END IF;
            UPDATE gb_private.model_snapshot_quota SET used_bytes=used_bytes+reservation,
                used_attempts=used_attempts+1 WHERE singleton;
            UPDATE gb_private.model_snapshot_owner_usage SET used_bytes=used_bytes+reservation,
                used_attempts=used_attempts+1 WHERE owner_id=NEW.owner_id;
            INSERT INTO gb_private.model_snapshot_attempt_usage(owner_id,attempt_id,payload_budget,frame_budget)
                VALUES(NEW.owner_id,NEW.attempt_id,NEW.payload_budget,NEW.frame_budget);
            RETURN NEW;
        END $$""")
    # Counter writes serialize admission, append and freeze. At stricter
    # transaction isolation, any conflicting update aborts rather than reusing
    # a stale counter row. Runtime default remains read committed.
    # AFTER INSERT: the attempt FK is already present; transaction rollback
    # reverts admission as well if any owner / quota constraint fails.
    op.execute("CREATE TRIGGER reserve_model_snapshot AFTER INSERT ON gb_private.model_snapshot_attempts FOR EACH ROW EXECUTE FUNCTION gb_private.reserve_model_snapshot()")
    op.execute("""CREATE FUNCTION gb_private.append_model_snapshot_frame() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE usage record; n integer;
        BEGIN
            -- Scope is the server-authenticated transaction GUC, not input.
            IF NEW.owner_id IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
                OR NEW.attempt_id::text IS DISTINCT FROM nullif(current_setting('gb.model_snapshot_attempt_id',true),'')
                THEN RAISE EXCEPTION 'invalid snapshot owner/attempt'; END IF;
            SELECT * INTO STRICT usage FROM gb_private.model_snapshot_attempt_usage
                WHERE owner_id=NEW.owner_id AND attempt_id=NEW.attempt_id FOR UPDATE;
            n := octet_length(NEW.payload);
            IF usage.frozen OR NEW.ordinal<>usage.next_ordinal OR usage.next_ordinal>=usage.frame_budget
                OR usage.used_payload+n>usage.payload_budget
            THEN RAISE EXCEPTION 'model frame invalid state or budget'; END IF;
            UPDATE gb_private.model_snapshot_attempt_usage SET next_ordinal=next_ordinal+1,
                used_payload=used_payload+n WHERE owner_id=NEW.owner_id AND attempt_id=NEW.attempt_id;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER append_model_snapshot_frame BEFORE INSERT ON gb_private.model_snapshot_frames FOR EACH ROW EXECUTE FUNCTION gb_private.append_model_snapshot_frame()")
    op.execute("""CREATE FUNCTION gb_private.freeze_model_snapshot() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE usage record;
        BEGIN
            IF NEW.owner_id IS DISTINCT FROM nullif(current_setting('gb.user_id',true),'')::uuid
                OR NEW.attempt_id::text IS DISTINCT FROM nullif(current_setting('gb.model_snapshot_attempt_id',true),'')
                THEN RAISE EXCEPTION 'invalid snapshot owner/attempt'; END IF;
            SELECT * INTO STRICT usage FROM gb_private.model_snapshot_attempt_usage
                WHERE owner_id=NEW.owner_id AND attempt_id=NEW.attempt_id FOR UPDATE;
            IF usage.frozen OR usage.next_ordinal<>NEW.frame_count
                OR usage.used_payload<>NEW.payload_bytes
            THEN RAISE EXCEPTION 'model freeze frame totals mismatch'; END IF;
            UPDATE gb_private.model_snapshot_attempt_usage SET frozen=true
                WHERE owner_id=NEW.owner_id AND attempt_id=NEW.attempt_id;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER freeze_model_snapshot BEFORE INSERT ON gb_private.model_snapshot_frozen FOR EACH ROW EXECUTE FUNCTION gb_private.freeze_model_snapshot()")
    for function in ("reserve_model_snapshot","append_model_snapshot_frame","freeze_model_snapshot"):
        op.execute(f"REVOKE ALL ON FUNCTION gb_private.{function}() FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
    # Ordinary PostgreSQL table defaults are owner-only. Preserve default
    # NULL ACLs for these internal relations: pg_dump/restore normalizes
    # explicit owner-only ACLs to NULL and exact schema rehearsal must match.
    # Abort if a deployment has unexpected default grants or role inheritance;
    # do not silently grant access or relax the backup fingerprint.
    op.execute("""DO $$
        DECLARE t text; runtime_role text;
        BEGIN
            FOREACH t IN ARRAY ARRAY['model_snapshot_quota','model_snapshot_owner_usage','model_snapshot_attempt_usage']
            LOOP
                IF EXISTS(SELECT 1 FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='gb_private' AND c.relname=t AND c.relacl IS NOT NULL)
                THEN RAISE EXCEPTION 'unexpected ACL on private snapshot quota relation'; END IF;
                FOREACH runtime_role IN ARRAY ARRAY['gb_identity_runtime','gb_account_admin','gb_core_runtime']
                LOOP
                    IF pg_catalog.has_table_privilege(runtime_role,
                        pg_catalog.format('gb_private.%I',t),
                        'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                    THEN RAISE EXCEPTION 'unexpected runtime access to private snapshot quota relation'; END IF;
                END LOOP;
            END LOOP;
        END $$""")
    scope = "owner_id=nullif(current_setting('gb.user_id',true),'')::uuid"
    attempt_scope = "attempt_id::text=nullif(current_setting('gb.model_snapshot_attempt_id',true),'')"
    for table in ("model_snapshot_attempts","model_snapshot_frames","model_snapshot_frozen","model_snapshot_seals"):
        op.execute(f"REVOKE ALL ON gb_private.{table} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
        op.execute(f"GRANT SELECT,INSERT ON gb_private.{table} TO gb_core_runtime")
        op.execute(f"ALTER TABLE gb_private.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE gb_private.{table} FORCE ROW LEVEL SECURITY")
        visible = scope
        if table != "model_snapshot_seals":
            published = f"EXISTS(SELECT 1 FROM gb_private.model_snapshot_seals s WHERE s.owner_id={table}.owner_id AND s.attempt_id={table}.attempt_id)"
            visible += f" AND ({attempt_scope} OR {published})"
        op.execute(f"CREATE POLICY owner_select ON gb_private.{table} FOR SELECT TO gb_core_runtime USING({visible})")
        extra = ""
        if table in ("model_snapshot_attempts","model_snapshot_seals"):
            extra = f""" AND EXISTS(SELECT 1 FROM gb_private.strategy_library s
                WHERE s.owner_id={table}.owner_id AND s.strategy_id={table}.strategy_id
                    AND s.revision_hash={table}.revision_hash AND s.instrument={table}.instrument
                    AND s.archived_at IS NULL)"""
        op.execute(f"CREATE POLICY owner_insert ON gb_private.{table} FOR INSERT TO gb_core_runtime WITH CHECK({scope} AND {attempt_scope}{extra})")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
