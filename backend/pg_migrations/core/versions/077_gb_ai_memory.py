"""Opt-in owner-scoped GB AI chat, preferences and research references."""

from alembic import op

revision = "core_077"
# The numeric prefix is an allocation, not migration ordering.
down_revision = "core_089"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.ai_research_contexts(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid) ON DELETE CASCADE,
        context_id uuid NOT NULL,
        exchange text NOT NULL CHECK(exchange IN ('NSE','BSE','INDEX')),
        symbol text NOT NULL CHECK(symbol ~ '^[A-Z0-9][A-Z0-9._&-]{0,39}$'),
        as_of date NOT NULL CHECK(isfinite(as_of)),
        evidence_sha256 text NOT NULL CHECK(evidence_sha256 ~ '^[a-f0-9]{64}$'),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,context_id)
    )""")
    op.execute("""CREATE TABLE gb_private.ai_chat_turns(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid) ON DELETE CASCADE,
        chat_id uuid NOT NULL,
        turn_id uuid NOT NULL,
        question text NOT NULL CHECK(char_length(btrim(question))>=1 AND char_length(question)<=4000),
        answer text NOT NULL CHECK(char_length(btrim(answer))>=1 AND char_length(answer)<=12000),
        source text NOT NULL CHECK(source IN ('deterministic','configured_model')),
        context_id uuid,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,chat_id,turn_id),
        FOREIGN KEY(owner_id,context_id) REFERENCES gb_private.ai_research_contexts(owner_id,context_id)
          ON DELETE SET NULL (context_id)
    )""")
    op.execute("""CREATE TABLE gb_private.ai_preferences(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid) ON DELETE CASCADE,
        preference_key text NOT NULL CHECK(preference_key ~ '^[a-z][a-z0-9_]{0,39}$'),
        value text NOT NULL CHECK(char_length(btrim(value))>=1 AND char_length(value)<=500),
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,preference_key)
    )""")
    op.execute("""CREATE INDEX ai_chat_owner_paging
        ON gb_private.ai_chat_turns(owner_id,chat_id,created_at DESC,turn_id DESC)""")
    op.execute("""CREATE INDEX ai_chat_owner_context
        ON gb_private.ai_chat_turns(owner_id,context_id) WHERE context_id IS NOT NULL""")
    op.execute("""CREATE INDEX ai_context_owner_paging
        ON gb_private.ai_research_contexts(owner_id,created_at DESC,context_id DESC)""")
    op.execute("""CREATE INDEX ai_preference_owner_paging
        ON gb_private.ai_preferences(owner_id,updated_at DESC,preference_key)""")
    for name in ("ai_chat_turns", "ai_preferences", "ai_research_contexts"):
        table = f"gb_private.{name}"
        op.execute(f"REVOKE ALL ON {table} FROM PUBLIC,gb_identity_runtime,gb_account_admin")
        op.execute(f"GRANT SELECT,INSERT,DELETE ON {table} TO gb_core_runtime")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY scoped_owner ON {table} TO gb_core_runtime
        USING (owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
        WITH CHECK (owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("GRANT UPDATE(value,updated_at) ON gb_private.ai_preferences TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
