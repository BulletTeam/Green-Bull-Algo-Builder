"""Support actual provider-scoped observations without granting dispatch authority."""
from alembic import op
revision="core_025"
down_revision="core_024"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""ALTER TABLE gb_private.broker_order_bindings
        DROP CONSTRAINT broker_order_bindings_provider_check,
        ADD CONSTRAINT broker_order_bindings_provider_check CHECK(provider IN ('groww','dhan','upstox','kotak'))""")
    op.execute("""ALTER TABLE gb_private.broker_order_observations
        DROP CONSTRAINT broker_order_observations_observation_check,
        ADD CONSTRAINT broker_order_observations_observation_check CHECK(jsonb_typeof(observation)='object'
            AND COALESCE(observation->>'source' IN ('groww_order_trade_observation','dhan_order_trade_observation',
                'upstox_order_trade_observation','kotak_order_trade_observation'),false)
            AND COALESCE(observation->'account_ucc_matched'='true'::jsonb,false)
            AND COALESCE(observation->'execution_eligible'='false'::jsonb,false)
            AND COALESCE(observation->'live_orders_enabled'='false'::jsonb,false)
            AND octet_length(observation::text)<=1048576)""")
    op.execute("""CREATE FUNCTION gb_private.check_order_binding_provider() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS(SELECT 1 FROM gb_private.broker_accounts a
              WHERE a.owner_id=NEW.owner_id AND a.account_id=NEW.account_id AND a.provider=NEW.provider)
          THEN RAISE EXCEPTION 'Order binding provider mismatch'; END IF;
          RETURN NEW;
        END; $$""")
    op.execute("""CREATE TRIGGER check_order_binding_provider BEFORE INSERT
        ON gb_private.broker_order_bindings FOR EACH ROW EXECUTE FUNCTION gb_private.check_order_binding_provider()""")
    op.execute("""CREATE FUNCTION gb_private.check_order_observation_provider() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF NOT EXISTS(SELECT 1 FROM gb_private.broker_order_bindings b
              WHERE b.owner_id=NEW.owner_id AND b.binding_id=NEW.binding_id
                AND NEW.observation->>'source'=b.provider||'_order_trade_observation'
                AND NEW.observation->>'account_id'=b.account_id::text)
          THEN RAISE EXCEPTION 'Order observation provider mismatch'; END IF;
          RETURN NEW;
        END; $$""")
    op.execute("""CREATE TRIGGER check_order_observation_provider BEFORE INSERT
        ON gb_private.broker_order_observations FOR EACH ROW EXECUTE FUNCTION gb_private.check_order_observation_provider()""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
