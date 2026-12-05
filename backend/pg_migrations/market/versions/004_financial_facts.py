"""Versioned normalized statement, valuation and ownership observations."""
from alembic import op

revision = "market_004"
down_revision = "market_003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_market.financial_facts (
        instrument_id uuid NOT NULL REFERENCES gb_market.instruments,
        source text NOT NULL,
        dataset text NOT NULL,
        metric text NOT NULL CHECK (length(metric) BETWEEN 1 AND 128),
        period date NOT NULL,
        observed_at timestamptz NOT NULL,
        published_day date,
        version text NOT NULL CHECK (version ~ '^[0-9a-f]{64}$'),
        value numeric NOT NULL CHECK (value > '-Infinity'::numeric AND value < 'Infinity'::numeric),
        unit text,
        CHECK ((source='nse' AND dataset='ownership') OR
               (source='yahoo' AND dataset IN ('info','income_stmt','balance_sheet','cashflow',
                   'quarterly_income_stmt','quarterly_balance_sheet','quarterly_cashflow'))),
        PRIMARY KEY (instrument_id,dataset,metric,period,observed_at)
    )""")
    op.execute("GRANT SELECT,INSERT ON gb_market.financial_facts TO gb_market_ingest")
    op.execute("GRANT SELECT ON gb_market.financial_facts TO gb_market_reader")
    op.execute("ALTER TABLE gb_market.import_batches DROP CONSTRAINT import_batches_kind_check")
    op.execute("""ALTER TABLE gb_market.import_batches ADD CONSTRAINT import_batches_kind_check
                 CHECK(kind IN ('catalog','daily','index_minute','financial'))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
