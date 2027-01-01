"""Actual disposable PostgreSQL source->model snapshot guarded pipeline."""
import os
from datetime import date
from unittest.mock import patch

from sqlalchemy import create_engine, text
from desk_auth import Denied
from gb_backend.database import backtest_source_generation as authority, builder_history as history
from gb_backend.strategy import backtest_source_snapshot as pipeline
from gb_backend.strategy import pg_backtest_model_snapshots as store
from gb_backend.strategy.pg_backtest_reports import canonical


def _reject(fn,message=None):
    try:fn()
    except (ValueError,Denied) as exc:
        if message is not None:assert message in str(exc),str(exc)
    else:raise AssertionError("stale source snapshot operation succeeded")


def exercise_source_snapshot_pipeline(pools,admin,owner,saved,settings,scope,engine,baseline):
    """Called only from existing isolated model fixture after its quota tests."""
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable CI cluster required")
    reader,workspace=pools["reader"],pools["workspace"]
    with admin.begin() as c:
        assert c.execute(text("SELECT current_database()")).scalar_one()=="gb_core"
        # Existing fixture has already proved default allocation denied and
        # exhaustion at its explicit three attempts. Add just three reserved
        # attempts for this isolated integration (success, stale, success).
        c.execute(text("""UPDATE gb_private.model_snapshot_quota
            SET global_attempts=6,owner_attempts=6 WHERE singleton"""))
    market_admin=create_engine(admin.url.set(database="gb_market"),hide_parameters=True)
    limits=dict(max_rows=history.MAX_OPTION_ROWS,max_series=history.MAX_CONTRACTS,
                payload_budget=1024*1024,frame_budget=1024,capacity_admitted=True)
    load_limits=dict(max_rows=limits["max_rows"],max_series=limits["max_series"],
                     max_payload_bytes=limits["payload_budget"])
    def prepare():
        return pipeline.prepare_source_snapshot(reader,workspace,owner,saved["strategy_id"],
            saved["snapshot_hash"],scope,engine,**limits)
    def load(prepared):
        return pipeline.load_current_source_snapshot(reader,workspace,owner,prepared.receipt,
            prepared.binding,engine,**load_limits)
    def writer_lock_available():
        with market_admin.begin() as c:
            return c.execute(text("SELECT pg_try_advisory_xact_lock(:lock)"),
                             dict(lock=authority.LOCK)).scalar_one()
    try:
        with market_admin.begin() as c:
            assert c.execute(text("SELECT current_database()")).scalar_one()=="gb_market"
            assert c.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()=="market_014"
        held=[]
        original_query=store._q
        def observe(c,sql,**params):
            if "INSERT INTO gb_private.model_snapshot_seals" in sql:
                # Real distinct market connection must not obtain writer lock
                # while the short core publication is executing.
                assert not writer_lock_available()
                held.append(True)
            return original_query(c,sql,**params)
        with patch.object(store,"_q",side_effect=observe):
            first=prepare()
        assert held==[True]
        assert writer_lock_available()
        assert first.published.manifest.model_sha256==engine.replay_dataset_digest(baseline)
        assert first.receipt["source_generation"]["authority"]==authority.VERSION
        assert first.receipt["source_generation"]["instrument"]==scope["instrument"]
        assert first.receipt["dataset_sha256"]!=first.published.manifest.model_sha256
        # Reuse exact persisted frames and cheap generation witnesses only:
        # any raw partition-reader invocation fails this actual PG test.
        with patch.object(pipeline,"read_partitioned_saved_history",
                          side_effect=AssertionError("archive rescan on reuse")):
            rebuilt=load(first)
        assert engine.replay_dataset_digest(rebuilt)==engine.replay_dataset_digest(baseline)
        a,b=(engine.clean(engine.backtest(model,settings)) for model in (baseline,rebuilt))
        assert a["trades"] and canonical(a)==canonical(b)
        assert canonical(engine.backtest_job_report(baseline,settings,{"inst":"N50"},a))==canonical(
            engine.backtest_job_report(rebuilt,settings,{"inst":"N50"},b))
        assert canonical(engine.completed_backtest_charts(baseline,settings,a))==canonical(
            engine.completed_backtest_charts(rebuilt,settings,b))

        # Same exact existing fixture row. Change then restore within one
        # committed transaction: data bytes finish identical but generation
        # advances, proving stale-cache rejection is not a guessed timestamp.
        def advance_generation():
            source=first.receipt["scope"]["spot_source"]
            with market_admin.begin() as c:
                minute=(date.fromisoformat(scope["first"])-history.EPOCH).days*1440+555
                row=c.execute(text("""SELECT volume FROM gb_market.index_minute_bars
                    WHERE instrument=:i AND source=:s AND minute=:m"""),
                    dict(i=scope["instrument"],s=source,m=minute)).all()
                # Restrict correction to the approved one-day fixture row.
                assert len(row)==1 and row[0][0] is not None
                values=[row[0][0]]
                params=dict(i=scope["instrument"],s=source,m=minute,v=values[0])
                sql=text("""UPDATE gb_market.index_minute_bars SET volume=:v
                    WHERE instrument=:i AND source=:s AND minute=:m""")
                assert c.execute(sql,dict(params,v=values[0]+1)).rowcount==1
                assert c.execute(sql,params).rowcount==1
        advance_generation()
        with patch.object(pipeline,"read_partitioned_saved_history",
                          side_effect=AssertionError("stale lookup scanned archive")), \
             patch.object(store,"get_published",side_effect=AssertionError("stale lookup reached core")):
            _reject(lambda:load(first),"generation changed")

        # Mutate after new raw proof and durable staging but before final
        # publication. Real store must deny the attempt under market guard.
        old_publish=store.publish
        stage={}
        def invalidate_then_publish(pool,uid,attempt,receipt,binding,**kwargs):
            stage.update(receipt=receipt,binding=binding)
            advance_generation()
            return old_publish(pool,uid,attempt,receipt,binding,**kwargs)
        with patch.object(store,"publish",side_effect=invalidate_then_publish):
            _reject(prepare,"generation changed")
        assert stage["receipt"]["dataset_sha256"]==first.receipt["dataset_sha256"]
        assert stage["receipt"]["source_generation"]!=first.receipt["source_generation"]
        assert store.get_published(workspace,owner,stage["receipt"],stage["binding"]) is None
        assert writer_lock_available()

        # A fresh exact proof after the committed generation change can be
        # staged and published with the same dataset SHA but new receipt.
        second=prepare()
        assert second.receipt["dataset_sha256"]==first.receipt["dataset_sha256"]
        assert second.receipt["source_generation"]!=stage["receipt"]["source_generation"]
        assert second.published.attempt_id!=first.published.attempt_id
        assert engine.replay_dataset_digest(load(second))==engine.replay_dataset_digest(baseline)
        # Reuse the existing real owner-scoped workspace and actual shared
        # evaluator through the saved route. This is a trusted auth fixture,
        # not a new HTTP endpoint or a physical browser acceptance claim.
        from contextlib import contextmanager
        from uuid import uuid4
        from gb_backend.workspace.trading import TradingMixin
        from gb_backend.strategy import pg_backtest_paged as paged_reports
        with pools["identity"].transaction() as c:
            other=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='bob'")).scalar_one()
        class Host(TradingMixin):
            market_reader=reader
            @contextmanager
            def workspace(self,token):
                if token not in ("owner","other"):raise Denied("authentication_required")
                principal=owner if token=="owner" else other
                with workspace.workspace(principal) as conn:yield conn,principal
        host=Host()
        body=dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                  archive_end=scope["last"],archive_source="existing_archive")
        ordinary=host.backtest_saved_strategy("owner",body,coverage_only=True)
        legacy=host.backtest_saved_strategy("owner",dict(body,days=ordinary["max_days"],
                    coverage_token=ordinary["coverage_token"],run_id=str(uuid4())))
        assert legacy["backtest_performed"] and legacy["result"]["trades"]
        assert "source_generation" not in legacy["dataset"]
        report_limits=dict(max_archive_bytes=16*1024*1024,max_charts=64,
                           max_legs_per_trade=8,max_trades=64)
        report_holds=[]
        real_report_query=paged_reports._q
        def observe_report(c,sql,**params):
            if "INSERT INTO gb_private.completed_backtest_reports" in sql:
                assert not writer_lock_available()
                report_holds.append(True)
            return real_report_query(c,sql,**params)
        with patch.object(pipeline,"read_partitioned_saved_history",side_effect=AssertionError("warm archive rescan")), \
             patch.object(history,"_automatic_history",side_effect=AssertionError("warm raw history")), \
             patch.object(engine,"backtest",wraps=engine.backtest) as evaluate:
            warm=host.backtest_saved_strategy("owner",body,coverage_only=True,prepared_snapshot=second)
            assert warm["state"]=="verified" and warm["covered_dates"]==ordinary["covered_dates"]
            assert warm["coverage_token"]!=ordinary["coverage_token"]
            assert warm["source_generation"]==second.receipt["source_generation"]
            assert evaluate.call_count==1
            req=dict(body,days=warm["max_days"],coverage_token=warm["coverage_token"],run_id=str(uuid4()))
            with patch.object(paged_reports,"_q",side_effect=observe_report):
                result=host.backtest_saved_strategy("owner",req,paged_limits=report_limits,prepared_snapshot=second)
            assert report_holds==[True] and writer_lock_available()
            assert evaluate.call_count==2
            assert result["result"]==legacy["result"],(result["result"],legacy["result"])
            assert {k:v for k,v in result["dataset"].items() if k!="source_generation"}==legacy["dataset"]
            assert result["input_snapshot"]==legacy["input_snapshot"]
            assert result["input_snapshot_canonical_json"]==legacy["input_snapshot_canonical_json"]
            assert host.read_backtest_report("owner",dict(run_id=req["run_id"]))==result
            listed=host.saved_backtest_reports("owner",dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"]))
            assert any(x["run_id"]==req["run_id"] for x in listed["items"])
            for i,trade in enumerate(result["result"]["trades"]):
                for leg in range(len(trade["legs"]) if trade.get("basket") else 1):
                    chart_body=dict(trade_index=i,leg_index=leg)
                    assert host.read_backtest_chart("owner",dict(chart_body,run_id=req["run_id"]))==host.read_backtest_chart(
                        "owner",dict(chart_body,run_id=legacy["run_id"]))
            _reject(lambda:host.read_backtest_report("other",dict(run_id=req["run_id"])))
            _reject(lambda:host.backtest_saved_strategy("owner",dict(req,run_id=str(uuid4()),coverage_token="0"*64),
                paged_limits=report_limits,prepared_snapshot=second),"archive_coverage_changed")
            assert evaluate.call_count==2

            # Commit a source correction/restore after frozen report verification
            # and before final core parent selection. Actual guard must deny.
            real_verify=paged_reports._verify_charts
            def changed_after_verify(*args,**kwargs):
                result=real_verify(*args,**kwargs)
                advance_generation()
                return result
            stale=dict(req,run_id=str(uuid4()))
            with patch.object(paged_reports,"_verify_charts",side_effect=changed_after_verify):
                _reject(lambda:host.backtest_saved_strategy("owner",stale,paged_limits=report_limits,
                    prepared_snapshot=second),"generation changed")
            assert evaluate.call_count==3
            _reject(lambda:host.read_backtest_report("owner",dict(run_id=stale["run_id"])))
            # Old immutable historical run remains idempotently readable, but
            # a new run matching stale preview receipt cannot evaluate.
            assert host.backtest_saved_strategy("owner",req,paged_limits=report_limits,prepared_snapshot=second)==result
            _reject(lambda:host.backtest_saved_strategy("owner",dict(req,run_id=str(uuid4())),
                paged_limits=report_limits,prepared_snapshot=second),"generation changed")
            assert evaluate.call_count==3
        print("WARM SAVED SNAPSHOT ROUTE PG PASS: exact owner/revision/coverage, actual shared engine and paged report/chart/history parity, no archive rescan, guarded stale rejection before evaluator and before publication, immutable replay",flush=True)
        print("GUARDED CENTRAL MODEL SNAPSHOT PG PASS: same pinned source generation+canonical read, actual core seal and lock, no archive rescan on reuse, stale generation denied before lookup/publication, exact engine and chart parity",flush=True)
    finally:
        market_admin.dispose()
