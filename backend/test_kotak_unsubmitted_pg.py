"""Actual PG local retirement/claim races. No broker call or send authority."""
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json
from threading import Event
import time
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from desk_auth import Denied
from gb_backend.execution.pg_order_lifecycle import (
    bind_observed_order, live_account_risk_scope, next_pending_live_attempt,
    read_live_attempt,read_live_run_state,read_observed_order,
    register_live_observation_run,request_active_live_stop,
    retire_unsubmitted_entry,stage_live_order_attempt)
from gb_backend.execution.live_dispatch import claim_dispatch,dispatch_state,_dispatch_once


def _denied(fn,code):
    try:fn()
    except Denied as exc:assert str(exc)==code,(str(exc),code)
    else:raise AssertionError("unexpected retirement acceptance")


def _wait_for_owner_lock(conn,pid,started):
    assert started.wait(1.5),"race connection not ready"
    until=time.monotonic()+1
    while time.monotonic()<until:
        if conn.execute(text("""SELECT EXISTS(SELECT 1 FROM pg_locks
                  WHERE pid=:p AND locktype='advisory' AND NOT granted)"""),dict(p=pid[0])).scalar_one():
            return
        time.sleep(.01)
    raise AssertionError("real independent transaction never waited on owner lock")


def _race(w,owner,winner,loser,expected):
    """Sample actual pg_locks: no timing-only claim about concurrent serialization."""
    pid=[];started=Event()
    def contend():
        try:
            with w.workspace(owner) as c:
                pid.append(c.execute(text("SELECT pg_backend_pid()")).scalar_one())
                started.set()
                loser(c)
        except Denied as exc:return str(exc)
        return "accepted"
    with ThreadPoolExecutor(max_workers=1) as pool:
        with w.workspace(owner) as c:
            winner(c)
            future=pool.submit(contend)
            _wait_for_owner_lock(c,pid,started)
        assert future.result(timeout=5)==expected


def exercise_unsubmitted_retirement(pools,race_pool,owner,stranger,account,run,terms,catalog,now,run_args):
    w=pools["workspace"]
    retired,leg=uuid4(),uuid4()
    original=dict(terms[0],reference="GB0123456789ABCDEF18")
    day=dt.date.fromisoformat(original["session_day"])
    with w.workspace(owner) as c:
        baseline=live_account_risk_scope(c,owner,account,run,original["session_day"])
        stage_live_order_attempt(c,owner,run,retired,leg,0,original,catalog)
        assert read_live_run_state(c,owner,run)["pending_bindings"]==[str(retired)]
        _denied(lambda:live_account_risk_scope(c,owner,account,run,original["session_day"]),
                "account_pending_reconciliation")
        _denied(lambda:retire_unsubmitted_entry(c,owner,retired,now),"unsubmitted_retirement_scope")
    def retire_first(c):
        stopped=request_active_live_stop(c,owner,run,now)
        assert stopped["stop_requested"] and not stopped["worker_acknowledged"]
        assert retire_unsubmitted_entry(c,owner,retired,now)["state"]=="local_never_dispatched"
    _race(race_pool,owner,retire_first,lambda c:claim_dispatch(c,owner,retired,uuid4(),now),
          "dispatch_locally_retired")
    wire=Mock(side_effect=AssertionError("no external transport permitted"))
    _denied(lambda:_dispatch_once(w.workspace,owner,retired,wire,lambda:now),"dispatch_locally_retired")
    wire.assert_not_called()
    w.dispose()
    with w.workspace(owner) as c:
        state=read_live_run_state(c,owner,run)
        assert state["local_retired_bindings"]==[str(retired)] and not state["pending_bindings"]
        assert state["recorded_attempts"]==3 and state["dispatch_states"][str(retired)]=="local_never_dispatched"
        assert len(state["legs"])==2 and len(state["markers"])==2
        assert {x["entry_side"]:x["remaining_quantity"] for x in state["legs"]}=={"buy":50,"sell":50}
        assert live_account_risk_scope(c,owner,account,run,original["session_day"])==baseline
        assert read_live_attempt(c,owner,retired)["terms"]==original
        assert next_pending_live_attempt(c,owner,day) is None
        assert dispatch_state(c,owner,retired)["state"]=="local_never_dispatched"
        assert retire_unsubmitted_entry(c,owner,retired,now)["state"]=="local_never_dispatched"
        _denied(lambda:read_observed_order(c,owner,retired),"not_found")
        _denied(lambda:bind_observed_order(c,owner,account,retired,dict(original,order_id="LOCAL-NO-WIRE"),expected_provider="kotak"),
                "dispatch_locally_retired")
        for table,field in (("broker_dispatch_claims","attempt_id"),("broker_dispatch_outcomes","attempt_id"),
                            ("broker_order_bindings","binding_id"),("broker_order_observations","binding_id")):
            assert c.execute(text(f"SELECT count(*) FROM gb_private.{table} WHERE owner_id=:u AND {field}=:a"),
                             dict(u=owner,a=retired)).scalar_one()==0
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_unsubmitted_attempts WHERE owner_id=:u AND attempt_id=:a"),
                         dict(u=owner,a=retired)).scalar_one()==1
        # Even trusted direct SQL cannot bypass the same owner lock or bind an
        # alternate ID to the retired immutable original reference.
        attempts=[
            ("INSERT INTO gb_private.broker_dispatch_claims(owner_id,attempt_id,claim_id) VALUES(:u,:a,:id)",
             dict(u=owner,a=retired,id=uuid4())),
        ]
        for binding in (retired,uuid4()):
            attempts.append(("""INSERT INTO gb_private.broker_order_bindings(owner_id,binding_id,account_id,provider,
                session_day,broker_order_id,order_reference,terms)
                VALUES(:u,:a,:account,'kotak',CAST(:day AS date),'LOCAL-NO-WIRE',:ref,CAST(:t AS jsonb))""",
                dict(u=owner,a=binding,account=account,day=original["session_day"],ref=original["reference"],
                     t=json.dumps(dict(original,order_id="LOCAL-NO-WIRE")))))
        for statement,params in attempts:
            try:
                with c.begin_nested():c.execute(text(statement),params)
            except DBAPIError as exc:assert exc.orig.sqlstate=="GB015",str(exc)
            else:raise AssertionError("direct SQL bypass accepted")
        try:
            with c.begin_nested():c.execute(text("DELETE FROM gb_private.broker_unsubmitted_attempts"))
        except DBAPIError as exc:assert exc.orig.sqlstate=="42501"
        else:raise AssertionError("local retirement was deletable")
    with w.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_unsubmitted_attempts")).scalar_one()==0
        _denied(lambda:retire_unsubmitted_entry(c,stranger,retired,now),"not_found")

    # Mirror the race using an independent actual PG owner/run, so the
    # intentionally unresolved committed claim cannot contaminate either
    # the original account basis or existing fake-wire counts.
    race_owner,race_data,race_account,race_run,race_attempt,race_leg=(uuid4() for _ in range(6))
    with pools["identity"].transaction() as c:
        c.execute(text("""INSERT INTO gb_identity.users(uid,username,password_hash,password_salt,password_iterations,role)
            VALUES(:u,'ci_kotak_retire_race',:h,:s,600000,'trader')"""),
            dict(u=race_owner,h=bytes(32),s=bytes(32)))
    with pools["account"].transaction() as c:
        for aid,provider,label in ((race_data,"groww","CIRETIRERACEDATA"),(race_account,"kotak","CIRETIRERACE")):
            c.execute(text("""INSERT INTO gb_private.broker_accounts
                (owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
                VALUES(:u,:a,:p,:label,:u,clock_timestamp())"""),
                dict(u=race_owner,a=aid,p=provider,label=label))
    route=dict(run_args["route"],data_account_id=str(race_data),execution_account_id=str(race_account))
    with w.workspace(race_owner) as c:
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
            VALUES(:u,:a,100,20000)"""),dict(u=race_owner,a=race_account))
        register_live_observation_run(c,race_owner,race_run,**dict(run_args,route=route),
            verify_active_execution=lambda conn,actor,aid,provider: conn is c and
                (actor,aid,provider)==(race_owner,race_account,"kotak"))
        stage_live_order_attempt(c,race_owner,race_run,race_attempt,race_leg,0,original,catalog)
    claim=uuid4()
    def loser(c):
        request_active_live_stop(c,race_owner,race_run,now)
        retire_unsubmitted_entry(c,race_owner,race_attempt,now)
    _race(race_pool,race_owner,lambda c:claim_dispatch(c,race_owner,race_attempt,claim,now),loser,
          "unsubmitted_retirement_not_proven")
    with w.workspace(race_owner) as c:
        assert dispatch_state(c,race_owner,race_attempt)["state"]=="unknown"
        assert read_live_run_state(c,race_owner,race_run)["pending_bindings"]==[str(race_attempt)]
        assert next_pending_live_attempt(c,race_owner,day)["attempt_id"]==race_attempt
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_unsubmitted_attempts")).scalar_one()==0
        assert c.execute(text("SELECT claim_id FROM gb_private.broker_dispatch_claims WHERE attempt_id=:a"),
                         dict(a=race_attempt)).scalar_one()==claim
        _denied(lambda:claim_dispatch(c,race_owner,race_attempt,uuid4(),now),"dispatch_already_claimed")
    print("KOTAK UNSUBMITTED PG PASS: both real owner-lock race winners, no wire, no alias binding, "
          "no synthetic broker terminal, two actual fixture residuals and risk preserved, restart and RLS",flush=True)
