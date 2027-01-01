"""Disposable PostgreSQL accounting and concurrency proof for paged reports."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier,Lock
from uuid import UUID,uuid4
import json
import random
import zlib

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from desk_auth import Denied
from gb_backend.strategy import pg_backtest_paged as paged
from gb_backend.strategy import pg_backtest_reports as reports
from gb_backend.strategy import pg_strategy_library as library


MIB=1024*1024


def _sqlstate(exc):
    return getattr(exc.orig,"sqlstate",getattr(exc.orig,"pgcode",None))


def exercise_paged_quota(auth,alice,bob,admin,race_pool):
    owner=UUID(alice.get("/api/auth/me").json()["uid"])
    stranger=UUID(bob.get("/api/auth/me").json()["uid"])
    settings=dict(general={"tf":1},ind={},cases=[])

    def new_saved(uid):
        with auth.workspaces.workspace(uid) as c:
            row=library.save(c,uid,"Paged quota fixture","N50",settings)
            return library.export_owned(c,uid,row["strategy_id"])
    saved=new_saved(owner)
    other=new_saved(stranger)
    def config(*,total=512*MIB,owned=512*MIB,reserve=MIB,pending=32,owner_pending=32,pages=1):
        with admin.begin() as c:
            c.execute(text("""UPDATE gb_private.backtest_paged_quota SET global_bytes=:t,
                owner_bytes=:o,attempt_bytes=:r,global_pending=:p,owner_pending=:op,
                attempt_pages=:pages WHERE singleton"""),
                dict(t=total,o=owned,r=reserve,p=pending,op=owner_pending,pages=pages))
    def totals():
        with admin.connect() as c:
            return tuple(c.execute(text("SELECT used_bytes,used_pending FROM gb_private.backtest_paged_quota WHERE singleton")).one())
    def usage(uid,rid,aid):
        with admin.connect() as c:
            return tuple(c.execute(text("""SELECT reserved_bytes,charged_bytes,pages,pending,admitted
                FROM gb_private.backtest_paged_attempt_usage
                WHERE owner_id=:u AND run_id=:r AND attempt_id=:a"""),dict(u=uid,r=rid,a=aid)).one())
    race_pids=set()
    race_lock=Lock()
    def insert_attempt(uid,scope,rid,aid,barrier=None):
        pool=auth.workspaces if barrier is None else race_pool
        with pool.workspace(uid) as c:
            c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),dict(a=str(aid)))
            if barrier is not None:
                pid=c.execute(text("SELECT pg_backend_pid()")).scalar_one()
                with race_lock:race_pids.add(pid)
                barrier.wait(timeout=10)
            c.execute(text("""INSERT INTO gb_private.backtest_paged_attempts
                (owner_id,run_id,attempt_id,strategy_id,revision_hash,request_hash,input_snapshot,source_hash)
                VALUES(:u,:r,:a,:s,:h,:d,CAST(:i AS jsonb),:source)"""),
                dict(u=uid,r=rid,a=aid,s=UUID(scope["strategy_id"]),h=scope["snapshot_hash"],
                     d="d"*64,i=reports.canonical(scope["settings"]),source="a"*64))
    def expect_quota(fn):
        try:fn()
        except DBAPIError as exc:assert _sqlstate(exc)=="GB001",_sqlstate(exc)
        else:raise AssertionError("quota bypassed")
    def new_attempt(uid,scope):
        rid,aid=uuid4(),uuid4()
        insert_attempt(uid,scope,rid,aid)
        return rid,aid
    def result(scope):
        return dict(strategy_id=scope["strategy_id"],snapshot_hash=scope["snapshot_hash"],
            backtest_performed=True,execution_eligible=False,live_orders_enabled=False,
            result=dict(trades=[{"net":13}],stats={"all":{"net":13}},meta={"fixture":True}))
    def retain(rid,renderer):
        return paged.retain_paged(lambda:auth.workspaces.workspace(owner),owner,rid,"e"*64,saved,
            result(saved),renderer,binding={"source":"a"*64},recheck_binding=lambda c:{"source":"a"*64},
            max_archive_bytes=MIB,max_charts=1,max_legs_per_trade=1,max_trades=1)

    # Exact default admission disabled; public runtime roles cannot alter or
    # enumerate accounting. Existing saved strategies remain available.
    assert totals()==(0,0)
    with admin.connect() as c:
        assert tuple(c.execute(text("""SELECT global_bytes,owner_bytes,attempt_bytes,
            global_pending,owner_pending,attempt_pages FROM gb_private.backtest_paged_quota""")).one())==(0,0,0,0,0,0)
    for table in ("backtest_paged_quota","backtest_paged_owner_usage","backtest_paged_attempt_usage"):
        with auth.workspaces.workspace(owner) as c:
            assert not c.execute(text("""SELECT has_table_privilege(current_user,:t,
                'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')"""),
                dict(t="gb_private."+table)).scalar_one()
    def no_render(_):raise AssertionError("default-disabled quota rendered work")
    try:retain(uuid4(),no_render)
    except Denied as exc:assert exc.code=="backtest_staging_quota_unavailable"
    else:raise AssertionError("default-disabled store admitted attempt")
    assert totals()==(0,0)

    # Concurrent reservations against exact global pending limit have one
    # winner; rejected attempt and quota updates roll back.
    config(pending=1,owner_pending=1)
    barrier=Barrier(2)
    ids=[(uuid4(),uuid4()) for _ in range(2)]
    def contender(pair):
        try:insert_attempt(owner,saved,*pair,barrier=barrier);return pair
        except DBAPIError as exc:
            assert _sqlstate(exc)=="GB001",_sqlstate(exc)
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        won=[v for v in pool.map(contender,ids) if v is not None]
    assert len(race_pids)==2, race_pids
    assert len(won)==1 and totals()==(MIB,1)
    rid,aid=won[0]
    expect_quota(lambda:new_attempt(stranger,other))
    config(owner_pending=1)
    expect_quota(lambda:new_attempt(owner,saved))
    other_rid,other_aid=new_attempt(stranger,other)
    assert totals()==(2*MIB,2)

    # Per-page quota as well as total bytes are checked by PG, independent
    # of Python callers. A failed append leaves neither row nor usage.
    def insert_page(uid,run,attempt,ordinal,raw):
        payload=zlib.compress(raw)
        desc=dict(ordinal=ordinal,first_trade=ordinal,trade_count=1,
            raw_bytes=len(raw),compressed_bytes=len(payload),
            raw_sha256=sha256(raw).hexdigest(),compressed_sha256=sha256(payload).hexdigest())
        with auth.workspaces.workspace(uid) as c:
            c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),dict(a=str(attempt)))
            c.execute(text("""INSERT INTO gb_private.backtest_paged_pages
              (owner_id,run_id,attempt_id,kind,ordinal,descriptor,raw_bytes,compressed_bytes,
               raw_sha256,compressed_sha256,payload)
              VALUES(:u,:r,:a,'trade',:n,CAST(:desc AS jsonb),:raw,:packed,:rh,:ph,:payload)"""),
                dict(u=uid,r=run,a=attempt,n=ordinal,desc=json.dumps(desc),
                     raw=len(raw),packed=len(payload),rh=desc["raw_sha256"],ph=desc["compressed_sha256"],payload=payload))
    insert_page(owner,rid,aid,0,b'[{"net":13}]')
    prior=usage(owner,rid,aid)
    assert prior[0]==MIB and prior[2:]==(1,True,True)
    expect_quota(lambda:insert_page(owner,rid,aid,1,b'[{"net":14}]'))
    assert usage(owner,rid,aid)==prior
    prior_other=usage(stranger,other_rid,other_aid)
    # Deterministic incompressible bytes, encoded as a valid zlib stream.
    expect_quota(lambda:insert_page(stranger,other_rid,other_aid,0,random.Random(42).randbytes(2*MIB)))
    assert usage(stranger,other_rid,other_aid)==prior_other
    with auth.workspaces.workspace(stranger) as c:
        c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),dict(a=str(other_aid)))
        assert c.execute(text("SELECT count(*) FROM gb_private.backtest_paged_pages WHERE run_id=:r"),dict(r=other_rid)).scalar_one()==0
    config(total=2*MIB,owned=2*MIB,pages=8)
    expect_quota(lambda:new_attempt(owner,saved))
    config(owned=MIB,pages=8)
    expect_quota(lambda:new_attempt(owner,saved))
    assert totals()==(2*MIB,2)

    # Successful publication releases unused reservation, never stored bytes;
    # exact replay neither reserves nor settles again.
    config(pages=8)
    completed=uuid4()
    response=retain(completed,lambda t:{"0:0":{"fixture":True}})
    with auth.workspaces.workspace(owner) as c:
        attempt=c.execute(text("""SELECT attempt_id FROM gb_private.completed_backtest_reports
            WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=completed)).scalar_one()
    charge=usage(owner,completed,attempt)
    assert charge[0]==charge[1] and 0<charge[1]<MIB and charge[2:]==(2,False,True)
    assert totals()==(2*MIB+charge[1],2)
    assert retain(completed,no_render)==response and totals()==(2*MIB+charge[1],2)
    # Exercise actual duplicate SQL insertion (not just Python's replay
    # shortcut): no AFTER INSERT settlement may run on a conflict loser.
    with auth.workspaces.workspace(owner) as c:
        c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),dict(a=str(attempt)))
        duplicate=c.execute(text("""INSERT INTO gb_private.completed_backtest_reports
            (owner_id,run_id,strategy_id,revision_hash,request_hash,input_snapshot,report,charts,storage_format,attempt_id)
            SELECT owner_id,run_id,strategy_id,revision_hash,request_hash,input_snapshot,report,charts,storage_format,attempt_id
            FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r
            ON CONFLICT(owner_id,run_id) DO NOTHING"""),dict(u=owner,r=completed))
        assert duplicate.rowcount==0
    assert totals()==(2*MIB+charge[1],2)

    # The same report's measured logical charge minus one byte admits all
    # staging and freeze rows, but not the final parent. Preserve private
    # frozen bytes and the reservation; never expose a partially paid report.
    config(reserve=charge[1]-1,pages=8)
    unselected=uuid4()
    try:retain(unselected,lambda t:{"0:0":{"fixture":True}})
    except Denied as exc:assert exc.code=="backtest_staging_quota_unavailable"
    else:raise AssertionError("under-reserved parent was published")
    with admin.connect() as c:
        failed=c.execute(text("""SELECT reserved_bytes,charged_bytes,pages,pending,admitted
            FROM gb_private.backtest_paged_attempt_usage WHERE run_id=:r"""),dict(r=unselected)).one()
        assert failed[0]==charge[1]-1 and 0<failed[1]<failed[0] and tuple(failed[2:])==(2,True,True)
        assert c.execute(text("""SELECT count(*) FROM gb_private.backtest_paged_freezes
            WHERE run_id=:r"""),dict(r=unselected)).scalar_one()==1
    with auth.workspaces.workspace(owner) as c:
        assert c.execute(text("""SELECT count(*) FROM gb_private.completed_backtest_reports
            WHERE run_id=:r"""),dict(r=unselected)).scalar_one()==0
        assert c.execute(text("""SELECT count(*) FROM gb_private.backtest_paged_freezes
            WHERE run_id=:r"""),dict(r=unselected)).scalar_one()==0
    assert totals()==(2*MIB+2*charge[1]-1,3)
    assert usage(owner,rid,aid)==prior and usage(stranger,other_rid,other_aid)==prior_other
    with admin.connect() as c:
        counters=c.execute(text("""SELECT used_bytes,used_pending FROM gb_private.backtest_paged_owner_usage
            WHERE owner_id=:u"""),dict(u=owner)).one()
        assert tuple(counters)==(MIB+2*charge[1]-1,2)
    for uid,scope in ((owner,saved),(stranger,other)):
        with auth.workspaces.workspace(uid) as c:
            library.archive(c,uid,scope["strategy_id"],scope["visibility_revision"])
    # Explicit, ample disposable fixture policy for the existing paged
    # runtime acceptance below. This is not part of the migration default.
    config(reserve=32*MIB,pages=8192)
    print("PAGED BACKTEST QUOTA PG PASS: disabled default, concurrent reservation, global/owner bytes and pending limits, page/byte rollback, owner ACL, retained bytes and unused reservation settlement, idempotent replay",flush=True)
