"""Real disposable PG, spawned historical-only child; capacity guard tested separately.

The bounded one-day canonical fixture exercises worker execution after the
independent admission boundary. It does NOT assert a completed resource
profile, a production runtime bootstrap, or two-year market coverage.
"""
from pathlib import Path
from uuid import UUID,uuid4
from unittest.mock import patch
from multiprocessing.reduction import DupFd
import multiprocessing
import json
from hashlib import sha256
import os
import time

from sqlalchemy import text
from desk_auth import Denied
from gb_backend.strategy import long_backtest_worker as worker
from gb_backend.strategy import long_backtest_worker_runtime as runtime
from gb_backend.strategy import long_backtest_dispatcher as dispatcher
from gb_backend.strategy import pg_backtest_long_jobs as jobs
from gb_backend.strategy import pg_backtest_result_views as views
from gb_backend.strategy import pg_strategy_library as library
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy


def _disposable():
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable CI cluster required")


def _fixture_child(handle,supervisor_pid,lease,bootstrap,mode,out):
    # Test-only execution after the unproven capacity boundary. The spawned
    # process receives only the nonsecret preclaim descriptor in a reduced
    # environment, and opens actual scoped pools from the dedicated envelope.
    _disposable()
    deps=runtime.make_historical_dependencies(bootstrap)
    workspace,reader,engine=deps.workspace,deps.reader,deps.engine
    fd=handle.detach()
    try:
        context=worker.WorkerContext(os.getpid(),supervisor_pid,fd)
        context.verify_isolated()
        assert workspace.check_ready() and reader.check_ready()
        with workspace.workspace(lease.owner) as c:
            assert c.execute(text("SELECT current_database()")).scalar_one()=="gb_core"
        with reader.transaction() as c:
            assert c.execute(text("SELECT current_database()")).scalar_one()=="gb_market"
            assert c.execute(text("SHOW transaction_read_only")).scalar_one()=="on"
        if mode in ("warm-baseline","warm-single-pass"):
            from pg_long_wide_warm_rebuild import _warm_rebuild_evidence
            phase="isolated-bootstrap"
            def set_phase(value):
                nonlocal phase
                phase=value
            def validate_lane(job,policy,persisted):
                assert job["scope"]==dict(instrument="N50",first="2026-10-13",last="2026-10-13")
                assert policy.input.calendar_days==1
                assert persisted["trade_count"]>0 and persisted["chart_count"]>0
            try:
                evidence=_warm_rebuild_evidence(deps,lease,mode.removeprefix("warm-"),validate_lane,set_phase)
            except Exception as exc:
                out.send((os.getpid(),{"phase":phase,"type":type(exc).__name__,"code":getattr(exc,"code",None)}))
            else:
                out.send((os.getpid(),evidence))
            return
        with patch.object(engine,"backtest",wraps=engine.backtest) as evaluate:
            try:
                job,saved=worker._saved(workspace,lease)
                policy=worker._policy(job)
                if mode=="interrupt":
                    with patch.object(worker.source_pipeline,"saved_snapshot_availability",
                        side_effect=RuntimeError("disposable post-bind interruption")):
                        worker._execute_admitted_job(deps,context,lease,job,saved,policy)
                elif mode=="restart":
                    with patch.object(worker.source_pipeline,"read_partitioned_saved_history",
                        side_effect=AssertionError("bound restart rescanned source")):
                        worker._execute_admitted_job(deps,context,lease,job,saved,policy)
                else:
                    worker._execute_admitted_job(deps,context,lease,job,saved,policy)
            except Exception as exc:
                out.send((os.getpid(),evaluate.call_count,type(exc).__name__,getattr(exc,"code",None)))
            else:
                out.send((os.getpid(),evaluate.call_count,"succeeded",None))
    finally:
        out.close()
        deps.close()
        os.close(fd)


def exercise_long_worker(pools,admin,port,workspace_password,reader_password,temp_dir):
    _disposable()
    from tempfile import TemporaryDirectory
    w=pools["workspace"]
    with pools["identity"].transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice'")).scalar_one()
    assert type(owner) is UUID
    day="2026-10-13"
    scope=dict(instrument="N50",first=day,last=day)
    settings={"general":{"from":day,"to":day,"tf":1,"win_from":"09:15","win_to":"09:20","sqoff":"09:25"},
              "ind":{},"cases":[{"trigger":"time","entry_time":"09:16","action":"BUY","opt":"CE",
              "entry":[],"exit":[],"strike":{"mode":"offset","off":0},
              "sl":{"mode":"none"},"tp":{"mode":"none"},"time_stop":1}]}
    policy=LongSavedBacktestPolicy(LongInputPolicy(1,1,250000,1000,128*1024*1024,64*1024*1024,250000),
        16*1024*1024,4_000_000,64,16*1024*1024,64,8,1024*1024,1024)
    with w.workspace(owner) as c:
        saved=library.save(c,owner,"Disposable spawned historical worker fixture","N50",settings)
        saved=library.export_owned(c,owner,saved["strategy_id"])
    def call(fn,*args):
        with w.workspace(owner) as c:return fn(c,owner,*args)
    def submit(r):
        return call(jobs.submit,r,saved,dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                    source="existing_archive"),scope,policy.receipt())
    def claim(r,seconds):
        q=call(jobs.claim_next,seconds)
        assert q["job"]["run_id"]==str(r)
        return worker.Lease(owner,r,q["lease_epoch"],q["lease_id"],seconds)
    def inspect(r):
        return call(jobs.inspect,r)
    def no_parent(r):
        with w.workspace(owner) as c:
            assert c.execute(text("SELECT count(*) FROM gb_private.completed_backtest_reports WHERE run_id=:r"),dict(r=r)).scalar_one()==0
    # Existing registry fixture has disabled admission again. Enable only
    # disposable jobs; keep previous used ledger, no deletion or reset. The
    # model fixture used exactly 7 reservations, add one for this saved scope.
    reservation=1024*1024+8*1024*1024+1024*512
    with admin.begin() as c:
        assert c.execute(text("SELECT current_database()")).scalar_one()=="gb_core"
        state=c.execute(text("SELECT enabled,used_pending,global_jobs-used_jobs FROM gb_private.long_backtest_job_policy WHERE singleton")).one()
        assert not state[0] and state[1]==0 and state[2]>=3,state
        c.execute(text("UPDATE gb_private.long_backtest_job_policy SET enabled=true WHERE singleton"))
        m=c.execute(text("SELECT used_attempts,used_bytes FROM gb_private.model_snapshot_quota WHERE singleton")).one()
        assert tuple(m)==(7,7*reservation),m
        c.execute(text("""UPDATE gb_private.model_snapshot_quota SET global_attempts=8,owner_attempts=8,
            global_bytes=:cap,owner_bytes=:cap WHERE singleton"""),dict(cap=8*reservation))
    context=multiprocessing.get_context("spawn")
    try:
        with TemporaryDirectory(dir=temp_dir) as tmp:
            slot=Path(tmp)/"long_backtest.slot"
            def child(lease,mode):
                with worker.exclusive_slot(tmp,slot) as fd:
                    assert fd is not None
                    receive,send=context.Pipe(duplex=False)
                    proc=context.Process(target=_fixture_child,args=(DupFd(fd),os.getpid(),lease,
                        bootstrap,mode,send))
                    child_env=env
                    if mode.startswith("warm-"):
                        # Exercise the exact corrected wide helper's reduced
                        # environment with the ordinary authentic CI fixture.
                        from pg_long_wide_warm_rebuild import _warm_child_environment
                        assert bootstrap.port==5433
                        child_env=_warm_child_environment(runtime,bootstrap)
                    with patch.dict(os.environ,child_env,clear=True):
                        proc.start()
                    send.close()
                    try:
                        assert receive.poll(60),"fixture child did not reply"
                        outcome=receive.recv()
                        proc.join(10)
                        assert not proc.is_alive() and proc.exitcode==0
                    finally:
                        if proc.is_alive():proc.kill();proc.join(5)
                        proc.close()
                        receive.close()
                    assert outcome[0]!=os.getpid()
                    return outcome[1:]
            # Dedicated encrypted historical envelope using ONLY disposable
            # role credentials; exact runtime DB checkout in reduced env.
            vault=Path(tmp)/"historical"
            runtime.provision_envelope(vault,port,workspace_password,reader_password)
            env={runtime.ENABLED:"1",runtime.DIRECTORY:str(vault),
                 runtime.PORT:str(port),"GITHUB_ACTIONS":os.environ["GITHUB_ACTIONS"],
                 "GB_PG_DISPOSABLE":os.environ["GB_PG_DISPOSABLE"]}
            engine_sha=worker.source_pipeline._engine_sha(runtime._engine())
            # Identity scan is bounded and only actual active owner UUIDs.
            with pools["identity"].transaction() as c:
                active=tuple(c.execute(text("SELECT uid FROM gb_identity.users WHERE active ORDER BY uid")).scalars())
            page=[]
            after=None
            while True:
                members,after=dispatcher.active_owner_page(pools["identity"],after,1)
                page.extend(members)
                if after is None:break
            assert tuple(page)==active and owner in page
            with patch.dict(os.environ,env,clear=True):
                bootstrap=runtime.preflight(engine_sha)
                assert runtime.still_enabled(bootstrap)
                deps=runtime.make_historical_dependencies(bootstrap)
                try:
                    with deps.workspace.workspace(owner) as c:
                        assert c.execute(text("SELECT current_user")).scalar_one()=="gb_workspace_login"
                    with deps.reader.transaction() as c:
                        assert c.execute(text("SELECT current_user")).scalar_one()=="gb_reader_login"
                        assert c.execute(text("SHOW transaction_read_only")).scalar_one()=="on"
                finally:deps.close()
            # Real cold prepare and durable parent, exactly one evaluation.
            first=uuid4()
            assert submit(first)["source"] is None
            first_lease=claim(first,60)
            assert child(first_lease,"run")== (1,"succeeded",None)
            done=inspect(first)
            assert done["state"]=="succeeded" and done["source_hash"]
            with w.workspace(owner) as c:
                summary=views.read_result_summary(c,owner,str(first))
                assert summary["run_id"]==str(first) and summary["trade_count"]>0
            assert submit(first)["state"]=="succeeded"
            # Two independent fresh spawned children, same completed source
            # seal, no extra run, claim, publication, acquisition or quota.
            baseline,=child(first_lease,"warm-baseline")
            current,=child(first_lease,"warm-single-pass")
            assert "phase" not in baseline and "phase" not in current,(baseline,current)
            assert current["fetch_count"]==current["frame_count"]<baseline["fetch_count"]
            assert current["fetch_bytes"]<baseline["fetch_bytes"]
            # A one-day seal may fit entirely in one bounded page. Actual
            # page/byte counts can legitimately be equal, not a fake win.
            assert 0<current["pg_page_reads"]<=baseline["pg_page_reads"]
            assert 0<current["pg_page_bytes"]<=baseline["pg_page_bytes"]
            assert baseline["authority_reads"]==current["authority_reads"]==2
            assert baseline["raw_archive_scans"]==current["raw_archive_scans"]==0
            for key in ("model_sha256","engine_sha256","engine_report_sha256","source_hash",
                        "persisted_report_sha256","trade_hashes_sha256","sample_chart_hashes_sha256",
                        "summary_sha256","sample_ordinals","frame_count"):
                assert baseline[key]==current[key],key
            assert current["model_sha256"]==done["source"]["snapshot"]["model_sha256"]
            assert current["source_hash"]==done["source_hash"]
            assert current["persisted_report_sha256"]==summary["report_sha256"]
            # Independent exact persisted report, every trade and every
            # chart of this one-day fixture, through existing bounded readers.
            from gb_backend.database.reference_plans import canonical
            from gb_backend.strategy import pg_backtest_paged as paged
            def digest(value):return sha256(canonical(value).encode()).hexdigest()
            result_summary=summary["summary"]["result"]
            assert current["engine_report_sha256"]==digest(result_summary["report"])
            assert current["summary_sha256"]==digest({k:v for k,v in result_summary.items() if k!="report"})
            trades=[]
            for page in range(summary["trade_page_count"]):
                with w.workspace(owner) as c:
                    trades.extend(views.read_result_trade_page(c,owner,str(first),page)["trades"])
            assert len(trades)==summary["trade_count"]
            assert current["trade_hashes_sha256"]==digest([digest(t) for t in trades])
            sample=[]
            sampled=0
            assert tuple(current["sample_ordinals"])==tuple(range(len(trades))),"small fixture should verify every chart"
            for ordinal,t in enumerate(trades):
                legs=len(t.get("legs",[])) if t.get("basket") else 1
                hashes=[]
                for leg in range(legs):
                    with w.workspace(owner) as c:
                        chart=paged.read_paged_chart(c,owner,str(first),ordinal,leg)
                    hashes.append(digest(chart))
                    sampled+=1
                sample.append(tuple(hashes))
            assert sampled==summary["chart_count"]
            assert current["sample_chart_hashes_sha256"]==digest(sample)
            assert inspect(first)==done
            print("SMALL WARM REBUILD ACTUAL PG PASS: "+json.dumps(dict(baseline=baseline,
                single_pass=current,trades_verified=len(trades),charts_verified=sampled),
                sort_keys=True),flush=True)
            # Restart after actual bound source, no parent, exact immutable
            # source witness retained; resumed spawned child cannot rescan.
            retry=uuid4()
            assert submit(retry)["source"] is None
            old=claim(retry,60)
            assert child(old,"interrupt")== (0,"RuntimeError",None)
            pending=inspect(retry)
            assert pending["state"]=="running" and pending["source_hash"]
            no_parent(retry)
            # Shorten the current actual lease, then recover using DB clock,
            # never manipulate stored expiry or simulate a lease transition.
            call(jobs.renew,retry,old.epoch,old.token,1)
            time.sleep(1.2)
            with patch.dict(os.environ,env,clear=True):
                recovered,cursor=dispatcher._recover_expired_page(w,owner,policy,bootstrap)
                assert recovered==1 and cursor is None
            restarted=inspect(retry)
            assert restarted["state"]=="queued" and restarted["source_hash"]==pending["source_hash"]
            fresh=claim(retry,60)
            assert fresh.epoch==old.epoch+1 and fresh.token!=old.token
            assert child(fresh,"restart")== (1,"succeeded",None)
            assert inspect(retry)["source_hash"]==pending["source_hash"]
            with w.workspace(owner) as c:
                assert views.read_result_summary(c,owner,str(retry))["trade_count"]==summary["trade_count"]
            # Cancel after claim, child cannot evaluate or publish.
            cancelled=uuid4()
            submit(cancelled)
            # Actual DB claim mismatch rolls back state and attempt counter.
            # Capacity gate mocked ONLY here to exercise atomic rejection
            # without inventing a completed measurement profile.
            from dataclasses import replace
            wrong=replace(policy,input=replace(policy.input,max_series=999))
            with patch.dict(os.environ,env,clear=True), \
                    patch.object(worker.capacity,"probe_linux",return_value=None), \
                    patch.object(worker.capacity,"admit",return_value=None), \
                    patch.object(worker.multiprocessing,"get_context",side_effect=AssertionError("mismatched job spawned")):
                try:
                    worker.supervise_one(w,owner,wrong,engine_sha,None,None,
                        local_path=tmp,core_path=tmp,slot_path=slot)
                except ValueError as exc:assert str(exc)=="queued historical policy mismatch"
                else:raise AssertionError("mismatched claim accepted")
            rolled=inspect(cancelled)
            assert rolled["state"]=="queued" and rolled["lease_epoch"]==0 and rolled["source_hash"] is None
            lease=claim(cancelled,60)
            assert call(jobs.cancel,cancelled)=="cancelled"
            assert child(lease,"run")== (0,"Denied","long_backtest_lease_unavailable")
            no_parent(cancelled)
            assert inspect(cancelled)["state"]=="cancelled"
    finally:
        with admin.begin() as c:
            c.execute(text("UPDATE gb_private.long_backtest_job_policy SET enabled=false WHERE singleton"))
    with w.workspace(owner) as c:
        library.archive(c,owner,saved["strategy_id"],saved["visibility_revision"])
    print("LONG HISTORICAL WORKER PG PASS: spawned scoped role child, actual one-day cold source, one engine evaluation and guarded paged parent, bound restart without raw rescan, cancelled child rejected; capacity profile remains unproven",flush=True)
    print("LONG HISTORICAL RUNTIME PG PASS: dedicated encrypted role envelope, actual checkout, bounded active owner scan, DB-clock exact-source recovery, mismatch claim rollback",flush=True)
