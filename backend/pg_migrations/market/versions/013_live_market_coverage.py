"""Canonical minute evidence and restartable repair queue, within gb_market.

Only market data explicitly authorized for this shared store may enter it.
A sampled quote bar is never represented as an authoritative provider candle.
"""
from alembic import op

revision = 'market_013'
down_revision = 'market_011'
branch_labels = None
depends_on = None


def upgrade():
    # Reuse the existing canonical instrument catalog. Derivative contract IDs
    # must be registered with their exact expiry/strike/type, not a rolling proxy.
    op.execute("""CREATE TABLE gb_market.minute_instrument_terms (
        instrument_id uuid PRIMARY KEY REFERENCES gb_market.instruments(instrument_id),
        segment text NOT NULL CHECK(segment IN ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO')),
        kind text NOT NULL CHECK(kind IN ('equity','index','future','option')),
        underlying_id uuid REFERENCES gb_market.instruments(instrument_id),
        expiry date,
        strike numeric(20,8) CHECK(strike>0 AND strike<'Infinity'::numeric),
        option_type text CHECK(option_type IN ('CE','PE')),
        identity_digest text NOT NULL CHECK(identity_digest ~ '^[0-9a-f]{64}$'),
        UNIQUE(instrument_id,segment),
        CHECK(underlying_id IS NULL OR underlying_id<>instrument_id),
        CHECK((kind IN ('equity','index') AND segment IN ('NSE_EQ','BSE_EQ')
            AND underlying_id IS NULL AND expiry IS NULL AND strike IS NULL AND option_type IS NULL)
          OR (kind='future' AND segment IN ('NSE_FNO','BSE_FNO')
            AND underlying_id IS NOT NULL AND expiry IS NOT NULL AND strike IS NULL AND option_type IS NULL)
          OR (kind='option' AND segment IN ('NSE_FNO','BSE_FNO')
            AND underlying_id IS NOT NULL AND expiry IS NOT NULL AND strike IS NOT NULL AND option_type IS NOT NULL))
    )""")
    op.execute("""CREATE UNIQUE INDEX minute_exact_derivative_identity
        ON gb_market.minute_instrument_terms(segment,kind,underlying_id,expiry,strike,option_type)
        NULLS NOT DISTINCT WHERE kind IN ('future','option')""")
    # Day-scoped exact mapping prevents reused provider tokens from conflating
    # contracts. No account IDs, credentials or private order data are stored.
    op.execute("""CREATE TABLE gb_market.minute_source_mapping (
        instrument_id uuid NOT NULL,
        segment text NOT NULL,
        trade_day date NOT NULL,
        provider text NOT NULL CHECK(provider IN ('dhan','upstox','kotak','groww')),
        source_key text NOT NULL CHECK(length(source_key) BETWEEN 1 AND 256),
        mapping_digest text NOT NULL CHECK(mapping_digest ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(instrument_id,trade_day,provider),
        UNIQUE(provider,segment,trade_day,source_key),
        UNIQUE(instrument_id,segment,trade_day,provider,source_key),
        FOREIGN KEY(instrument_id,segment) REFERENCES gb_market.minute_instrument_terms(instrument_id,segment),
        FOREIGN KEY(segment,trade_day) REFERENCES gb_market.reviewed_session_days(segment,trade_day)
    )""")
    op.execute("""CREATE TABLE gb_market.minute_observations (
        instrument_id uuid NOT NULL,
        segment text NOT NULL,
        trade_day date NOT NULL,
        minute_start timestamptz NOT NULL,
        provider text NOT NULL,
        source_key text NOT NULL,
        observed_at timestamptz NOT NULL,
        source_digest text NOT NULL CHECK(source_digest ~ '^[0-9a-f]{64}$'),
        finality text NOT NULL CHECK(finality IN ('sampled','provider_final')),
        open numeric(20,8) NOT NULL,
        high numeric(20,8) NOT NULL,
        low numeric(20,8) NOT NULL,
        close numeric(20,8) NOT NULL,
        volume bigint CHECK(volume>=0),
        oi bigint CHECK(oi>=0),
        PRIMARY KEY(instrument_id,minute_start,provider,source_digest),
        UNIQUE(instrument_id,minute_start,provider,source_digest,finality),
        FOREIGN KEY(instrument_id,segment,trade_day,provider,source_key)
            REFERENCES gb_market.minute_source_mapping(instrument_id,segment,trade_day,provider,source_key),
        CHECK(isfinite(minute_start) AND isfinite(observed_at)),
        CHECK(extract(epoch FROM minute_start)%60=0),
        CHECK((minute_start AT TIME ZONE 'Asia/Kolkata')::date=trade_day),
        CHECK(observed_at>=minute_start+interval '1 minute'),
        CHECK(low>0 AND high<'Infinity'::numeric AND low<=least(open,close)
            AND high>=greatest(open,close) AND low<=high)
    )""")
    op.execute("""CREATE INDEX minute_observations_latest
        ON gb_market.minute_observations(instrument_id,minute_start,finality,observed_at DESC)""")
    # One repair row per exact minute. Workers may group contiguous due rows
    # into an API request but each completion has its own committed evidence.
    op.execute("""CREATE TABLE gb_market.minute_gap_queue (
        instrument_id uuid NOT NULL,
        segment text NOT NULL,
        trade_day date NOT NULL,
        minute_start timestamptz NOT NULL,
        detected_at timestamptz NOT NULL DEFAULT now(),
        detection_digest text NOT NULL CHECK(detection_digest ~ '^[0-9a-f]{64}$'),
        priority integer NOT NULL DEFAULT 10 CHECK(priority BETWEEN 0 AND 100),
        state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','leased','recovered','unavailable','unknown','no_trade')),
        attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0),
        next_at timestamptz NOT NULL DEFAULT now(),
        lease_token uuid,
        lease_until timestamptz,
        resolved_provider text,
        resolved_digest text,
        resolved_finality text CHECK(resolved_finality='provider_final'),
        PRIMARY KEY(instrument_id,minute_start),
        FOREIGN KEY(instrument_id,segment) REFERENCES gb_market.minute_instrument_terms(instrument_id,segment),
        FOREIGN KEY(segment,trade_day) REFERENCES gb_market.reviewed_session_days(segment,trade_day),
        FOREIGN KEY(instrument_id,minute_start,resolved_provider,resolved_digest,resolved_finality)
            REFERENCES gb_market.minute_observations(instrument_id,minute_start,provider,source_digest,finality),
        CHECK(isfinite(minute_start) AND isfinite(detected_at)),
        CHECK(extract(epoch FROM minute_start)%60=0),
        CHECK((minute_start AT TIME ZONE 'Asia/Kolkata')::date=trade_day),
        CHECK(detected_at>=minute_start+interval '1 minute'),
        CHECK((state='leased' AND lease_token IS NOT NULL AND lease_until IS NOT NULL)
          OR (state<>'leased' AND lease_token IS NULL AND lease_until IS NULL)),
        CHECK((state='recovered' AND resolved_provider IS NOT NULL AND resolved_digest IS NOT NULL AND resolved_finality IS NOT NULL)
          OR (state<>'recovered' AND resolved_provider IS NULL AND resolved_digest IS NULL AND resolved_finality IS NULL))
    )""")
    op.execute("""CREATE INDEX minute_gap_due ON gb_market.minute_gap_queue(priority,next_at,minute_start)
        WHERE state IN ('pending','unavailable')""")
    op.execute("""CREATE INDEX minute_gap_expired_lease ON gb_market.minute_gap_queue(lease_until)
        WHERE state='leased'""")
    op.execute("""CREATE TABLE gb_market.minute_gap_attempts (
        instrument_id uuid NOT NULL,
        minute_start timestamptz NOT NULL,
        attempt_no integer NOT NULL CHECK(attempt_no>0),
        lease_token uuid NOT NULL,
        provider text NOT NULL CHECK(provider IN ('dhan','upstox','kotak','groww')),
        started_at timestamptz NOT NULL,
        finished_at timestamptz NOT NULL CHECK(finished_at>=started_at),
        outcome text NOT NULL CHECK(outcome IN ('recovered','empty','unavailable','failed','rate_limited','paused','low_storage','expired')),
        evidence_digest text CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(instrument_id,minute_start,attempt_no),
        FOREIGN KEY(instrument_id,minute_start) REFERENCES gb_market.minute_gap_queue(instrument_id,minute_start),
        CHECK(outcome<>'recovered' OR evidence_digest IS NOT NULL)
    )""")
    # Reject unreviewed/closed/out-of-session minutes even if a trusted writer
    # accidentally supplies a plausible timestamp. Reject expired contracts.
    op.execute("""CREATE FUNCTION gb_market.check_market_minute() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        DECLARE local_minute integer;
        BEGIN
            local_minute := extract(hour FROM NEW.minute_start AT TIME ZONE 'Asia/Kolkata')::integer*60
                + extract(minute FROM NEW.minute_start AT TIME ZONE 'Asia/Kolkata')::integer;
            IF NOT EXISTS (SELECT 1 FROM gb_market.reviewed_session_days s
                CROSS JOIN LATERAL jsonb_array_elements(s.spans) AS span(value)
                WHERE s.segment=NEW.segment AND s.trade_day=NEW.trade_day AND s.status='open'
                  AND local_minute >= (span.value->>0)::integer AND local_minute < (span.value->>1)::integer) THEN
                RAISE EXCEPTION 'Minute outside reviewed open session';
            END IF;
            IF EXISTS (SELECT 1 FROM gb_market.minute_instrument_terms t
                WHERE t.instrument_id=NEW.instrument_id AND t.expiry<NEW.trade_day) THEN
                RAISE EXCEPTION 'Minute after contract expiry';
            END IF;
            RETURN NEW;
        END; $$""")
    op.execute('REVOKE ALL ON FUNCTION gb_market.check_market_minute() FROM PUBLIC')
    for table in ('minute_observations','minute_gap_queue'):
        op.execute('CREATE TRIGGER validate_market_minute BEFORE INSERT ON gb_market.'+table+
                   ' FOR EACH ROW EXECUTE FUNCTION gb_market.check_market_minute()')
    for table in ('minute_instrument_terms','minute_source_mapping','minute_observations',
                  'minute_gap_queue','minute_gap_attempts'):
        op.execute('REVOKE ALL ON gb_market.'+table+' FROM PUBLIC')
        op.execute('GRANT SELECT,INSERT ON gb_market.'+table+' TO gb_market_ingest')
        op.execute('GRANT SELECT ON gb_market.'+table+' TO gb_market_reader')
    op.execute('GRANT UPDATE(priority,state,attempts,next_at,lease_token,lease_until,resolved_provider,resolved_digest,resolved_finality) ON gb_market.minute_gap_queue TO gb_market_ingest')
    op.execute('CREATE INDEX minute_mapping_session ON gb_market.minute_source_mapping(trade_day,segment)')
    op.execute('CREATE INDEX minute_observations_session ON gb_market.minute_observations(trade_day,segment,minute_start)')
    op.execute('CREATE INDEX minute_gap_session ON gb_market.minute_gap_queue(trade_day,segment,state)')


def downgrade():
    raise RuntimeError('Destructive downgrade disabled; restore a verified backup instead')
