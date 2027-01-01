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
import os
import sys
import time

from sqlalchemy import text
from desk_auth import Denied
from gb_backend.strategy import long_backtest_worker as worker
from gb_backend.strategy import pg_backtest_long_jobs as jobs
from gb_backend.strategy import pg_backtest_result_views as views
from gb_backend.strategy import pg_strategy_library as library
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy


def _disposable():
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable CI cluster required")


def _fixture_child(handle,supervisor_pid,lease,port,workspace_password,reader_password,mode,out):
    # Only this test child receives the two freshly provisioned disposable
    # role credentials (no admin, identity, account, provider or vault).
    _disposable()
    from pg_runtime import RuntimePool
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
    import algo_builder as engine
    workspace=RuntimePool("workspace",workspace_password,port=port,pool_size=1)
    reader=RuntimePool("reader",reader_password,port=port,pool_size=1)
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
        deps=worker.HistoricalDependencies(workspace,reader,engine,lambda:None)
        engine.BASE_TF=1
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
        reader.dispose()
        workspace.dispose()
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
                        port,workspace_password,reader_password,mode,send))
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
            assert call(jobs.interrupt_expired,retry)=="interrupted"
            assert call(jobs.requeue,retry,pending["source_hash"])=="queued"
            fresh=claim(retry,60)
            assert fresh.epoch==old.epoch+1 and fresh.token!=old.token
            assert child(fresh,"restart")== (1,"succeeded",None)
            assert inspect(retry)["source_hash"]==pending["source_hash"]
            with w.workspace(owner) as c:
                assert views.read_result_summary(c,owner,str(retry))["trade_count"]==summary["trade_count"]
            # Cancel after claim, child cannot evaluate or publish.
            cancelled=uuid4()
            submit(cancelled)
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
