"""Versioned contract identity, exchange sessions and events; append-only market evidence, not live execution."""
from alembic import op
revision="market_005"
down_revision="market_004"
branch_labels=None
depends_on=None

def _append_only(table):
    name="gb_market."+table
    op.execute("REVOKE ALL ON "+name+" FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON "+name+" TO gb_market_ingest")
    op.execute("GRANT SELECT ON "+name+" TO gb_market_reader")

def upgrade():
    op.execute("""CREATE TABLE gb_market.instrument_reference_revisions(
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        provider text NOT NULL CHECK(char_length(provider) BETWEEN 1 AND 40),
        observed_at timestamptz NOT NULL,
        effective_day date NOT NULL,
        symbol text NOT NULL CHECK(char_length(symbol) BETWEEN 1 AND 80),
        state text NOT NULL CHECK(state IN ('active','delisted','suspended','unknown')),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(instrument_id,provider,observed_at,effective_day)
    )""")
    _append_only("instrument_reference_revisions")
    op.execute("""CREATE TABLE gb_market.contract_revisions(
        provider text NOT NULL CHECK(char_length(provider) BETWEEN 1 AND 40),
        contract_key text NOT NULL CHECK(char_length(contract_key) BETWEEN 1 AND 160),
        observed_at timestamptz NOT NULL,
        underlying_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        exchange text NOT NULL CHECK(exchange IN ('NSE','BSE')),
        kind text NOT NULL CHECK(kind IN ('FUT','CE','PE')),
        expiry date NOT NULL,
        strike numeric(20,8),
        lot_size integer NOT NULL CHECK(lot_size>0),
        tick_size numeric(20,8) NOT NULL CHECK(tick_size>0 AND tick_size<'Infinity'::numeric),
        exchange_token text CHECK(char_length(exchange_token) BETWEEN 1 AND 128),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(provider,contract_key,observed_at),
        CHECK((kind='FUT' AND strike IS NULL) OR
              (kind IN ('CE','PE') AND strike IS NOT NULL AND strike>0 AND strike<'Infinity'::numeric))
    )""")
    _append_only("contract_revisions")
    op.execute("CREATE INDEX contract_lookup ON gb_market.contract_revisions(underlying_id,expiry,kind,strike,observed_at DESC)")
    op.execute("""CREATE TABLE gb_market.derivative_observations(
        provider text NOT NULL,
        contract_key text NOT NULL,
        contract_observed_at timestamptz NOT NULL,
        interval_start timestamptz NOT NULL,
        interval_seconds integer NOT NULL CHECK(interval_seconds IN (60,300,900,1800,3600,86400)),
        acquired_at timestamptz NOT NULL,
        open numeric(20,8) NOT NULL,
        high numeric(20,8) NOT NULL,
        low numeric(20,8) NOT NULL,
        close numeric(20,8) NOT NULL,
        volume bigint CHECK(volume>=0),
        open_interest bigint CHECK(open_interest>=0),
        PRIMARY KEY(provider,contract_key,interval_start,interval_seconds,acquired_at),
        FOREIGN KEY(provider,contract_key,contract_observed_at)
          REFERENCES gb_market.contract_revisions(provider,contract_key,observed_at),
        CHECK(acquired_at>=interval_start AND acquired_at>=contract_observed_at),
        CHECK(low>=0 AND high<'Infinity'::numeric AND low<=least(open,close)
          AND high>=greatest(open,close) AND low<=high)
    )""")
    _append_only("derivative_observations")
    op.execute("CREATE INDEX derivative_latest ON gb_market.derivative_observations(provider,contract_key,interval_seconds,interval_start DESC,acquired_at DESC)")
    op.execute("""CREATE TABLE gb_market.session_calendar_revisions(
        exchange text NOT NULL CHECK(exchange IN ('NSE','BSE')),
        segment text NOT NULL CHECK(segment IN ('CASH','FNO')),
        trade_day date NOT NULL,
        provider text NOT NULL CHECK(char_length(provider) BETWEEN 1 AND 40),
        observed_at timestamptz NOT NULL,
        state text NOT NULL CHECK(state IN ('open','closed','unknown')),
        opens_at timestamptz,
        closes_at timestamptz,
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(exchange,segment,trade_day,provider,observed_at),
        CHECK((state='open' AND opens_at IS NOT NULL AND closes_at IS NOT NULL AND opens_at<closes_at
          AND (opens_at AT TIME ZONE 'Asia/Kolkata')::date=trade_day
          AND (closes_at AT TIME ZONE 'Asia/Kolkata')::date=trade_day)
          OR (state IN ('closed','unknown') AND opens_at IS NULL AND closes_at IS NULL))
    )""")
    _append_only("session_calendar_revisions")
    op.execute("""CREATE TABLE gb_market.market_event_revisions(
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        provider text NOT NULL CHECK(char_length(provider) BETWEEN 1 AND 40),
        event_key text NOT NULL CHECK(char_length(event_key) BETWEEN 1 AND 160),
        observed_at timestamptz NOT NULL,
        published_at timestamptz,
        effective_day date,
        kind text NOT NULL CHECK(kind IN ('dividend','split','bonus','earnings','announcement','other')),
        evidence_digest text NOT NULL CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        facts jsonb NOT NULL CHECK(jsonb_typeof(facts)='object' AND octet_length(facts::text)<=16384),
        PRIMARY KEY(instrument_id,provider,event_key,observed_at),
        CHECK(published_at IS NULL OR published_at<=observed_at)
    )""")
    _append_only("market_event_revisions")
    op.execute("CREATE INDEX market_event_effective ON gb_market.market_event_revisions(instrument_id,effective_day,observed_at DESC)")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
