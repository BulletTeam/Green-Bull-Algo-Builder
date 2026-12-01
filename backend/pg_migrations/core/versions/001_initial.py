"""Schema 001; DDL verified by rollback-only PostgreSQL acceptance test."""
from alembic import op

revision = "core_001"
down_revision = None
branch_labels = None
depends_on = None

DDL = """
CREATE ROLE gb_identity_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE gb_core_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE gb_account_admin NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE SCHEMA gb_identity;
CREATE SCHEMA gb_private;
REVOKE ALL ON SCHEMA gb_identity, gb_private FROM PUBLIC;
CREATE TABLE gb_identity.users (
    uid uuid PRIMARY KEY,
    username text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_]{3,32}$'),
    password_hash bytea NOT NULL CHECK (octet_length(password_hash) = 32),
    password_salt bytea NOT NULL CHECK (octet_length(password_salt) = 32),
    password_iterations integer NOT NULL CHECK (password_iterations >= 600000),
    role text NOT NULL CHECK (role IN ('owner','trader','researcher','team_lead')),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_one_owner ON gb_identity.users (role) WHERE role='owner';
CREATE TABLE gb_identity.invites (
    digest bytea PRIMARY KEY CHECK (octet_length(digest)=32),
    username text NOT NULL CHECK (username ~ '^[a-z0-9_]{3,32}$'),
    role text NOT NULL CHECK (role IN ('trader','researcher','team_lead')),
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz
);
CREATE TABLE gb_identity.sessions (
    digest bytea PRIMARY KEY CHECK (octet_length(digest)=32),
    uid uuid NOT NULL REFERENCES gb_identity.users(uid),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz
);
CREATE INDEX sessions_uid ON gb_identity.sessions(uid);
CREATE TABLE gb_private.broker_accounts (
    account_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
    provider text NOT NULL CHECK (provider IN ('upstox','dhan','angel','fyers','breeze','shoonya','kotak','zerodha','flattrade')),
    canonical_account_id text NOT NULL CHECK (canonical_account_id=trim(canonical_account_id) AND length(canonical_account_id) BETWEEN 1 AND 128),
    verified_at timestamptz NOT NULL,
    UNIQUE (provider, canonical_account_id),
    UNIQUE (owner_id, account_id)
);
CREATE INDEX broker_owner ON gb_private.broker_accounts(owner_id);
CREATE TABLE gb_private.ai_memory (
    owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
    memory_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('postmortem','advisor','lesson','note','trade','portfolio')),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(owner_id, memory_id)
);
CREATE INDEX memory_owner_time ON gb_private.ai_memory(owner_id, created_at DESC);
CREATE TABLE gb_private.ai_chat (
    owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
    message_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    role text NOT NULL CHECK (role IN ('user','assistant','system')),
    content text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(owner_id, message_id)
);
CREATE INDEX chat_owner_thread ON gb_private.ai_chat(owner_id, thread_id, created_at);
REVOKE ALL ON ALL TABLES IN SCHEMA gb_identity, gb_private FROM PUBLIC;
GRANT USAGE ON SCHEMA gb_identity TO gb_identity_runtime;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA gb_identity TO gb_identity_runtime;
GRANT USAGE ON SCHEMA gb_private TO gb_core_runtime, gb_account_admin;
GRANT SELECT ON gb_private.broker_accounts TO gb_core_runtime;
GRANT SELECT, INSERT, UPDATE ON gb_private.broker_accounts TO gb_account_admin;
GRANT SELECT, INSERT, UPDATE, DELETE ON gb_private.ai_memory, gb_private.ai_chat TO gb_core_runtime;
ALTER TABLE gb_private.broker_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE gb_private.broker_accounts FORCE ROW LEVEL SECURITY;
CREATE POLICY account_read ON gb_private.broker_accounts FOR SELECT TO gb_core_runtime
    USING (owner_id = nullif(current_setting('gb.user_id', true), '')::uuid);
CREATE POLICY account_assignment ON gb_private.broker_accounts TO gb_account_admin USING (true) WITH CHECK (true);
ALTER TABLE gb_private.ai_memory ENABLE ROW LEVEL SECURITY;
ALTER TABLE gb_private.ai_memory FORCE ROW LEVEL SECURITY;
CREATE POLICY memory_owner ON gb_private.ai_memory TO gb_core_runtime
    USING (owner_id = nullif(current_setting('gb.user_id', true), '')::uuid)
    WITH CHECK (owner_id = nullif(current_setting('gb.user_id', true), '')::uuid);
ALTER TABLE gb_private.ai_chat ENABLE ROW LEVEL SECURITY;
ALTER TABLE gb_private.ai_chat FORCE ROW LEVEL SECURITY;
CREATE POLICY chat_owner ON gb_private.ai_chat TO gb_core_runtime
    USING (owner_id = nullif(current_setting('gb.user_id', true), '')::uuid)
    WITH CHECK (owner_id = nullif(current_setting('gb.user_id', true), '')::uuid);
"""


def upgrade():
    for statement in DDL.split(";"):
        if statement.strip():
            op.execute(statement.strip())


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
