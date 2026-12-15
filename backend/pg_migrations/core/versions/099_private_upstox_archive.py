"""Owner-only minute batches and intake state; not reachable from market readers."""
from alembic import op

revision = "core_099"
down_revision = "core_098"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.upstox_minute_batches(
      owner_id uuid NOT NULL,
      account_id uuid NOT NULL,
      instrument text NOT NULL CONSTRAINT upx_batch_instrument CHECK(instrument IN ('BN','N50','FIN','SEN')),
      kind text NOT NULL CONSTRAINT upx_batch_kind CHECK(kind IN ('spot','expired_option','expired_future','active_option','active_future')),
      series_key text NOT NULL CONSTRAINT upx_batch_series CHECK(length(series_key) BETWEEN 1 AND 128),
      trade_day date NOT NULL,
      digest text NOT NULL CONSTRAINT upx_batch_digest CHECK(digest ~ '^[0-9a-f]{64}$'),
      payload jsonb NOT NULL CONSTRAINT upx_batch_payload CHECK(jsonb_typeof(payload)='object' AND octet_length(payload::text)<=262144),
      stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      PRIMARY KEY(owner_id,account_id,instrument,kind,series_key,trade_day),
      FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
      ON DELETE CASCADE
    )""")
    op.execute("""CREATE TABLE gb_private.upstox_intake_status(
      owner_id uuid NOT NULL,
      account_id uuid NOT NULL,
      state text NOT NULL CONSTRAINT upx_intake_state CHECK(state IN
        ('stored','upstox_token_expired','upstox_token_rejected','provider_empty','provider_unavailable','archive_conflict')),
      attempted_at timestamptz NOT NULL,
      last_success_at timestamptz,
      CONSTRAINT upx_intake_success_time CHECK(last_success_at IS NULL OR last_success_at<=attempted_at),
      PRIMARY KEY(owner_id,account_id),
      FOREIGN KEY(owner_id,account_id) REFERENCES gb_private.broker_accounts(owner_id,account_id)
      ON DELETE CASCADE
    )""")
    for table in ("upstox_minute_batches", "upstox_intake_status"):
        name = "gb_private." + table
        op.execute(f"REVOKE ALL ON {name} FROM PUBLIC")
        op.execute(f"GRANT SELECT,INSERT ON {name} TO gb_core_runtime")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY scoped_owner ON {name} TO gb_core_runtime
          USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
          WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("""GRANT UPDATE(state,attempted_at,last_success_at)
                  ON gb_private.upstox_intake_status TO gb_core_runtime""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
