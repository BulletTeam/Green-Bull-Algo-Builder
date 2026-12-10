"""Preserve NSE symbol, listing and exchange metadata evidence without deleting identities."""
from alembic import op

revision="market_011"
down_revision="market_010"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE gb_market.instrument_symbol_history(
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        symbol text NOT NULL CHECK(length(symbol) BETWEEN 1 AND 40),
        valid_from date NOT NULL,
        valid_to date NULL CHECK(valid_to IS NULL OR valid_to>valid_from),
        source_digest text NOT NULL CHECK(source_digest ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(instrument_id,symbol,valid_from)
    )""")
    op.execute("""CREATE TABLE gb_market.instrument_listing_intervals(
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        listed_from date NOT NULL,
        absent_from date NULL CHECK(absent_from IS NULL OR absent_from>listed_from),
        evidence_digest_from text NOT NULL CHECK(evidence_digest_from ~ '^[0-9a-f]{64}$'),
        evidence_digest_to text NULL CHECK(evidence_digest_to ~ '^[0-9a-f]{64}$'),
        CHECK((absent_from IS NULL)=(evidence_digest_to IS NULL)),
        PRIMARY KEY(instrument_id,listed_from)
    )""")
    op.execute("""CREATE TABLE gb_market.instrument_exchange_metadata(
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments(instrument_id),
        observed_at timestamptz NOT NULL,
        series text NOT NULL CHECK(length(series) BETWEEN 1 AND 12),
        paid_up_value numeric NULL CHECK(paid_up_value IS NULL OR (paid_up_value>=0 AND paid_up_value<'Infinity'::numeric)),
        market_lot integer NULL CHECK(market_lot IS NULL OR market_lot>0),
        face_value numeric NULL CHECK(face_value IS NULL OR (face_value>=0 AND face_value<'Infinity'::numeric)),
        listing_date date NULL,
        source_digest text NOT NULL CHECK(source_digest ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(instrument_id,observed_at)
    )""")
    op.execute("CREATE UNIQUE INDEX instrument_open_symbol ON gb_market.instrument_symbol_history(instrument_id) WHERE valid_to IS NULL")
    op.execute("CREATE UNIQUE INDEX instrument_open_listing ON gb_market.instrument_listing_intervals(instrument_id) WHERE absent_from IS NULL")
    for table in ("instrument_symbol_history","instrument_listing_intervals","instrument_exchange_metadata"):
        op.execute("REVOKE ALL ON gb_market."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_market."+table+" TO gb_market_ingest")
        op.execute("GRANT SELECT ON gb_market."+table+" TO gb_market_reader")
    # An open interval may be closed once; its identity and starting evidence
    # remain immutable. No DELETE or general UPDATE permission is granted.
    op.execute("""CREATE FUNCTION gb_market.close_universe_interval() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
            IF TG_TABLE_NAME='instrument_symbol_history' THEN
                IF OLD.valid_to IS NOT NULL OR NEW.valid_to IS NULL OR
                   (NEW.instrument_id,NEW.symbol,NEW.valid_from,NEW.source_digest) IS DISTINCT FROM
                   (OLD.instrument_id,OLD.symbol,OLD.valid_from,OLD.source_digest) THEN
                    RAISE EXCEPTION 'Symbol history is immutable except initial closure';
                END IF;
            ELSE
                IF OLD.absent_from IS NOT NULL OR NEW.absent_from IS NULL OR
                   (NEW.instrument_id,NEW.listed_from,NEW.evidence_digest_from) IS DISTINCT FROM
                   (OLD.instrument_id,OLD.listed_from,OLD.evidence_digest_from) THEN
                    RAISE EXCEPTION 'Listing history is immutable except initial closure';
                END IF;
            END IF;
            RETURN NEW;
        END; $$""")
    op.execute("REVOKE ALL ON FUNCTION gb_market.close_universe_interval() FROM PUBLIC")
    op.execute("""CREATE TRIGGER close_symbol_once BEFORE UPDATE ON gb_market.instrument_symbol_history
        FOR EACH ROW EXECUTE FUNCTION gb_market.close_universe_interval()""")
    op.execute("""CREATE TRIGGER close_listing_once BEFORE UPDATE ON gb_market.instrument_listing_intervals
        FOR EACH ROW EXECUTE FUNCTION gb_market.close_universe_interval()""")
    op.execute("GRANT UPDATE(valid_to) ON gb_market.instrument_symbol_history TO gb_market_ingest")
    op.execute("GRANT UPDATE(absent_from,evidence_digest_to) ON gb_market.instrument_listing_intervals TO gb_market_ingest")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
