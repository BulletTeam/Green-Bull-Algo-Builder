"""Explicit profile sharing metadata; no implicit access to underlying private rows."""
from alembic import op
revision="core_068"
down_revision="core_067"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.profile_share_settings(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        enabled boolean NOT NULL DEFAULT false,
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )""")
    op.execute("""CREATE TABLE gb_private.profile_share_grants(
        grant_id uuid PRIMARY KEY,
        owner_id uuid NOT NULL REFERENCES gb_private.profile_share_settings(owner_id),
        recipient_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        category text NOT NULL CHECK(category IN ('profile','portfolio','watchlist','strategies','runs')),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        revoked_at timestamptz,
        CHECK(owner_id<>recipient_id),
        CHECK(revoked_at IS NULL OR revoked_at>=created_at)
    )""")
    op.execute("""CREATE UNIQUE INDEX profile_share_active ON gb_private.profile_share_grants(owner_id,recipient_id,category)
        WHERE revoked_at IS NULL""")
    for table in ("profile_share_settings","profile_share_grants"):
        op.execute("REVOKE ALL ON gb_private."+table+" FROM PUBLIC")
        op.execute("ALTER TABLE gb_private."+table+" ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE gb_private."+table+" FORCE ROW LEVEL SECURITY")
        op.execute("GRANT SELECT ON gb_private."+table+" TO gb_core_runtime")
        op.execute("CREATE POLICY share_owner_read ON gb_private."+table+
            " FOR SELECT TO gb_core_runtime USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)")
    # No raw table mutation privilege; all operations below derive their actor
    # from the trusted server transaction, never from a client owner argument.
    op.execute("""CREATE FUNCTION gb_private.profile_share_toggle(value boolean) RETURNS boolean
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
      DECLARE actor uuid := nullif(current_setting('gb.user_id',true),'')::uuid;
      BEGIN
        IF actor IS NULL OR value IS NULL OR NOT EXISTS(SELECT 1 FROM gb_identity.users WHERE uid=actor AND active) THEN
          RAISE EXCEPTION 'sharing unavailable' USING ERRCODE='42501';
        END IF;
        INSERT INTO gb_private.profile_share_settings(owner_id,enabled) VALUES(actor,value)
          ON CONFLICT(owner_id) DO UPDATE SET enabled=EXCLUDED.enabled,updated_at=clock_timestamp();
        IF NOT value THEN
          UPDATE gb_private.profile_share_grants SET revoked_at=clock_timestamp() WHERE owner_id=actor AND revoked_at IS NULL;
        END IF;
        RETURN value;
      END $$""")
    op.execute("""CREATE FUNCTION gb_private.profile_share_search(prefix text) RETURNS TABLE(recipient_id uuid,username text)
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
        SELECT u.uid,u.username FROM gb_identity.users u
        WHERE prefix ~ '^[a-z0-9_]{3,32}$' AND u.active
          AND u.uid<>nullif(current_setting('gb.user_id',true),'')::uuid
          AND EXISTS(SELECT 1 FROM gb_identity.users a WHERE a.uid=nullif(current_setting('gb.user_id',true),'')::uuid AND a.active)
          AND left(u.username,length(prefix))=prefix
        ORDER BY u.username LIMIT 20
      $$""")
    op.execute("""CREATE FUNCTION gb_private.profile_share_grant(id uuid,recipient uuid,kind text) RETURNS uuid
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
      DECLARE actor uuid := nullif(current_setting('gb.user_id',true),'')::uuid;
      DECLARE permitted boolean;
      DECLARE granted uuid;
      BEGIN
        IF actor IS NULL OR id IS NULL OR recipient IS NULL OR actor=recipient
          OR kind IS NULL OR kind NOT IN ('profile','portfolio','watchlist','strategies','runs')
          OR NOT EXISTS(SELECT 1 FROM gb_identity.users WHERE uid=actor AND active)
          OR NOT EXISTS(SELECT 1 FROM gb_identity.users WHERE uid=recipient AND active) THEN
          RAISE EXCEPTION 'sharing unavailable' USING ERRCODE='42501';
        END IF;
        SELECT enabled INTO permitted FROM gb_private.profile_share_settings WHERE owner_id=actor FOR UPDATE;
        IF permitted IS DISTINCT FROM true THEN RAISE EXCEPTION 'sharing disabled' USING ERRCODE='42501'; END IF;
        INSERT INTO gb_private.profile_share_grants(grant_id,owner_id,recipient_id,category)
          VALUES(id,actor,recipient,kind)
          ON CONFLICT(owner_id,recipient_id,category) WHERE revoked_at IS NULL DO NOTHING
          RETURNING grant_id INTO granted;
        IF granted IS NULL THEN
          SELECT grant_id INTO granted FROM gb_private.profile_share_grants
            WHERE owner_id=actor AND recipient_id=recipient AND category=kind AND revoked_at IS NULL;
        END IF;
        RETURN granted;
      END $$""")
    op.execute("""CREATE FUNCTION gb_private.profile_share_revoke(id uuid) RETURNS boolean
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
      DECLARE actor uuid := nullif(current_setting('gb.user_id',true),'')::uuid;
      BEGIN
        IF actor IS NULL THEN RETURN false; END IF;
        UPDATE gb_private.profile_share_grants SET revoked_at=clock_timestamp()
          WHERE owner_id=actor AND grant_id=id AND revoked_at IS NULL;
        RETURN FOUND;
      END $$""")
    op.execute("""CREATE FUNCTION gb_private.profile_share_allowed(source uuid,kind text) RETURNS boolean
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
        SELECT EXISTS(SELECT 1 FROM gb_private.profile_share_grants g
          JOIN gb_private.profile_share_settings s ON s.owner_id=g.owner_id AND s.enabled
          JOIN gb_identity.users o ON o.uid=g.owner_id AND o.active
          JOIN gb_identity.users r ON r.uid=g.recipient_id AND r.active
          WHERE g.owner_id=source AND g.recipient_id=nullif(current_setting('gb.user_id',true),'')::uuid
            AND g.category=kind AND g.revoked_at IS NULL)
      $$""")
    for signature in ("profile_share_toggle(boolean)","profile_share_search(text)",
                      "profile_share_grant(uuid,uuid,text)","profile_share_revoke(uuid)",
                      "profile_share_allowed(uuid,text)"):
        op.execute("REVOKE ALL ON FUNCTION gb_private."+signature+" FROM PUBLIC")
        op.execute("GRANT EXECUTE ON FUNCTION gb_private."+signature+" TO gb_core_runtime")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
