"""Disposable PostgreSQL long Backtest registry/lease/final report regression.

Synthetic witness values test binding only; no actual source authority, engine
coverage, provider, production or order operation is claimed.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier,Lock
from time import sleep
from uuid import UUID,uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from desk_auth import Denied
from gb_backend.database import backtest_source_generation as generation
from gb_backend.strategy import pg_backtest_long_jobs as jobs
from gb_backend.strategy import pg_backtest_paged as paged
from gb_backend.strategy import pg_backtest_reports as reports
from gb_backend.strategy import pg_strategy_library as library


def exercise_long_backtest_jobs(auth,alice,bob,admin,race_pool):
    owner=UUID(alice.get("/api/auth/me").json()["uid"])
    foreign=UUID(bob.get("/api/auth/me").json()["uid"])
    settings=dict(general={"tf":1},ind={},cases=[])
    scope=dict(instrument="N50",first="2024-01-01",last="2025-12-31")  # 731 calendar days
    policy=dict(version="long-job-test",execution_eligible=False,live_orders_enabled=False)

    def new_saved(uid):
        with auth.workspaces.workspace(uid) as c:
            s=library.save(c,uid,"Long Backtest registry fixture","N50",settings)
            return library.export_owned(c,uid,s["strategy_id"])
    saved=new_saved(owner)
    other=new_saved(foreign)
    def request(s):return dict(strategy_id=s["strategy_id"],snapshot_hash=s["snapshot_hash"],intent="long_backtest")
    def call(fn,uid,*args):
        with auth.workspaces.workspace(uid) as c:
            return fn(c,uid,*args)
    def deny(fn,code=None):
        try:fn()
        except Denied as exc:
            if code is not None:assert exc.code==code,exc.code
        else:raise AssertionError("forbidden long Backtest transition succeeded")
    def status(rid):return call(jobs.inspect,owner,rid)
    def submit(rid,s=saved,uid=owner,p=policy):
        return call(jobs.submit,uid,rid,s,request(s),scope,p)
    def totals():
        with admin.connect() as c:
            return tuple(c.execute(text("SELECT used_bytes,used_jobs,used_pending FROM gb_private.long_backtest_job_policy WHERE singleton")).one())
    def binding(s=saved):
        return dict(source="existing_archive",routing=None,coverage_token="a"*64,dataset_sha256="b"*64,
            strategy_id=s["strategy_id"],revision_hash=s["snapshot_hash"],
            scope=dict(scope,option_archive="upstox_option",spot_source="legacy_gb_spot"),
            snapshot=dict(generation=dict(authority=generation.VERSION,**scope,
                    generation_sha256="c"*64,calendar_sha256="d"*64),
                model_sha256="e"*64,seal_sha256="f"*64,receipt_sha256="1"*64,
                binding_sha256="2"*64,engine_sha256="3"*64))
    with admin.connect() as c:
        assert tuple(c.execute(text("""SELECT enabled,global_bytes,global_jobs,global_pending FROM
            gb_private.long_backtest_job_policy WHERE singleton""")).one())==(False,0,0,0)
    deny(lambda:submit(uuid4()),"long_backtest_admission_unavailable")
    assert totals()==(0,0,0)
    for table in ("long_backtest_job_policy","long_backtest_job_usage","long_backtest_job_state"):
        with auth.workspaces.workspace(owner) as c:
            assert not c.execute(text("""SELECT has_table_privilege(current_user,:t,
                'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')"""),
                dict(t="gb_private."+table)).scalar_one()
    with admin.begin() as c:
        c.execute(text("""UPDATE gb_private.long_backtest_job_policy
            SET enabled=true,global_bytes=8388608,owner_bytes=8388608,global_jobs=32,owner_jobs=16,
                global_pending=1,owner_pending=1,max_attempts=2,max_lease_seconds=60 WHERE singleton"""))

    deny(lambda:submit(uuid4(),{**saved,"snapshot_hash":"0"*64}),"not_found")
    rid=uuid4();queued=submit(rid)
    assert queued["state"]=="queued" and queued["source"] is None and queued["source_hash"] is None
    assert queued["first"]==scope["first"] and queued["last"]==scope["last"]
    assert queued["lease_epoch"]==0 and "lease_id" not in queued
    used=totals()
    assert used[0]>262144 and used[1:]==(1,1)
    assert submit(rid)==queued and totals()==used
    deny(lambda:submit(rid,p={**policy,"version":"different"}),"long_backtest_binding_conflict")
    deny(lambda:submit(uuid4()),"long_backtest_admission_unavailable")
    deny(lambda:submit(uuid4(),other,foreign),"long_backtest_admission_unavailable")
    deny(lambda:call(jobs.inspect,foreign,rid),"not_found")
    assert totals()==used

    # Direct actual parent SQL must fail for an expired/cancelled/deactivated
    # lease even if a caller manually supplies its old transaction-local GUC.
    def forbidden_parent(uid,s,job,epoch,token):
        try:
            with auth.workspaces.workspace(uid) as c:
                for key,val in (("gb.long_backtest_run_id",job["run_id"]),
                                ("gb.long_backtest_lease_epoch",str(epoch)),
                                ("gb.long_backtest_lease_id",str(token))):
                    c.execute(text("SELECT set_config(:k,:v,true)"),dict(k=key,v=val))
                c.execute(text("""INSERT INTO gb_private.completed_backtest_reports
                    (owner_id,run_id,strategy_id,revision_hash,request_hash,input_snapshot,report,charts)
                    VALUES(:u,:r,:s,:h,:d,CAST(:i AS jsonb),'{}'::jsonb,:charts)"""),
                    dict(u=uid,r=UUID(job["run_id"]),s=UUID(s["strategy_id"]),h=s["snapshot_hash"],
                         d=job["request_hash"],i=reports.canonical(s["settings"]),charts=b""))
        except DBAPIError as exc:
            assert getattr(exc.orig,"sqlstate",getattr(exc.orig,"pgcode",None))=="GB012"
        else:raise AssertionError("expired/cancelled/deactivated long job parent published")
        deny(lambda:call(reports.read_owned,uid,job["run_id"]),"not_found")

    # Two genuine independent owner-scoped workspace-role sessions can race
    # the bounded claim, but only one current epoch/token is issued.
    barrier=Barrier(2);lock=Lock();pids=set()
    def compete(_):
        with race_pool.workspace(owner) as c:
            pid=c.execute(text("SELECT pg_backend_pid()")).scalar_one()
            with lock:pids.add(pid)
            barrier.wait(timeout=10)
            return jobs.claim_next(c,owner,60)
    with ThreadPoolExecutor(max_workers=2) as workers:
        winners=[r for r in workers.map(compete,range(2)) if r is not None]
    assert len(pids)==2 and len(winners)==1,(pids,winners)
    lease=winners[0];epoch,token=lease["lease_epoch"],lease["lease_id"]
    assert epoch==1 and lease["job"]["run_id"]==str(rid)
    b=binding()
    deny(lambda:call(jobs.authorize_publication,owner,rid,epoch,token,"0"*64),"long_backtest_binding_conflict")
    deny(lambda:call(jobs.bind_source,owner,rid,epoch,uuid4(),b),"long_backtest_lease_unavailable")
    digest=call(jobs.bind_source,owner,rid,epoch,token,b)
    assert call(jobs.bind_source,owner,rid,epoch,token,b)==digest
    deny(lambda:call(jobs.bind_source,owner,rid,epoch,token,{**b,"dataset_sha256":"9"*64}),
         "long_backtest_binding_conflict")
    assert status(rid)["source"]==b and status(rid)["source_hash"]==digest
    with auth.workspaces.workspace(owner) as c:
        for table in ("long_backtest_jobs","long_backtest_job_sources"):
            for stmt in (f"UPDATE gb_private.{table} SET run_id=run_id WHERE false",
                         f"DELETE FROM gb_private.{table} WHERE false"):
                try:
                    with c.begin_nested():c.execute(text(stmt))
                except DBAPIError:pass
                else:raise AssertionError("immutable long Backtest metadata mutation permitted")
    assert call(jobs.cancel,owner,rid)=="cancelled"
    forbidden_parent(owner,saved,queued,epoch,token)
    assert totals()==(used[0],1,0)
    deny(lambda:call(jobs.renew,owner,rid,epoch,token,60),"long_backtest_lease_unavailable")
    deny(lambda:call(jobs.authorize_publication,owner,rid,epoch,token,digest),"long_backtest_lease_unavailable")
    deny(lambda:call(jobs.requeue,owner,rid,digest),"long_backtest_lease_unavailable")

    # Restart after a genuine elapsed DB deadline retains exact source and
    # increments fencing epoch; stale original token cannot publish or bind.
    lost=uuid4();lost_job=submit(lost);old=call(jobs.claim_next,owner,2)
    old_epoch,old_token=old["lease_epoch"],old["lease_id"]
    old_digest=call(jobs.bind_source,owner,lost,old_epoch,old_token,b)
    sleep(2.15)
    deny(lambda:call(jobs.authorize_publication,owner,lost,old_epoch,old_token,old_digest),"long_backtest_lease_unavailable")
    forbidden_parent(owner,saved,lost_job,old_epoch,old_token)
    assert call(jobs.interrupt_expired,owner,lost)=="interrupted"
    deny(lambda:call(jobs.requeue,owner,lost,"0"*64),"long_backtest_binding_conflict")
    assert call(jobs.requeue,owner,lost,old_digest)=="queued"
    new=call(jobs.claim_next,owner,60)
    assert new["lease_epoch"]==2 and new["lease_id"]!=old_token
    deny(lambda:call(jobs.bind_source,owner,lost,old_epoch,old_token,b),"long_backtest_lease_unavailable")
    assert call(jobs.bind_source,owner,lost,2,new["lease_id"],b)==old_digest
    assert call(jobs.fail,owner,lost,2,new["lease_id"],"engine_failed")=="failed"
    assert totals()[2]==0
    deny(lambda:call(jobs.requeue,owner,lost,old_digest),"long_backtest_lease_unavailable")

    # A job-bound completed parent cannot publish through the existing
    # writer without current lease authorization. True authorized final
    # insert atomically succeeds the durable job, retains quota and report.
    finish=uuid4();queued=submit(finish);active=call(jobs.claim_next,owner,60)
    active_digest=call(jobs.bind_source,owner,finish,active["lease_epoch"],active["lease_id"],b)
    result=dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
        instrument="N50",dataset={"dataset_sha256":b["dataset_sha256"]},
        backtest_performed=True,execution_eligible=False,live_orders_enabled=False,
        result=dict(trades=[{"net":7}],stats={"all":{"net":7}},meta={"fixture":True}))
    def retain(recheck,source_binding=b,renderer=lambda t:{"0:0":{"fixture":True}}):
        return paged.retain_paged(lambda:auth.workspaces.workspace(owner),owner,finish,
            queued["request_hash"],saved,result,renderer,
            binding=source_binding,recheck_binding=recheck,max_archive_bytes=1024*1024,
            max_charts=1,max_legs_per_trade=1,max_trades=1)
    try:retain(lambda c:b)
    except DBAPIError as exc:
        assert getattr(exc.orig,"sqlstate",getattr(exc.orig,"pgcode",None))=="GB012"
    else:raise AssertionError("unguarded long job report published")
    deny(lambda:call(reports.read_owned,owner,str(finish)),"not_found")
    assert status(finish)["state"]=="running"
    deny(lambda:call(jobs.authorize_publication,owner,finish,active["lease_epoch"],active["lease_id"],"0"*64),
         "long_backtest_binding_conflict")
    def final(c):
        return jobs.authorize_publication(c,owner,finish,active["lease_epoch"],active["lease_id"],active_digest)
    # Even if an erroneous future caller authorizes the true lease then
    # hands the paged writer a different source, the parent DB guard denies.
    wrong={**b,"dataset_sha256":"9"*64}
    def wrong_final(c):
        final(c)
        return wrong
    try:retain(wrong_final,wrong)
    except DBAPIError as exc:
        assert getattr(exc.orig,"sqlstate",getattr(exc.orig,"pgcode",None))=="GB014"
    else:raise AssertionError("different source reached authoritative long job parent")
    deny(lambda:call(reports.read_owned,owner,str(finish)),"not_found")
    assert status(finish)["state"]=="running"
    retained=retain(final)
    assert status(finish)["state"]=="succeeded" and totals()[2]==0
    assert call(reports.read_owned,owner,str(finish))==retained
    assert call(reports.read_chart,owner,str(finish),0,0)=={"fixture":True}
    assert submit(finish)["state"]=="succeeded"
    def no_work(*args):raise AssertionError("succeeded run was recomputed")
    assert retain(no_work,renderer=no_work)==retained
    assert call(jobs.cancel,owner,finish)=="succeeded"
    deny(lambda:call(jobs.requeue,owner,finish,active_digest),"long_backtest_lease_unavailable")
    deny(lambda:call(jobs.authorize_publication,owner,finish,active["lease_epoch"],active["lease_id"],active_digest),
         "long_backtest_lease_unavailable")

    # A stale already claimed foreign owner is denied by DB active-user
    # lock/check even if a trusted worker still has the previous scope.
    disabled=uuid4();disabled_job=submit(disabled,other,foreign)
    disabled_lease=call(jobs.claim_next,foreign,60)
    dbind=binding(other)
    ddigest=call(jobs.bind_source,foreign,disabled,disabled_lease["lease_epoch"],disabled_lease["lease_id"],dbind)
    with admin.begin() as c:c.execute(text("UPDATE gb_identity.users SET active=false WHERE uid=:u"),dict(u=foreign))
    try:
        deny(lambda:call(jobs.authorize_publication,foreign,disabled,disabled_lease["lease_epoch"],disabled_lease["lease_id"],ddigest),
             "long_backtest_lease_unavailable")
        forbidden_parent(foreign,other,disabled_job,disabled_lease["lease_epoch"],disabled_lease["lease_id"])
    finally:
        with admin.begin() as c:c.execute(text("UPDATE gb_identity.users SET active=true WHERE uid=:u"),dict(u=foreign))
    assert call(jobs.cancel,foreign,disabled)=="cancelled"
    # Archived active Library revision cannot be claimed for execution.
    archived=new_saved(owner);stale=uuid4();submit(stale,archived)
    with auth.workspaces.workspace(owner) as c:
        library.archive(c,owner,archived["strategy_id"],archived["visibility_revision"])
    assert call(jobs.claim_next,owner,60) is None
    assert status(stale)["state"]=="failed" and status(stale)["reason"]=="revision_unavailable"
    assert totals()[2]==0
    for uid,s in ((owner,saved),(foreign,other)):
        with auth.workspaces.workspace(uid) as c:
            library.archive(c,uid,s["strategy_id"],s["visibility_revision"])
    with admin.begin() as c:
        c.execute(text("UPDATE gb_private.long_backtest_job_policy SET enabled=false WHERE singleton"))
    print("LONG BACKTEST JOB PG PASS: disabled default, 731-day immutable submit without source, owner quotas and RLS, concurrent claim, once-only exact source, cancel/expiry/restart fencing, actual paged parent atomic success, archived revision rejection",flush=True)
