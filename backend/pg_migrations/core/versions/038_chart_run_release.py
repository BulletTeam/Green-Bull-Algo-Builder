"""Private chart layouts and immutable research/run/release receipts; additive schema, not execution authorization."""
from alembic import op
revision="core_038"
down_revision="core_037"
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
    op.execute("""CREATE TABLE gb_private.chart_layout_revisions(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        layout_id uuid NOT NULL,
        revision bigint NOT NULL CHECK(revision>0),
        name text NOT NULL CHECK(char_length(name) BETWEEN 1 AND 100),
        layout jsonb NOT NULL CHECK(jsonb_typeof(layout)='object' AND octet_length(layout::text)<=65536),
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,layout_id,revision)
    )""")
    _scope("chart_layout_revisions")
    op.execute("""CREATE TABLE gb_private.backtest_receipts(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        receipt_id uuid NOT NULL,
        input_digest text NOT NULL CHECK(input_digest ~ '^[0-9a-f]{64}$'),
        dataset_digest text NOT NULL CHECK(dataset_digest ~ '^[0-9a-f]{64}$'),
        result_digest text NOT NULL CHECK(result_digest ~ '^[0-9a-f]{64}$'),
        engine_revision text NOT NULL CHECK(engine_revision ~ '^[0-9a-f]{40,64}$'),
        manifest jsonb NOT NULL CHECK(jsonb_typeof(manifest)='object' AND octet_length(manifest::text)<=524288),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,receipt_id)
    )""")
    _scope("backtest_receipts")
    op.execute("""CREATE TABLE gb_private.run_evidence_receipts(
        owner_id uuid NOT NULL,
        run_id uuid NOT NULL,
        run_version bigint NOT NULL CHECK(run_version>0),
        receipt_id uuid NOT NULL,
        kind text NOT NULL CHECK(kind IN ('checkpoint','reconciliation','chart','review')),
        digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=524288),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(owner_id,run_id,receipt_id),
        FOREIGN KEY(owner_id,run_id) REFERENCES gb_private.strategy_runs(owner_id,run_id)
    )""")
    _scope("run_evidence_receipts")
    op.execute("CREATE INDEX run_evidence_versions ON gb_private.run_evidence_receipts(owner_id,run_id,run_version)")
    # Administrative evidence only, never a capability/authorization gate.
    op.execute("""CREATE TABLE gb_identity.release_evidence(
        receipt_id uuid PRIMARY KEY,
        commit_sha text NOT NULL CHECK(commit_sha ~ '^[0-9a-f]{40}$'),
        artifact_sha256 text NOT NULL CHECK(artifact_sha256 ~ '^[0-9a-f]{64}$'),
        kind text NOT NULL CHECK(kind IN ('ci','device','provider','package')),
        outcome text NOT NULL CHECK(outcome IN ('pass','fail','blocked')),
        evidence jsonb NOT NULL CHECK(jsonb_typeof(evidence)='object' AND octet_length(evidence::text)<=16384),
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )""")
    op.execute("REVOKE ALL ON gb_identity.release_evidence FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_identity.release_evidence TO gb_identity_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
