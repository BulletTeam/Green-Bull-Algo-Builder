"""Versioned alerts and durable notification evidence; additive schema, not execution authorization."""
from alembic import op
revision="core_037"
down_revision="core_036"
branch_labels=None
depends_on=None

def _scope(table,update=()):
    name="gb_private."+table
    actor="nullif(current_setting('gb.user_id',true),'')::uuid"
    op.execute("REVOKE ALL ON "+name+" FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON "+name+" TO gb_core_runtime")
    if update:op.execute("GRANT UPDATE("+",".join(update)+") ON "+name+" TO gb_core_runtime")
    op.execute("ALTER TABLE "+name+" ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE "+name+" FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY scoped_owner ON "+name+" TO gb_core_runtime "
               +f"USING(owner_id={actor}) WITH CHECK(owner_id={actor})")

def upgrade():
    op.execute("""CREATE TABLE gb_private.alert_rule_revisions(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        rule_id uuid NOT NULL,
        revision bigint NOT NULL CHECK(revision>0),
        name text NOT NULL CHECK(char_length(name) BETWEEN 1 AND 100),
        kind text NOT NULL CHECK(kind IN ('price','scan','risk','system')),
        definition jsonb NOT NULL CHECK(jsonb_typeof(definition)='object' AND octet_length(definition::text)<=16384),
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        enabled boolean NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,rule_id,revision)
    )""")
    _scope("alert_rule_revisions")
    op.execute("""CREATE TABLE gb_private.alert_evidence(
        owner_id uuid NOT NULL,
        event_id text NOT NULL CHECK(char_length(event_id) BETWEEN 1 AND 160),
        rule_id uuid NOT NULL,
        rule_revision bigint NOT NULL,
        observed_at timestamptz NOT NULL,
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=65536),
        PRIMARY KEY(owner_id,event_id),
        FOREIGN KEY(owner_id,rule_id,rule_revision) REFERENCES gb_private.alert_rule_revisions(owner_id,rule_id,revision),
        CHECK(observed_at<=recorded_at)
    )""")
    _scope("alert_evidence")
    op.execute("CREATE INDEX alert_evidence_recent ON gb_private.alert_evidence(owner_id,recorded_at DESC)")
    op.execute("""CREATE TABLE gb_private.notification_preferences(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        revision bigint NOT NULL CHECK(revision>0),
        noncritical_categories text[] NOT NULL DEFAULT ARRAY[]::text[] CHECK(cardinality(noncritical_categories)<=16),
        quiet_start time,
        quiet_end time,
        quiet_timezone text,
        updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        CHECK((quiet_start IS NULL AND quiet_end IS NULL AND quiet_timezone IS NULL)
          OR (quiet_start IS NOT NULL AND quiet_end IS NOT NULL AND quiet_start<>quiet_end
          AND quiet_timezone IS NOT NULL AND char_length(quiet_timezone) BETWEEN 1 AND 64))
    )""")
    _scope("notification_preferences",("revision","noncritical_categories","quiet_start","quiet_end","quiet_timezone","updated_at"))
    op.execute("""CREATE TABLE gb_private.notification_delivery_attempts(
        owner_id uuid NOT NULL,
        event_id text NOT NULL,
        channel text NOT NULL CHECK(channel IN ('in_app','android','external')),
        attempt integer NOT NULL CHECK(attempt BETWEEN 1 AND 20),
        outcome text NOT NULL CHECK(outcome IN ('delivered','retryable','failed','unavailable')),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        retry_after timestamptz,
        detail_code text CHECK(detail_code ~ '^[a-z0-9_]{1,64}$'),
        PRIMARY KEY(owner_id,event_id,channel,attempt),
        FOREIGN KEY(owner_id,event_id) REFERENCES gb_private.notifications(owner_id,event_id),
        CHECK((outcome='retryable' AND retry_after IS NOT NULL AND retry_after>recorded_at)
          OR (outcome<>'retryable' AND retry_after IS NULL))
    )""")
    _scope("notification_delivery_attempts")
    op.execute("""CREATE TABLE gb_private.market_protection_revisions(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        revision bigint NOT NULL CHECK(revision>0),
        policy jsonb NOT NULL CHECK(jsonb_typeof(policy)='object' AND octet_length(policy::text)<=16384),
        action_mode text NOT NULL DEFAULT 'alert_only' CHECK(action_mode='alert_only'),
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,revision)
    )""")
    _scope("market_protection_revisions")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
