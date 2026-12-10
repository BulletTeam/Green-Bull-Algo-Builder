"""DDL for market_014 once the migration chain and registered head are ready.

Use upgrade_event_schema(op) from the Alembic revision. This module deliberately
does not create tables from the application's runtime or grant it DDL rights.
"""


def upgrade_event_schema(op):
    op.execute("""CREATE TABLE gb_market.equity_event_imports(
        plan_digest text PRIMARY KEY CHECK(plan_digest ~ '^[0-9a-f]{64}$'),
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        captured_at timestamptz NOT NULL,
        imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        coverage jsonb NOT NULL CHECK(
            jsonb_typeof(coverage)='object'
            AND coverage ?& ARRAY['earnings_history','calendar','announcements']
            AND coverage - ARRAY['earnings_history','calendar','announcements']::text[]='{}'::jsonb
            AND COALESCE(coverage->>'earnings_history' IN ('available','missing','stale','failed'),false)
            AND COALESCE(coverage->>'calendar' IN ('available','missing','stale','failed'),false)
            AND COALESCE(coverage->>'announcements' IN ('available','missing','stale','failed'),false)),
        observation_count integer NOT NULL CHECK(observation_count BETWEEN 0 AND 10000),
        CHECK(captured_at<=imported_at),
        UNIQUE(instrument_id,captured_at),
        UNIQUE(plan_digest,instrument_id)
    )""")
    op.execute("""CREATE TABLE gb_market.equity_event_observations(
        evidence_digest text PRIMARY KEY CHECK(evidence_digest ~ '^[0-9a-f]{64}$'),
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        dataset text NOT NULL,
        source text NOT NULL,
        category text NOT NULL CHECK(category IN ('earnings','announcement','event')),
        date_kind text NOT NULL,
        event_day date NOT NULL,
        event_end_day date NOT NULL CHECK(event_end_day>=event_day),
        observed_at timestamptz NOT NULL,
        raw_payload text NOT NULL CHECK(octet_length(raw_payload) BETWEEN 2 AND 2000000),
        first_plan_digest text NOT NULL,
        FOREIGN KEY(first_plan_digest,instrument_id)
            REFERENCES gb_market.equity_event_imports(plan_digest,instrument_id),
        CHECK(
            (source='yahoo' AND dataset='earnings_history' AND category='earnings'
                AND date_kind='fiscal_period_end' AND event_day=event_end_day)
            OR (source='yahoo' AND dataset='calendar' AND category='earnings'
                AND date_kind='expected_earnings_date')
            OR (source='yahoo' AND dataset='calendar' AND category='event'
                AND date_kind IN ('dividend_date','ex_dividend_date') AND event_day=event_end_day)
            OR (source='nse' AND dataset='exchange_announcements' AND category='announcement'
                AND date_kind='publication_date' AND event_day=event_end_day))
    )""")
    op.execute("""CREATE INDEX equity_event_query ON gb_market.equity_event_observations
        (instrument_id,event_day,evidence_digest) INCLUDE (category,event_end_day)""")
    op.execute("""CREATE INDEX equity_event_category_query ON gb_market.equity_event_observations
        (instrument_id,category,event_day,evidence_digest)""")
    op.execute("""CREATE INDEX equity_event_latest_source ON gb_market.equity_event_observations
        (instrument_id,dataset,observed_at DESC)""")
    op.execute("""CREATE INDEX equity_event_latest_import ON gb_market.equity_event_imports
        (instrument_id,captured_at DESC,plan_digest DESC)""")
    op.execute("""CREATE INDEX equity_event_acquisition_identity ON gb_market.equity_event_observations
        (instrument_id,dataset,source,observed_at)""")
    # Keep receipt chronology true even for direct, permissioned batch inserts.
    # The transition table lets one statement check the whole set under the
    # existing ingest role rather than granting the function elevated rights.
    op.execute("""CREATE FUNCTION gb_market.check_equity_event_receipt() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM inserted_event_rows o
                JOIN gb_market.equity_event_imports r
                  ON r.plan_digest=o.first_plan_digest AND r.instrument_id=o.instrument_id
                WHERE o.observed_at>r.captured_at) THEN
                RAISE EXCEPTION 'Event observation follows its acquisition receipt' USING ERRCODE='23514';
            END IF;
            RETURN NULL;
        END;
        $$""")
    op.execute("REVOKE ALL ON FUNCTION gb_market.check_equity_event_receipt() FROM PUBLIC")
    op.execute("""CREATE TRIGGER equity_event_receipt_chronology AFTER INSERT ON gb_market.equity_event_observations
        REFERENCING NEW TABLE AS inserted_event_rows
        FOR EACH STATEMENT EXECUTE FUNCTION gb_market.check_equity_event_receipt()""")
    op.execute("""CREATE FUNCTION gb_market.reject_equity_event_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
            RAISE EXCEPTION 'Equity event evidence is append-only' USING ERRCODE='55000';
        END;
        $$""")
    op.execute("REVOKE ALL ON FUNCTION gb_market.reject_equity_event_mutation() FROM PUBLIC")
    for name in ('equity_event_imports','equity_event_observations'):
        table = 'gb_market.'+name
        op.execute("REVOKE ALL ON "+table+" FROM PUBLIC")
        op.execute("REVOKE ALL ON "+table+" FROM gb_market_reader,gb_market_ingest")
        op.execute("GRANT SELECT,INSERT ON "+table+" TO gb_market_ingest")
        op.execute("GRANT SELECT ON "+table+" TO gb_market_reader")
        op.execute("CREATE TRIGGER immutable_"+name+" BEFORE UPDATE OR DELETE OR TRUNCATE ON "
                   +table+" FOR EACH STATEMENT EXECUTE FUNCTION gb_market.reject_equity_event_mutation()")
