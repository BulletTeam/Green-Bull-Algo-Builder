"""Explicit opt-in synthetic broad retained-source benchmark, fresh PG18 CI only.

Standalone command (existing fixture service, not regular 8-min CI):
  GITHUB_ACTIONS=true GB_PG_DISPOSABLE=yes GB_LONG_BACKTEST_BENCHMARK=disposable \\
  GB_PG_FIXTURE_PASSWORD=disposable-ci-fixture GB_PG_PORT=5433 \\
  python backend/pg_long_backtest_benchmark.py

The PostgreSQL18 service must be newly started for this run, at loopback:5433
with the exact fixture role/password and no gb_core or gb_market databases.
Local isolated cloud runner: use GB_LONG_BACKTEST_BENCHMARK=local-disposable
(without GITHUB_ACTIONS=true), same fixture flags and fixed loopback port,
GB_PG_LOCAL_DATA_DIR=/tmp/gb-long-pg-<unique>/data or dedicated workspace path,
GB_PG_LOCAL_SYSTEM_ID=<fresh pg_control system identifier>. No other databases,
non-built-in roles or client sessions may exist. The connected server must
match the local directory, PG18 and exact system identifier before any write.
No production host/profile, no broker or provider calls, no automatic trigger.
The dedicated public-repository standard GitHub-hosted review workflow uses
ci-local-disposable with actual GitHub runner/event/head markers, preserving
the same exact local cluster and COPY guard. No general CI mode bypass.
Optional GB_LONG_BACKTEST_BENCHMARK_PROFILE=bounded-35d exercises the same
actual source/receipt/model path across >31 days and >250,000 rows with a
smaller fixed synthetic archive. Default wide-731d is unchanged.
Optional GB_LONG_BACKTEST_SEED_MODE=fixture-copy requires an exact fresh
PG18 cluster and synthetic identities only. It never changes apply_plan or
production writers; full independent source/receipt/model/report parity remains.
The ordinary CI does not execute this workload. The cold source run alone is
minutes; allow enough time and memory/storage on the disposable runner.
"""
import os
import tempfile
import resource
import time
import json
from pathlib import Path
from datetime import date,timedelta
from decimal import Decimal
import hashlib

def guard():
    """Explicit mode selection, before importing or connecting to PostgreSQL."""
    mode=os.getenv("GB_LONG_BACKTEST_BENCHMARK")
    wide=os.getenv("GB_LONG_WORKER_CAPACITY_BENCHMARK")=="wide-732d-four-leg"
    extended=os.getenv("GB_LONG_WORKER_CAPACITY_BENCHMARK")=="bounded-822d-single"
    positive=os.getenv("GB_LONG_WORKER_POSITIVE_FIXTURE")
    if extended and (mode!="ci-local-disposable"
            or os.getenv("GB_LONG_BACKTEST_SEED_MODE")!="fixture-copy"
            or positive not in (None,"approved-bounded-822d-single")):
        raise SystemExit("Exact dedicated 822-day measurement fixture required")
    warm=os.getenv("GB_LONG_WORKER_WARM_REBUILD")
    if warm is not None and (warm!="approved-wide-732d" or not wide or mode!="ci-local-disposable"
            or os.getenv("GB_LONG_WORKER_POSITIVE_FIXTURE") is not None):
        raise SystemExit("Exact dedicated wide warm reconstruction fixture required")
    if wide and (mode!="ci-local-disposable"
            or os.getenv("GB_LONG_BACKTEST_SEED_MODE")!="fixture-copy"
            or os.getenv("GB_LONG_WORKER_POSITIVE_FIXTURE") is not None):
        raise SystemExit("Exact dedicated wide measurement fixture required")
    if os.getenv("GB_LONG_WORKER_POSITIVE_FIXTURE") is not None and mode!="ci-local-disposable":
        raise SystemExit("Exact dedicated positive review fixture required")
    if mode in ("local-disposable","ci-local-disposable"):
        ci_local=mode=="ci-local-disposable"
        positive=os.getenv("GB_LONG_WORKER_POSITIVE_FIXTURE")
        # Only the one explicitly reviewed positive synthetic fixture variant
        # may consume a same-run measurement. No broad CI/local admission.
        expected_review=("review/bounded-732-positive-browser-20270102",
                         "Disposable bounded 732 positive browser",
                         "bounded-732-positive-browser") if positive=="approved-bounded-732d-single" else (
                         "review/bounded-732-worker-capacity-20270102",
                         "Disposable bounded 732 worker measurement",
                         "bounded-732-worker")
        if wide:
            expected_review=("review/verified-model-wide-warm-20270102" if warm=="approved-wide-732d"
                             else "review/wide-732-worker-measurement-20270102",
                             "Disposable wide 732 four-leg worker measurement",
                             "wide-732-worker-measurement")
        if extended:
            expected_review=(("review/backtest-production-supervisor-integration-20270103",
                              "Disposable bounded 822 positive browser",
                              "bounded-822-positive-browser")
                             if positive=="approved-bounded-822d-single" else
                             ("review/bounded-822-worker-capacity-20270103",
                              "Disposable bounded 822 worker measurement",
                              "bounded-822-worker"))
        valid_positive=("approved-bounded-822d-single" if extended else "approved-bounded-732d-single")
        if positive is not None and (not ci_local or positive!=valid_positive):
            raise SystemExit("Exact dedicated positive review fixture required")
        if ci_local and (os.getenv("GITHUB_ACTIONS")!="true"
                or os.getenv("RUNNER_ENVIRONMENT")!="github-hosted"
                or os.getenv("RUNNER_OS")!="Linux"
                or os.getenv("GITHUB_REPOSITORY")!="BulletTeam/Green-Bull-Algo-Builder"
                or os.getenv("GITHUB_EVENT_NAME")!="pull_request"
                or (os.getenv("GITHUB_HEAD_REF"),os.getenv("GITHUB_WORKFLOW"),os.getenv("GITHUB_JOB"))!=expected_review):
            raise SystemExit("Exact dedicated GitHub-hosted review measurement required")
        if ((not ci_local and os.getenv("GITHUB_ACTIONS")=="true") or os.getenv("GB_PG_DISPOSABLE")!="yes"
                or os.getenv("GB_PG_FIXTURE_PASSWORD")!="disposable-ci-fixture"
                or os.getenv("GB_PG_PORT","5433")!="5433"
                or any(os.getenv(key) for key in ("PGHOSTADDR","PGSERVICE","PGSERVICEFILE","PGOPTIONS"))):
            raise SystemExit("Exact local disposable PG18 fixture required")
        raw=os.getenv("GB_PG_LOCAL_DATA_DIR","")
        sid=os.getenv("GB_PG_LOCAL_SYSTEM_ID","")
        path=Path(raw)
        try:
            # Named dedicated data directory, no symlink aliases, no arbitrary
            # server path. Also confirm local PG18 files exist before connecting.
            resolved=path.resolve(strict=True)
            workspace=Path("/workspace/scratch")
            tmp=Path("/tmp")
            under_allowed=(resolved.is_relative_to(workspace) or resolved.is_relative_to(tmp))
            if (not path.is_absolute() or path!=resolved or not under_allowed
                    or path.name!="data" or not (path.parent.name=="pg18-bench" or path.parent.name.startswith("gb-long-pg-"))
                    or (path/"PG_VERSION").read_text().strip()!="18"
                    or not (path/"global"/"pg_control").is_file()
                    or not sid.isascii() or not sid.isdecimal() or not 1<=int(sid)<2**64
                    or str(int(sid))!=sid):
                raise ValueError("local fixture identity")
        except (OSError,ValueError,RuntimeError):
            raise SystemExit("Exact dedicated local PG18 data directory and system identifier required")
        return str(path),sid
    if (os.getenv("GITHUB_ACTIONS")!="true" or os.getenv("GB_PG_DISPOSABLE")!="yes"
            or os.getenv("GB_LONG_BACKTEST_BENCHMARK")!="disposable"
            or os.getenv("GB_PG_FIXTURE_PASSWORD")!="disposable-ci-fixture"
            or os.getenv("GB_PG_PORT","5433")!="5433"):
        raise SystemExit("Exact fresh disposable PG18 CI service required")
    return None


def verify_local_cluster(admin,identity):
    """Require the connected server to be the exact fresh local cluster."""
    if identity is None:
        return
    data_dir,system_id=identity
    actual=admin.execute("SHOW data_directory").fetchone()[0]
    sid=admin.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()[0]
    host,port,user=admin.execute("SELECT host(inet_server_addr()),inet_server_port(),current_user").fetchone()
    databases={r[0] for r in admin.execute("SELECT datname FROM pg_database").fetchall()}
    roles={r[0] for r in admin.execute("SELECT rolname FROM pg_roles WHERE left(rolname,3)<>'pg_'").fetchall()}
    busy=admin.execute("SELECT 1 FROM pg_stat_activity WHERE backend_type='client backend' AND pid<>pg_backend_pid() LIMIT 1").fetchone()
    if ((actual,str(sid))!=(data_dir,system_id) or host!="127.0.0.1" or port!=5433
            or user!="gb_admin" or databases!={"postgres","template0","template1"}
            or roles!={"gb_admin"} or busy):
        raise SystemExit("Connected server is not the exact fresh local disposable cluster")


def benchmark_profile(name=None):
    """Fixed synthetic scope profiles; never a production admission policy."""
    name="wide-731d" if name is None else name
    if name=="wide-731d":
        return dict(name=name,days=731,open_days=523,spot_rows=196125,
                    option_rows=5491500,contracts=1484,
                    capacity=(732,7,6000000,1600,512*1024*1024,128*1024*1024,732*375))
    if name=="bounded-35d":
        # 25 weekday sessions × 28 contracts × 375 exact observations,
        # crossing both the legacy calendar and aggregate raw row caps.
        return dict(name=name,days=35,open_days=25,spot_rows=9375,
                    option_rows=262500,contracts=98,
                    capacity=(35,7,300000,100,32*1024*1024,16*1024*1024,35*375))
    raise SystemExit("Unknown disposable long benchmark profile")


def seed_mode(name=None):
    """Only two explicit fixture seed modes; ordinary writer remains default."""
    name=os.getenv("GB_LONG_BACKTEST_SEED_MODE","normal") if name is None else name
    if name not in ("normal","fixture-copy"):
        raise SystemExit("Unknown disposable benchmark seed mode")
    if name=="fixture-copy" and any(os.getenv(key) for key in
            ("PGHOSTADDR","PGSERVICE","PGSERVICEFILE","PGOPTIONS")):
        raise SystemExit("Fixture COPY forbids PostgreSQL connection overrides")
    return name


def marker(stage,**kw):
    print(json.dumps(dict(stage=stage,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,**kw)),flush=True)

def seed_fixture(pools,admin,sample,mode="normal",cluster=None,*,fixture_factory=None):
    """Shared synthetic-only seeding, no worker admission; caller must guard cluster."""
    import numpy as np
    from test_backtest_model_archive import model_fixture,fixture_settings,gb
    from test_derivative_archive import URL
    from pg_derivative_ci import session_row,reference_report
    from gb_backend.database.reference_store import apply_reference
    from gb_backend.database import derivative_plans as plans,derivative_store as store
    from gb_backend.database.derivative_identity import upstox_option_identity
    from gb_backend.database import pg_index_minutes as spot
    from gb_backend.database import builder_history as history
    from gb_backend.strategy.backtest_source_snapshot import read_central_source
    from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
    from gb_backend.database.reference_plans import canonical
    gb.BASE_TF=1
    factory=model_fixture if fixture_factory is None else fixture_factory
    D,days,scope=factory(True,sample['days'],8*1024*1024)
    scope=dict(scope,instrument="N50")
    opens=set(days);first,last=map(date.fromisoformat,(scope["first"],scope["last"]))
    assert len(days)==sample['open_days'] and len(D.t)==sample['spot_rows'] and len(D.opt)==sample['contracts']
    ingest,reader=pools["ingest"],pools["reader"]
    marker('profile',seed_mode=mode,**sample)
    def amount(x):return int(round(float(x)*100))
    def count(x):return int(x) if np.isfinite(x) else None
    def wall(d):return (d-spot.EPOCH).days*1440
    start=time.perf_counter(); a=first
    while a<=last:
        b=min(last,a+timedelta(days=6)); ss,ee=a.isoformat(),b.isoformat()
        dates=[a+timedelta(days=i) for i in range((b-a).days+1)]
        cal=dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",scope=dict(first=ss,last=ee),
            observations=[session_row(segment,d.isoformat(),"open" if d in opens else "closed",URL,
                                [("09:15","15:30",URL)] if d in opens else [])
                          for segment in ("NSE_EQ","NSE_FNO") for d in dates])
        apply_reference(ingest,cal,reference_report(cal)["sha256"])
        lo,hi=np.searchsorted(D.t,[wall(a),wall(b+timedelta(days=1))])
        if hi>lo:
            sb=dict(version=1,source=spot.SOURCE,instrument="N50",first=ss,last=ee,
                    rows=[dict(minute=int(D.t[i]),open=str(Decimal(amount(D.o[i])).scaleb(-2)),
                        high=str(Decimal(amount(D.h[i])).scaleb(-2)),low=str(Decimal(amount(D.l[i])).scaleb(-2)),
                        close=str(Decimal(amount(D.c[i])).scaleb(-2)),volume=count(D.v[i])) for i in range(lo,hi)])
            assert spot.apply_plan(ingest,sb,spot.report(sb)["sha256"])["state"]=="imported"
        a=b+timedelta(days=1)
    marker("calendar_spot_seed",seconds=time.perf_counter()-start,spot=len(D.t))
    # Seed plans and independent content hash in global SQL series order.
    # Hash signalled values in normalized integer-paise representation; compute
    # expected canonical archive hash independently from SQL readback later.
    identities={}
    for n,key in enumerate(D.opt,1):
        ex,right,strike=key; expiry=gb.day_str(ex)
        identities[key]=(n,upstox_option_identity(f"NSE_FO|long_fixture_{expiry}_{right}_{strike:g}",
            "N50",expiry,str(strike),right,1,D.opt_contract_lot[key],"SYNTH "+right))
    expected=hashlib.sha256();rows=batches=series_done=0
    pending=[];pending_rows=0;probe_done=False
    if mode=="fixture-copy":
        from pg_long_backtest_fixture_copy import (
            MAX_COPY_ROWS, MAX_COPY_PLANS, copy_plans, readback_receipts, rollback_probe,
        )
        def flush():
            nonlocal pending_rows
            if pending:
                persisted=copy_plans(ingest,admin,cluster,pending)
                readback_receipts(reader,persisted)
                pending.clear();pending_rows=0
    elif mode!="normal":
        raise ValueError("Unknown benchmark seed mode")
    def content(sid,r,digest):
        vals=[sid,r["ts"],r["revision_epoch"],str(r["trade_day"]),*[amount(r[k]) for k in ("open","high","low","close")],
              r["volume"],r["oi"],r["volume_zero_ambiguous"],r["oi_zero_ambiguous"],digest]
        return (canonical(vals)+"\n").encode()
    start=time.perf_counter()
    for key,(native,identity) in sorted(identities.items(),key=lambda z:z[1][1]["series_id"]):
        sid=identity["series_id"]; parts=D.opt[key];vol,oi,interval=D.opt_liq[key]
        for offset in range(0,len(parts[0]),plans.MAX_PAGE):
            stop=min(len(parts[0]),offset+plans.MAX_PAGE)
            observations=[plans.option_row((int(parts[0][i]),*[amount(x[i]) for x in parts[1:]],
                                            count(vol[i]),count(oi[i])),identity) for i in range(offset,stop)]
            p=dict(version=1,archive="upstox_option",identity=identity,
                   scope=dict(first=observations[0]["trade_day"],last=observations[-1]["trade_day"],
                        after=None,source_native_key=native,limit=plans.MAX_PAGE,legacy_downloader_state=None),
                   observations=observations,jobs=[])
            digest=plans.report(p)["sha256"]
            if mode=="fixture-copy":
                if not probe_done:
                    rollback_probe(ingest,reader,admin,cluster,p,digest)
                    marker("fixture_copy_rollback_verified")
                    probe_done=True
                if pending and (len(pending)>=MAX_COPY_PLANS or pending_rows+len(observations)>MAX_COPY_ROWS):
                    flush()
                pending.append((p,digest));pending_rows+=len(observations)
                # Persist before reporting a progress checkpoint.
                if len(pending)>=MAX_COPY_PLANS or pending_rows==MAX_COPY_ROWS:
                    flush()
            else:
                receipt=store.apply_plan(ingest,p,digest)
                assert receipt["state"]=="imported"
                persisted=store.batch_receipt(reader,digest)
                assert persisted["digest"]==digest and persisted["series_id"]==sid and persisted["observation_count"]==len(observations)
            for r in observations:expected.update(content(sid,r,digest))
            rows+=len(observations);batches+=1
        # Legacy archive's raw zero liquidity is not known zero.
        vol[vol==0]=np.nan;oi[oi==0]=np.nan
        series_done+=1
        if series_done%25==0 or series_done==sample['contracts']:
            if mode=="fixture-copy":flush()
            marker('option_seed_progress',seconds=time.perf_counter()-start,rows=rows,batches=batches,
                series=series_done,total_series=sample['contracts'])
    if mode=="fixture-copy":
        flush()
        assert probe_done and not pending and pending_rows==0
        with reader.transaction() as c:
            receipt_totals=c.exec_driver_sql("""SELECT count(*),coalesce(sum(observation_count),0)
                FROM gb_market.derivative_batches""").one()
            series_count=c.exec_driver_sql("SELECT count(*) FROM gb_market.derivative_series").scalar_one()
            generation_rows=c.exec_driver_sql("""SELECT domain,scope,day
                FROM gb_market.backtest_source_generations
                WHERE domain IN ('option_observation','option_series')""").all()
        assert tuple(receipt_totals)==(batches,rows) and series_count==len(identities)
        expected_generations={("option_observation","*",d) for d in opens}
        expected_generations.update(("option_series","N50",date.fromisoformat(identity["expiry"]))
            for _,identity in identities.values())
        assert {tuple(r) for r in generation_rows}==expected_generations
        marker("fixture_copy_receipts_verified",batches=batches,rows=rows,series=series_count,
               generation_keys=len(generation_rows))
    assert rows==sample['option_rows'] and len(identities)==sample['contracts'] and len(D.t)==sample['spot_rows']
    return D,days,scope,expected.hexdigest(),rows,batches,content,start


def exercise(pools,admin,sample,mode="normal",cluster=None):
    from test_backtest_model_archive import fixture_settings,gb
    from gb_backend.database import builder_history as history
    from gb_backend.strategy.backtest_source_snapshot import read_central_source
    from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
    from gb_backend.database.reference_plans import canonical
    D,days,scope,expected_sha,rows,batches,content,start=seed_fixture(pools,admin,sample,mode,cluster)
    reader=pools["reader"]
    expected_model=gb.replay_dataset_digest(D)
    expected_report=gb.backtest(D,fixture_settings(scope))
    expected_report_sha=hashlib.sha256(canonical(gb.clean(expected_report)).encode()).hexdigest()
    assert len(expected_report["trades"])==sample["open_days"] and all(len(t["legs"])==4 for t in expected_report["trades"])
    assert expected_report["stats"]["all"]["net"]!=0 and not any(expected_report["meta"]["skipped"].values())
    expected_chart_sha=[hashlib.sha256(canonical(gb.completed_backtest_charts(D,fixture_settings(scope),dict(trades=[expected_report["trades"][i]]))).encode()).hexdigest() for i in (0,-1)]
    del expected_report
    marker("option_seed",seconds=time.perf_counter()-start,rows=rows,batches=batches,source_value_sha=expected_sha,expected_model_sha=expected_model)
    del D
    # Actual SQL reader with full exact chronology, no provider/broker.
    profile=LongInputPolicy(*sample['capacity'])
    t=time.perf_counter()
    data,receipt=read_central_source(reader,scope,long_policy=profile)
    assert receipt['source_generation']['first']==scope['first'] and receipt['source_generation']['last']==scope['last']
    assert receipt["state"]=="stored_history" and receipt["calendar_verified"] and not receipt["gaps"]
    assert receipt["spot_rows"]==sample["spot_rows"] and receipt["option_rows"]==rows and receipt["option_contracts"]==sample["contracts"]
    marker("actual_reader",seconds=time.perf_counter()-t,rows=receipt["option_rows"],series=receipt["option_contracts"],dataset_sha=receipt["dataset_sha256"],typed=data["_typed_series"].storage_info())
    # Independent SQL reconstruction of exact canonical dataset JSON bytes:
    # metadata from validated reader scope/coverage; source expected from seed
    # content hash above ensures all option identity/value/receipt bits match.
    from sqlalchemy import text
    coverage=dict(calendar_verified=receipt["calendar_verified"],source_policy=receipt["source_policy"],
        reviewed_open_dates=receipt["reviewed_open_dates"],calendar_evidence=receipt["calendar_evidence"],
        reviewed_spot_minutes=receipt["reviewed_spot_minutes"],excluded_outside_reviewed_session=receipt["excluded_outside_reviewed_session"],gaps=receipt["gaps"])
    metadata=dict(scope=data["scope"],spot=data["spot"],contracts=data["contracts"],coverage=coverage)
    observed=hashlib.sha256(); raw_hash=hashlib.sha256(); raw_hash.update(b"{");n=0
    with reader.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        for i,key in enumerate(sorted((*metadata,"options"))):
            if i:raw_hash.update(b",")
            raw_hash.update((canonical(key)+":").encode())
            if key!="options":
                raw_hash.update(canonical(metadata[key]).encode());continue
            raw_hash.update(b"[")
            result=c.execution_options(stream_results=True,max_row_buffer=2048).execute(text("""SELECT series_id,ts,trade_day,open,high,low,close,volume,oi,volume_zero_ambiguous,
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
    assert n==rows and observed.hexdigest()==expected_sha and raw_hash.hexdigest()==receipt["dataset_sha256"]
    marker("independent_sql_witness",rows=n,source_value_sha=observed.hexdigest(),dataset_sha=raw_hash.hexdigest())
    t=time.perf_counter(); model=history.builder_input(data,gb,compressed_prices=True,typed_series=data["_typed_series"])
    assert gb.replay_dataset_digest(model)==expected_model
    marker("model",seconds=time.perf_counter()-t,sha=expected_model)
    # Reuse the exact model-only evaluator fixture, once over full chronology.
    settings=fixture_settings(scope)
    t=time.perf_counter();report=gb.backtest(model,settings)
    report_sha=hashlib.sha256(canonical(gb.clean(report)).encode()).hexdigest()
    assert report_sha==expected_report_sha
    assert [hashlib.sha256(canonical(gb.completed_backtest_charts(model,settings,dict(trades=[report["trades"][i]]))).encode()).hexdigest() for i in (0,-1)]==expected_chart_sha
    marker("engine",seconds=time.perf_counter()-t,report_sha=report_sha,trades=len(report["trades"]),net=report["stats"]["all"]["net"])
    # Relation/WAL measures are fixture-only readbacks, no production query.
    with admin.cursor() as c:
        c.execute("SELECT pg_total_relation_size('gb_market.derivative_observations'),pg_total_relation_size('gb_market.derivative_series'),pg_total_relation_size('gb_market.derivative_batches'),pg_current_wal_lsn()")
        marker("pg_bytes",values=[str(x) for x in c.fetchone()])

def main():
    local_identity=guard()
    sample=benchmark_profile(os.getenv('GB_LONG_BACKTEST_BENCHMARK_PROFILE'))
    mode=seed_mode()
    import psycopg
    from psycopg import sql
    from sqlalchemy import URL,create_engine
    from pg_migrate import migrate
    from pg_provision import provision,credentials,verify
    from credential_vault import LocalVault
    from pg_runtime import RuntimePool
    args=dict(host="127.0.0.1",port=5433,user="gb_admin",password="disposable-ci-fixture")
    created=[];pools={}
    with psycopg.connect(dbname="postgres",autocommit=True,**args) as admin:
        version=admin.execute("SHOW server_version_num").fetchone()[0]
        if not 180000<=int(version)<190000:
            raise SystemExit("PostgreSQL18 required")
        verify_local_cluster(admin,local_identity)
        if admin.execute("SELECT 1 FROM pg_database WHERE datname IN ('gb_core','gb_market')").fetchone():
            raise SystemExit("fresh disposable cluster required")
        cluster=None
        if mode=="fixture-copy":
            from pg_long_backtest_fixture_copy import fresh_fixture_cluster
            cluster=fresh_fixture_cluster(admin)
        try:
            for target,name in (("core","gb_core"),("market","gb_market")):
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
                created.append(name)
                engine=create_engine(URL.create("postgresql+psycopg",username="gb_admin",
                    password=args["password"],host=args["host"],port=args["port"],database=name),
                    hide_parameters=True)
                try:
                    with engine.begin() as c:migrate(c,target)
                finally:engine.dispose()
            with tempfile.TemporaryDirectory(prefix="gb-long-fixture-") as temp:
                directory=Path(temp)/"runtime";provision(directory,args["password"],args["port"])
                verify(directory,args["port"]);pw=credentials(LocalVault(directory),args["port"])
                for role in ("reader","ingest"):
                    pools[role]=RuntimePool(role,pw[role],port=args["port"],pool_size=1)
                with psycopg.connect(dbname="gb_market",autocommit=True,**args) as market:
                    wal_before=market.execute("SELECT pg_current_wal_lsn()").fetchone()[0]
                    exercise(pools,market,sample,mode,cluster)
                    marker("wal_bytes",bytes=str(market.execute("SELECT pg_wal_lsn_diff(pg_current_wal_lsn(),%s::pg_lsn)",(wal_before,)).fetchone()[0]))
        finally:
            for pool in pools.values():pool.dispose()
            for name in reversed(created):
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
            marker("cleanup",created_databases_removed=created)

if __name__=="__main__":main()
