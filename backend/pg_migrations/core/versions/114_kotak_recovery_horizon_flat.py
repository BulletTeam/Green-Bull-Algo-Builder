"""Append-only reviewed recovery session horizon and independent flat proof."""
from alembic import op

revision="core_114"
down_revision="core_113"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE gb_private.kotak_recovery_horizons(
      owner_id uuid NOT NULL,run_id uuid NOT NULL,
      trade_day date NOT NULL,
      session_digest text NOT NULL CHECK(session_digest ~ '^[0-9a-f]{64}$'),
      source_digest text NOT NULL CHECK(source_digest ~ '^[0-9a-f]{64}$'),
      first_minute smallint NOT NULL CHECK(first_minute=555),
      last_minute smallint NOT NULL CHECK(last_minute IN (930,945)),
      recovery_last_minute smallint NOT NULL CHECK(recovery_last_minute BETWEEN 556 AND 945),
      broker_cutoff_at timestamptz NOT NULL,
      broker_cutoff_digest text NOT NULL CHECK(broker_cutoff_digest ~ '^[0-9a-f]{64}$'),
      squareoff_minute smallint NOT NULL,
      margin_minutes smallint NOT NULL CHECK(margin_minutes>=5),
      pinned_at timestamptz NOT NULL,
      CHECK(recovery_last_minute<=last_minute),
      CHECK(squareoff_minute>first_minute AND squareoff_minute<930 AND squareoff_minute+margin_minutes<=recovery_last_minute),
      PRIMARY KEY(owner_id,run_id),
      FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.kotak_recovery_grants(owner_id,run_id)
    )""")
    op.execute("""CREATE TABLE gb_private.kotak_recovery_flat_evidence(
      owner_id uuid NOT NULL,run_id uuid NOT NULL,
      basis_digest text NOT NULL CHECK(basis_digest ~ '^[0-9a-f]{64}$'),
      books_digest text NOT NULL CHECK(books_digest ~ '^[0-9a-f]{64}$'),
      observed_at timestamptz NOT NULL,
      verified_at timestamptz NOT NULL,
      CHECK(observed_at<=verified_at AND verified_at-observed_at<=interval '5 seconds'),
      PRIMARY KEY(owner_id,run_id),
      FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.kotak_recovery_grants(owner_id,run_id)
    )""")
    scope="owner_id=nullif(current_setting('gb.user_id',true),'')::uuid"
    for name in ("kotak_recovery_horizons","kotak_recovery_flat_evidence"):
        table="gb_private."+name
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC,gb_identity_runtime,gb_account_admin,gb_core_runtime")
        op.execute(f"GRANT SELECT,INSERT ON {table} TO gb_core_runtime")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_read ON {table} FOR SELECT TO gb_core_runtime USING ({scope})")
        op.execute(f"CREATE POLICY owner_insert ON {table} FOR INSERT TO gb_core_runtime WITH CHECK ({scope})")
    op.execute("""CREATE FUNCTION gb_private.kotak_recovery_terminal_flat_guard()
    RETURNS trigger LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog AS $f$
    BEGIN
      IF NEW.reason='verified_flat' THEN
        PERFORM gb_private.kotak_unsubmitted_entry_lock(NEW.owner_id);
        IF NOT EXISTS(SELECT 1 FROM gb_private.kotak_recovery_flat_evidence e
            WHERE e.owner_id=NEW.owner_id AND e.run_id=NEW.run_id
              AND e.verified_at<=NEW.closed_at AND NEW.closed_at-e.observed_at<=interval '5 seconds')
        THEN RAISE EXCEPTION 'independent broker-flat evidence required' USING ERRCODE='GB016'; END IF;
      END IF;
      RETURN NEW;
    END;
    $f$""")
    op.execute("""CREATE TRIGGER kotak_recovery_terminal_flat_guard BEFORE INSERT ON gb_private.kotak_recovery_grant_terminal
        FOR EACH ROW EXECUTE FUNCTION gb_private.kotak_recovery_terminal_flat_guard()""")
    op.execute("REVOKE ALL ON FUNCTION gb_private.kotak_recovery_terminal_flat_guard() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION gb_private.kotak_recovery_terminal_flat_guard() TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
