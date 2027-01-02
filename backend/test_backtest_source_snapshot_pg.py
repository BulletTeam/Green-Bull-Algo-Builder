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
            assert c.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()=="market_015"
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
        # Long policy admission is tested on this same one-day actual PG
        # fixture only. The earlier test has exhausted its explicit 6 model
        # attempts; add one isolated reservation after all its assertions.
        from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
        from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
        from gb_backend.strategy import pg_backtest_result_views as result_views
        # The core109 quota reserves payload + 8MiB manifest + 512B/frame,
        # even for an interrupted attempt. Six one-MiB/1024-frame attempts
        # consume 57MiB, and seven need 66.5MiB (not the earlier 64MiB).
        # Verify the exact fixture accounting before admitting one more.
        reservation=1024*1024+8*1024*1024+1024*512
        with admin.begin() as c:
            used=c.execute(text("""SELECT used_attempts,used_bytes
                FROM gb_private.model_snapshot_quota WHERE singleton""")).one()
            assert tuple(used)==(6,6*reservation),used
            c.execute(text("""UPDATE gb_private.model_snapshot_quota
                SET global_attempts=7,owner_attempts=7,global_bytes=:capacity,owner_bytes=:capacity
                WHERE singleton"""),dict(capacity=7*reservation))
        input_policy=LongInputPolicy(calendar_days=732,partition_days=7,max_raw_option_rows=250000,
            max_series=1000,max_source_payload_bytes=128*1024*1024,
            max_typed_payload_bytes=64*1024*1024,max_series_rows=250000)
        long_policy=LongSavedBacktestPolicy(input=input_policy,max_report_bytes=16*1024*1024,
            max_summary_bytes=4_000_000,max_trades=64,max_archive_bytes=16*1024*1024,
            max_charts=64,max_legs_per_trade=8,max_model_payload_bytes=1024*1024,max_model_frames=1024)
        long_prepared=pipeline.prepare_source_snapshot(reader,workspace,owner,saved["strategy_id"],
            saved["snapshot_hash"],scope,engine,capacity_admitted=True,max_rows=input_policy.max_raw_option_rows,
            max_series=input_policy.max_series,payload_budget=long_policy.max_model_payload_bytes,
            frame_budget=long_policy.max_model_frames,long_policy=long_policy)
        assert long_prepared.receipt["long_input_policy"]==long_policy.receipt()["input"]
        # No raw reread, and no full retained report reconstruction in either
        # bounded response or exact previous-run replay. All data are actual
        # persisted PG model/trade/chart frames in this disposable fixture.
        with patch.object(pipeline,"read_partitioned_saved_history",side_effect=AssertionError("long raw rescan")), \
             patch.object(history,"_automatic_history",side_effect=AssertionError("long raw history")), \
             patch.object(paged_reports,"read_paged_report",side_effect=AssertionError("long full report reconstruction")), \
             patch.object(engine,"backtest",wraps=engine.backtest) as evaluate:
            long_coverage=host.backtest_saved_strategy("owner",body,coverage_only=True,
                prepared_snapshot=long_prepared,long_policy=long_policy)
            assert long_coverage["engine_calendar_cap"]==732 and long_coverage["covered_dates"]==[scope["first"]]
            assert long_coverage["long_policy"]==long_policy.receipt()
            long_req=dict(body,days=long_coverage["max_days"],coverage_token=long_coverage["coverage_token"],run_id=str(uuid4()))
            bounded=host.backtest_saved_strategy("owner",long_req,paged_limits=long_policy.page_limits(),
                prepared_snapshot=long_prepared,long_policy=long_policy)
            assert evaluate.call_count==2 and bounded["paging_available"] is True
            assert bounded["run_id"]==long_req["run_id"] and bounded["storage_format"]=="paged_v1"
            assert bounded["report_bytes"]<=long_policy.max_report_bytes and bounded["summary_bytes"]<=long_policy.max_summary_bytes
            assert "trades" not in bounded["summary"]["result"]
            assert bounded["summary"]["result"]=={k:v for k,v in legacy["result"].items() if k!="trades"}
            assert bounded["trade_count"]==len(legacy["result"]["trades"])
            collected=[]
            with host.workspace("owner") as (c,principal):
                assert result_views.read_result_summary(c,principal,long_req["run_id"])==bounded
                for ordinal in range(bounded["trade_page_count"]):
                    page=result_views.read_result_trade_page(c,principal,long_req["run_id"],ordinal)
                    assert page["report_sha256"]==bounded["report_sha256"]
                    collected.extend(page["trades"])
            assert collected==legacy["result"]["trades"]
            for index,trade in enumerate(collected):
                for leg in range(len(trade["legs"]) if trade.get("basket") else 1):
                    args=dict(trade_index=index,leg_index=leg)
                    assert host.read_backtest_chart("owner",dict(args,run_id=long_req["run_id"]))==host.read_backtest_chart(
                        "owner",dict(args,run_id=legacy["run_id"]))
            advance_generation()
            assert host.backtest_saved_strategy("owner",long_req,paged_limits=long_policy.page_limits(),
                long_policy=long_policy)==bounded
            _reject(lambda:host.backtest_saved_strategy("owner",dict(long_req,run_id=str(uuid4())),
                paged_limits=long_policy.page_limits(),prepared_snapshot=long_prepared,long_policy=long_policy),"generation changed")
            assert evaluate.call_count==2
        print("LONG POLICY BOUNDED SAVED SNAPSHOT PG PASS: actual one-day fixture, one engine call per preview/run, exact trade pages/chart parity, no raw or full-report reconstruction, stale rejection and historical summary replay",flush=True)
        print("GUARDED CENTRAL MODEL SNAPSHOT PG PASS: same pinned source generation+canonical read, actual core seal and lock, no archive rescan on reuse, stale generation denied before lookup/publication, exact engine and chart parity",flush=True)
    finally:
        market_admin.dispose()
