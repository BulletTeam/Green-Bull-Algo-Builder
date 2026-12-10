"""Opt-in recipient readers for existing profile share permissions."""
from alembic import op

revision="core_091"
down_revision="core_068"
branch_labels=None
depends_on=None

def upgrade():
    # Existing grants intentionally stay metadata-only until an explicit publish.
    op.execute("""ALTER TABLE gb_private.profile_share_grants
        ADD COLUMN data_consent_version integer,
        ADD CONSTRAINT profile_share_data_consent_v1 CHECK(data_consent_version=1)""")
    op.execute("""CREATE INDEX profile_share_inbox ON gb_private.profile_share_grants(recipient_id,grant_id)
        WHERE revoked_at IS NULL AND data_consent_version=1""")
    # Any existing internal permission checks must also honor publication.
    op.execute("""CREATE OR REPLACE FUNCTION gb_private.profile_share_allowed(source uuid,kind text) RETURNS boolean
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
        SELECT EXISTS(SELECT 1 FROM gb_private.profile_share_grants g
          JOIN gb_private.profile_share_settings s ON s.owner_id=g.owner_id AND s.enabled
          JOIN gb_identity.users o ON o.uid=g.owner_id AND o.active
          JOIN gb_identity.users r ON r.uid=g.recipient_id AND r.active
          WHERE g.owner_id=source AND g.recipient_id=nullif(current_setting('gb.user_id',true),'')::uuid
            AND g.category=kind AND g.revoked_at IS NULL AND g.data_consent_version=1)
      $$""")
    op.execute("""CREATE FUNCTION gb_private.profile_share_publish(id uuid, consent integer) RETURNS boolean
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
      DECLARE actor uuid := nullif(current_setting('gb.user_id',true),'')::uuid;
      BEGIN
        IF consent IS DISTINCT FROM 1 OR actor IS NULL THEN RETURN false; END IF;
        PERFORM 1 FROM gb_private.profile_share_settings WHERE owner_id=actor AND enabled FOR UPDATE;
        IF NOT FOUND THEN RETURN false; END IF;
        UPDATE gb_private.profile_share_grants g SET data_consent_version=1
          WHERE g.owner_id=actor AND g.grant_id=id AND g.revoked_at IS NULL
            AND EXISTS(SELECT 1 FROM gb_identity.users WHERE uid=actor AND active)
            AND EXISTS(SELECT 1 FROM gb_identity.users WHERE uid=g.recipient_id AND active);
        RETURN FOUND;
      END $$""")
    op.execute("""CREATE FUNCTION gb_private.profile_share_incoming(after_id uuid)
        RETURNS TABLE(grant_id uuid,username text,category text)
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
        SELECT g.grant_id,o.username,g.category FROM gb_private.profile_share_grants g
          JOIN gb_private.profile_share_settings s ON s.owner_id=g.owner_id AND s.enabled
          JOIN gb_identity.users o ON o.uid=g.owner_id AND o.active
          JOIN gb_identity.users r ON r.uid=g.recipient_id AND r.active
          WHERE g.recipient_id=nullif(current_setting('gb.user_id',true),'')::uuid
            AND g.revoked_at IS NULL AND g.data_consent_version=1
            AND (after_id IS NULL OR g.grant_id>after_id)
          ORDER BY g.grant_id LIMIT 101
      $$""")
    op.execute("""CREATE FUNCTION gb_private.profile_share_read(id uuid, page_offset integer) RETURNS jsonb
      LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
      DECLARE source uuid; kind text; source_name text; payload jsonb;
      BEGIN
        IF page_offset IS NULL OR page_offset<0 OR page_offset>100000 THEN RETURN NULL; END IF;
        SELECT g.owner_id,g.category,o.username INTO source,kind,source_name
          FROM gb_private.profile_share_grants g
          JOIN gb_private.profile_share_settings s ON s.owner_id=g.owner_id AND s.enabled
          JOIN gb_identity.users o ON o.uid=g.owner_id AND o.active
          JOIN gb_identity.users r ON r.uid=g.recipient_id AND r.active
          WHERE g.grant_id=id AND g.recipient_id=nullif(current_setting('gb.user_id',true),'')::uuid
            AND g.revoked_at IS NULL AND g.data_consent_version=1;
        IF NOT FOUND THEN RETURN NULL; END IF;
        CASE kind
          WHEN 'profile' THEN
            payload := CASE WHEN page_offset=0 THEN jsonb_build_array(jsonb_build_object('username',source_name)) ELSE '[]'::jsonb END;
          WHEN 'portfolio' THEN
            SELECT coalesce(jsonb_agg(jsonb_build_object('symbol',x.symbol,'exchange',x.exchange,
                    'quantity',x.quantity::text,'average_price',x.average_price::text) ORDER BY x.exchange,x.symbol),'[]'::jsonb)
              INTO payload FROM (SELECT symbol,exchange,quantity,average_price FROM gb_private.manual_holdings
                WHERE owner_id=source ORDER BY exchange,symbol LIMIT 51 OFFSET page_offset) x;
          WHEN 'watchlist' THEN
            SELECT coalesce(jsonb_agg(jsonb_build_object('symbol',x.symbol,'exchange',x.exchange) ORDER BY x.exchange,x.symbol),'[]'::jsonb)
              INTO payload FROM (SELECT symbol,exchange FROM gb_private.watch_items
                WHERE owner_id=source ORDER BY exchange,symbol LIMIT 51 OFFSET page_offset) x;
          WHEN 'strategies' THEN
            SELECT coalesce(jsonb_agg(jsonb_build_object('name',x.name,'instrument',x.instrument,
                    'created_at',x.created_at) ORDER BY x.created_at DESC,x.strategy_id),'[]'::jsonb)
              INTO payload FROM (SELECT strategy_id,name,instrument,created_at FROM gb_private.strategy_library
                WHERE owner_id=source AND archived_at IS NULL ORDER BY created_at DESC,strategy_id LIMIT 51 OFFSET page_offset) x;
          WHEN 'runs' THEN
            SELECT coalesce(jsonb_agg(jsonb_build_object('instrument',x.instrument,'mode',x.execution_mode,
                    'status',x.status,'updated_at',x.updated_at) ORDER BY x.updated_at DESC,x.run_id),'[]'::jsonb)
              INTO payload FROM (SELECT run_id,instrument,execution_mode,status,updated_at FROM gb_private.strategy_runs
                WHERE owner_id=source ORDER BY updated_at DESC,run_id LIMIT 51 OFFSET page_offset) x;
          ELSE RETURN NULL;
        END CASE;
        RETURN jsonb_build_object('category',kind,'username',source_name,'items',payload);
      END $$""")
    for signature in ("profile_share_publish(uuid,integer)","profile_share_incoming(uuid)","profile_share_read(uuid,integer)"):
        op.execute("REVOKE ALL ON FUNCTION gb_private."+signature+" FROM PUBLIC")
        op.execute("GRANT EXECUTE ON FUNCTION gb_private."+signature+" TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
