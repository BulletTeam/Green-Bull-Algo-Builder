"""Disposable PG18 proof for fixture-only durable multicase planning.

A separate database and role are created and removed by this CI fixture.
No gb_core/gb_market tables, production roles or migrations are changed.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from threading import Barrier
from uuid import UUID,uuid4
import json
import os
import subprocess
import sys
import psycopg
from sqlalchemy import URL,create_engine,text
from sqlalchemy.exc import DBAPIError

from gb_backend.execution.multicase_rehearsal_store import (
    FIXTURE_DATABASE,FIXTURE_ROLE,RehearsalBinding,RehearsalStore,RehearsalConflict
)
from gb_backend.execution.multicase_model_rehearsal import _canonical,_digest
from test_multicase_model_rehearsal import MulticaseModelRehearsalTests

DDL=(
    "CREATE SCHEMA gb_fixture",
    """CREATE TABLE gb_fixture.rehearsal_runs (
        owner_id uuid NOT NULL,run_id uuid NOT NULL UNIQUE,account_id uuid NOT NULL,strategy_id uuid NOT NULL,
        strategy_revision text NOT NULL CHECK(strategy_revision ~ '^[0-9a-f]{64}$'),
        scope_sha256 text NOT NULL CHECK(scope_sha256 ~ '^[0-9a-f]{64}$'),scope text NOT NULL CHECK(jsonb_typeof(scope::jsonb)='object'),
        version integer NOT NULL DEFAULT 0 CHECK(version BETWEEN 0 AND 4096),
        op_count integer NOT NULL DEFAULT 0 CHECK(op_count BETWEEN 0 AND 4096),
        journal_sha256 text NOT NULL CHECK(journal_sha256 ~ '^[0-9a-f]{64}$'),
        chain_sha256 text NOT NULL CHECK(chain_sha256 ~ '^[0-9a-f]{64}$'),PRIMARY KEY(owner_id,run_id))""",
    """CREATE TABLE gb_fixture.rehearsal_commands (
        owner_id uuid NOT NULL,run_id uuid NOT NULL,command_id uuid NOT NULL,version integer NOT NULL CHECK(version BETWEEN 1 AND 4096),
        command_sha256 text NOT NULL CHECK(command_sha256 ~ '^[0-9a-f]{64}$'),receipt text NOT NULL CHECK(jsonb_typeof(receipt::jsonb)='object'),
        receipt_sha256 text NOT NULL CHECK(receipt_sha256 ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY(owner_id,run_id,command_id),UNIQUE(owner_id,run_id,version),
        FOREIGN KEY(owner_id,run_id) REFERENCES gb_fixture.rehearsal_runs(owner_id,run_id))""",
    """CREATE TABLE gb_fixture.rehearsal_operations (
        owner_id uuid NOT NULL,run_id uuid NOT NULL,ordinal integer NOT NULL CHECK(ordinal BETWEEN 1 AND 4096),
        command_id uuid NOT NULL,operation text NOT NULL CHECK(jsonb_typeof(operation::jsonb)='object'),
        operation_sha256 text NOT NULL CHECK(operation_sha256 ~ '^[0-9a-f]{64}$'),
        prior_chain_sha256 text NOT NULL CHECK(prior_chain_sha256 ~ '^[0-9a-f]{64}$'),
        chain_sha256 text NOT NULL CHECK(chain_sha256 ~ '^[0-9a-f]{64}$'),
        intent_ref uuid,event_ref uuid,
        CHECK((operation::jsonb->>'kind'='reserve')=(intent_ref IS NOT NULL)),
        CHECK(intent_ref IS NULL OR intent_ref::text=operation::jsonb->>'request_id'),
        CHECK((operation::jsonb->>'kind'='transition')=(event_ref IS NOT NULL)),
        CHECK(event_ref IS NULL OR event_ref::text=operation::jsonb->'event'->>'event_id'),
        PRIMARY KEY(owner_id,run_id,ordinal),UNIQUE(owner_id,run_id,intent_ref),UNIQUE(owner_id,run_id,event_ref),
        FOREIGN KEY(owner_id,run_id,command_id) REFERENCES gb_fixture.rehearsal_commands(owner_id,run_id,command_id))""",
)


def exercise_multicase_rehearsal(password,port):
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable rehearsal cluster required")
    args=dict(host="127.0.0.1",port=port,user="gb_admin",password=password)
    with psycopg.connect(dbname="postgres",autocommit=True,**args) as admin:
        assert 180000<=int(admin.execute("SHOW server_version_num").fetchone()[0])<190000
        # Never reuse an existing database or role. CREATE fails on collision;
        # cleanup only objects this fixture successfully created.
        admin.execute("CREATE ROLE "+FIXTURE_ROLE+" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
        created_db=False
        try:
            admin.execute("CREATE DATABASE "+FIXTURE_DATABASE);created_db=True
            _exercise(args)
        finally:
            if created_db:admin.execute("DROP DATABASE "+FIXTURE_DATABASE+" WITH (FORCE)")
            admin.execute("DROP ROLE "+FIXTURE_ROLE)


def _exercise(args):
    url=URL.create("postgresql+psycopg",username=args["user"],password=args["password"],
                   host=args["host"],port=args["port"],database=FIXTURE_DATABASE)
    def engine():return create_engine(url,pool_size=4,max_overflow=0,hide_parameters=True)
    db=engine()
    try:
        with db.begin() as c:
            for statement in DDL:c.execute(text(statement))
            c.execute(text("GRANT USAGE ON SCHEMA gb_fixture TO "+FIXTURE_ROLE))
            c.execute(text("GRANT SELECT,INSERT ON ALL TABLES IN SCHEMA gb_fixture TO "+FIXTURE_ROLE))
            c.execute(text("GRANT UPDATE(version,op_count,journal_sha256,chain_sha256) ON gb_fixture.rehearsal_runs TO "+FIXTURE_ROLE))
            for table in ("rehearsal_runs","rehearsal_commands","rehearsal_operations"):
                c.execute(text(f"ALTER TABLE gb_fixture.{table} ENABLE ROW LEVEL SECURITY"))
                c.execute(text(f"ALTER TABLE gb_fixture.{table} FORCE ROW LEVEL SECURITY"))
                c.execute(text(f"""CREATE POLICY fixture_owner ON gb_fixture.{table} TO {FIXTURE_ROLE}
                    USING(owner_id=nullif(current_setting('gb.rehearsal_owner',true),'')::uuid)
                    WITH CHECK(owner_id=nullif(current_setting('gb.rehearsal_owner',true),'')::uuid)"""))
        fixture=MulticaseModelRehearsalTests();fixture.setUp()
        binding=RehearsalBinding.from_scope(fixture.scope);store=RehearsalStore(binding)

        @contextmanager
        def tx(owner=binding.owner):
            with db.begin() as c:
                c.execute(text("SET LOCAL ROLE "+FIXTURE_ROLE))
                c.execute(text("SELECT set_config('gb.rehearsal_owner',:u,true)"),{"u":str(owner)})
                yield c

        def apply(version,kind,payload,command=None):
            with tx() as c:
                return store.apply(c,command_id=command or uuid4(),expected_version=version,kind=kind,payload=payload)

        def raw_event(event):
            return {k:str(v) if isinstance(v,UUID) else v for k,v in vars(event).items()}

        with tx() as c:
            assert store.create(c,fixture.scope)["version"]==0
            assert store.create(c,fixture.scope)["version"]==0
        with db.begin() as c:
            try:store.read(c)
            except RehearsalConflict:pass
            else:raise AssertionError("privileged non-fixture connection accepted")
        foreign=uuid4()
        with tx(foreign) as c:
            assert c.execute(text("SELECT count(*) FROM gb_fixture.rehearsal_runs")).scalar_one()==0
            try:store.read(c)
            except RehearsalConflict:pass
            else:raise AssertionError("foreign owner scope accepted")
        wrong=deepcopy(fixture.scope);wrong["account"]=str(uuid4())
        with tx() as c:
            try:RehearsalStore(RehearsalBinding.from_scope(wrong)).create(c,wrong)
            except RehearsalConflict:pass
            else:raise AssertionError("immutable account scope changed")
        first=fixture.snapshot(1);orders=fixture.orders(first)
        receipt=apply(0,"model",{"snapshot":first});rid=receipt["next_synthetic_step_id"];o=orders[rid]
        # Two real concurrent transactions race one identical command. The
        # loser sees its exact immutable receipt, no second reservation.
        barrier=Barrier(2);same=uuid4()
        def concurrent(command,version,kind,payload):
            barrier.wait(timeout=10)
            try:return apply(version,kind,payload,command)
            except RehearsalConflict as exc:return {"error":str(exc)}
        with ThreadPoolExecutor(max_workers=2) as executor:
            a=executor.submit(concurrent,same,1,"reserve",{"request_id":rid})
            b=executor.submit(concurrent,same,1,"reserve",{"request_id":rid})
            receipts=[a.result(timeout=20),b.result(timeout=20)]
        assert all("duplicate_command" in r for r in receipts),receipts
        assert sorted(r["duplicate_command"] for r in receipts)==[False,True]
        assert all(r["version"]==2 and r["recorded_step_count"]==1 for r in receipts)
        fill=fixture.event(rid,0,"fill",65,o["price"])
        receipt=apply(2,"event",{"event":raw_event(fill)})
        assert receipt["version"]==3 and receipt["pending_count"]==1
        # Close the process's connection pool and reopen through a new store.
        # No in-memory session or cached model state survives this boundary.
        db.dispose()
        restart=uuid4()
        child=subprocess.run([sys.executable,str(Path(__file__).resolve()),"--restart-fixture"],
            input=json.dumps(dict(owner=str(binding.owner),account=str(binding.account),run_id=str(binding.run_id),
                strategy_id=str(binding.strategy_id),revision=binding.revision,scope_sha256=binding.scope_sha256,
                command_id=str(restart),expected_version=3)),text=True,capture_output=True,timeout=30)
        assert child.returncode==0,child.stderr
        receipt=json.loads(child.stdout)
        assert receipt["version"]==4 and receipt["state"]=="pending_synthetic_reconciliation"
        db=engine();store=RehearsalStore(binding)
        with tx() as c:
            persisted=store.read(c)
            assert persisted==receipt and persisted["next_synthetic_step_id"] is None
        assert apply(3,"restart",{},restart)["duplicate_command"] is True
        with tx() as c:
            try:store.apply(c,command_id=restart,expected_version=3,kind="abort",payload={})
            except RehearsalConflict:pass
            else:raise AssertionError("changed command accepted")
        # Different commands compete at the same immutable version. Only one
        # exact reconcile event can consume it; the other is stale.
        f=fixture.event(rid,2,"reconcile_fill",o["quantity"]-65,o["price"])
        barrier=Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as executor:
            a=executor.submit(concurrent,uuid4(),4,"event",{"event":raw_event(f)})
            b=executor.submit(concurrent,uuid4(),4,"event",{"event":raw_event(f)})
            results=[a.result(timeout=20),b.result(timeout=20)]
        assert sum(r.get("version")==5 for r in results)==1,results
        assert sum(r.get("error")=="fixture version conflict" for r in results)==1,results
        receipt=next(r for r in results if "version" in r)
        def drain(receipt,orders):
            while (rid:=receipt["next_synthetic_step_id"]) is not None:
                order=orders[rid]
                receipt=apply(receipt["version"],"reserve",{"request_id":rid})
                e=fixture.event(rid,0,"fill",order["quantity"],order["price"])
                receipt=apply(receipt["version"],"event",{"event":raw_event(e)})
            assert receipt["state"]=="model_prefix_settled"
            return receipt
        receipt=drain(receipt,orders)
        for offset in range(2,5):
            current=fixture.snapshot(offset)
            receipt=apply(receipt["version"],"model",{"snapshot":current})
            receipt=drain(receipt,fixture.orders(current))
        assert {g["case_index"] for g in receipt["case_states"]}=={0,2}
        assert {x["model_transition"] for g in receipt["case_states"] for x in g["legs"]}=={"initial","roll","reentry"}
        assert receipt["account_risk_handoff_required"] and not receipt["account_risk_verified"]
        assert not receipt["execution_eligible"] and not receipt["live_orders_enabled"]
        receipt=apply(receipt["version"],"abort",{})
        assert receipt["state"]=="abort_latched" and receipt["next_synthetic_step_id"] is None
        # Rollback a valid no-op CAS: no command/head/operations survive.
        try:
            with tx() as c:
                assert store.apply(c,command_id=uuid4(),expected_version=receipt["version"],kind="abort",payload={})["version"]==receipt["version"]+1
                raise RuntimeError("fixture rollback")
        except RuntimeError:pass
        with tx() as c:
            assert store.read(c)==receipt
            assert c.execute(text("SELECT count(*) FROM gb_fixture.rehearsal_commands")).scalar_one()==receipt["version"]
            # Independent database uniqueness fence for synthetic intent
            # refs, even if a fixture caller bypassed the pure reducer.
            try:
                with c.begin_nested():
                    c.execute(text("""INSERT INTO gb_fixture.rehearsal_operations
                       (owner_id,run_id,ordinal,command_id,operation,operation_sha256,prior_chain_sha256,chain_sha256,intent_ref,event_ref)
                       SELECT owner_id,run_id,ordinal+1000,command_id,operation,operation_sha256,prior_chain_sha256,chain_sha256,intent_ref,event_ref
                       FROM gb_fixture.rehearsal_operations WHERE intent_ref IS NOT NULL LIMIT 1"""))
            except DBAPIError:pass
            else:raise AssertionError("duplicate synthetic intent ref accepted")
            # All journal operations and immutable scope remain append-only.
            for sql in ("DELETE FROM gb_fixture.rehearsal_operations",
                        "UPDATE gb_fixture.rehearsal_commands SET receipt='{}'",
                        "UPDATE gb_fixture.rehearsal_runs SET scope='{}'"):
                try:
                    with c.begin_nested():c.execute(text(sql))
                except DBAPIError:pass
                else:raise AssertionError("fixture immutable evidence changed")
        # A command ref reassignment is caught by the hash chain even if
        # the operation payload itself was left untouched.
        try:
            with db.begin() as c:
                c.execute(text("""UPDATE gb_fixture.rehearsal_operations SET command_id=
                    (SELECT command_id FROM gb_fixture.rehearsal_commands ORDER BY version DESC LIMIT 1)
                    WHERE ordinal=1"""))
                c.execute(text("SET LOCAL ROLE "+FIXTURE_ROLE))
                c.execute(text("SELECT set_config('gb.rehearsal_owner',:u,true)"),{"u":str(binding.owner)})
                try:store.read(c)
                except RehearsalConflict as exc:
                    assert str(exc)=="fixture journal chain mismatch"
                    raise RuntimeError("fixture reassignment rolled back")
                else:raise AssertionError("changed command identity accepted")
        except RuntimeError as exc:assert str(exc)=="fixture reassignment rolled back"
        # Even a privileged isolated edit recomputing the receipt digest
        # cannot relabel a retry's non-authority flags as actual Live.
        try:
            with db.begin() as c:
                old=json.loads(c.execute(text("SELECT receipt FROM gb_fixture.rehearsal_commands WHERE command_id=:id"),
                                         {"id":restart}).scalar_one())
                old["live_orders_enabled"]=True
                c.execute(text("UPDATE gb_fixture.rehearsal_commands SET receipt=:raw,receipt_sha256=:sha WHERE command_id=:id"),
                          {"raw":_canonical(old),"sha":_digest(old),"id":restart})
                c.execute(text("SET LOCAL ROLE "+FIXTURE_ROLE))
                c.execute(text("SELECT set_config('gb.rehearsal_owner',:u,true)"),{"u":str(binding.owner)})
                try:store.apply(c,command_id=restart,expected_version=3,kind="restart",payload={})
                except RehearsalConflict as exc:
                    assert str(exc)=="fixture prior receipt mismatch"
                    raise RuntimeError("fixture authority tamper rolled back")
                else:raise AssertionError("forged retry authority accepted")
        except RuntimeError as exc:assert str(exc)=="fixture authority tamper rolled back"
        # Privileged isolated test corruption is rolled back. The adapter
        # checks exact canonical text and the append-only hash chain on read.
        try:
            with db.begin() as c:
                c.execute(text("UPDATE gb_fixture.rehearsal_operations SET operation='{}' WHERE ordinal=1"))
                c.execute(text("SET LOCAL ROLE "+FIXTURE_ROLE))
                c.execute(text("SELECT set_config('gb.rehearsal_owner',:u,true)"),{"u":str(binding.owner)})
                try:store.read(c)
                except RehearsalConflict:raise RuntimeError("fixture tamper rolled back")
                else:raise AssertionError("corrupted journal accepted")
        except RuntimeError as exc:assert str(exc)=="fixture tamper rolled back"
        with tx() as c:assert store.read(c)==receipt
        print("PG MULTICASE SYNTHETIC REHEARSAL PASS: pinned owner/account/run/revision, real CAS races, unique intent/event refs, exact canonical text and append-only lineage, independent process restart reconciliation, no duplicate, rollback and abort; no account risk or live authority",flush=True)
    finally:db.dispose()


def _restart_child(password,port):
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable rehearsal cluster required")
    raw=json.loads(sys.stdin.read(8192))
    binding=RehearsalBinding(*(UUID(raw[k]) for k in ("owner","account","run_id","strategy_id")),
                             raw["revision"],raw["scope_sha256"])
    db=create_engine(URL.create("postgresql+psycopg",username="gb_admin",password=password,
                        host="127.0.0.1",port=port,database=FIXTURE_DATABASE),hide_parameters=True)
    try:
        with db.begin() as c:
            c.execute(text("SET LOCAL ROLE "+FIXTURE_ROLE))
            c.execute(text("SELECT set_config('gb.rehearsal_owner',:u,true)"),{"u":str(binding.owner)})
            receipt=RehearsalStore(binding).apply(c,command_id=UUID(raw["command_id"]),
                       expected_version=raw["expected_version"],kind="restart",payload={})
        print(json.dumps(receipt),flush=True)
    finally:db.dispose()


if __name__=="__main__":
    password=os.environ["GB_PG_FIXTURE_PASSWORD"];port=int(os.environ.get("GB_PG_PORT","5433"))
    if sys.argv[1:]==["--restart-fixture"]:_restart_child(password,port)
    elif not sys.argv[1:]:exercise_multicase_rehearsal(password,port)
    else:raise SystemExit("invalid fixture mode")
