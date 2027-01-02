"""Standalone, local disposable-only exact 732/822-day *single-leg* worker measurements.

Not regular CI, no production access or admission. Requires the original fresh
loopback PG18 guard, exact local data directory/system ID, explicit fixture COPY,
and an additional opt-in marker. A real completed synthetic profile is usable
only for this exact measured row/series/strategy artifact envelope after
independent review. No production profile is approved or installed here.
"""
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, timedelta
from hashlib import sha256
from multiprocessing.reduction import DupFd
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
import gc
import json
import math
import multiprocessing
import os
import resource
import time

import pg_long_backtest_benchmark as benchmark

def window_fixture(mode):
    if mode=="bounded-732d-single":
        return dict(scope={"instrument":"N50","first":"2024-10-01","last":"2026-10-02"},
                    length=732, closed_dates=(date(2026,10,2),), rows=392250,
                    series=210, max_series_rows=1875, opens=523, spot=196125)
    if mode=="bounded-822d-single":
        # Match exact requested endpoints and observed open/closed *counts*,
        # not actual exchange evidence. 30 deterministic synthetic weekday
        # closures plus weekends; individually reviewed as synthetic by seed.
        # The real special-session geometry still requires separate support.
        start=date(2024,10,1)
        weekdays=[start+timedelta(days=i) for i in range(822)
                  if (start+timedelta(days=i)).weekday()<5]
        closed=tuple(weekdays[10+19*i] for i in range(30))
        return dict(scope={"instrument":"N50","first":"2024-10-01","last":"2026-12-31"},
                    length=822,closed_dates=closed,rows=418500,series=236,
                    max_series_rows=1875,opens=558,spot=209250)
    raise ValueError("Unknown bounded measurement fixture")


MODE=os.getenv("GB_LONG_WORKER_CAPACITY_BENCHMARK","bounded-732d-single")
# The wide fixture imports shared helpers; it retains the original constants.
if MODE=="wide-732d-four-leg":MODE="bounded-732d-single"
WINDOW=window_fixture(MODE)
SCOPE, LENGTH, CLOSED_DATES = WINDOW["scope"], WINDOW["length"], WINDOW["closed_dates"]
CLOSED=CLOSED_DATES[0]  # original 732 closed-edge compatibility
ROWS,SERIES,SERIES_ROWS,OPENS,SPOT=(WINDOW[k] for k in ("rows","series","max_series_rows","opens","spot"))
SAVED_NAME=f"Disposable bounded {LENGTH}-day single-leg worker"
MB=1024*1024
# Separate absolute test safety fences. These are NOT actual measurements.
TEST_WALL_SECONDS=420
TEST_RSS_BYTES=2*1024*MB
TEST_FREE_BYTES=2*1024*MB


def guard():
    exact=benchmark.guard()
    if (exact is None or benchmark.seed_mode()!="fixture-copy"
            or os.getenv("GB_LONG_WORKER_CAPACITY_BENCHMARK")!=MODE):
        raise SystemExit("Exact fresh local disposable bounded worker measurement required")
    return exact


def fixture_factory(compressed,length,budget):
    from test_backtest_model_archive import model_fixture
    if (compressed,length)!=(True,LENGTH):
        raise ValueError("exact bounded synthetic fixture required")
    return model_fixture(compressed,length,budget,expiry_offsets=(0,),
                         strike_values=(24000,),closed_dates=CLOSED_DATES)


def single_settings(scope):
    day_settings={"from":scope["first"],"to":scope["last"],"tf":1,"win_from":"09:15","win_to":"09:20","sqoff":"09:25",
        "capital":200000,"lots":1,"max_trades":1,"slip":0,"brokerage":0,"charges_pct":0}
    return {"general":day_settings,"ind":{},"cases":[{"trigger":"time","entry_time":"09:16",
        "action":"BUY","opt":"CE","entry":[],"exit":[],"strike":{"mode":"offset","off":0},
        "sl":{"mode":"none"},"tp":{"mode":"none"},"time_stop":1}]}


def _directory_bytes(path):
    # Only inside our dedicated guard-verified fresh cluster or fixture
    # scratch; capture physically allocated blocks rather than logical sizes.
    total=0
    for root,dirs,files in os.walk(path,followlinks=False):
        if any((Path(root)/d).is_symlink() for d in dirs):
            raise ValueError("unexpected disposable directory symlink")
        for name in files:
            entry=Path(root)/name
            try:st=entry.lstat()
            except FileNotFoundError:
                # PG can recycle WAL during a sample; cumulative WAL and
                # free-space growth are separately retained as conservative proof.
                continue
            if entry.is_symlink():raise ValueError("unexpected disposable file symlink")
            total+=st.st_blocks*512
    return total


def _free(path):
    st=os.statvfs(path)
    return st.f_bavail*st.f_frsize


def _readable_guard_child(bootstrap,exact,ci_local):
    # Only the actual local guard-made fixture parent calls this test-only
    # child. No production worker may import it as a runtime factory.
    data=Path(exact[0])
    parent=Path(bootstrap.directory).parent
    genuine_ci=os.getenv("GITHUB_ACTIONS")=="true"
    if (type(ci_local) is not bool or genuine_ci!=ci_local or os.getenv("GB_PG_DISPOSABLE")!="yes"
            or bootstrap.port!=5433 or not parent.name.startswith("gb-worker-capacity-")
            or data.name!="data" or data!=data.resolve(strict=True) or parent.parent!=data.parent
            or not (data/"global"/"pg_control").is_file() or (data/"PG_VERSION").read_text().strip()!="18"
            or type(exact[1]) is not str or not exact[1].isascii() or not exact[1].isdecimal()):
        raise ValueError("disposable measurement child required")


def _measure_child(handle,parent,lease,bootstrap,exact,ci_local,fixture_mode,out):
    # Test-only measurement prior to resource admission. The real evaluator,
    # source, manifest and paged store are called without changing behavior.
    from gb_backend.strategy import long_backtest_worker as worker
    from gb_backend.strategy import long_backtest_worker_runtime as runtime
    from gb_backend.strategy.backtest_canonical_fragments import CanonicalOptionFragments
    from gb_backend.strategy.backtest_typed_series import TypedOptionSeriesSink
    _readable_guard_child(bootstrap,exact,ci_local)
    spec=window_fixture(fixture_mode)
    SCOPE,LENGTH=spec["scope"],spec["length"]
    CLOSED=spec["closed_dates"][0]
    ROWS,SERIES,SERIES_ROWS,OPENS,SPOT=(spec[k] for k in ("rows","series","max_series_rows","opens","spot"))
    SAVED_NAME=f"Disposable bounded {LENGTH}-day single-leg worker"
    fd=handle.detach()
    deps=None
    evidence={}
    try:
        ctx=worker.WorkerContext(os.getpid(),parent,fd)
        ctx.verify_isolated()
        try:
            child_sample=worker.capacity.probe_linux(Path(bootstrap.directory).parent,Path(exact[0]))
        except ValueError:
            evidence["child_cgroup_capacity_available"]=False
        else:
            evidence.update(child_cgroup_capacity_available=True,
                            child_cgroup_capacity_sample=asdict(child_sample))
        deps=runtime.make_historical_dependencies(bootstrap)
        job,saved=worker._saved(deps.workspace,lease)
        policy=worker._policy(job)
        assert job["scope"]==SCOPE and saved["name"]==SAVED_NAME
        assert policy.input.calendar_days==LENGTH and policy.input.max_raw_option_rows==ROWS
        assert policy.input.max_series==SERIES and policy.input.max_series_rows==SERIES_ROWS
        assert policy.max_legs_per_trade==1 and job["source"] is None
        engine=deps.engine
        source_seal=CanonicalOptionFragments.seal
        typed_seal=TypedOptionSeriesSink.seal
        read_source=worker.source_pipeline.read_central_source
        stage_model=worker.codec.stage_model_snapshot
        stage_trade=worker.paged.trades.stage_trade_result
        stage_chart=worker.paged.charts.stage_chart_pages
        def capture_source(self,*a,**k):
            result=source_seal(self,*a,**k)
            assert "source_payload_bytes" not in evidence
            info=self.info()
            evidence.update(source_payload_bytes=info["compressed_payload_bytes"],
                            option_rows=info["raw_option_rows"],series=len(info["retained_series"]))
            return result
        def capture_typed(self,*a,**k):
            result=typed_seal(self,*a,**k)
            assert "typed_payload_bytes" not in evidence
            evidence.update(typed_payload_bytes=self.storage_info()["typed_payload_bytes"],
                            max_series_rows=max(v.rows for v in self.descriptors()))
            return result
        def capture_receipt(*a,**k):
            data,receipt=read_source(*a,**k)
            assert "dataset_sha256" not in evidence
            assert receipt["scope"]["first"]==SCOPE["first"] and receipt["scope"]["last"]==SCOPE["last"]
            assert len(receipt["reviewed_open_dates"])==OPENS and CLOSED.isoformat() not in receipt["reviewed_open_dates"]
            assert (SCOPE["last"] in receipt["reviewed_open_dates"]) == (LENGTH==822)
            assert SCOPE["last"] in receipt["calendar_evidence"] and receipt["gaps"]==[]
            evidence.update(dataset_sha256=receipt["dataset_sha256"],spot_rows=receipt["spot_rows"])
            return data,receipt
        def capture_model(*a,**k):
            manifest=stage_model(*a,**k)
            assert "model_frames" not in evidence
            evidence.update(model_frames=len(manifest.spot_frames)+sum(len(v.frames) for v in manifest.series),
                            model_payload_bytes=manifest.payload_bytes,model_sha256=manifest.model_sha256)
            return manifest
        def capture_trade(*a,**k):
            staged=stage_trade(*a,**k)
            assert "trade_pages" not in evidence
            evidence.update(trade_pages=len(staged.manifest.pages),trade_count=staged.manifest.trade_count,
                            trade_payload_bytes=sum(v.compressed_bytes for v in staged.manifest.pages),
                            summary_bytes=staged.manifest.summary_bytes,report_bytes=staged.manifest.report_bytes,
                            report_sha256=staged.manifest.report_sha256)
            return staged
        def capture_chart(*a,**k):
            manifest=stage_chart(*a,**k)
            assert "chart_pages" not in evidence
            evidence.update(chart_pages=len(manifest.pages),chart_count=manifest.chart_count,
                            report_archive_bytes=manifest.chart_map_bytes,
                            chart_payload_bytes=sum(v.compressed_bytes for v in manifest.pages),
                            chart_map_sha256=manifest.chart_map_sha256)
            return manifest
        with patch.object(CanonicalOptionFragments,"seal",capture_source), \
             patch.object(TypedOptionSeriesSink,"seal",capture_typed), \
             patch.object(worker.source_pipeline,"read_central_source",capture_receipt), \
             patch.object(worker.codec,"stage_model_snapshot",capture_model), \
             patch.object(worker.paged.trades,"stage_trade_result",capture_trade), \
             patch.object(worker.paged.charts,"stage_chart_pages",capture_chart), \
             patch.object(engine,"backtest",wraps=engine.backtest) as evaluate:
            assert worker._execute_admitted_job(deps,ctx,lease,job,saved,policy)=="succeeded"
            assert evaluate.call_count==1
            evidence["single_engine_evaluation"]=True
        assert (evidence["option_rows"],evidence["series"],evidence["max_series_rows"])==(ROWS,SERIES,SERIES_ROWS)
        assert evidence["spot_rows"]==SPOT and evidence["trade_count"]==OPENS and evidence["chart_count"]==OPENS
        with deps.workspace.workspace(lease.owner) as c:
            result=worker.jobs.inspect(c,lease.owner,lease.run_id)
            assert result["state"]=="succeeded" and result["source"]["dataset_sha256"]==evidence["dataset_sha256"]
            assert result["source"]["snapshot"]["model_sha256"]==evidence["model_sha256"]
        evidence["source_hash"]=result["source_hash"]
        deps.close()
        deps=None
        # Capture absolute spawned-process high-water including bootstrap and
        # whole report/chart publication, not just the engine call.
        usage=resource.getrusage(resource.RUSAGE_SELF)
        evidence.update(peak_rss_bytes=usage.ru_maxrss*1024,
                        cpu_millis=math.ceil((usage.ru_utime+usage.ru_stime)*1000),
                        report_packed_bytes=evidence["trade_payload_bytes"]+
                           evidence["chart_payload_bytes"]+evidence["summary_bytes"])
        out.send(("completed",evidence))
    except BaseException as exc:
        out.send(("failed",{"type":type(exc).__name__,"code":getattr(exc,"code",None)}))
        raise SystemExit(1) from None
    finally:
        if deps is not None:deps.close()
        out.close()
        os.close(fd)


def _verify_guarded_target(admin,core_dir):
    exact=guard()
    path=admin.execute("SHOW data_directory").fetchone()[0]
    sid=admin.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()[0]
    host,port,user,db=admin.execute("SELECT host(inet_server_addr()),inet_server_port(),current_user,current_database()").fetchone()
    if (str(core_dir)!=exact[0] or (path,str(sid))!=exact or (host,port,user,db)!=("127.0.0.1",5433,"gb_admin","gb_market")):
        raise ValueError("disposable measurement target changed")
    return exact


def _measure_job(workspace,owner,run_id,bootstrap,local_dir,core_dir,admin):
    from gb_backend.strategy import long_backtest_worker as worker
    from gb_backend.strategy import pg_backtest_long_jobs as jobs
    exact=_verify_guarded_target(admin,core_dir)
    with workspace.workspace(owner) as c:
        claim=jobs.claim_next(c,owner,300)
        assert claim["job"]["run_id"]==str(run_id)
    lease=worker.Lease(owner,run_id,claim["lease_epoch"],claim["lease_id"],300)
    local0=_directory_bytes(local_dir);core0=_directory_bytes(core_dir)
    local_peak,core_peak=local0,core0
    local_free0,core_free0=_free(local_dir),_free(core_dir)
    local_free_min,core_free_min=local_free0,core_free0
    core_db0=admin.execute("SELECT pg_database_size('gb_core')").fetchone()[0]
    wal0=admin.execute("SELECT pg_current_wal_lsn()").fetchone()[0]
    ctx=multiprocessing.get_context("spawn")
    # Only nonsecret config/fixture marker and explicitly single-threaded
    # numerical libraries; no admin/identity/broker/provider env or args.
    from gb_backend.strategy import long_backtest_worker_runtime as runtime
    ci_local=os.getenv("GB_LONG_BACKTEST_BENCHMARK")=="ci-local-disposable"
    env={runtime.ENABLED:"1",runtime.DIRECTORY:bootstrap.directory,runtime.PORT:"5433",
         "GB_PG_DISPOSABLE":os.environ["GB_PG_DISPOSABLE"],
         "OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1","MKL_NUM_THREADS":"1",
         "NUMEXPR_NUM_THREADS":"1","PYTHONDONTWRITEBYTECODE":"1"}
    if ci_local:
        env["GITHUB_ACTIONS"]=os.environ["GITHUB_ACTIONS"]  # real marker, never synthesized
    with worker.exclusive_slot(local_dir,Path(local_dir)/"long_backtest.slot") as fd:
        assert fd is not None
        receive,send=ctx.Pipe(duplex=False)
        proc=ctx.Process(target=_measure_child,args=(DupFd(fd),os.getpid(),lease,bootstrap,exact,ci_local,MODE,send))
        start=time.monotonic()
        next_renew=start+60
        try:
            with patch.dict(os.environ,env,clear=True):proc.start()
            send.close()
            sampled_rss=0
            outcome=None
            while proc.is_alive():
                if outcome is None and receive.poll(0.5):outcome=receive.recv()
                elif outcome is not None:proc.join(0.5)
                now=time.monotonic()
                try:rss,_=worker._process_resource(proc.pid)
                except ValueError:
                    if not proc.is_alive():break
                    raise
                sampled_rss=max(sampled_rss,rss)
                local_peak=max(local_peak,_directory_bytes(local_dir))
                core_peak=max(core_peak,_directory_bytes(core_dir))
                local_free_min=min(local_free_min,_free(local_dir))
                core_free_min=min(core_free_min,_free(core_dir))
                if (now-start>TEST_WALL_SECONDS or sampled_rss>TEST_RSS_BYTES
                        or min(local_free_min,core_free_min)<TEST_FREE_BYTES):
                    raise RuntimeError("disposable worker resource safety fence reached")
                if now>=next_renew:
                    with workspace.workspace(owner) as c:
                        state=jobs.inspect(c,owner,run_id)
                        if state["state"]=="running":
                            jobs.renew(c,owner,run_id,lease.epoch,lease.token,300)
                    next_renew=now+60
                if outcome is not None:proc.join(0.5)
            proc.join(5)
            if outcome is None and receive.poll(2):outcome=receive.recv()
            if proc.is_alive() or proc.exitcode!=0 or outcome is None or outcome[0]!="completed":
                raise RuntimeError("disposable historical measurement failed",outcome)
            evidence=outcome[1]
            evidence["peak_rss_bytes"]=max(evidence["peak_rss_bytes"],sampled_rss)
            evidence["wall_millis"]=math.ceil((time.monotonic()-start)*1000)
        finally:
            if proc.pid is not None:
                worker._stop(proc)
                proc.close()
            send.close()
            receive.close()
    local_peak=max(local_peak,_directory_bytes(local_dir))
    core_peak=max(core_peak,_directory_bytes(core_dir))
    local_free_min=min(local_free_min,_free(local_dir))
    core_free_min=min(core_free_min,_free(core_dir))
    db_growth=max(0,admin.execute("SELECT pg_database_size('gb_core')").fetchone()[0]-core_db0)
    wal_bytes=int(admin.execute("SELECT pg_wal_lsn_diff(pg_current_wal_lsn(),%s::pg_lsn)",(wal0,)).fetchone()[0])
    # Keep literal observed physical/free-space/WAL counters. Conservative
    # capacity charge includes generated WAL even if recycled during samples.
    evidence.update(local_physical_peak_growth=max(0,local_peak-local0),
                    core_physical_peak_growth=max(0,core_peak-core0),
                    local_free_peak_growth=max(0,local_free0-local_free_min),
                    core_free_peak_growth=max(0,core_free0-core_free_min),
                    core_database_growth_bytes=db_growth,wal_generated_bytes=wal_bytes)
    evidence["local_disk_growth_bytes"]=max(evidence["local_physical_peak_growth"],evidence["local_free_peak_growth"])
    evidence["core_disk_growth_bytes"]=max(evidence["core_physical_peak_growth"],
        evidence["core_free_peak_growth"],db_growth+wal_bytes)
    return evidence

def _actual_counts(reader):
    from sqlalchemy import text
    with reader.transaction() as c:
        rows,series,maximum=c.execute(text("""SELECT sum(n),count(*),max(n)
            FROM (SELECT series_id,count(*) n FROM gb_market.derivative_observations
                  GROUP BY series_id) q""")).one()
        if tuple(map(int,(rows,series,maximum)))!=(ROWS,SERIES,SERIES_ROWS):
            raise ValueError("independent actual source count mismatch")
        spot=c.execute(text("SELECT count(*) FROM gb_market.index_minute_bars")).scalar_one()
        assert spot==SPOT
        for seg in ("NSE_EQ","NSE_FNO"):
            statuses=dict(c.execute(text("""SELECT status,count(*) FROM gb_market.reviewed_session_days
                WHERE segment=:s GROUP BY status"""),{"s":seg}).all())
            assert statuses=={"open":OPENS,"closed":LENGTH-OPENS}
            assert c.execute(text("""SELECT status FROM gb_market.reviewed_session_days
                WHERE segment=:s AND trade_day=:d"""),{"s":seg,"d":CLOSED}).scalar_one()=="closed"
    return int(rows),int(series),int(maximum)


def _sql_verify(reader,policy,evidence,expected_value_hash,content):
    # Independent post-measurement verification, not part of timed worker
    # and never mislabeled as avoiding all oracle/archive reads.
    from sqlalchemy import text
    from gb_backend.strategy.backtest_source_snapshot import read_central_source
    from gb_backend.database import builder_history as history
    from gb_backend.database.reference_plans import canonical
    data,receipt=read_central_source(reader,SCOPE,long_policy=policy.input)
    assert receipt["dataset_sha256"]==evidence["dataset_sha256"]
    coverage=dict(calendar_verified=receipt["calendar_verified"],source_policy=receipt["source_policy"],
        reviewed_open_dates=receipt["reviewed_open_dates"],calendar_evidence=receipt["calendar_evidence"],
        reviewed_spot_minutes=receipt["reviewed_spot_minutes"],
        excluded_outside_reviewed_session=receipt["excluded_outside_reviewed_session"],gaps=receipt["gaps"])
    metadata=dict(scope=data["scope"],spot=data["spot"],contracts=data["contracts"],coverage=coverage)
    del data
    observed=sha256();raw_hash=sha256();raw_hash.update(b"{");n=0
    with reader.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        for i,key in enumerate(sorted((*metadata,"options"))):
            if i:raw_hash.update(b",")
            raw_hash.update((canonical(key)+":").encode())
            if key!="options":
                raw_hash.update(canonical(metadata[key]).encode());continue
            raw_hash.update(b"[")
            result=c.execution_options(stream_results=True,max_row_buffer=2048).execute(text("""SELECT
                series_id,ts,trade_day,open,high,low,close,volume,oi,volume_zero_ambiguous,
                oi_zero_ambiguous,revision_epoch,batch_digest FROM gb_market.derivative_observations
                ORDER BY series_id,ts,revision_epoch"""))
            try:
                for r in result.mappings().yield_per(2048):
                    if n:raw_hash.update(b",")
                    raw_hash.update(canonical(history._canonical_row(dict(r))).encode())
                    observed.update(content(r["series_id"],r,r["batch_digest"]));n+=1
            finally:result.close()
            raw_hash.update(b"]")
    raw_hash.update(b"}")
    assert n==ROWS and observed.hexdigest()==expected_value_hash and raw_hash.hexdigest()==evidence["dataset_sha256"]
    return raw_hash.hexdigest()


def _oracle(model,saved,gb):
    from gb_backend.database.reference_plans import canonical
    settings=saved["settings"]
    result=gb.clean(gb.backtest(model,settings))
    assert len(result["trades"])==OPENS and not any(result["meta"]["skipped"].values())
    trades=[sha256(canonical(t).encode()).hexdigest() for t in result["trades"]]
    charts=[]
    for t in result["trades"]:
        actual=gb.completed_backtest_charts(model,settings,{"trades":[t]})
        assert set(actual)=={"0:0"} and actual["0:0"]["spot"] and actual["0:0"]["prem"]
        charts.append(sha256(canonical(actual["0:0"]).encode()).hexdigest())
    summary=sha256(canonical({k:v for k,v in result.items() if k!="trades"}).encode()).hexdigest()
    return dict(model_sha256=gb.replay_dataset_digest(model),summary=summary,trades=trades,charts=charts)


def _all_stored(workspace,owner,rid,oracle,evidence):
    from gb_backend.strategy import pg_backtest_result_views as views
    from gb_backend.strategy import pg_backtest_paged as paged
    from gb_backend.database.reference_plans import canonical
    with workspace.workspace(owner) as c:
        summary=views.read_result_summary(c,owner,str(rid))
        assert summary["report_sha256"]==evidence["report_sha256"]
        assert summary["trade_count"]==OPENS and summary["chart_count"]==OPENS
        engine_summary={k:v for k,v in summary["summary"]["result"].items() if k!="report"}
        assert sha256(canonical(engine_summary).encode()).hexdigest()==oracle["summary"]
    index=0
    for page in range(summary["trade_page_count"]):
        with workspace.workspace(owner) as c:
            item=views.read_result_trade_page(c,owner,str(rid),page)
        for trade in item["trades"]:
            assert sha256(canonical(trade).encode()).hexdigest()==oracle["trades"][index]
            index+=1
    assert index==OPENS
    # Every individual stored chart via public-equivalent bounded reader;
    # not merely first/last, no missing chart deletion or truncation.
    for ordinal,expected in enumerate(oracle["charts"]):
        with workspace.workspace(owner) as c:
            chart=paged.read_paged_chart(c,owner,str(rid),ordinal,0)
        assert sha256(canonical(chart).encode()).hexdigest()==expected
    return dict(trades_verified=index,charts_verified=len(oracle["charts"]))


def _exercise(pools,market,core,cluster,pw,temp,core_dir):
    _verify_guarded_target(market,core_dir)
    from sqlalchemy import text
    from gb_backend.strategy import long_backtest_worker_capacity as cap
    from gb_backend.strategy import long_backtest_worker_runtime as runtime
    from gb_backend.strategy import long_backtest_worker as worker
    from gb_backend.strategy import pg_strategy_library as library
    from gb_backend.strategy import pg_backtest_long_jobs as jobs
    from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
    from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
    from test_backtest_model_archive import gb
    sample=dict(name=MODE,days=LENGTH,open_days=OPENS,spot_rows=SPOT,
                option_rows=ROWS,contracts=SERIES)
    D,days,scope,expected_value,rows,batches,content,_=benchmark.seed_fixture(
        pools,market,sample,"fixture-copy",cluster,fixture_factory=fixture_factory)
    assert scope==SCOPE and len(days)==OPENS and not set(CLOSED_DATES).intersection(days)
    observed_rows,observed_series,observed_max=_actual_counts(pools["reader"])
    # Exact independently measured row/series ceilings, not the broad
    # 6-million/1600 benchmark policy. Other limits are separate bounded safety
    # ceilings; completed observed bytes and timings are recorded afterward.
    policy=LongSavedBacktestPolicy(LongInputPolicy(LENGTH,7,observed_rows,observed_series,64*MB,32*MB,observed_max),
        16*MB,4_000_000,OPENS,128*MB,OPENS,1,32*MB,2048)
    owner=uuid4()
    run=uuid4()
    with core.begin() as c:
        c.execute(text("""INSERT INTO gb_identity.users(uid,username,password_hash,password_salt,password_iterations,role)
            VALUES(:u,'workerfixture732',:h,:s,600000,'trader')"""),
            {"u":owner,"h":bytes(32),"s":bytes(32)})
        model_reservation=policy.max_model_payload_bytes+8*MB+policy.max_model_frames*512
        c.execute(text("""UPDATE gb_private.model_snapshot_quota SET global_bytes=:n,owner_bytes=:n,
            global_attempts=1,owner_attempts=1 WHERE singleton"""),{"n":model_reservation})
        c.execute(text("""UPDATE gb_private.backtest_paged_quota SET global_bytes=134217728,
            owner_bytes=134217728,attempt_bytes=134217728,attempt_pages=2048,
            global_pending=1,owner_pending=1 WHERE singleton"""))
        c.execute(text("""UPDATE gb_private.long_backtest_job_policy SET enabled=true,
            global_bytes=2097152,owner_bytes=2097152,global_jobs=1,owner_jobs=1,
            global_pending=1,owner_pending=1,max_attempts=1,max_lease_seconds=300 WHERE singleton"""))
    workspace=pools["workspace"]
    with workspace.workspace(owner) as c:
        row=library.save(c,owner,SAVED_NAME,"N50",single_settings(SCOPE))
        saved=library.export_owned(c,owner,row["strategy_id"])
        jobs.submit(c,owner,run,saved,dict(strategy_id=saved["strategy_id"],
            snapshot_hash=saved["snapshot_hash"],**SCOPE,source="existing_archive"),SCOPE,policy.receipt())
    gb.BASE_TF=1
    oracle_start=time.monotonic()
    oracle=_oracle(D,saved,gb)
    del D
    gc.collect()
    benchmark.marker("pre_measurement_oracle",seconds=time.monotonic()-oracle_start,
                     options=rows,series=observed_series,max_series_rows=observed_max,charts=len(oracle["charts"]))
    vault=Path(temp)/"historical"
    runtime.provision_envelope(vault,5433,pw["workspace"],pw["reader"])
    env={runtime.ENABLED:"1",runtime.DIRECTORY:str(vault),runtime.PORT:"5433",
         "GB_PG_DISPOSABLE":os.environ["GB_PG_DISPOSABLE"],"PYTHONDONTWRITEBYTECODE":"1"}
    if os.getenv("GB_LONG_BACKTEST_BENCHMARK")=="ci-local-disposable":
        env["GITHUB_ACTIONS"]=os.environ["GITHUB_ACTIONS"]
    with patch.dict(os.environ,env,clear=True):
        bootstrap=runtime.preflight(worker.source_pipeline._engine_sha(gb))
        runtime.verify_supervisor_pool(workspace,bootstrap,"workspace")
    # Verify genuine AF_UNIX capability used by the spawned lock handle and
    # report real cgroup headroom if visible; neither is a capacity approval.
    import socket
    socket_path=Path(temp)/"worker-probe.sock"
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as probe:
        probe.bind(str(socket_path))
        assert socket_path.is_socket()
    socket_path.unlink()
    try:
        sample=cap.probe_linux(Path(temp),Path(core_dir))
    except ValueError:
        benchmark.marker("worker_host_probe",unix_socket=True,cgroup_capacity_available=False)
    else:
        benchmark.marker("worker_host_probe",unix_socket=True,cgroup_capacity_available=True,
                         sample=asdict(sample))
    evidence=_measure_job(workspace,owner,run,bootstrap,Path(temp),Path(core_dir),market)
    assert evidence["model_sha256"]==oracle["model_sha256"]
    verify_start=time.monotonic()
    assert _sql_verify(pools["reader"],policy,evidence,expected_value,content)==evidence["dataset_sha256"]
    verified=_all_stored(workspace,owner,run,oracle,evidence)
    # Completed profile only AFTER actual worker success, complete independent
    # SQL receipt/model and every retained chart/trade have been verified.
    profile=cap.ColdProfile(engine_sha256=bootstrap.engine_sha256,
        policy_sha256=sha256(cap._canonical(policy.receipt())).hexdigest(),
        profile_version=1,actual_disposable_pg=True,completed=True,
        single_engine_evaluation=evidence["single_engine_evaluation"],fixture_kind="synthetic",
        calendar_days=LENGTH,option_rows=observed_rows,series=observed_series,max_series_rows=observed_max,
        **{k:evidence[k] for k in ("source_payload_bytes","typed_payload_bytes","model_frames","model_payload_bytes",
          "report_archive_bytes","report_packed_bytes","peak_rss_bytes","local_disk_growth_bytes",
          "core_disk_growth_bytes","wall_millis","cpu_millis")})
    benchmark.marker(f"full_{LENGTH}d_worker_measurement",profile=asdict(profile),profile_sha256=profile.digest(),
        policy=policy.receipt(),evidence=evidence,verified=verified,
        independent_verification_seconds=time.monotonic()-verify_start,
        production_capacity_approved=False,fixture_synthetic=True)
    # Explicit dedicated standard-hosted positive fixture only. The approval
    # is this same-run, completed and independently checked synthetic digest;
    # never an installed production profile or bypassed resource guard.
    if os.getenv("GB_LONG_WORKER_POSITIVE_FIXTURE")==f"approved-bounded-{LENGTH}d-single":
        if evidence.get("child_cgroup_capacity_available") is not True:
            raise ValueError("genuine measured child capacity unavailable")
        cap.probe_linux(Path(temp),Path(core_dir))
        from pg_long_positive_browser import exercise_positive_long_backtest
        exercise_positive_long_backtest(pools,market,core,pw,temp,core_dir,
            policy=policy,profile=profile,approved_profile_sha256=profile.digest(),
            scope=scope,settings=saved["settings"],measurement_owner=owner,
            measurement_run=run,measurement_evidence=evidence,oracle=oracle)
    # Default measurement path does not approve limits or run a dispatcher.


def main():
    exact=guard()
    # Guard verified before connecting or writing anything. Use only this
    # fresh explicitly authorized disposable local cluster.
    import psycopg
    from psycopg import sql
    from sqlalchemy import URL,create_engine
    from credential_vault import LocalVault
    from pg_migrate import migrate
    from pg_provision import provision,verify,credentials
    from pg_runtime import RuntimePool
    from pg_long_backtest_fixture_copy import fresh_fixture_cluster
    args=dict(host="127.0.0.1",port=5433,user="gb_admin",password="disposable-ci-fixture")
    created=[];pools={};core=None
    def engine(name):
        return create_engine(URL.create("postgresql+psycopg",username=args["user"],
            password=args["password"],host=args["host"],port=args["port"],database=name),hide_parameters=True)
    with psycopg.connect(dbname="postgres",autocommit=True,**args) as admin:
        benchmark.verify_local_cluster(admin,exact)
        cluster=fresh_fixture_cluster(admin)
        try:
            for target,name in (("core","gb_core"),("market","gb_market")):
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
                created.append(name)
                e=engine(name)
                try:
                    with e.begin() as c:migrate(c,target)
                finally:e.dispose()
            core=engine("gb_core")
            with TemporaryDirectory(prefix="gb-worker-capacity-",dir=Path(exact[0]).parent) as temp:
                directory=Path(temp)/"runtime"
                provision(directory,args["password"],args["port"])
                verify(directory,args["port"])
                pw=credentials(LocalVault(directory),args["port"])
                for role in ("reader","ingest","workspace","identity"):
                    pools[role]=RuntimePool(role,pw[role],port=args["port"],pool_size=1)
                with psycopg.connect(dbname="gb_market",autocommit=True,**args) as market:
                    _exercise(pools,market,core,cluster,pw,temp,exact[0])
        finally:
            for pool in pools.values():pool.dispose()
            if core is not None:core.dispose()
            for name in reversed(created):
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
            benchmark.marker("cleanup",created_databases_removed=created)


if __name__=="__main__":
    main()
