"""Atomically register an independently verified broker identity and its sealed credentials."""
from alembic import op

revision = "core_069"
down_revision = "core_082"
branch_labels = None
depends_on = None


def upgrade():
    # Only the trusted account service may call this after provider verification.
    # No new table reads, updates, or workspace privilege are granted.
    op.execute("""CREATE FUNCTION gb_private.register_verified_broker(
      member_id uuid, new_id uuid, broker_name text, broker_subject text, sealed_credential bytea)
      RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $body$
      BEGIN
        IF member_id IS NULL OR new_id IS NULL OR broker_name IS NULL
          OR broker_name NOT IN ('groww','kotak','dhan','upstox') OR broker_subject IS NULL
          OR broker_subject !~ '^[A-Z0-9][A-Z0-9_.-]{0,127}$' OR sealed_credential IS NULL
          OR octet_length(sealed_credential) NOT BETWEEN 32 AND 16384 THEN
          RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='invalid verified broker registration';
        END IF;
        INSERT INTO gb_private.broker_accounts
          (account_id,owner_id,provider,canonical_account_id,assigned_by,assigned_at)
        VALUES (new_id,member_id,broker_name,broker_subject,member_id,clock_timestamp());
        INSERT INTO gb_private.broker_credentials(owner_id,account_id,envelope)
        VALUES (member_id,new_id,sealed_credential);
      END;
      $body$""")
    op.execute("REVOKE ALL ON FUNCTION gb_private.register_verified_broker(uuid,uuid,text,text,bytea) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION gb_private.register_verified_broker(uuid,uuid,text,text,bytea) TO gb_account_admin")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
