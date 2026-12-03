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
