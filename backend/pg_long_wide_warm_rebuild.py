"""Review-only warm model measurement on the exact same disposable wide seal.

The baseline is the original verified rebuild from Main b2a147a9
(blob 1989e4468ecc3683e67f67602b17d1960c24142e), kept here only as an
explicit benchmark reference. No runtime factory, production admission,
new job, cache alias, source acquisition, or report publication.
"""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from multiprocessing.reduction import DupFd
from pathlib import Path
from unittest.mock import patch
import multiprocessing
import os
import resource
import time

from gb_backend.strategy.backtest_model_archive import CompressedOptionPrices
from gb_backend.strategy.backtest_model_snapshot import (
    ModelSnapshot, encode_model_snapshot, verify_model_snapshot,
    read_snapshot_spot, iter_snapshot_series,
)

def _baseline_rebuild(engine, manifest, fetch_frame, *, current_witness,
                           expected_model_sha256, max_rows, max_series,
                           max_payload_bytes):
    """Read verified immutable frames through a trusted current-witness callback.

    current_witness must return independently verified (receipt, binding),
    not values copied from the artifact. The exact witnesses are checked
    before frame reads and again after reconstruction. The caller still
    owns final admission/publication and any subsequent freshness check.
    Explicit budgets are limits for this internal reconstruction, not public
    historical admission changes or measured total process memory.
    """
    if (type(manifest) is not ModelSnapshot or not callable(fetch_frame) or
            not callable(current_witness) or
            any(type(n) is not int or n < 1 for n in (max_rows,max_series,max_payload_bytes)) or
            type(expected_model_sha256) is not str or len(expected_model_sha256) != 64 or
            any(ch not in "0123456789abcdef" for ch in expected_model_sha256)):
        raise ValueError("invalid verified model rebuild scope")

    def witness():
        value=current_witness()
        if type(value) is not tuple or len(value)!=2:
            raise ValueError("invalid authoritative current snapshot witness")
        receipt,binding=value
        if type(receipt) is not dict or type(binding) is not dict:
            raise ValueError("invalid authoritative current snapshot witness")
        # Same executable engine SHA used by the existing job-report receipt.
        try:
            actual_engine=sha256(Path(engine.__file__).read_bytes()).hexdigest()
        except (OSError,TypeError,AttributeError):
            raise ValueError("engine identity unavailable") from None
        if binding.get("engine_sha256")!=actual_engine:
            raise ValueError("snapshot engine identity changed")
        # Public codec validates exact canonical witness bytes, not Python's
        # looser numeric/dict equality. No frame allocation at this step.
        envelope=encode_model_snapshot(manifest,receipt,binding)
        return receipt,binding,envelope

    receipt,binding,envelope=witness()
    if (manifest.model_sha256!=expected_model_sha256 or
            receipt["option_rows"]>max_rows or receipt["option_contracts"]>max_series or
            manifest.payload_bytes>max_payload_bytes):
        raise ValueError("snapshot rebuild digest or budget mismatch")
    if verify_model_snapshot(manifest,receipt,binding,fetch_frame)!=expected_model_sha256:
        raise ValueError("snapshot model witness changed")
    model=engine.Data()
    model._bars,model._cache={},{}
    (model.t,model.o,model.h,model.l,model.c,model.v)=read_snapshot_spot(
        manifest,receipt,binding,fetch_frame)
    model.opt_liq,model.opt_contract_lot,model.strikes={},{},{}
    model.exp_lot,model.exp_range=dict(manifest.expiry_lots),dict(manifest.expiry_ranges)

    def prices():
        for series,parts in iter_snapshot_series(manifest,receipt,binding,fetch_frame):
            model.opt_liq[series.key]=(parts[5],parts[6],1)
            model.opt_contract_lot[series.key]=series.lot
            yield series.key,parts[:5]

    # Identical existing compressed price mapping and derived data setup.
    model.opt=CompressedOptionPrices(prices())
    engine._spot_finish(model,lambda *args:None,view=True)
    model.base=1
    engine._opt_finish(model,lambda *args:None)
    if engine.replay_dataset_digest(model)!=expected_model_sha256:
        raise ValueError("rebuilt engine model differs from verified snapshot")
    _,_,current=witness()
    if current!=envelope:
        raise ValueError("snapshot source or revision changed during rebuild")
    return model


def _warm_rebuild_evidence(deps,lease,variant,validate_lane,set_phase):
    """Actual same-seal verified rebuild; only disposable tests call this."""
    from gb_backend.strategy import long_backtest_worker as worker
    from gb_backend.strategy import backtest_model_rebuild as current
    from gb_backend.strategy import pg_strategy_library as library
    from gb_backend.strategy import pg_backtest_model_snapshots as model_store
    from gb_backend.strategy import pg_backtest_result_views as views
    from gb_backend.database.reference_plans import canonical
    if variant not in ("baseline","single-pass"):
        raise ValueError("invalid disposable warm variant")
    set_phase("completed-job-metadata")
    engine=deps.engine
    engine.BASE_TF=1
    # This is the real *completed* job's original identity, not a new
    # claim or a lease grant. The read-only reopen helper uses its owner.
    with deps.workspace.workspace(lease.owner) as c:
        job=worker.jobs.inspect(c,lease.owner,lease.run_id)
        saved=library.export_owned(c,lease.owner,job["strategy_id"])
        persisted=views.read_result_summary(c,lease.owner,str(lease.run_id))
    assert job["state"]=="succeeded"
    policy=worker._policy(job)
    validate_lane(job,policy,persisted)
    trade_count=persisted["trade_count"]
    assert persisted["report_sha256"] and trade_count>0
    canonical_hash=lambda value:sha256(canonical(value).encode()).hexdigest()
    report_hash=canonical_hash(persisted["summary"]["result"]["report"])
    set_phase("sealed-source-reopen")
    prepared=worker._reopen_prepared(deps.workspace,deps.reader,lease,job,engine)
    binding,receipt=prepared.binding,prepared.receipt
    assert receipt["dataset_sha256"]==job["source"]["dataset_sha256"]
    assert prepared.published.manifest.model_sha256==job["source"]["snapshot"]["model_sha256"]
    expected=prepared.published.manifest
    frame_count=len(expected.spot_frames)+sum(len(s.frames) for s in expected.series)
    calls=Counter()
    evidence=dict(fetch_bytes=0,pg_page_reads=0,pg_page_bytes=0,
                  authority_reads=0,raw_archive_scans=0)
    get_published=model_store.get_published
    def counted_get(*args,**kw):
        selected=get_published(*args,**kw)
        assert selected is not None and selected.attempt_id==prepared.published.attempt_id
        assert selected.manifest==expected
        reader=selected.fetch_frame
        assert type(reader) is model_store._PageReader
        def fetch(ordinal):
            before=reader.start
            payload=reader(ordinal)
            calls[ordinal]+=1
            evidence["fetch_bytes"]+=len(payload)
            # The real bounded page reader issues one owner-scoped SQL
            # query on each page change, including its first call.
            if reader.start!=before:
                evidence["pg_page_reads"]+=1
                evidence["pg_page_bytes"]+=sum(len(v) for v in reader.page.values())
            return payload
        return replace(selected,fetch_frame=fetch)
    rebuild=_baseline_rebuild if variant=="baseline" else current.rebuild_verified_model
    def measured_rebuild(*args,**kw):
        real_witness=kw["current_witness"]
        def witnessed():
            evidence["authority_reads"]+=1
            return real_witness()
        kw["current_witness"]=witnessed
        started=time.perf_counter()
        cpu=time.process_time()
        result=rebuild(*args,**kw)
        evidence.update(rebuild_seconds=time.perf_counter()-started,
                        rebuild_cpu_seconds=time.process_time()-cpu)
        return result
    def no_scan(*a,**k):
        evidence["raw_archive_scans"]+=1
        raise AssertionError("warm rebuild must not read the raw archive")
    set_phase("verified-rebuild")
    started=time.perf_counter()
    with patch.object(worker.source_pipeline,"read_central_source",no_scan), \
         patch.object(worker.source_pipeline.builder_history,"_automatic_history",no_scan), \
         patch.object(model_store,"get_published",counted_get), \
         patch.object(worker.source_pipeline,"rebuild_verified_model",measured_rebuild):
        model=worker.source_pipeline.load_current_source_snapshot(deps.reader,deps.workspace,
            lease.owner,receipt,binding,engine,max_rows=policy.input.max_raw_option_rows,
            max_series=policy.input.max_series,max_payload_bytes=policy.max_model_payload_bytes)
    evidence.update(load_seconds=time.perf_counter()-started,fetch_count=sum(calls.values()),
                    distinct_frames=len(calls),frame_count=frame_count,
                    rebuild_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024)
    assert evidence["authority_reads"]==2 and evidence["raw_archive_scans"]==0
    assert sorted(calls)==list(range(frame_count))
    spot={f.ordinal for f in expected.spot_frames}
    assert all(n==(1 if variant=="single-pass" else 2 if ordinal in spot else 3)
               for ordinal,n in calls.items())
    assert evidence["pg_page_reads"]>0 and evidence["pg_page_bytes"]>0
    assert engine.replay_dataset_digest(model)==expected.model_sha256
    # Recompute the normal chronological engine and its receipt, plus
    # selected actual charts. Cold full report/all-chart verification
    # independently verifies the other charts, without rendering twice.
    set_phase("engine-report-chart-parity")
    started=time.perf_counter()
    result=engine.clean(engine.backtest(model,saved["settings"]))
    assert len(result["trades"])==trade_count and not any(result["meta"]["skipped"].values())
    report=engine.backtest_job_report(model,saved["settings"],{"inst":"N50"},result)
    assert canonical_hash(report)==report_hash
    trade_hashes=[canonical_hash(t) for t in result["trades"]]
    chart_hashes=[]
    sample_ordinals=tuple(sorted({0,trade_count//2,trade_count-1}))
    for ordinal in sample_ordinals:
        t=result["trades"][ordinal]
        charts=engine.completed_backtest_charts(model,saved["settings"],{"trades":[t]})
        legs=len(t.get("legs",[])) if t.get("basket") else 1
        assert 1<=legs<=policy.max_legs_per_trade and set(charts)=={f"0:{i}" for i in range(legs)}
        chart_hashes.append(tuple(canonical_hash(charts[f"0:{i}"]) for i in range(legs)))
    set_phase("check-completed-job-immutable")
    with deps.workspace.workspace(lease.owner) as c:
        final=worker.jobs.inspect(c,lease.owner,lease.run_id)
    assert final==job
    usage=resource.getrusage(resource.RUSAGE_SELF)
    evidence.update(model_sha256=expected.model_sha256,source_hash=job["source_hash"],
                    engine_sha256=binding["engine_sha256"],persisted_report_sha256=persisted["report_sha256"],
                    engine_report_sha256=report_hash,summary_sha256=canonical_hash(
                        {k:v for k,v in result.items() if k!="trades"}),
                    trade_hashes_sha256=canonical_hash(trade_hashes),
                    sample_chart_hashes_sha256=canonical_hash(chart_hashes),
                    sample_ordinals=sample_ordinals,trade_count=trade_count,
                    parity_seconds=time.perf_counter()-started,
                    peak_rss_bytes=usage.ru_maxrss*1024,cpu_seconds=usage.ru_utime+usage.ru_stime)
    return evidence


def _warm_child(handle,parent,lease,bootstrap,exact,ci_local,warm_review,variant,out):
    from pg_long_wide_worker_measurement import _readable_guard_child,SCOPE,ROWS,SERIES,OPENS,CHARTS
    from gb_backend.strategy import long_backtest_worker as worker
    from gb_backend.strategy import long_backtest_worker_runtime as runtime
    _readable_guard_child(bootstrap,exact,ci_local)
    if (variant not in ("baseline","single-pass") or not ci_local
            or warm_review!="approved-wide-732d"):
        raise ValueError("exact wide warm reconstruction review required")
    fd=handle.detach()
    deps=None
    phase="isolated-bootstrap"
    def set_phase(value):
        nonlocal phase
        phase=value
    def validated(job,policy,persisted):
        assert job["scope"]==SCOPE
        assert policy.input.calendar_days==732 and policy.input.max_raw_option_rows==ROWS
        assert policy.input.max_series==SERIES and policy.max_charts==CHARTS
        assert persisted["trade_count"]==OPENS and persisted["chart_count"]==CHARTS
    try:
        worker.WorkerContext(os.getpid(),parent,fd).verify_isolated()
        deps=runtime.make_historical_dependencies(bootstrap)
        evidence=_warm_rebuild_evidence(deps,lease,variant,validated,set_phase)
        out.send(("completed",evidence))
    except BaseException as exc:
        out.send(("failed",{"phase":phase,"type":type(exc).__name__,"code":getattr(exc,"code",None)}))
        raise SystemExit(1) from None
    finally:
        if deps is not None:deps.close()
        out.close()
        os.close(fd)


def _warm_child_environment(runtime,bootstrap):
    """No test-only authorization token is added to the runtime environment."""
    return {runtime.ENABLED:"1",runtime.DIRECTORY:bootstrap.directory,runtime.PORT:"5433",
         "GB_PG_DISPOSABLE":os.environ["GB_PG_DISPOSABLE"],
         "GITHUB_ACTIONS":os.environ["GITHUB_ACTIONS"],
         "OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1","MKL_NUM_THREADS":"1",
         "NUMEXPR_NUM_THREADS":"1","PYTHONDONTWRITEBYTECODE":"1"}


def measure_warm_pair(workspace,lease,bootstrap,local_dir,core_dir,admin,oracle,cold):
    from pg_long_wide_worker_measurement import (_verify_guarded_target,_free,TEST_WALL_SECONDS,
        TEST_RSS_BYTES,TEST_FREE_BYTES,OPENS)
    from gb_backend.strategy import long_backtest_worker as worker
    from gb_backend.strategy import long_backtest_worker_runtime as runtime
    from gb_backend.database.reference_plans import canonical
    import pg_long_backtest_benchmark as benchmark
    exact=_verify_guarded_target(admin,core_dir)
    warm_review=os.getenv("GB_LONG_WORKER_WARM_REBUILD")
    if warm_review!="approved-wide-732d":
        raise ValueError("exact warm review marker required")
    ci_local=os.getenv("GB_LONG_BACKTEST_BENCHMARK")=="ci-local-disposable"
    assert ci_local
    ctx=multiprocessing.get_context("spawn")
    env=_warm_child_environment(runtime,bootstrap)
    measurements={}
    for variant in ("baseline","single-pass"):
        _verify_guarded_target(admin,core_dir)
        with worker.exclusive_slot(local_dir,Path(local_dir)/"long_backtest.slot") as fd:
            assert fd is not None
            receive,send=ctx.Pipe(duplex=False)
            proc=ctx.Process(target=_warm_child,args=(DupFd(fd),os.getpid(),lease,bootstrap,exact,ci_local,warm_review,variant,send))
            started=time.monotonic()
            try:
                with patch.dict(os.environ,env,clear=True):proc.start()
                send.close()
                sampled_rss=0
                outcome=None
                while proc.is_alive():
                    if outcome is None and receive.poll(0.5):outcome=receive.recv()
                    elif outcome is not None:proc.join(0.5)
                    try:rss,_=worker._process_resource(proc.pid)
                    except ValueError:
                        if not proc.is_alive():break
                        raise
                    sampled_rss=max(sampled_rss,rss)
                    if (time.monotonic()-started>TEST_WALL_SECONDS or sampled_rss>TEST_RSS_BYTES
                            or min(_free(local_dir),_free(core_dir))<TEST_FREE_BYTES):
                        raise RuntimeError("disposable warm resource safety fence reached")
                proc.join(5)
                if outcome is None and receive.poll(2):outcome=receive.recv()
                if proc.is_alive() or proc.exitcode!=0 or outcome is None or outcome[0]!="completed":
                    raise RuntimeError("disposable warm reconstruction failed",outcome)
                measured=outcome[1]
                measured["peak_rss_bytes"]=max(measured["peak_rss_bytes"],sampled_rss)
                measured["child_wall_seconds"]=time.monotonic()-started
                measurements[variant]=measured
            finally:
                if proc.pid is not None:
                    worker._stop(proc)
                    proc.close()
                send.close()
                receive.close()
    expected_trade=sha256(canonical(oracle["trades"]).encode()).hexdigest()
    expected_charts=sha256(canonical([oracle["charts"][i] for i in (0,OPENS//2,OPENS-1)]).encode()).hexdigest()
    for m in measurements.values():
        assert m["model_sha256"]==cold["model_sha256"]==oracle["model_sha256"]
        assert m["source_hash"]==cold["source_hash"]
        assert m["persisted_report_sha256"]==cold["report_sha256"]
        assert m["summary_sha256"]==oracle["summary"]
        assert m["trade_hashes_sha256"]==expected_trade
        assert m["sample_chart_hashes_sha256"]==expected_charts
    for key in ("model_sha256","engine_sha256","engine_report_sha256","source_hash",
                "trade_hashes_sha256","sample_chart_hashes_sha256","summary_sha256","frame_count"):
        assert measurements["baseline"][key]==measurements["single-pass"][key]
    before,after=measurements["baseline"],measurements["single-pass"]
    assert after["fetch_count"]==after["frame_count"]<before["fetch_count"]
    assert after["fetch_bytes"]==cold["model_payload_bytes"]<before["fetch_bytes"]
    assert after["pg_page_reads"]<before["pg_page_reads"]
    assert after["pg_page_bytes"]<before["pg_page_bytes"]
    benchmark.marker("full_wide_732d_warm_rebuild_measurement",baseline=before,single_pass=after,
        fixture_synthetic=True,same_immutable_seal=True,raw_archive_rescan=False,
        actual_disposable_pg=True,production_capacity_approved=False)
