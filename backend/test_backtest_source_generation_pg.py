"""Disposable PostgreSQL source-generation integration; no real provider or trading."""
from contextlib import contextmanager
from datetime import date,datetime,timedelta,timezone
from hashlib import sha256
from time import sleep
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from gb_backend.database import backtest_source_generation as authority


def _q(c,sql,**params):
    return c.execute(text(sql),params)


def _denied(fn, message):
    try:
        fn()
    except ValueError as exc:
        assert message in str(exc),str(exc)
    else:
        raise AssertionError("Expected source authority denial: "+message)


def exercise_backtest_source_generation(admin_engine, reader_pool, ingest_pool):
    """Run last in a disposable market migration CI DB, never production.

    This fixture intentionally commits synthetic evidence across actual
    PostgreSQL connections to exercise generation, visibility and locking.
    It removes its own source rows afterwards using the disposable admin.
    """
    with admin_engine.connect() as probe:
        assert _q(probe,"SELECT current_database()").scalar_one()=="gb_market"
        assert _q(probe,"SELECT version_num FROM public.alembic_version").scalar_one()=="market_015"
    # Distinct scopes, far from ordinary market fixtures. No trading coverage
    # or provider-authenticity claim: only source freshness is tested here.
    d=date(2001,2,5); d2=d+timedelta(days=1); d3=d+timedelta(days=2)
    moment=(d-date(1970,1,1)).days*1440+555
    other=(d2-date(1970,1,1)).days*1440+555
    sid=sha256(uuid4().bytes).hexdigest()
    bd=sha256(uuid4().bytes).hexdigest()
    cd=sha256(uuid4().bytes).hexdigest()
    ed=sha256(uuid4().bytes).hexdigest()
    key="generation-fixture-"+uuid4().hex
    url="https://example.invalid/"+key
    ts=int(datetime(2001,2,5,3,45,tzinfo=timezone.utc).timestamp())
    args=dict(d=d,d2=d2,sid=sid,bd=bd,cd=cd,ed=ed,key=key,url=url,ts=ts,m=moment,m2=other)

    def capture(instrument="N50",first=d,last=d):
        with reader_pool.transaction() as c:
            c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            return authority.capture(c,instrument,first.isoformat(),last.isoformat())

    def guarded(expected):
        with authority.publication_guard(reader_pool,expected) as current:
            assert current==expected

    def spot(c,source,minute):
        _q(c,"""INSERT INTO gb_market.index_minute_bars
           (instrument,source,minute,open,high,low,close,volume)
           VALUES('N50',:s,:m,100,102,99,101,10) ON CONFLICT DO NOTHING""",s=source,m=minute)

    # Initial exact witness does not imply any valid data exists.
    initial=capture(); unrelated=capture("BN"); outside=capture(first=d2,last=d2)
    # Do not touch or delete any pre-existing evidence if fixture IDs collide.
    with reader_pool.transaction() as c:
        if _q(c,"SELECT EXISTS(SELECT 1 FROM gb_market.index_minute_bars WHERE instrument='N50' AND minute IN (:m,:m2))",**args).scalar_one():
            raise AssertionError("synthetic source fixture minute already exists")
        if _q(c,"SELECT EXISTS(SELECT 1 FROM gb_market.reviewed_session_days WHERE segment='NSE_EQ' AND trade_day=:d)",**args).scalar_one():
            raise AssertionError("synthetic calendar fixture date already exists")
    try:
        with ingest_pool.transaction() as c:
            spot(c,"legacy_gb_spot",moment)
        legacy=capture()
        assert legacy["generation_sha256"]!=initial["generation_sha256"]
        assert legacy["calendar_sha256"]==initial["calendar_sha256"]
        assert capture("BN")==unrelated and capture(first=d2,last=d2)==outside
        _denied(lambda:guarded(initial),"generation changed")
        guarded(legacy)
        # Duplicate ignored SQL insertion changes no generation and preserves
        # the exact prior receipt. A rolled-back correction is also invisible.
        with ingest_pool.transaction() as c:
            spot(c,"legacy_gb_spot",moment)
        assert capture()==legacy
        with admin_engine.begin() as c:
            _q(c,"UPDATE gb_market.index_minute_bars SET close=close WHERE instrument='N50' AND source='legacy_gb_spot' AND minute=:m",**args)
        assert capture()==legacy
        with admin_engine.connect() as c:
            tx=c.begin()
            try:
                _q(c,"UPDATE gb_market.index_minute_bars SET close=100 WHERE instrument='N50' AND source='legacy_gb_spot' AND minute=:m",**args)
            finally:tx.rollback()
        assert capture()==legacy
        # Snapshot before a new committed primary spot observation retains the
        # old exact witness; fresh guard must reject. Legacy fallback changes
        # even though its own records were not modified.
        with reader_pool.transaction() as snapshot:
            snapshot.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            old=authority.capture(snapshot,"N50",d.isoformat(),d.isoformat())
            with ingest_pool.transaction() as writer:
                spot(writer,"upstox_spot",moment)
            assert authority.capture(snapshot,"N50",d.isoformat(),d.isoformat())==old
        primary=capture()
        assert primary["generation_sha256"]!=legacy["generation_sha256"]
        _denied(lambda:guarded(old),"generation changed")
        # Writer holding the normal lock makes guard deny promptly, before a
        # publication could start. Conversely a held shared guard prevents DML.
        with ingest_pool.transaction() as writer:
            _q(writer,"SELECT pg_advisory_xact_lock(:lock)",lock=authority.LOCK)
            _denied(lambda:guarded(primary),"writer busy")
        with authority.publication_guard(reader_pool,primary):
            with admin_engine.connect() as writer:
                tx=writer.begin()
                try:
                    writer.exec_driver_sql("SET LOCAL lock_timeout='100ms'")
                    try:
                        spot(writer,"upstox_spot",other)
                    except DBAPIError as exc:
                        assert getattr(exc.orig,"sqlstate",None)=="55P03",str(exc)
                    else:raise AssertionError("source writer crossed publication guard")
                finally:tx.rollback()
        assert capture()==primary
        # Privileged correction moves row to a new scope. Both old+new
        # transition table keys must be invalidated.
        with admin_engine.begin() as c:
            _q(c,"UPDATE gb_market.index_minute_bars SET minute=:m2 WHERE instrument='N50' AND source='upstox_spot' AND minute=:m",**args)
        moved=capture()
        assert moved["generation_sha256"]!=primary["generation_sha256"]
        assert capture(first=d2,last=d2)["generation_sha256"]!=outside["generation_sha256"]
        with admin_engine.begin() as c:
            _q(c,"DELETE FROM gb_market.index_minute_bars WHERE instrument='N50' AND source='upstox_spot' AND minute=:m2",**args)
        # Series expiry horizon includes first..last+45 even with no bars yet.
        # This is deliberately synthetic source identity, not a valid engine
        # contract fixture. The freshness helper does not certify it.
        before_copy=capture(first=d2,last=d2)
        with ingest_pool.transaction() as c:
            with c.connection.driver_connection.cursor() as cur:
                with cur.copy("""COPY gb_market.index_minute_bars
                    (instrument,source,minute,open,high,low,close,volume) FROM STDIN""") as copy:
                    copy.write_row(("N50","upstox_spot",other,100,102,99,101,10))
        assert capture(first=d2,last=d2)["generation_sha256"]!=before_copy["generation_sha256"]
        before_series=capture()
        with ingest_pool.transaction() as c:
            _q(c,"""INSERT INTO gb_market.derivative_series
               (series_id,archive,source_key,identity_kind,underlying,segment,instrument_kind,
                interval_minutes,expiry,option_type,strike,lot_size,metadata,metadata_digest)
               VALUES(:sid,'upstox_option',:key,'expired_option','N50','NSE_FNO','OPTIDX',
               1,:d2,'CE',100,25,'{}'::jsonb,:ed)""",**args)
        series=capture()
        assert series["generation_sha256"]!=before_series["generation_sha256"]
        unrelated_day_before=capture("BN")
        with ingest_pool.transaction() as c:
            _q(c,"""INSERT INTO gb_market.derivative_batches
                (digest,archive,series_id,first_day,last_day,observation_count,source_scope)
                VALUES(:bd,'upstox_option',:sid,:d,:d,1,'{}'::jsonb)""",**args)
            _q(c,"""INSERT INTO gb_market.derivative_observations
                (series_id,ts,revision_epoch,trade_day,open,high,low,close,volume,oi,
                volume_zero_ambiguous,oi_zero_ambiguous,batch_digest)
                VALUES(:sid,:ts,0,:d,100,102,99,101,10,5,false,false,:bd)""",**args)
        observed=capture()
        assert observed["generation_sha256"]!=series["generation_sha256"]
        assert capture("BN")["generation_sha256"]!=unrelated_day_before["generation_sha256"]
        with ingest_pool.transaction() as c:
            # Actual additional unsupported revision must invalidate. Existing
            # history readers independently reject it rather than adopting it.
            _q(c,"""INSERT INTO gb_market.derivative_observations
                (series_id,ts,revision_epoch,trade_day,open,high,low,close,volume,oi,
                volume_zero_ambiguous,oi_zero_ambiguous,batch_digest)
                VALUES(:sid,:ts,:ts+1,:d,100,102,99,100,10,5,false,false,:bd)""",**args)
        revised=capture()
        assert revised["generation_sha256"]!=observed["generation_sha256"]
        with admin_engine.begin() as c:
            _q(c,"UPDATE gb_market.derivative_series SET lot_size=50 WHERE series_id=:sid",**args)
        assert capture()["generation_sha256"]!=revised["generation_sha256"]
        before_batch=capture()
        with admin_engine.begin() as c:
            _q(c,"UPDATE gb_market.derivative_batches SET source_scope=CAST(:scope AS jsonb) WHERE digest=:bd",scope='{"review":true}',**args)
        assert capture()["generation_sha256"]!=before_batch["generation_sha256"]

        before_calendar=capture()
        with ingest_pool.transaction() as c:
            _q(c,"""INSERT INTO gb_market.reference_batches(digest,kind,source,observation_count)
                VALUES(:cd,'calendar','generation-fixture',1)""",**args)
            _q(c,"""INSERT INTO gb_market.reviewed_session_days
                (segment,trade_day,status,source_url,spans,evidence_digest,batch_digest)
                VALUES('NSE_EQ',:d,'open',:url,'[[555,930]]'::jsonb,:ed,:cd)""",**args)
        reviewed=capture()
        assert reviewed["generation_sha256"]!=before_calendar["generation_sha256"]
        assert reviewed["calendar_sha256"]!=before_calendar["calendar_sha256"]
        with ingest_pool.transaction() as c:
            _q(c,"""INSERT INTO gb_market.reviewed_session_sources
                (segment,trade_day,fetched_at,valid_from,valid_through,source_url,evidence_digest,batch_digest)
                VALUES('NSE_EQ',:d,clock_timestamp()-interval '1 hour',:d,:d,:url,:ed,:cd)""",**args)
        metadata=capture()
        assert metadata["generation_sha256"]!=reviewed["generation_sha256"]
        assert metadata["calendar_sha256"]!=reviewed["calendar_sha256"]
        # With no source mutation, time alone can make a future retrieval
        # eligible. Capture refuses it before crossing; fresh witness after
        # crossing changes even though the generation no longer changed.
        with ingest_pool.transaction() as c:
            future=_q(c,"""INSERT INTO gb_market.reviewed_session_sources
               (segment,trade_day,fetched_at,valid_from,valid_through,source_url,evidence_digest,batch_digest)
               VALUES('NSE_EQ',:d,clock_timestamp()+interval '5 seconds',:d,:d,:url,:ed,:cd)
               RETURNING fetched_at""",**args).scalar_one()
        _denied(capture,"future-dated")
        _denied(lambda:guarded(metadata),"future-dated")
        # Bounded wait is solely a disposable time-crossing test.
        for _ in range(70):
            with reader_pool.transaction() as c:
                crossed=_q(c,"SELECT transaction_timestamp()>=:f",f=future).scalar_one()
            if crossed:break
            sleep(.1)
        else:raise AssertionError("calendar time boundary did not cross")
        later=capture()
        assert later["calendar_sha256"]!=metadata["calendar_sha256"]
        guarded(later)

        # Runtime generation table is deliberately read-only/hidden to writers.
        with ingest_pool.transaction() as c:
            try:
                with c.begin_nested():
                    _q(c,"UPDATE gb_market.backtest_source_generations SET generation=gen_random_uuid()")
                raise AssertionError("ingest can forge generation")
            except DBAPIError:pass
        with reader_pool.transaction() as c:
            try:
                with c.begin_nested():
                    _q(c,"DELETE FROM gb_market.backtest_source_generations")
                raise AssertionError("reader can erase generation")
            except DBAPIError:pass
        # Existing contract is ordinary relation only. Direct inherited child
        # writes would not hit a parent statement trigger, so detect topology
        # and reject, even within a rolled-back disposable schema experiment.
        with admin_engine.connect() as c:
            tx=c.begin()
            try:
                c.exec_driver_sql("CREATE TABLE gb_market.gb_generation_test_child () INHERITS (gb_market.index_minute_bars)")
                _denied(lambda:authority._check_contract(c),"topology unavailable")
            finally:tx.rollback()
        with admin_engine.connect() as c:
            tx=c.begin()
            try:
                c.exec_driver_sql("ALTER TABLE gb_market.index_minute_bars DISABLE TRIGGER gb_bt_source_ins")
                _denied(lambda:authority._check_contract(c),"topology unavailable")
            finally:tx.rollback()
        with admin_engine.connect() as c:
            tx=c.begin()
            try:
                c.exec_driver_sql("GRANT UPDATE ON gb_market.backtest_source_generations TO gb_market_ingest")
                _denied(lambda:authority._check_contract(c),"write privilege unavailable")
            finally:tx.rollback()
        with admin_engine.connect() as c:
            tx=c.begin()
            try:
                try:c.exec_driver_sql("TRUNCATE gb_market.index_minute_bars")
                except DBAPIError as exc:
                    assert "cannot be truncated" in str(exc.orig)
                else:raise AssertionError("authoritative source truncated")
            finally:tx.rollback()
        guarded(later)
        print("CENTRAL SOURCE GENERATION PG PASS: fallback, exact duplicate, rollback, old/new correction, option revision, source time crossing, lock, topology, role grants",flush=True)
    finally:
        # Only known synthetic IDs. No broad database cleanup or source data.
        with admin_engine.begin() as c:
            _q(c,"DELETE FROM gb_market.reviewed_session_sources WHERE segment='NSE_EQ' AND trade_day=:d AND source_url=:url",**args)
            _q(c,"DELETE FROM gb_market.reviewed_session_days WHERE segment='NSE_EQ' AND trade_day=:d AND source_url=:url",**args)
            _q(c,"DELETE FROM gb_market.reference_batches WHERE digest=:cd",**args)
            _q(c,"DELETE FROM gb_market.derivative_observations WHERE series_id=:sid",**args)
            _q(c,"DELETE FROM gb_market.derivative_batches WHERE digest=:bd",**args)
            _q(c,"DELETE FROM gb_market.derivative_series WHERE series_id=:sid",**args)
            _q(c,"DELETE FROM gb_market.index_minute_bars WHERE instrument='N50' AND minute IN (:m,:m2)",**args)
