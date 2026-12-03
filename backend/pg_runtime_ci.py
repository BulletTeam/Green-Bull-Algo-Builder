"""Real PostgreSQL integration probe, ONLY for disposable GitHub CI cluster."""
import os
import secrets
import uuid
import tempfile
from pathlib import Path
from pg_provision import provision,verify,credentials,DATABASES as required_revisions
from credential_vault import LocalVault
import psycopg
from psycopg import sql
from sqlalchemy import URL,create_engine,text
from sqlalchemy.exc import DBAPIError
from pg_migrate import migrate,config_for,DATABASES,HEADS
from alembic import command
from pg_identity_ci import exercise
from legacy_import_ci import exercise_import
from pg_runtime import RuntimePool,SERVICES

def exercise_observed_orders(pools,u,v):
    """Disposable database only; the order observations below are fixtures."""
    from datetime import datetime,timezone,timedelta
    from types import SimpleNamespace
    from desk_auth import Denied
    from gb_backend.execution.pg_order_lifecycle import read_observed_order,record_observed_order
    from gb_backend.workspace.groww import GrowwMixin
    from groww_readonly import execution_binding
    account,other,binding_id=uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
    with pools["account"].transaction() as c:
        for owner,mid,name in ((u,account,"OBSERVATIONA"),(v,other,"OBSERVATIONB")):
            c.execute(text("""INSERT INTO gb_private.broker_accounts
                (account_id,owner_id,provider,canonical_account_id,assigned_by,assigned_at)
                VALUES(:a,:u,'groww',:n,:u,clock_timestamp())"""),dict(a=mid,u=owner,n=name))
    w=pools["workspace"]
    terms=execution_binding(dict(reference="GBFIXTURE001",order_id="FIXTUREORDER",
                    symbol="TEST",exchange="NSE",segment="CASH",product="MIS",
                    side="buy",quantity=4,limit_price="100",session_day="2026-12-03"))
    stamp=datetime(2026,12,3,4,30,tzinfo=timezone.utc)
    def observation(n,status,step):
        fills=[dict(fill_id="F"+str(i),exchange_trade_id="T"+str(i),
                    exchange_order_id="EXORDER",quantity=1,price="99",
                    timestamp=(stamp-timedelta(minutes=1)+timedelta(seconds=i)).isoformat())
               for i in range(n)]
        return dict(source="groww_order_trade_observation",account_ucc_matched=True,
                    account_id=str(account),order_binding=terms,order_id=terms["order_id"],
                    reference=terms["reference"],broker_status=status,
                    state="filled" if n==4 else "cancelled" if status=="CANCELLED" else "partially_filled",
                    quantity=4,filled_quantity=n,remaining_quantity=4-n,filled_notional=str(n*99),
                    fills=fills,observed_at=(stamp+timedelta(minutes=step)).isoformat(),
                    atomic_snapshot=False,execution_eligible=False,live_orders_enabled=False)
    evidence=observation(2,"OPEN",0)
    calls=[]
    def fixture_transport(owner,mid,expected):
        assert (owner,mid,expected)==(u,account,terms)
        calls.append((owner,mid))
        return evidence
    host=SimpleNamespace(paper_worker_workspace=w.workspace,read_bound_groww_order_execution=fixture_transport)
    assert GrowwMixin.bind_groww_order_observation(host,u,account,binding_id,terms)==terms
    assert GrowwMixin.bind_groww_order_observation(host,u,account,binding_id,terms)==terms
    with w.workspace(u) as c:
        assert read_observed_order(c,u,binding_id)["observation"] is None
    saved=GrowwMixin.observe_groww_order(host,u,binding_id)
    assert saved["version"]==1 and saved["observation"]["filled_quantity"]==2
    assert GrowwMixin.observe_groww_order(host,u,binding_id)==saved
    evidence=observation(3,"OPEN",1)
    saved=GrowwMixin.observe_groww_order(host,u,binding_id)
    assert saved["version"]==2 and saved["observation"]["filled_quantity"]==3
    # New database transaction sees the same cumulative state; replaying a
    # prior read or changing historical fills cannot append a new version.
    with w.workspace(u) as c:
        assert read_observed_order(c,u,binding_id)["version"]==2
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_order_observations WHERE binding_id=:b"),{"b":binding_id}).scalar_one()==2
        try:record_observed_order(c,u,binding_id,account,observation(2,"OPEN",0))
        except ValueError:pass
        else:raise AssertionError("stale observation accepted")
    evidence=observation(3,"CANCELLED",2)
    assert GrowwMixin.observe_groww_order(host,u,binding_id)["version"]==3
    evidence=observation(4,"COMPLETED",3)
    try:GrowwMixin.observe_groww_order(host,u,binding_id)
    except ValueError:pass
    else:raise AssertionError("terminal order changed")
    with w.workspace(u) as c:
        last=read_observed_order(c,u,binding_id)
        assert last["version"]==3 and last["observation"]["state"]=="cancelled"
        assert last["observation"]["remaining_quantity"]==1
        assert c.execute(text("SELECT count(*) FROM gb_private.order_execution_events WHERE owner_id=:u"),{"u":u}).scalar_one()==0
    with w.workspace(v) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_order_bindings")).scalar_one()==0
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_order_observations")).scalar_one()==0
        try:read_observed_order(c,v,binding_id)
        except Denied:pass
        else:raise AssertionError("cross-owner broker observation read")
    count=len(calls)
    try:GrowwMixin.observe_groww_order(host,v,binding_id)
    except Denied:pass
    else:raise AssertionError("cross-owner broker observation")
    assert len(calls)==count
    try:GrowwMixin.bind_groww_order_observation(host,v,account,uuid.uuid4(),terms)
    except Denied:pass
    else:raise AssertionError("cross-owner broker binding")
    try:GrowwMixin.bind_groww_order_observation(host,u,account,uuid.uuid4(),terms)
    except DBAPIError:pass
    else:raise AssertionError("duplicate broker order binding")
    for table in ("broker_order_bindings","broker_order_observations"):
        try:
            with w.workspace(u) as c:c.execute(text("DELETE FROM gb_private."+table+" WHERE binding_id=:b"),{"b":binding_id})
        except DBAPIError:pass
        else:raise AssertionError("append-only broker evidence delete accepted")
        with w._engine.begin() as c:
            assert c.execute(text("SELECT count(*) FROM gb_private."+table)).scalar_one()==0
        try:
            with pools["account"].transaction() as c:c.execute(text("SELECT * FROM gb_private."+table))
        except DBAPIError:pass
        else:raise AssertionError("account admin read actual broker evidence")
    # Actual entry order filled 3 of its intended 4 units. Read-only leg
    # projection must use 3, not the original request, after restart/readback.
    close_id=uuid.uuid4()
    close_terms=execution_binding(dict(terms,reference="GBFIXTURE002",order_id="FIXTURECLOSE",
                                       side="sell",quantity=2,limit_price="105"))
    GrowwMixin.bind_groww_order_observation(host,u,account,close_id,close_terms)
    p=GrowwMixin.read_groww_leg_state(host,u,account,binding_id,[close_id])
    assert p["remaining_quantity"]==3 and p["state"]=="awaiting_reconciliation"
    assert p["confirmed_quantity_for_review"]==0
    close_observation=dict(observation(1,"CANCELLED",4),order_binding=close_terms,
        reference=close_terms["reference"],order_id=close_terms["order_id"],quantity=2,
        remaining_quantity=1,filled_notional="110",fills=[dict(fill_id="CLOSE1",exchange_trade_id="CT1",
            exchange_order_id="CEXORDER",quantity=1,price="110",timestamp=(stamp+timedelta(minutes=3)).isoformat())])
    with w.workspace(u) as c:
        assert record_observed_order(c,u,close_id,account,close_observation)["version"]==1
    p=GrowwMixin.read_groww_leg_state(host,u,account,binding_id,[close_id])
    assert (p["entry_quantity"],p["closed_quantity"],p["remaining_quantity"])==(3,1,2),p
    assert p["realized_gross"]=="11" and p["remaining_cost"]=="198",p
    assert p["confirmed_quantity_for_review"]==2 and not p["execution_eligible"]
    assert p["state"]=="open" and not p["complete_account_position"]
    try:GrowwMixin.read_groww_leg_state(host,v,account,binding_id,[close_id])
    except Denied:pass
    else:raise AssertionError("cross-owner actual leg read")
    # Read an independent second leg in the same owner-locked transaction;
    # missing evidence is not a fill or complete basket.
    second_id=uuid.uuid4()
    second_terms=execution_binding(dict(terms,symbol="TEST2",reference="GBFIXTURE003",
                                        order_id="FIXTURESECOND"))
    GrowwMixin.bind_groww_order_observation(host,u,account,second_id,second_terms)
    legs=[dict(leg_id=uuid.uuid4(),entry_binding=binding_id,exit_bindings=[close_id]),
          dict(leg_id=uuid.uuid4(),entry_binding=second_id,exit_bindings=[])]
    basket=GrowwMixin.read_groww_basket_state(host,u,account,legs)
    assert basket["state"]=="awaiting_reconciliation" and len(basket["markers"])==4
    second_observation=dict(observation(1,"CANCELLED",4),order_binding=second_terms,
        reference=second_terms["reference"],order_id=second_terms["order_id"],
        fills=[dict(fill_id="SECOND1",exchange_trade_id="ST1",exchange_order_id="SEXORDER",
                    quantity=1,price="99",timestamp=stamp.isoformat())])
    with w.workspace(u) as c:
        record_observed_order(c,u,second_id,account,second_observation)
    basket=GrowwMixin.read_groww_basket_state(host,u,account,legs)
    assert basket["state"]=="open" and len(basket["markers"])==5
    assert [x["remaining_quantity"] for x in basket["legs"]]==[2,1]
    assert basket["realized_gross"]=="11" and not basket["live_orders_enabled"]
    assert all(m["source"]=="groww_order_trade_observation" for m in basket["markers"])
    try:GrowwMixin.read_groww_basket_state(host,v,account,legs)
    except Denied:pass
    else:raise AssertionError("cross-owner basket read")
    try:GrowwMixin.read_groww_basket_state(host,u,account,[legs[0],dict(legs[1],entry_binding=binding_id)])
    except ValueError:pass
    else:raise AssertionError("duplicate basket binding accepted")
    # A lost submission acknowledgement can be recovered from an original
    # reference without creating another order or changing earlier bindings.
    recover_id=uuid.uuid4()
    recover_terms=execution_binding(dict(terms,symbol="RECOVERTEST",reference="GBFIXTURE004",
                                          order_id="FIXTURERECOVER"))
    original={k:v for k,v in recover_terms.items() if k!="order_id"}
    recovered=dict(observation(1,"CANCELLED",4),order_binding=recover_terms,
        reference=recover_terms["reference"],order_id=recover_terms["order_id"],
        fills=[dict(fill_id="RECOVER1",exchange_trade_id="RT1",exchange_order_id="REXORDER",
                    quantity=1,price="99",timestamp=stamp.isoformat())])
    def recovery_transport(owner,mid,expected):
        assert (owner,mid)==(u,account)
        return recovered
    host.read_bound_groww_order_execution=recovery_transport
    result=GrowwMixin.recover_groww_order_observation(host,u,account,recover_id,original)
    assert result["version"]==1 and result["observation"]["filled_quantity"]==1
    assert GrowwMixin.recover_groww_order_observation(host,u,account,recover_id,original)==result
    with w.workspace(u) as c:
        assert read_observed_order(c,u,recover_id)["terms"]==recover_terms
    try:
        GrowwMixin.recover_groww_order_observation(host,u,account,recover_id,dict(original,quantity=2))
    except ValueError:pass
    else:raise AssertionError("changed recovery terms accepted")
    print("BROKER OBSERVATION LEDGER PASS: immutable binding, monotonic fills, terminal state, RLS, no Paper mutation",flush=True)


def main():
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise SystemExit("Disposable CI cluster required")
    assert required_revisions == {database:HEADS[name] for name,database in DATABASES.items()}
    password=os.environ["GB_PG_FIXTURE_PASSWORD"]
    port=int(os.environ.get("GB_PG_PORT","5433"))
    args=dict(host="127.0.0.1",port=port,user="gb_admin",password=password)
    with psycopg.connect(dbname="postgres",autocommit=True,**args) as c:
        for db in ("gb_core","gb_market"):
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
    for target,db in (("core","gb_core"),("market","gb_market")):
        engine=create_engine(URL.create("postgresql+psycopg",username="gb_admin",password=password,host="127.0.0.1",port=port,database=db),hide_parameters=True)
        if target=='core':
            with engine.begin() as c:command.upgrade(config_for(target,c),'core_001')
        with engine.begin() as c:migrate(c,target)
        engine.dispose()
    pools={}
    tmp=tempfile.TemporaryDirectory()
    directory=Path(tmp.name)/"runtime"
    try:
        provision(directory,password,port)
        vault=LocalVault(directory)
        before=vault.data_path.read_bytes()
        # Idempotent repeat must neither rotate passwords nor rewrite ciphertext.
        provision(directory,password,port)
        assert vault.data_path.read_bytes()==before
        verify(directory,port)
        pw=credentials(vault,port)
        for service in SERVICES:
            pools[service]=RuntimePool(service,pw[service],port=port,pool_size=1)
        print("SERVICE VAULT PASS: real provision, encrypted persistence, idempotent rerun, cross-DB login denied",flush=True)
        exercise(pools)
        exercise_import(pools,Path(tmp.name))
        u,v=uuid.uuid4(),uuid.uuid4()
        with pools["identity"].transaction() as c:
            for uid,name in ((u,"test_one"),(v,"test_two")):
                c.execute(text("INSERT INTO gb_identity.users(uid,username,password_hash,password_salt,password_iterations,role) VALUES(:u,:n,:h,:s,600000,'trader')"),dict(u=uid,n=name,h=bytes(32),s=bytes(32)))
        w=pools["workspace"]
        for uid in (u,v):
            with w.workspace(uid) as c:
                c.execute(text("INSERT INTO gb_private.ai_chat(owner_id,message_id,thread_id,role,content) VALUES(:u,:m,:t,'user','fixture')"),dict(u=uid,m=uuid.uuid4(),t=uuid.uuid4()))
                assert c.execute(text("SELECT owner_id FROM gb_private.ai_chat")).scalars().all()==[uid]
        try:
            with w.workspace(u) as c:
                c.execute(text("INSERT INTO gb_private.ai_chat(owner_id,message_id,thread_id,role,content) VALUES(:u,:m,:t,'user','forbidden')"),dict(u=v,m=uuid.uuid4(),t=uuid.uuid4()))
            raise AssertionError("RLS cross-user write accepted")
        except DBAPIError:pass
        with w.workspace(v) as c:
            assert c.execute(text("SELECT owner_id FROM gb_private.ai_chat")).scalars().all()==[v]
        # Same physical pool after commit and rollback must default deny.
        with w._engine.begin() as c:
            assert c.execute(text("SELECT count(*) FROM gb_private.ai_chat")).scalar_one()==0
        with pools["account"].transaction() as c:
            assert c.execute(text("SELECT count(*) FROM gb_private.broker_accounts")).scalar_one()==0
        try:
            with pools["account"].transaction() as c:c.execute(text("SELECT * FROM gb_private.ai_chat"))
            raise AssertionError("Account admin read private chat")
        except DBAPIError:pass
        instrument=uuid.uuid4()
        with pools["ingest"].transaction() as c:
            c.execute(text("INSERT INTO gb_market.instruments VALUES(:i,'NSE','fixture','TEST',NULL)"),{"i":instrument})
        with pools["reader"].transaction() as c:
            assert c.execute(text("SELECT instrument_id FROM gb_market.instruments")).scalar_one()==instrument
        try:
            with pools["reader"].transaction() as c:c.execute(text("DELETE FROM gb_market.instruments"))
            raise AssertionError("Reader write accepted")
        except DBAPIError:pass
        exercise_observed_orders(pools,u,v)
        from pg_workspace_ci import exercise_workspace
        exercise_workspace(pools,directory)
        # Isolate the market suite from prior suites' deliberate login-throttling tests.
        # This runner is restricted to a disposable CI database; production limits are unchanged.
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_market_ci import exercise_market
        exercise_market(pools,Path(tmp.name))
        from pg_index_minutes_ci import exercise_minutes
        exercise_minutes(pools,Path(tmp.name))
        # Earlier HTTP suites intentionally exercise login throttling and
        # repeated sign-ins. The browser suite gets its own quota on this
        # disposable cluster only; production rate limits are unchanged.
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_workspace_browser import exercise_browser
        exercise_browser(pools,directory,Path(tmp.name))
        print("POSTGRES RUNTIME PASS: five real service logins, RLS commit/rollback reset, account isolation, reader denied write",flush=True)
    finally:
        for pool in pools.values():pool.dispose()
        tmp.cleanup()

if __name__=="__main__":main()
