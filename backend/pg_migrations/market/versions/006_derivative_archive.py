"""Provider-scoped market archive, immutable revisions and bounded batch receipts."""
from alembic import op

revision="market_006"
down_revision="market_005"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("""CREATE TABLE gb_market.derivative_series(
        series_id text PRIMARY KEY CHECK(series_id ~ '^[0-9a-f]{64}$'),
        archive text NOT NULL CHECK(archive IN ('dhan','upstox_option','upstox_future_proxy')),
        source_key text NOT NULL CHECK(length(source_key) BETWEEN 1 AND 256),
        identity_kind text NOT NULL CHECK(identity_kind IN
            ('rolling_relative','provider_security','expired_option','continuous_future_proxy')),
        underlying text,
        segment text NOT NULL CHECK(segment IN ('NSE_FNO','BSE_FNO','NSE_EQ','BSE_EQ','IDX_I')),
        instrument_kind text NOT NULL CHECK(instrument_kind IN ('OPTIDX','OPTSTK','FUTIDX','FUTSTK','INDEX','EQUITY')),
        interval_minutes integer NOT NULL CHECK(interval_minutes IN (0,1,5,15,25,60)),
        expiry date,
        option_type text CHECK(option_type IN ('CE','PE')),
        strike numeric(20,8) CHECK(strike>0 AND strike<'Infinity'::numeric),
        lot_size integer CHECK(lot_size BETWEEN 1 AND 1000000),
        metadata jsonb NOT NULL CHECK(jsonb_typeof(metadata)='object'),
        metadata_digest text NOT NULL CHECK(metadata_digest ~ '^[0-9a-f]{64}$'),
        UNIQUE(archive,source_key),
        CHECK((identity_kind='expired_option' AND expiry IS NOT NULL AND option_type IS NOT NULL
            AND strike IS NOT NULL AND archive='upstox_option')
            OR (identity_kind<>'expired_option' AND expiry IS NULL AND strike IS NULL)),
        CHECK((identity_kind='continuous_future_proxy')=(archive='upstox_future_proxy')),
        CHECK((identity_kind='rolling_relative')=(archive='dhan' AND option_type IS NOT NULL))
    )""")
    op.execute("""CREATE INDEX derivative_catalog_filter ON gb_market.derivative_series
        (archive,underlying,identity_kind,expiry,series_id)""")
    op.execute("""CREATE TABLE gb_market.derivative_batches(
        digest text PRIMARY KEY CHECK(digest ~ '^[0-9a-f]{64}$'),
        archive text NOT NULL CHECK(archive IN ('dhan','upstox_option','upstox_future_proxy')),
        series_id text NOT NULL REFERENCES gb_market.derivative_series,
        first_day date NOT NULL,
        last_day date NOT NULL CHECK(last_day>=first_day),
        observation_count integer NOT NULL CHECK(observation_count BETWEEN 0 AND 2000),
        source_scope jsonb NOT NULL CHECK(jsonb_typeof(source_scope)='object'),
        imported_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE gb_market.derivative_observations(
        series_id text NOT NULL REFERENCES gb_market.derivative_series,
        ts bigint NOT NULL CHECK(ts>=0),
        revision_epoch bigint NOT NULL CHECK(revision_epoch>=0),
        trade_day date NOT NULL,
        open numeric(20,8),
        high numeric(20,8),
        low numeric(20,8),
        close numeric(20,8),
        volume bigint CHECK(volume>=0),
        oi bigint CHECK(oi>=0),
        iv numeric(20,8) CHECK(iv>=0 AND iv<'Infinity'::numeric),
        observed_strike numeric(20,8) CHECK(observed_strike>=0 AND observed_strike<'Infinity'::numeric),
        spot numeric(20,8) CHECK(spot>=0 AND spot<'Infinity'::numeric),
        volume_zero_ambiguous boolean NOT NULL,
        oi_zero_ambiguous boolean NOT NULL,
        batch_digest text NOT NULL REFERENCES gb_market.derivative_batches,
        PRIMARY KEY(series_id,ts,revision_epoch),
        CHECK((open IS NULL AND high IS NULL AND low IS NULL AND close IS NULL)
          OR (open IS NOT NULL AND high IS NOT NULL AND low IS NOT NULL AND close IS NOT NULL
            AND low>=0 AND high<'Infinity'::numeric AND low<=least(open,close) AND high>=greatest(open,close))),
        CHECK(NOT volume_zero_ambiguous OR volume=0 AND volume IS NOT NULL),
        CHECK(NOT oi_zero_ambiguous OR oi=0 AND oi IS NOT NULL),
        CHECK(revision_epoch=0 OR revision_epoch>=ts)
    )""")
    op.execute("""CREATE INDEX derivative_observed_day ON gb_market.derivative_observations
        (series_id,trade_day,ts,revision_epoch DESC)""")
    op.execute("""CREATE INDEX derivative_batch_recent ON gb_market.derivative_batches(imported_at DESC,digest)""")
    op.execute("""CREATE TABLE gb_market.derivative_source_jobs(
        series_id text NOT NULL REFERENCES gb_market.derivative_series,
        first_day date NOT NULL,
        end_exclusive date NOT NULL CHECK(end_exclusive>first_day),
        snapshot_digest text NOT NULL CHECK(snapshot_digest ~ '^[0-9a-f]{64}$'),
        status text NOT NULL CHECK(status IN ('pending','received','empty','error')),
        attempts integer NOT NULL CHECK(attempts>=0),
        reported_rows integer NOT NULL CHECK(reported_rows>=0),
        imported_at timestamptz NOT NULL DEFAULT now(),
        batch_digest text NOT NULL REFERENCES gb_market.derivative_batches,
        PRIMARY KEY(series_id,first_day,end_exclusive,snapshot_digest)
    )""")
    op.execute("""CREATE INDEX derivative_job_window ON gb_market.derivative_source_jobs
        (series_id,first_day,end_exclusive,imported_at DESC)""")
    op.execute("ALTER TABLE gb_market.sync_run_receipts DROP CONSTRAINT sync_run_receipts_dataset_check")
    op.execute("""ALTER TABLE gb_market.sync_run_receipts ADD CONSTRAINT sync_run_receipts_dataset_check
        CHECK(dataset IN ('catalog','daily','financial','index_minute','calendar','actions','universe',
                          'dhan_history','upstox_futures','upstox_options'))""")
    for table in ("derivative_series","derivative_batches","derivative_observations","derivative_source_jobs"):
        op.execute("REVOKE ALL ON gb_market."+table+" FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT ON gb_market."+table+" TO gb_market_ingest")
        op.execute("GRANT SELECT ON gb_market."+table+" TO gb_market_reader")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")
