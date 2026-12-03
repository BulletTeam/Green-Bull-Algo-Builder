"""Immutable owner-scoped GB AI rule analysis journal."""
from alembic import op

revision="core_011"
down_revision="core_010"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.gb_ai_journal(
        owner_id uuid NOT NULL, entry_id uuid NOT NULL, instrument_id uuid NOT NULL,
        symbol text NOT NULL CHECK(symbol ~ '^[A-Z0-9][A-Z0-9&._-]{0,39}$'),
        exchange text NOT NULL CHECK(exchange IN ('NSE','BSE')),
        recorded_day date NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        payload jsonb NOT NULL CHECK(jsonb_typeof(payload)='object'
            AND COALESCE(payload->'execution_eligible' = 'false'::jsonb,false)),
        PRIMARY KEY(owner_id,entry_id),
        UNIQUE(owner_id,instrument_id,recorded_day)
    )""")
    op.execute("REVOKE ALL ON gb_private.gb_ai_journal FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_private.gb_ai_journal TO gb_core_runtime")
    op.execute("ALTER TABLE gb_private.gb_ai_journal ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gb_private.gb_ai_journal FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped_owner ON gb_private.gb_ai_journal TO gb_core_runtime
        USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
