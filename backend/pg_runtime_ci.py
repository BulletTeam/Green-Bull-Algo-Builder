"""Real PostgreSQL integration probe, ONLY for disposable GitHub CI cluster."""
import os
import secrets
import uuid
import tempfile
from pathlib import Path
from pg_provision import provision,verify,credentials,reconcile,DATABASES as required_revisions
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
    # Reserve an original reference to a specific stopped Live run before
    # any transport. All broker evidence here is a disposable fixture.
    from gb_backend.execution.pg_order_lifecycle import (register_live_observation_run,
        stage_live_order_attempt,read_live_run_state,read_live_attempt)
    from pg_paper_checkpoints import read_chart,list_runs
    from routing_preferences import public
    run_id,leg_id,attempt_id,exit_id=uuid.uuid4(),uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
    route=dict(public(dict(data_mode="own",data_account_id=account,backup_account_id=None,
        execution_account_id=account,revision=1)),source_role="primary",scope="saved_default",
        providers={"data_account_id":"groww","execution_account_id":"groww"})
    import hashlib,json
    review_settings=dict(general=dict(tf=1,sqoff="15:20",lots=99),
        cases=[dict(name="Actual fill fixture",action="BUY",opt="CE",entry=[],exit=[],
                   time_stop=5,sl=dict(mode="pct",val=10),tp=dict(mode="pct",val=10))])
    review_revision=hashlib.sha256(json.dumps(review_settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    run_args=dict(strategy_id=uuid.uuid4(),strategy_revision=review_revision,dataset_digest="b"*64,
                  instrument="N50",name="actual evidence fixture",route=route,session_day="2026-12-03")
    original=dict(reference="GBRUNFIXTURE1",symbol="NIFTYTEST",exchange="NSE",segment="FNO",product="MIS",
                  side="buy",quantity=4,limit_price="100",session_day="2026-12-03")
    catalog={"NSE-NIFTY":dict(exchange="NSE",segment="CASH",exchange_token="1",
        trading_symbol="NIFTY",groww_symbol="NSE-NIFTY",instrument_type="INDEX"),
        "NSE-NIFTYTEST":dict(exchange="NSE",segment="FNO",exchange_token="2",
        trading_symbol="NIFTYTEST",groww_symbol="NSE-NIFTYTEST",instrument_type="CE",
        underlying_symbol_raw="NIFTY",underlying_exchange_token_raw="1",expiry_date_raw="2026-12-10",
        strike_price_raw="25000",lot_size_raw="1",tick_size_raw="0.05")}
    with w.workspace(u) as c:
        registered=register_live_observation_run(c,u,run_id,**run_args)
        assert register_live_observation_run(c,u,run_id,**run_args)==registered
        staged=stage_live_order_attempt(c,u,run_id,attempt_id,leg_id,0,original,catalog)
        assert stage_live_order_attempt(c,u,run_id,attempt_id,leg_id,0,original,catalog)==staged
        assert read_live_run_state(c,u,run_id)["pending_bindings"]==[str(attempt_id)]
        chart=read_chart(c,u,run_id)
        assert chart["execution_mode"]=="live" and chart["markers"]==[] and chart["bars"]==[]
        assert any(x["run_id"]==str(run_id) and x["execution_mode"]=="live" for x in list_runs(c,u)["items"])
        try:stage_live_order_attempt(c,u,run_id,attempt_id,leg_id,0,dict(original,quantity=5),catalog)
        except ValueError:pass
        else:raise AssertionError("changed attempt accepted")
        try:stage_live_order_attempt(c,u,run_id,exit_id,leg_id,1,
            dict(original,reference="GBRUNFIXTURE2",side="sell",quantity=2),catalog)
        except ValueError as exc:assert "awaiting reconciliation" in str(exc)
        else:raise AssertionError("exit staged before confirmed entry")
    from gb_backend.execution.live_dispatch import (_dispatch_once,claim_dispatch,dispatch_state,
        record_dispatch_outcome,submit_reserved_live_attempt)
    # Existing risk policy blocks claiming until explicitly configured.
    with w.workspace(u) as c:
        try:claim_dispatch(c,u,attempt_id,uuid.uuid4(),stamp)
        except Denied as exc:assert str(exc)=="risk_limits_unconfigured"
        else:raise AssertionError("unconfigured dispatch risk accepted")
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
            VALUES(:u,:a,10,10000)"""),dict(u=u,a=account))
    # Active lifecycle is distinct from the retained observation ledger.
    from gb_backend.execution.pg_order_lifecycle import require_active_live_run,request_active_live_stop
    with w.workspace(u) as c:
        save=c.begin_nested();active_id=uuid.uuid4()
        active=register_live_observation_run(c,u,active_id,**run_args,active=True)
        assert active["source"]=="live_supervisor"
        assert require_active_live_run(c,u,active_id)["status"]=="running"
        from gb_backend.execution.pg_order_lifecycle import live_account_risk_scope
        from gb_backend.execution.execution_safety import live_policy
        # All account references, not only those belonging to the active run,
        # must be settled before new risk can be authorized.
        try:live_account_risk_scope(c,u,account,active_id,run_args["session_day"])
        except Denied as exc:assert str(exc)=="account_pending_reconciliation"
        else:raise AssertionError("unresolved account order escaped risk scope")
        try:require_active_live_run(c,u,run_id)
        except Denied as exc:assert str(exc)=="live_run_not_active"
        else:raise AssertionError("observation run granted active scope")
        try:register_live_observation_run(c,u,uuid.uuid4(),**run_args,active=True)
        except Denied as exc:assert str(exc)=="live_account_already_running"
        else:raise AssertionError("duplicate active account accepted")
        stopped=request_active_live_stop(c,u,active_id,stamp)
        assert stopped["checkpoint_status"]=="stopped" and stopped["worker_acknowledged"]
        try:require_active_live_run(c,u,active_id)
        except Denied:pass
        else:raise AssertionError("stopped active run authorized")
        save.rollback()
    send_calls=[]
    def lost_response(owner,mid,expected):
        assert (owner,mid,expected)==(u,account,original)
        # The claim must be visible on a separate transaction BEFORE adapter I/O.
        with w.workspace(u) as c:
            assert dispatch_state(c,u,attempt_id)["state"]=="unknown"
        send_calls.append(expected)
        raise TimeoutError("fixture lost acknowledgement")
    try:submit_reserved_live_attempt(w.workspace,u,attempt_id,lost_response,lambda:stamp)
    except Denied:pass
    else:raise AssertionError("live gate opened")
    assert not send_calls
    from unittest.mock import patch
    from datetime import timedelta
    transport_start=stamp
    # Wall-clock reordering cannot contaminate the monotonic elapsed measurement.
    transport_return=stamp-timedelta(seconds=1)
    with patch("gb_backend.execution.live_dispatch._sample_adapter_clock",
               side_effect=[(transport_start,1000000),(transport_return,15123456)]):
        assert _dispatch_once(w.workspace,u,attempt_id,lost_response,lambda:stamp)["state"]=="unknown"
    with w.workspace(u) as c:
        saved_timing=c.execute(text("""SELECT adapter_started_at,adapter_returned_at,adapter_elapsed_us
            FROM gb_private.broker_dispatch_outcomes WHERE attempt_id=:a"""),{"a":attempt_id}).one()
        assert saved_timing==(transport_start,transport_return,14123)
    try:_dispatch_once(w.workspace,u,attempt_id,lost_response,lambda:stamp)
    except Denied:pass
    else:raise AssertionError("duplicate submission allowed")
    assert len(send_calls)==1
    with w.workspace(u) as c:
        assert read_live_run_state(c,u,run_id)["dispatch_states"]=={str(attempt_id):"unknown"}
        assert read_live_run_state(c,u,run_id)["markers"]==[]
    run_terms=execution_binding(dict(original,order_id="ACTUALFIXTURE"))
    actual=dict(observation(2,"CANCELLED",4),order_binding=run_terms,
        reference=run_terms["reference"],order_id=run_terms["order_id"],
        fills=[dict(fill_id="RUNFILL",exchange_trade_id="RUNTRADE",exchange_order_id="RUNEX",
                    quantity=2,price="99",timestamp=stamp.isoformat())])
    def run_transport(owner,mid,expected):
        assert (owner,mid,expected)==(u,account,original)
        return actual
    host.read_bound_groww_order_execution=run_transport
    host.recover_groww_order_observation=lambda *args:GrowwMixin.recover_groww_order_observation(host,*args)
    try:GrowwMixin.bind_groww_order_observation(host,u,account,uuid.uuid4(),run_terms)
    except ValueError:pass
    else:raise AssertionError("reserved reference attached to another binding")
    result=GrowwMixin.recover_groww_run_attempt(host,u,attempt_id)
    assert result["version"]==1 and result["observation"]["filled_quantity"]==2
    assert GrowwMixin.recover_groww_run_attempt(host,u,attempt_id)==result
    with w.workspace(u) as c:
        state=read_live_run_state(c,u,run_id)
        assert state["state"]=="open" and state["legs"][0]["remaining_quantity"]==2
        assert state["recorded_attempts"]==1 and not state["execution_eligible"]
        # Shared Builder evaluator starts from actual average 99 and two
        # filled units, not the requested 4 at 100 or configured 99 lots.
        import sys
        builder=str(Path(__file__).resolve().parents[1]/"builder")
        if builder not in sys.path:sys.path.insert(0,builder)
        import algo_builder as gb
        from gb_backend.execution.pg_order_lifecycle import review_confirmed_single_leg_exit
        leg=state["legs"][0];contract=leg["contract_identity"]
        from groww_paper_candles import IST
        minute=(stamp.astimezone(IST).date()-datetime(1970,1,1).date()).days*1440+601
        def review(bars,**kw):
            return review_confirmed_single_leg_exit(c,u,run_id,leg_id,engine=gb,
                settings=review_settings,contract=contract,bars=bars,
                now=kw.pop("now",stamp+timedelta(minutes=5)),**kw)
        complete=[(minute+i,100.,108.,99.,108.) for i in range(4)]
        triggered=complete[:-1]+[(minute+3,100.,109.,99.,108.)]
        assert review(complete[:1],now=stamp+timedelta(minutes=2))["state"]=="broker_evidence_after_review"
        decision=review(triggered)
        assert decision["state"]=="exit_signal_review" and decision["quantity"]==2,decision
        assert decision["side"]=="sell" and decision["entry_price"]==99
        assert abs(decision["target"]-108.9)<1e-8 and not decision["live_orders_enabled"]
        waiting=review(complete)
        assert waiting["state"]=="awaiting_exit_signal" and waiting["quantity"]==0
        timeout=review(complete+[(minute+4,100.,108.,99.,108.)],now=stamp+timedelta(minutes=6))
        assert (timeout["reason"],timeout["trigger_minute"])==("Time Stop",minute+4),timeout
        assert review([])["state"]=="incomplete_post_fill_bars"
        assert read_live_run_state(c,u,run_id)==state
        # The trusted single-leg coordinator consumes the actual shared review,
        # reserves the exact residual with independent limit evidence and never sends.
        from gb_backend.execution.basket_close_coordination import reserve_single_leg_close
        save_single=c.begin_nested()
        review_now=stamp+timedelta(minutes=5)
        def reserve_single(evidence):
            return reserve_single_leg_close(c,u,run_id,leg_id,engine=gb,
                settings=review_settings,contract=contract,bars=triggered,now=review_now,
                limit_evidence=evidence,catalog=catalog)
        assert reserve_single({})["state"]=="fresh_execution_limit_required"
        limit=dict(account_id=str(account),contract=contract,side="sell",quantity=2,
                   limit_price="110",observed_at=review_now)
        reserved=reserve_single(limit)
        assert reserved["state"]=="reserved_for_review" and reserved["terms"]["quantity"]==2
        assert reserved["terms"]["limit_price"]=="110" and not reserved["live_orders_enabled"]
        assert reserve_single(limit)["state"]=="pending_reconciliation"
        assert read_live_run_state(c,u,run_id)["legs"][0]["remaining_quantity"]==2
        save_single.rollback()
        assert read_live_run_state(c,u,run_id)==state
        # Immutable designated target reservations, not inferred target hits.
        from gb_backend.execution.pg_order_lifecycle import bind_observed_order
        save_target=c.begin_nested()
        target_id=uuid.uuid4()
        target_terms=dict(original,reference="GBTARGETFIX1",side="sell",quantity=1,limit_price="110")
        target=stage_live_order_attempt(c,u,run_id,target_id,leg_id,1,target_terms,catalog,
            target_tag="T1",target_quantity=1)
        assert target==stage_live_order_attempt(c,u,run_id,target_id,leg_id,1,target_terms,catalog,
            target_tag="T1",target_quantity=1)
        try:stage_live_order_attempt(c,u,run_id,target_id,leg_id,1,target_terms,catalog,
            target_tag="T2",target_quantity=1)
        except ValueError as exc:assert "identity conflict" in str(exc)
        else:raise AssertionError("target attribution changed")
        leg_target=read_live_run_state(c,u,run_id)["legs"][0]
        assert leg_target["target_progress"]["T1"]==dict(planned_quantity=1,
            confirmed_filled_quantity=0,pending=True,remaining_quantity=1,complete=False)
        binding=execution_binding(dict(target_terms,order_id="TARGETFIXTURE"))
        bind_observed_order(c,u,account,target_id,binding)
        target_obs=dict(actual,order_binding=binding,reference=binding["reference"],order_id=binding["order_id"],
            quantity=1,filled_quantity=1,remaining_quantity=0,filled_notional="110",
            broker_status="COMPLETED",state="filled",fills=[dict(fill_id="TARGETFILL1",
            exchange_trade_id="TARGETTRADE1",exchange_order_id="TARGETEX",quantity=1,price="110",
            timestamp=(stamp+timedelta(minutes=1)).isoformat())])
        record_observed_order(c,u,target_id,account,target_obs)
        leg_target=read_live_run_state(c,u,run_id)["legs"][0]
        assert leg_target["remaining_quantity"]==1 and leg_target["realized_gross"]=="11"
        assert leg_target["target_progress"]["T1"]==dict(planned_quantity=1,
            confirmed_filled_quantity=1,pending=False,remaining_quantity=0,complete=True)
        assert leg_target["exit_attempts"][0]["target_tag"]=="T1"
        for tag,expected_error in (("T1","target quantity exceeded"),("T2","retain one runner")):
            try:stage_live_order_attempt(c,u,run_id,uuid.uuid4(),leg_id,2,
                dict(target_terms,reference="GBTARGETFIX2"),catalog,target_tag=tag,target_quantity=1)
            except ValueError as exc:assert expected_error in str(exc)
            else:raise AssertionError("overallocated target accepted")
        save_target.rollback()
        assert read_live_run_state(c,u,run_id)==state
        chart=read_chart(c,u,run_id)
        assert len(chart["markers"])==1 and chart["markers"][0]["source"]=="groww_order_trade_observation"
        assert chart["markers"][0]["premium"]=="99" and chart["markers"][0]["quantity"]==2
        assert chart["markers"][0]["time_ms"]==int(stamp.timestamp()*1000)
        from gb_backend.execution.pg_order_lifecycle import live_run_payoff_basis
        bar=dict(start_ms=int(stamp.timestamp()*1000),close=24000.)
        basis=live_run_payoff_basis(state,[bar])
        assert basis["state"]=="scenario_available" and basis["legs"][0]["qty"]==2
        assert basis["legs"][0]["premium"]=="99" and basis["legs"][0]["expiry"]=="2026-12-10"
        assert basis["legs"][0]["T_days"]>7 and basis["anchor_ms"]==bar["start_ms"]+60000
        assert live_run_payoff_basis(state,[dict(bar,start_ms=bar["start_ms"]-60000)])["state"]=="spot_precedes_fill"
        assert live_run_payoff_basis(state,[])["state"]=="spot_unavailable"
        try:stage_live_order_attempt(c,u,run_id,exit_id,leg_id,1,
            dict(original,reference="GBRUNFIXTURE2",side="sell",quantity=3,limit_price="110"),catalog)
        except ValueError as exc:assert "over-exit" in str(exc)
        else:raise AssertionError("exit exceeded confirmed entry quantity")
        stage_live_order_attempt(c,u,run_id,exit_id,leg_id,1,
            dict(original,reference="GBRUNFIXTURE2",side="sell",quantity=2,limit_price="110"),catalog)
        state=read_live_run_state(c,u,run_id)
        assert state["state"]=="awaiting_reconciliation" and state["pending_bindings"]==[str(exit_id)]
        assert state["legs"][0]["remaining_quantity"]==2 and len(state["markers"])==1
        assert live_run_payoff_basis(state,[bar])["state"]=="pending_reconciliation"
        try:stage_live_order_attempt(c,u,run_id,uuid.uuid4(),leg_id,2,
            dict(original,reference="GBRUNFIXTURE3",side="sell",quantity=1,limit_price="110"),catalog)
        except ValueError as exc:assert "awaiting reconciliation" in str(exc)
        else:raise AssertionError("second exit staged before prior exit settled")
    from contextlib import contextmanager
    @contextmanager
    def authenticated(token):
        owner={"owner":u,"other":v}[token]
        with w.workspace(owner) as c:yield c,owner
    host.workspace=authenticated
    host.recover_groww_run_attempt=lambda *args:GrowwMixin.recover_groww_run_attempt(host,*args)
    host.observe_groww_order=lambda *args:GrowwMixin.observe_groww_order(host,*args)
    host.reconcile_saved_live_attempt=lambda *args:GrowwMixin.reconcile_saved_live_attempt(host,*args)
    closing=dict(original,reference="GBRUNFIXTURE2",side="sell",quantity=2,limit_price="110")
    closing_terms=execution_binding(dict(closing,order_id="FIXTURERUNEXIT"))
    ack=dict(reference=closing["reference"],order_id=closing_terms["order_id"],broker_status="OPEN",
             state="awaiting_reconciliation",confirmed_fill=False,execution_eligible=False)
    def accept_fixture(owner,mid,expected):
        assert (owner,mid,expected)==(u,account,closing)
        return ack
    assert _dispatch_once(w.workspace,u,exit_id,accept_fixture,lambda:stamp)["state"]=="acknowledged"
    with w.workspace(u) as c:
        assert dispatch_state(c,u,exit_id)["acknowledgement"]==ack
        from gb_backend.execution.pg_order_lifecycle import bind_observed_order
        try:bind_observed_order(c,u,account,exit_id,dict(closing_terms,order_id="WRONGFIXTURE"))
        except ValueError as exc:assert "acknowledgement identity conflict" in str(exc)
        else:raise AssertionError("acknowledged order ID replaced")
        assert read_live_run_state(c,u,run_id)["legs"][0]["remaining_quantity"]==2
        assert read_live_run_state(c,u,run_id)["pending_bindings"]==[str(exit_id)]
    with w.workspace(v) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_dispatch_claims")).scalar_one()==0
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_dispatch_outcomes")).scalar_one()==0
    close_fill=dict(observation(2,"OPEN",5),order_binding=closing_terms,
        reference=closing_terms["reference"],order_id=closing_terms["order_id"],
        quantity=2,filled_quantity=1,remaining_quantity=1,filled_notional="110",
        fills=[dict(fill_id="RUNEXIT1",exchange_trade_id="RUNEXITTRADE1",exchange_order_id="RUNEXITEX",
             quantity=1,price="110",timestamp=(stamp+timedelta(minutes=4)).isoformat())])
    calls=[]
    def close_transport(owner,mid,expected):
        assert (owner,mid)==(u,account)
        assert expected==(closing if not calls else closing_terms)
        calls.append(expected)
        return close_fill
    host.read_bound_groww_order_execution=close_transport
    body=dict(run_id=str(run_id),attempt_id=str(exit_id))
    for token,b in (("other",body),("owner",dict(body,run_id=str(uuid.uuid4()))),
                    ("owner",dict(body,attempt_id=str(attempt_id)))):
        try:GrowwMixin.reconcile_live_run_attempt(host,token,b)
        except Denied:pass
        else:raise AssertionError("unauthorized or terminal reconciliation")
    assert not calls
    # Server-owned recovery selects only durable current-day pending attempts.
    from gb_backend.execution.pg_order_lifecycle import next_pending_live_attempt
    from gb_backend.execution.live_reconciliation import LiveReconciliation
    with w.workspace(u) as c:
        assert next_pending_live_attempt(c,u,stamp.date())==dict(run_id=run_id,attempt_id=exit_id)
        assert next_pending_live_attempt(c,u,stamp.date()+timedelta(days=1)) is None
    with w.workspace(v) as c:
        assert next_pending_live_attempt(c,v,stamp.date()) is None
    host.identity=pools["identity"]
    worker=LiveReconciliation(host,clock=lambda:stamp,owner_page=lambda after:[u] if after!=u else [])
    assert worker.cycle()=="observed"
    assert len(calls)==1
    with w.workspace(u) as c:
        result=read_live_run_state(c,u,run_id)
    assert result["pending_bindings"]==[str(exit_id)] and not result["live_orders_enabled"]
    with w.workspace(u) as c:
        state=read_live_run_state(c,u,run_id)
        assert state["legs"][0]["remaining_quantity"]==1 and state["realized_gross"]=="11"
    # Terminal cancellation with one confirmed fill leaves one unit to close.
    # Exercise this alternate broker outcome in a rolled-back savepoint.
    with w.workspace(u) as c:
        assert review(triggered)["state"]=="pending_reconciliation"
        save=c.begin_nested()
        cancelled=dict(close_fill,broker_status="CANCELLED",state="cancelled",
                       observed_at=(stamp+timedelta(minutes=6)).isoformat())
        record_observed_order(c,u,exit_id,account,cancelled)
        residual=review(complete+[(minute+4,100.,108.,99.,108.)],now=stamp+timedelta(minutes=6))
        assert (residual["entry_quantity"],residual["quantity"],residual["side"])==(2,1,"sell"),residual
        save.rollback()
    close_fill=dict(close_fill,broker_status="COMPLETED",state="filled",filled_quantity=2,
        remaining_quantity=0,filled_notional="220",observed_at=(stamp+timedelta(minutes=6)).isoformat(),
        fills=close_fill["fills"]+[dict(fill_id="RUNEXIT2",exchange_trade_id="RUNEXITTRADE2",
             exchange_order_id="RUNEXITEX",quantity=1,price="110",
             timestamp=(stamp+timedelta(minutes=5)).isoformat())])
    result=GrowwMixin.reconcile_live_run_attempt(host,"owner",body)
    assert result["state"]=="flat" and result["pending_bindings"]==[] and len(calls)==2
    assert worker.cycle()=="idle"
    with w.workspace(u) as c:
        state=read_live_run_state(c,u,run_id)
        assert state["legs"][0]["remaining_quantity"]==0 and state["realized_gross"]=="22"
        chart=read_chart(c,u,run_id)
        assert len(chart["markers"])==3 and chart["chart_spot_available"] is True
        assert chart["chart_spot"]==dict(exchange="NSE",segment="CASH",exchange_token="1",
                                        trading_symbol="NIFTY",groww_symbol="NSE-NIFTY")
        from gb_backend.workspace.charts import ChartsMixin
        from gb_backend.execution.pg_order_lifecycle import live_chart_spot
        from copy import deepcopy
        bad=deepcopy(state);bad["legs"][0]["contract_identity"]["underlying_symbol"]="BANKNIFTY"
        try:live_chart_spot(bad,"N50")
        except ValueError:pass
        else:raise AssertionError("foreign underlying accepted")
        # Exercise exact route/session scope with a fixture credential reader.
        from types import SimpleNamespace
        from groww_paper_candles import IST
        from datetime import datetime
        now=datetime(2026,12,3,10,10,tzinfo=IST)
        fake=SimpleNamespace(groww_sessions=SimpleNamespace(clock=lambda:now))
        def select_route(c,who,mid,revision,role,override):
            assert (who,mid,revision,role,override)==(u,account,1,"primary",None)
            return "FIXTURE",b"envelope",b"issued",SimpleNamespace(access="fixture"),route
        fake._paper_route_selection=select_route
        key,rev,inst,status,ucc,_=ChartsMixin._run_observation_scope(fake,c,u,run_id)
        assert key.owner==u and key.account==account and inst==("NSE","CASH","1")
        fake.groww_sessions.clock=lambda:now+timedelta(days=1)
        try:ChartsMixin._run_observation_scope(fake,c,u,run_id)
        except Denied:pass
        else:raise AssertionError("different day live chart accepted")
        try:stage_live_order_attempt(c,u,run_id,uuid.uuid4(),leg_id,2,
            dict(original,reference="GBRUNFIXTURE3",side="sell",quantity=1,limit_price="110"),catalog)
        except ValueError as exc:assert "over-exit" in str(exc)
        else:raise AssertionError("closed leg exited again")
    # Exercise the existing whole-basket risk evaluator, real PG reservation,
    # exact contract catalog and confirmed residual quantities together. All
    # records are fixture observations; no transport is invoked.
    from gb_backend.execution.basket_close_coordination import reserve_next_basket_close
    with w.workspace(u) as c:
        save=c.begin_nested()
        basket_run,short_leg,long_leg=uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
        basket_settings=dict(general=dict(tf=1,lots=1,size_mode="fixed"),ind={},
            cases=[dict(on=True,entry=[],exit=[],basket=dict(lock_at=20,lock_to=10),
                legs=[dict(action="BUY",opt="PE",sl=dict(mode="none"),tp=dict(mode="none")),
                      dict(action="SELL",opt="CE",sl=dict(mode="none"),tp=dict(mode="none"))])])
        # Use exact lot sizes from the fixture catalog (one unit).
        basket_revision=hashlib.sha256(json.dumps(basket_settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        basket_catalog={**catalog,"NSE-NIFTYPE":{**catalog["NSE-NIFTYTEST"],
            "exchange_token":"3","trading_symbol":"NIFTYPE","groww_symbol":"NSE-NIFTYPE","instrument_type":"PE"}}
        from gb_backend.strategy.pg_strategy_library import save as save_strategy
        saved_basket=save_strategy(c,u,"Confirmed basket review fixture","N50",basket_settings)
        assert saved_basket["snapshot_hash"]==basket_revision
        register_live_observation_run(c,u,basket_run,**dict(run_args,strategy_id=uuid.UUID(saved_basket["strategy_id"]),strategy_revision=basket_revision))
        def observe_fixture(aid,expected,price,quantity,when,status="COMPLETED"):
            binding=execution_binding(dict(expected,order_id="B"+aid.hex[:20]))
            bind_observed_order(c,u,account,aid,binding)
            fills=[dict(fill_id="F"+aid.hex[:20],exchange_trade_id="T"+aid.hex[:20],
                exchange_order_id="E"+aid.hex[:20],quantity=quantity,price=str(price),timestamp=when.isoformat())] if quantity else []
            obs=dict(actual,order_binding=binding,reference=binding["reference"],order_id=binding["order_id"],
                quantity=expected["quantity"],filled_quantity=quantity,remaining_quantity=expected["quantity"]-quantity,
                filled_notional=str(price*quantity),broker_status=status,
                state="filled" if status=="COMPLETED" else "cancelled",
                observed_at=(when+timedelta(seconds=1)).isoformat(),fills=fills)
            record_observed_order(c,u,aid,account,obs)
        for lid,symbol,side,price in ((short_leg,"NIFTYTEST","sell",100),(long_leg,"NIFTYPE","buy",50)):
            aid=uuid.uuid4()
            expected=dict(original,reference="GB"+aid.hex[:18].upper(),symbol=symbol,side=side,quantity=1,limit_price=str(price))
            stage_live_order_attempt(c,u,basket_run,aid,lid,0,expected,basket_catalog)
            observe_fixture(aid,expected,price,1,stamp)
        basket_minute=(stamp.astimezone(IST).date()-datetime(1970,1,1).date()).days*1440+600
        # Actual shared entry evaluator + disposable PG serial reservation:
        # reserve the buy first, then advance only on complete actual evidence.
        from gb_backend.execution.strategy_model_orders import review_initial_live_entry,reserve_initial_live_entry
        sequence_settings=dict(general=dict(tf=1,lots=2,size_mode="fixed",
            win_from="09:15",win_to="14:30",sqoff="15:20",max_trades=1,slip=0),ind={},
            cases=[dict(on=True,trigger="time",entry_time="10:00",entry=[],exit=[],
                legs=[dict(action="SELL",opt="CE",sl=dict(mode="none"),tp=dict(mode="none")),
                      dict(action="BUY",opt="PE",sl=dict(mode="none"),tp=dict(mode="none"))])])
        seq_saved=save_strategy(c,u,"Serial basket fixture","N50",sequence_settings)
        seq_run=uuid.uuid4()
        seq_args=dict(run_args,strategy_id=uuid.UUID(seq_saved["strategy_id"]),
                      strategy_revision=seq_saved["snapshot_hash"])
        seq_snapshot=register_live_observation_run(c,u,seq_run,**seq_args)
        d=basket_minute//1440;expiry=gb.day_int("2026-12-10")
        dataset=gb.Data()
        dataset.t=gb.np.arange(d*1440+555,basket_minute+1,dtype="int64")
        n=len(dataset.t)
        dataset.o=dataset.c=gb.np.full(n,25000.)
        dataset.h=dataset.o+1;dataset.l=dataset.o-1;dataset.v=gb.np.full(n,10.)
        dataset._bars={};dataset._cache={}
        gb._spot_finish(dataset,lambda *args:None,view=True);dataset.base=1
        def constant(price):
            a=gb.np.full(n,float(price))
            return dataset.t,a,a,a,a
        dataset.opt={(expiry,"CE",25000.):constant(100),(expiry,"PE",25000.):constant(50)}
        dataset.opt_liq={k:(gb.np.full(n,100.),None,1) for k in dataset.opt}
        dataset.opt_contract_lot={k:1 for k in dataset.opt}
        dataset.exp_lot={expiry:1};dataset.exp_range={expiry:(int(dataset.t[0]),int(dataset.t[-1]))}
        dataset.strikes={};gb._opt_finish(dataset,lambda *args:None)
        dataset._strict_paper=True;dataset._basket_catalog_strikes=dataset.strikes.copy()
        seq_contracts=[dict(expiry="2026-12-10",option_type=typ,strike="25000",
            lot_size=1,tick_size=".05",groww_symbol=symbol,exchange_token=token)
            for typ,symbol,token in (("CE","NSE-NIFTYTEST","2"),("PE","NSE-NIFTYPE","3"))]
        decision=stamp+timedelta(minutes=1)
        review=review_initial_live_entry(c,u,seq_run,engine=gb,dataset=dataset,
            route=route,contracts=seq_contracts,now=decision)
        assert review["state"]=="initial_entry_signal_review",review
        by_side={x["side"]:x for x in review["candidates"]}
        assert set(by_side)=={"buy","sell"}
        def seq_reserve(side,when=decision,**changes):
            candidate=by_side[side]
            limit=dict(account_id=str(account),contract=candidate["contract"],
                side=side,quantity=candidate["quantity"],product="MIS",
                limit_price="50" if side=="buy" else "100",observed_at=when)
            limit.update(changes)
            return reserve_initial_live_entry(c,u,seq_run,engine=gb,dataset=dataset,
                route=route,contracts=seq_contracts,now=when,limit_evidence=limit,catalog=basket_catalog)
        assert seq_reserve("sell")["state"]=="stale_or_mismatched_execution_limit"
        assert read_live_run_state(c,u,seq_run)["recorded_attempts"]==0
        first=seq_reserve("buy")
        assert first["state"]=="reserved_for_review" and first["terms"]["side"]=="buy",first
        assert first["total_legs"]==2 and first["confirmed_legs"]==0
        assert register_live_observation_run(c,u,seq_run,**seq_args)==seq_snapshot
        assert seq_reserve("sell")["state"]=="pending_reconciliation"
        assert read_live_run_state(c,u,seq_run)["markers"]==[]
        partial=c.begin_nested()
        observe_fixture(uuid.UUID(first["attempt_id"]),first["terms"],50,1,
                        decision+timedelta(seconds=1),"CANCELLED")
        assert seq_reserve("sell",decision+timedelta(seconds=3))["state"]=="basket_entry_partial_requires_review"
        partial.rollback()
        observe_fixture(uuid.UUID(first["attempt_id"]),first["terms"],50,2,decision+timedelta(seconds=1))
        assert seq_reserve("sell",decision+timedelta(minutes=1))["state"]=="basket_entry_window_expired"
        assert seq_reserve("sell",decision+timedelta(seconds=1))["state"]=="basket_entry_observation_unavailable"
        second=seq_reserve("sell",decision+timedelta(seconds=3))
        assert second["state"]=="reserved_for_review" and second["confirmed_legs"]==1,second
        assert second["terms"]["side"]=="sell" and second["terms"]["quantity"]==2
        assert seq_reserve("sell",decision+timedelta(seconds=4))["state"]=="pending_reconciliation"
        observe_fixture(uuid.UUID(second["attempt_id"]),second["terms"],100,2,decision+timedelta(seconds=4))
        complete=seq_reserve("sell",decision+timedelta(seconds=6))
        assert complete["state"]=="basket_entry_complete" and complete["confirmed_legs"]==2,complete
        assert not complete["live_orders_enabled"] and read_live_run_state(c,u,seq_run)["recorded_attempts"]==2
        # Actual-fill leg rules, T1/runner and explicit incomplete basket
        # recovery. No broker transport: observations are disposable fixtures.
        from gb_backend.execution.basket_close_coordination import request_basket_abort,reserve_basket_recovery_close
        from gb_backend.execution.pg_order_lifecycle import review_confirmed_basket_exit
        from gb_backend.execution.confirmed_run_review import project_confirmed_review
        abort_run=uuid.uuid4()
        register_live_observation_run(c,u,abort_run,**seq_args)
        ainitial=review_initial_live_entry(c,u,abort_run,engine=gb,dataset=dataset,
            route=route,contracts=seq_contracts,now=decision)
        acandidate=next(x for x in ainitial["candidates"] if x["side"]=="buy")
        ae=dict(account_id=str(account),contract=acandidate["contract"],side="buy",
                quantity=acandidate["quantity"],product="MIS",limit_price="50",observed_at=decision)
        def astart():
            return reserve_initial_live_entry(c,u,abort_run,engine=gb,dataset=dataset,route=route,
                contracts=seq_contracts,now=decision,limit_evidence=ae,catalog=basket_catalog)
        afirst=astart()
        assert afirst["state"]=="reserved_for_review",afirst
        assert request_basket_abort(c,u,abort_run,now=decision,reason="incomplete_entry")["state"]=="basket_abort_latched"
        assert astart()["state"]=="basket_recovery_required"
        assert reserve_basket_recovery_close(c,u,abort_run,now=decision,limit_evidence={},catalog=basket_catalog)["state"]=="pending_reconciliation"
        observe_fixture(uuid.UUID(afirst["attempt_id"]),afirst["terms"],50,1,
                        decision+timedelta(seconds=1),"CANCELLED")
        ast=read_live_run_state(c,u,abort_run)
        assert ast["basket_abort_requested"] and ast["legs"][0]["remaining_quantity"]==1
        anow=decision+timedelta(seconds=4)
        alimit=dict(account_id=str(account),contract=ast["legs"][0]["contract_identity"],
            side="sell",quantity=1,limit_price="49",observed_at=anow)
        ar=reserve_basket_recovery_close(c,u,abort_run,now=anow,limit_evidence=alimit,catalog=basket_catalog)
        assert ar["state"]=="reserved_for_review" and ar["terms"]["quantity"]==1,ar
        observe_fixture(uuid.UUID(ar["attempt_id"]),ar["terms"],49,1,anow+timedelta(seconds=1))
        assert reserve_basket_recovery_close(c,u,abort_run,now=anow+timedelta(seconds=3),
            limit_evidence={},catalog=basket_catalog)["state"]=="basket_recovery_flat"
        # Use actual entry averages for static two-leg rules. T1 is one of
        # two lots; the runner's stop moves only after observed target fill.
        leg_settings=deepcopy(sequence_settings)
        leg_settings["cases"][0]["legs"][0].update(sl=dict(mode="pct",val=20),
            tg=dict(on=True,unit="pct",t1=dict(val=10,qty=50),t2=dict(on=False),a1=dict(mode="be")))
        lsave=save_strategy(c,u,"Confirmed basket leg targets fixture","N50",leg_settings)
        lrun=uuid.uuid4()
        register_live_observation_run(c,u,lrun,**dict(run_args,
            strategy_id=uuid.UUID(lsave["strategy_id"]),strategy_revision=lsave["snapshot_hash"]))
        lreview=review_initial_live_entry(c,u,lrun,engine=gb,dataset=dataset,
            route=route,contracts=seq_contracts,now=decision)
        assert lreview["state"]=="initial_entry_signal_review",lreview
        for i,candidate in enumerate(sorted(lreview["candidates"],key=lambda x:x["side"]!="buy")):
            when=decision+timedelta(seconds=3*i)
            premium="50" if candidate["side"]=="buy" else "100"
            limit=dict(account_id=str(account),contract=candidate["contract"],side=candidate["side"],
                quantity=candidate["quantity"],product="MIS",limit_price=premium,observed_at=when)
            staged=reserve_initial_live_entry(c,u,lrun,engine=gb,dataset=dataset,
                route=route,contracts=seq_contracts,now=when,limit_evidence=limit,catalog=basket_catalog)
            assert staged["state"]=="reserved_for_review",staged
            observe_fixture(uuid.UUID(staged["attempt_id"]),staged["terms"],int(premium),
                staged["terms"]["quantity"],when+timedelta(seconds=1))
        lst=read_live_run_state(c,u,lrun)
        lids=[uuid.UUID(next(l["leg_id"] for l in lst["legs"] if l["entry_side"]==side)) for side in ("sell","buy")]
        ce=("NSE","NSE-NIFTYTEST");pe=("NSE","NSE-NIFTYPE")
        first_min=basket_minute+2
        leg_bars=[(first_min,{ce:85,pe:50})]
        leg_samples={ce:[(first_min,100,100,85,85)],pe:[(first_min,50,50,50,50)]}
        lnow=decision+timedelta(minutes=2)
        def ldecision(now=lnow,samples=leg_samples):
            return review_confirmed_basket_exit(c,u,lrun,engine=gb,settings=leg_settings,
                leg_ids=lids,bars=leg_bars,now=now,leg_samples=samples)
        assert ldecision(samples={})["state"]=="complete_basket_leg_ohlc_required"
        target=ldecision()
        assert target["state"]=="basket_exit_signal_review" and target["reason"]=="T1",target
        assert target["target_quantity"]==1 and target["legs"][0]["quantity"]==1,target
        ltarget=target["legs"][0]
        llimit=dict(account_id=str(account),contract=ltarget["contract"],side="buy",quantity=1,
            limit_price="90",observed_at=lnow)
        booked=reserve_next_basket_close(c,u,lrun,engine=gb,settings=leg_settings,
            leg_ids=lids,bars=leg_bars,now=lnow,limit_evidence=llimit,catalog=basket_catalog,leg_samples=leg_samples)
        assert booked["state"]=="reserved_for_review" and booked["target_tag"]=="T1",booked
        observe_fixture(uuid.UUID(booked["attempt_id"]),booked["terms"],90,1,lnow+timedelta(seconds=1))
        for m,p in ((first_min+1,85),(first_min+2,105)):
            leg_bars.append((m,{ce:p,pe:50}))
            leg_samples[ce].append((m,p,p,p,p));leg_samples[pe].append((m,50,50,50,50))
        runner=ldecision(lnow+timedelta(minutes=2))
        assert runner["state"]=="basket_exit_signal_review" and runner["reason"]=="Leg SL",runner
        assert runner["legs"][0]["quantity"]==1 and "target_tag" not in runner,runner
        chart_samples={k:[(*row,10) for row in rows] for k,rows in leg_samples.items()}
        chart=project_confirmed_review(c,u,lrun,read_live_run_state(c,u,lrun),chart_samples,
            lnow+timedelta(minutes=2),engine=gb)
        assert chart["state"]=="basket_exit_signal_review" and chart["candidates"][0]["quantity"]==1,chart
        # Exact, bounded re-entry uses the shared ASAP/recost decision and
        # a new immutable leg identity, not the prior simulated trade price.
        from gb_backend.execution.basket_close_coordination import reserve_basket_reentry
        rs=deepcopy(sequence_settings)
        rs["cases"][0]["legs"][0]["sl"]=dict(mode="pct",val=20)
        rs["cases"][0]["basket"]=dict(reentry=1,reentry_mode="asap",on_leg_sl="none")
        rsave=save_strategy(c,u,"Confirmed same-contract re-entry fixture","N50",rs)
        rerun=uuid.uuid4()
        register_live_observation_run(c,u,rerun,**dict(run_args,
            strategy_id=uuid.UUID(rsave["strategy_id"]),strategy_revision=rsave["snapshot_hash"]))
        initial=review_initial_live_entry(c,u,rerun,engine=gb,dataset=dataset,
            route=route,contracts=seq_contracts,now=decision)
        assert initial["state"]=="initial_entry_signal_review" and initial["reentry_enabled"],initial
        for i,candidate in enumerate(sorted(initial["candidates"],key=lambda x:x["side"]!="buy")):
            when=decision+timedelta(seconds=3*i)
            premium="50" if candidate["side"]=="buy" else "100"
            evidence=dict(account_id=str(account),contract=candidate["contract"],side=candidate["side"],
                quantity=candidate["quantity"],product="MIS",limit_price=premium,observed_at=when)
            staged=reserve_initial_live_entry(c,u,rerun,engine=gb,dataset=dataset,
                route=route,contracts=seq_contracts,now=when,limit_evidence=evidence,catalog=basket_catalog)
            assert staged["state"]=="reserved_for_review",staged
            observe_fixture(uuid.UUID(staged["attempt_id"]),staged["terms"],int(premium),
                staged["terms"]["quantity"],when+timedelta(seconds=1))
        rstate=read_live_run_state(c,u,rerun)
        rid=[uuid.UUID(l["leg_id"]) for l in rstate["legs"]]
        parent=next(l for l in rstate["legs"] if l["entry_side"]=="sell")
        start_min=basket_minute+2
        rb=[(start_min,{ce:125,pe:50})]
        ro={ce:[(start_min,125,125,125,125)],pe:[(start_min,50,50,50,50)]}
        rnow=decision+timedelta(minutes=2)
        def re_review(now):
            return review_confirmed_basket_exit(c,u,rerun,engine=gb,settings=rs,
                leg_ids=rid,bars=rb,leg_samples=ro,now=now)
        close=re_review(rnow)
        assert close["state"]=="basket_exit_signal_review" and close["reason"]=="Leg SL",close
        assert close["legs"][0]["leg_id"]==parent["leg_id"]
        limit=dict(account_id=str(account),contract=parent["contract_identity"],side="buy",quantity=2,
            limit_price="125",observed_at=rnow)
        staged=reserve_next_basket_close(c,u,rerun,engine=gb,settings=rs,
            leg_ids=rid,bars=rb,leg_samples=ro,now=rnow,limit_evidence=limit,catalog=basket_catalog)
        assert staged["state"]=="reserved_for_review",staged
        # Actual exit is delayed by one minute, but the original trigger
        # stays latched and a new entry must wait for a subsequent opening.
        delayed=rnow+timedelta(minutes=1,seconds=1)
        observe_fixture(uuid.UUID(staged["attempt_id"]),staged["terms"],125,2,delayed)
        for m,p in ((start_min+1,120),(start_min+2,115),(start_min+3,100)):
            rb.append((m,{ce:p,pe:50}));ro[ce].append((m,p,p,p,p));ro[pe].append((m,50,50,50,50))
        next_now=rnow+timedelta(minutes=3)
        re=re_review(next_now)
        assert re["state"]=="basket_reentry_signal_review" and re["reentry"]["parent"]==parent["leg_id"],re
        new=re["reentry"]
        assert new["quantity"]==2 and new["contract"]==parent["contract_identity"] and new["leg_id"]!=parent["leg_id"]
        re_limit=dict(account_id=str(account),contract=new["contract"],side="sell",quantity=2,
            product="MIS",limit_price="100",observed_at=next_now)
        def re_reserve(route_arg=route):
            return reserve_basket_reentry(c,u,rerun,engine=gb,settings=rs,
                leg_ids=rid,bars=rb,leg_samples=ro,now=next_now,route=route_arg,
                limit_evidence=re_limit,catalog=basket_catalog)
        assert re_reserve({})["state"]=="route_binding_changed"
        opened=re_reserve()
        assert opened["state"]=="reserved_for_review" and opened["leg_id"]==new["leg_id"],opened
        assert re_reserve()["state"]=="pending_reconciliation"
        observe_fixture(uuid.UUID(opened["attempt_id"]),opened["terms"],100,2,next_now+timedelta(seconds=1))
        for m,p in ((start_min+4,100),(start_min+5,125)):
            rb.append((m,{ce:p,pe:50}));ro[ce].append((m,p,p,p,p));ro[pe].append((m,50,50,50,50))
        last=next_now+timedelta(minutes=2)
        again=re_review(last)
        assert again["state"]=="basket_exit_signal_review" and again["reason"]=="Leg SL",again
        assert again["legs"][0]["leg_id"]==new["leg_id"] and again["legs"][0]["quantity"]==2,again
        history=read_live_run_state(c,u,rerun)
        assert len(history["legs"])==3 and history["basket_reentry_enabled"]
        re_chart=project_confirmed_review(c,u,rerun,history,
            {k:[(*row,10) for row in rows] for k,rows in ro.items()},last,engine=gb)
        assert re_chart["state"]=="basket_exit_signal_review" and re_chart["candidates"][0]["leg_id"]==new["leg_id"],re_chart
        # Read-only server review status is durable, but never an order permit
        # or worker heartbeat. The same evidence is idempotent.
        from gb_backend.execution.pg_order_lifecycle import record_live_review_checkpoint
        assert record_live_review_checkpoint(c,u,rerun,history,re_chart)
        checkpoint=read_chart(c,u,rerun)
        summary=checkpoint["server_review"]
        assert summary["state"]=="last_review_recorded" and summary["candidate_count"]==1,summary
        assert summary["decision_state"]=="basket_exit_signal_review" and not summary["execution_eligible"]
        assert "candidates" not in summary and summary["worker_liveness"]=="not_checked"
        assert record_live_review_checkpoint(c,u,rerun,history,re_chart)
        assert read_chart(c,u,rerun)["version"]==checkpoint["version"]
        older=dict(re_chart,reviewed_at=(last-timedelta(minutes=1)).isoformat())
        assert not record_live_review_checkpoint(c,u,rerun,history,older)
        try:record_live_review_checkpoint(c,u,rerun,history,dict(re_chart,execution_eligible=True))
        except ValueError:pass
        else:raise AssertionError("executable checkpoint accepted")
        # A second SL consumes the final runner, never opens a generation
        # beyond the configured budget.
        cap=dict(account_id=str(account),contract=new["contract"],side="buy",quantity=2,
            limit_price="125",observed_at=last)
        done=reserve_next_basket_close(c,u,rerun,engine=gb,settings=rs,
            leg_ids=rid,bars=rb,leg_samples=ro,now=last,limit_evidence=cap,catalog=basket_catalog)
        assert done["state"]=="reserved_for_review",done
        assert read_chart(c,u,rerun)["server_review"]["state"]=="evidence_changed"
        assert not record_live_review_checkpoint(c,u,rerun,history,re_chart)
        observe_fixture(uuid.UUID(done["attempt_id"]),done["terms"],125,2,last+timedelta(seconds=1))
        for m in (start_min+6,start_min+7):
            rb.append((m,{ce:100,pe:50}));ro[ce].append((m,100,100,100,100));ro[pe].append((m,50,50,50,50))
        exhausted=re_review(last+timedelta(minutes=2))
        assert exhausted["state"]=="awaiting_basket_exit_signal",exhausted
        # Auto protective wings are selected by the real shared Builder, not
        # supplied as extra caller legs. Reserve all buys before any short.
        hedge_settings=deepcopy(sequence_settings)
        hedge_case=hedge_settings["cases"][0]
        hedge_case["legs"][1]["action"]="SELL"
        hedge_case["basket"]=dict(auto_hedge=True,hedge_prem=10,adjust_search_steps=1,mtm_tp=20)
        hedge_saved=save_strategy(c,u,"Auto protective basket fixture","N50",hedge_settings)
        hedge_run=uuid.uuid4()
        register_live_observation_run(c,u,hedge_run,**dict(run_args,
            strategy_id=uuid.UUID(hedge_saved["strategy_id"]),strategy_revision=hedge_saved["snapshot_hash"]))
        hd=deepcopy(dataset)
        hc=dict(basket_catalog);hcontracts=deepcopy(seq_contracts)
        for typ,strike,symbol,token,base_symbol in (
                ("CE",25100.,"NIFTYCEWING","4","NSE-NIFTYTEST"),
                ("PE",24900.,"NIFTYPEWING","5","NSE-NIFTYPE")):
            key=(expiry,typ,strike)
            hd.opt[key]=constant(10)
            hd.opt_liq[key]=(gb.np.full(n,100.),None,1)
            hd.opt_contract_lot[key]=1
            full="NSE-"+symbol
            hc[full]={**basket_catalog[base_symbol],"exchange_token":token,
                "trading_symbol":symbol,"groww_symbol":full,"strike_price_raw":str(int(strike))}
            hcontracts.append(dict(expiry="2026-12-10",option_type=typ,strike=str(int(strike)),
                lot_size=1,tick_size=".05",groww_symbol=full,exchange_token=token))
        hd.strikes={};gb._opt_finish(hd,lambda *args:None)
        hd._basket_catalog_strikes=hd.strikes.copy()
        hreview=review_initial_live_entry(c,u,hedge_run,engine=gb,dataset=hd,
            route=route,contracts=hcontracts,now=decision)
        assert hreview["state"]=="initial_entry_signal_review" and hreview["auto_hedge"],hreview
        planned=sorted(hreview["candidates"],key=lambda x:(x["side"]!="buy",x["candidate_id"]))
        assert [x["side"] for x in planned]==["buy","buy","sell","sell"]
        def reserve_hedge(candidate,when):
            premium="10" if candidate["side"]=="buy" else ("100" if candidate["contract"]["option_type"]=="CE" else "50")
            evidence=dict(account_id=str(account),contract=candidate["contract"],
                side=candidate["side"],quantity=candidate["quantity"],product="MIS",
                limit_price=premium,observed_at=when)
            return reserve_initial_live_entry(c,u,hedge_run,engine=gb,dataset=hd,route=route,
                contracts=hcontracts,now=when,limit_evidence=evidence,catalog=hc)
        assert reserve_hedge(planned[2],decision)["state"]=="stale_or_mismatched_execution_limit"
        for i,candidate in enumerate(planned):
            when=decision+timedelta(seconds=3*i)
            staged=reserve_hedge(candidate,when)
            assert staged["state"]=="reserved_for_review" and staged["confirmed_legs"]==i,staged
            assert reserve_hedge(candidate,when)["state"]=="pending_reconciliation"
            observe_fixture(uuid.UUID(staged["attempt_id"]),staged["terms"],
                int(staged["terms"]["limit_price"]),staged["terms"]["quantity"],when+timedelta(seconds=1))
        assert reserve_hedge(planned[-1],decision+timedelta(seconds=12))["state"]=="basket_entry_complete"
        from gb_backend.execution.pg_order_lifecycle import review_confirmed_basket_exit
        from gb_backend.execution.confirmed_run_review import project_confirmed_review
        hnow=decision+timedelta(minutes=2)
        hstate=read_live_run_state(c,u,hedge_run)
        hids=[uuid.UUID(x["leg_id"]) for x in hstate["legs"]]
        hmarks=[(basket_minute+2,{("NSE",x["contract_identity"]["groww_symbol"]):
            10 if x["entry_side"]=="buy" else (80 if x["contract_identity"]["option_type"]=="CE" else 40)
            for x in hstate["legs"]})]
        def hedge_review():
            return review_confirmed_basket_exit(c,u,hedge_run,engine=gb,settings=hedge_settings,
                leg_ids=hids,bars=hmarks,now=hnow)
        hclose=hedge_review()
        assert hclose["state"]=="basket_exit_signal_review" and hclose["reason"]=="Basket TP",hclose
        assert [x["side"] for x in hclose["legs"]]==["buy","buy","sell","sell"],hclose
        assert hclose["gross"]=="60",hclose
        hsamples={k:[(basket_minute+2,v,v,v,v,10)] for k,v in hmarks[0][1].items()}
        hprojection=project_confirmed_review(c,u,hedge_run,hstate,hsamples,hnow,engine=gb)
        assert hprojection["state"]=="basket_exit_signal_review" and len(hprojection["candidates"])==4,hprojection
        choice=hclose["legs"][0]
        hlimit=dict(account_id=str(account),contract=choice["contract"],side="buy",
                    quantity=choice["quantity"],limit_price="80",observed_at=hnow)
        hexit=reserve_next_basket_close(c,u,hedge_run,engine=gb,settings=hedge_settings,
            leg_ids=hids,bars=hmarks,now=hnow,limit_evidence=hlimit,catalog=hc)
        assert hexit["state"]=="reserved_for_review" and hexit["terms"]["side"]=="buy",hexit
        assert not hexit["live_orders_enabled"]
        # Protective wings survive a short's partial target, actual runner
        # stop and bounded re-entry. The new short uses the exact same
        # confirmed contract and quantity, never the previous runner size.
        protected=deepcopy(hedge_settings)
        protected["cases"][0]["basket"].update(mtm_tp=0,reentry=1,reentry_mode="asap",on_leg_sl="none")
        protected["cases"][0]["legs"][0].update(sl=dict(mode="pct",val=20),
            tg=dict(on=True,unit="pct",t1=dict(val=10,qty=50),t2=dict(on=False),a1=dict(mode="be")))
        psave=save_strategy(c,u,"Protected target and re-entry fixture","N50",protected)
        hedge_run=uuid.uuid4()
        register_live_observation_run(c,u,hedge_run,**dict(run_args,
            strategy_id=uuid.UUID(psave["strategy_id"]),strategy_revision=psave["snapshot_hash"]))
        preview=review_initial_live_entry(c,u,hedge_run,engine=gb,dataset=hd,
            route=route,contracts=hcontracts,now=decision)
        assert preview["state"]=="initial_entry_signal_review" and preview["auto_hedge"] and preview["reentry_enabled"],preview
        for i,candidate in enumerate(sorted(preview["candidates"],key=lambda x:(x["side"]!="buy",x["candidate_id"]))):
            when=decision+timedelta(seconds=3*i)
            staged=reserve_hedge(candidate,when)
            assert staged["state"]=="reserved_for_review",staged
            observe_fixture(uuid.UUID(staged["attempt_id"]),staged["terms"],int(staged["terms"]["limit_price"]),
                staged["terms"]["quantity"],when+timedelta(seconds=1))
        pstate=read_live_run_state(c,u,hedge_run)
        pids=[uuid.UUID(l["leg_id"]) for l in pstate["legs"]]
        pshort=next(l for l in pstate["legs"] if l["entry_side"]=="sell" and l["contract_identity"]["option_type"]=="CE")
        pcontract=pshort["contract_identity"]
        pk=(pcontract["exchange"],pcontract["groww_symbol"])
        pbase={ (l["contract_identity"]["exchange"],l["contract_identity"]["groww_symbol"]):
            10 if l["entry_side"]=="buy" else 100 if l["contract_identity"]["option_type"]=="CE" else 50
            for l in pstate["legs"] }
        pb=[];po={k:[] for k in pbase}
        def append_protected(m,price):
            prices=dict(pbase);prices[pk]=price
            pb.append((m,prices))
            for k,v in prices.items():po[k].append((m,v,v,v,v))
        def protected_review(when):
            return review_confirmed_basket_exit(c,u,hedge_run,engine=gb,settings=protected,
                leg_ids=pids,bars=pb,leg_samples=po,now=when)
        def protected_close(when,qty,price):
            return reserve_next_basket_close(c,u,hedge_run,engine=gb,settings=protected,
                leg_ids=pids,bars=pb,leg_samples=po,now=when,catalog=hc,
                limit_evidence=dict(account_id=str(account),contract=pcontract,side="buy",
                    quantity=qty,limit_price=str(price),observed_at=when))
        pm=basket_minute+2
        pnow=decision+timedelta(minutes=2)
        append_protected(pm,85)
        ptarget=protected_review(pnow)
        assert ptarget["state"]=="basket_exit_signal_review" and ptarget["reason"]=="T1",ptarget
        assert ptarget["legs"][0]["leg_id"]==pshort["leg_id"] and ptarget["legs"][0]["quantity"]==1,ptarget
        booked=protected_close(pnow,1,90)
        assert booked["state"]=="reserved_for_review" and booked["target_tag"]=="T1",booked
        observe_fixture(uuid.UUID(booked["attempt_id"]),booked["terms"],90,1,pnow+timedelta(seconds=1))
        append_protected(pm+1,85);append_protected(pm+2,105)
        stop_now=pnow+timedelta(minutes=2)
        runner=protected_review(stop_now)
        assert runner["state"]=="basket_exit_signal_review" and runner["reason"]=="Leg SL",runner
        assert runner["legs"][0]["quantity"]==1 and "target_tag" not in runner,runner
        stopped=protected_close(stop_now,1,105)
        assert stopped["state"]=="reserved_for_review",stopped
        observe_fixture(uuid.UUID(stopped["attempt_id"]),stopped["terms"],105,1,stop_now+timedelta(seconds=1))
        append_protected(pm+3,105);append_protected(pm+4,100)
        re_now=stop_now+timedelta(minutes=2)
        re=protected_review(re_now)
        assert re["state"]=="basket_reentry_signal_review" and re["reentry"]["parent"]==pshort["leg_id"],re
        assert re["reentry"]["quantity"]==2,re
        entered=reserve_basket_reentry(c,u,hedge_run,engine=gb,settings=protected,
            leg_ids=pids,bars=pb,leg_samples=po,now=re_now,route=route,catalog=hc,
            limit_evidence=dict(account_id=str(account),contract=pcontract,side="sell",
                quantity=2,product="MIS",limit_price="100",observed_at=re_now))
        assert entered["state"]=="reserved_for_review",entered
        observe_fixture(uuid.UUID(entered["attempt_id"]),entered["terms"],100,2,re_now+timedelta(seconds=1))
        append_protected(pm+5,100);append_protected(pm+6,85)
        pfinal=re_now+timedelta(minutes=2)
        next_target=protected_review(pfinal)
        assert next_target["state"]=="basket_exit_signal_review" and next_target["reason"]=="T1",next_target
        assert next_target["legs"][0]["leg_id"]==entered["leg_id"] and next_target["legs"][0]["quantity"]==1,next_target
        pstate=read_live_run_state(c,u,hedge_run)
        assert sum(l["remaining_quantity"] for l in pstate["legs"] if l["entry_side"]=="buy")==4
        projected=project_confirmed_review(c,u,hedge_run,pstate,
            {k:[(*row,10) for row in rows] for k,rows in po.items()},pfinal,engine=gb)
        assert projected["state"]=="basket_exit_signal_review" and projected["candidates"][0]["leg_id"]==entered["leg_id"],projected
        # Combined auto-hedge + adjustment + profit lock, including the
        # pre-roll peak and the exact inward replacement with both wings intact.
        from gb_backend.execution.basket_close_coordination import reserve_first_basket_roll
        combined=deepcopy(hedge_settings)
        combined["cases"][0]["basket"]=dict(auto_hedge=True,hedge_prem=10,
            adjust=True,adj_ratio=2,adj_delta=0,adj_max=1,adjust_search_steps=1,
            lock_at=20,lock_to=5)
        saved=save_strategy(c,u,"Combined hedge roll risk fixture","N50",combined)
        hedge_run=uuid.uuid4()
        register_live_observation_run(c,u,hedge_run,**dict(run_args,
            strategy_id=uuid.UUID(saved["strategy_id"]),strategy_revision=saved["snapshot_hash"]))
        extra=(expiry,"PE",25100.)
        hd.opt[extra]=constant(80)
        hd.opt_liq[extra]=(gb.np.full(n,100.),None,1);hd.opt_contract_lot[extra]=1
        hd.strikes={};gb._opt_finish(hd,lambda *args:None)
        hd._basket_catalog_strikes=hd.strikes.copy()
        hc["NSE-NIFTYPEIN"]={**basket_catalog["NSE-NIFTYPE"],"exchange_token":"6",
            "trading_symbol":"NIFTYPEIN","groww_symbol":"NSE-NIFTYPEIN","strike_price_raw":"25100"}
        hcontracts.append(dict(expiry="2026-12-10",option_type="PE",strike="25100",
            lot_size=1,tick_size=".05",groww_symbol="NSE-NIFTYPEIN",exchange_token="6"))
        initial=review_initial_live_entry(c,u,hedge_run,engine=gb,dataset=hd,route=route,
            contracts=hcontracts,now=decision)
        assert initial["state"]=="initial_entry_signal_review",initial
        ordered=sorted(initial["candidates"],key=lambda x:(x["side"]!="buy",x["candidate_id"]))
        assert len(ordered)==4 and [x["side"] for x in ordered]==["buy","buy","sell","sell"]
        for i,candidate in enumerate(ordered):
            when=decision+timedelta(seconds=3*i)
            staged=reserve_hedge(candidate,when)
            assert staged["state"]=="reserved_for_review",staged
            observe_fixture(uuid.UUID(staged["attempt_id"]),staged["terms"],
                int(staged["terms"]["limit_price"]),staged["terms"]["quantity"],when+timedelta(seconds=1))
        hs=read_live_run_state(c,u,hedge_run)
        hids=[uuid.UUID(l["leg_id"]) for l in hs["legs"]]
        old_pe=next(l for l in hs["legs"] if l["entry_side"]=="sell" and l["contract_identity"]["option_type"]=="PE")
        old_contract=old_pe["contract_identity"]
        from gb_backend.execution.pg_order_lifecycle import _run_contract
        new_contract=_run_contract("N50",dict(exchange="NSE",segment="FNO",symbol="NIFTYPEIN",
            session_day="2026-12-03",quantity=2,limit_price="80"),hc)
        hr=gb.Data();hr.t=gb.np.arange(d*1440+555,basket_minute+4,dtype="int64")
        hr.o=hr.c=gb.np.full(len(hr.t),25000.);hr.base=1;hr._strict_paper=True
        def hseries(p):
            x=gb.np.full(len(hr.t),float(p));return hr.t,x,x,x,x
        hr.opt={(expiry,"CE",25000.):hseries(80),(expiry,"PE",25000.):hseries(20),
                (expiry,"CE",25100.):hseries(10),(expiry,"PE",24900.):hseries(10),
                (expiry,"PE",25100.):hseries(80)}
        hr.strikes=hd.strikes.copy();hr._basket_catalog_strikes=hr.strikes.copy()
        hr.opt_contract_lot={k:1 for k in hr.opt}
        hrows=[(int(t),25000.,25001.,24999.,25000.,10) for t in hr.t]
        initial_marks={("NSE",l["contract_identity"]["groww_symbol"]):
            10 if l["entry_side"]=="buy" else (80 if l["contract_identity"]["option_type"]=="CE" else 20)
            for l in hs["legs"]}
        hbars=[(m,dict(initial_marks)) for m in (basket_minute+2,basket_minute+3)]
        clock=decision+timedelta(minutes=3)
        def combine_reserve(side,when=clock,marks=hbars):
            evidence=dict(account_id=str(account),contract=old_contract if side=="buy" else new_contract,
                side=side,quantity=2,limit_price="20" if side=="buy" else "80",observed_at=when)
            if side=="sell":evidence["product"]="MIS"
            return reserve_first_basket_roll(c,u,hedge_run,engine=gb,settings=combined,leg_ids=hids,
                bars=marks,now=when,spot_samples=hrows,dataset=hr,route=route,limit_evidence=evidence,catalog=hc)
        risk_marks=[hbars[0],(hbars[1][0],dict(hbars[1][1]))]
        risk_marks[1][1][("NSE","NSE-NIFTYTEST")]=150
        assert combine_reserve("buy",marks=risk_marks)["state"]=="basket_exit_signal_review"
        assert read_live_run_state(c,u,hedge_run)["recorded_attempts"]==4
        close=combine_reserve("buy")
        assert close["state"]=="reserved_for_review" and close["leg_id"]==old_pe["leg_id"],close
        observe_fixture(uuid.UUID(close["attempt_id"]),close["terms"],20,2,clock+timedelta(seconds=1))
        opened=combine_reserve("sell",clock+timedelta(seconds=3))
        assert opened["state"]=="reserved_for_review" and opened["terms"]["symbol"]=="NIFTYPEIN",opened
        observe_fixture(uuid.UUID(opened["attempt_id"]),opened["terms"],80,2,clock+timedelta(seconds=4))
        settled=read_live_run_state(c,u,hedge_run)
        active_ids=[uuid.UUID(l["leg_id"]) for l in settled["legs"] if l["leg_id"]!=old_pe["leg_id"]]
        after=dict(initial_marks);after.pop(("NSE","NSE-NIFTYPE"));after[("NSE","NSE-NIFTYPEIN")]=80
        loss=dict(after);loss[("NSE","NSE-NIFTYTEST")]=120;loss[("NSE","NSE-NIFTYPEIN")]=110
        full_marks=hbars+[(basket_minute+4,after),(basket_minute+5,loss)]
        later=clock+timedelta(minutes=2)
        def combined_review(marks):
            return review_confirmed_basket_exit(c,u,hedge_run,engine=gb,settings=combined,
                leg_ids=active_ids,bars=marks,now=later)
        combined_exit=combined_review(full_marks)
        assert combined_exit["state"]=="basket_exit_signal_review" and combined_exit["reason"]=="Lock/Trail Profit",combined_exit
        assert combined_exit["peak_gross"]=="100" and combined_exit["gross"]=="-40",combined_exit
        assert [x["side"] for x in combined_exit["legs"]]==["buy","buy","sell","sell"]
        assert combined_review(full_marks[2:])["state"]=="incomplete_post_roll_marks"
        hsamples={}
        for m,prices in full_marks:
            for k,p in prices.items():hsamples.setdefault(k,[]).append((m,p,p,p,p,10))
        projection=project_confirmed_review(c,u,hedge_run,settled,hsamples,later,engine=gb)
        assert projection["state"]=="basket_exit_signal_review" and len(projection["candidates"])==4,projection
        assert not projection["live_orders_enabled"]
        # One mixed confirmed generation chain: T1 -> residual roll ->
        # replacement SL -> protected same-contract re-entry. No model fills.
        mixed=deepcopy(protected)
        mixed["cases"][0]["legs"][0].update(sl=dict(mode="none"),tg=dict(on=False))
        mixed["cases"][0]["legs"][1].update(sl=dict(mode="pct",val=20),
            tg=dict(on=True,unit="pct",t1=dict(val=10,qty=50),t2=dict(on=False),a1=dict(mode="be")))
        mixed["cases"][0]["basket"].update(adjust=True,adj_ratio=3,adj_delta=0,adj_max=1,
            adjust_search_steps=1,mtm_tp=0)
        mixed_saved=save_strategy(c,u,"Confirmed partial roll and re-entry fixture","N50",mixed)
        hedge_run=uuid.uuid4()
        register_live_observation_run(c,u,hedge_run,**dict(run_args,
            strategy_id=uuid.UUID(mixed_saved["strategy_id"]),strategy_revision=mixed_saved["snapshot_hash"]))
        initial=review_initial_live_entry(c,u,hedge_run,engine=gb,dataset=hd,route=route,
            contracts=hcontracts,now=decision)
        assert initial["state"]=="initial_entry_signal_review" and initial["mixed_roll_enabled"],initial
        # Real PG ledger + shared coordinator: the server can preview a pristine
        # run without inventing a fill, reserving an order or enabling live POST.
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import patch
        from gb_backend.execution.live_reconciliation import (
            reserve_next_saved_live_action,supervise_saved_live_run,_saved_market_scope,_minute)
        @contextmanager
        def fixture_workspace(owner):
            assert owner==u
            yield c
        host=SimpleNamespace(paper_worker_workspace=fixture_workspace,
            groww_sessions=SimpleNamespace(clock=lambda:decision))
        _,_,_,fence=_saved_market_scope(c,u,hedge_run)
        bundle=dict(engine=gb,route=route,catalog=hc,samples={},spot_samples=None,
            dataset=hd,contracts=hcontracts)
        # Capture the existing canonical rule evaluation on synthetic, complete
        # authenticated feed input. Only the transport is substituted.
        from gb_backend.execution.pg_order_lifecycle import read_live_builder_signals
        issued=b"fixture-auth-generation"
        captured_generation=hashlib.sha256(issued+hedge_run.bytes).hexdigest()
        def prepare_fixture(*args,audit_market_scope):
            minute=_minute(decision)
            audit_market_scope.update(route=route,spot=catalog["NSE-NIFTY"],
                route_generation=captured_generation,observed_minute=minute,
                completed_minutes=list(range(minute-minute%1440+555,minute)))
            return bundle,fence,minute
        with patch("gb_backend.execution.live_reconciliation.prepare_saved_live_bundle",
                   side_effect=prepare_fixture):
            supervised=supervise_saved_live_run(host,u,hedge_run)
        assert supervised["state"]=="candidate_ready" and supervised["candidate_count"]==1,supervised
        assert supervised["live_orders_enabled"] is False
        assert read_live_run_state(c,u,hedge_run)["recorded_attempts"]==0
        spot,signals=read_live_builder_signals(c,u,hedge_run,captured_generation,instrument=("NSE","CASH","1"))
        assert spot["exchange_token"]=="1" and signals["state"]=="observed",signals
        assert signals["events"] and all(e["kind"]=="entry_rule"
            and e["bar_close_ms"]<=int(decision.timestamp()*1000) for e in signals["events"]),signals
        assert read_live_builder_signals(c,u,hedge_run,"f"*64)[1]["state"]=="unavailable"
        assert read_live_builder_signals(c,u,hedge_run,captured_generation,instrument=("NSE","CASH","2"))[1]["state"]=="unavailable"
        assert read_chart(c,u,hedge_run)["markers"]==[]
        from gb_backend.workspace.charts import ChartsMixin
        host._paper_route_selection=lambda *args:("synthetic-account",b"envelope",issued,SimpleNamespace(access="fixture"),route)
        assert ChartsMixin._run_observation_scope(host,c,u,hedge_run)[2]==("NSE","CASH","1")
        print("LIVE BUILDER SIGNAL PG PASS: canonical closed candle, scoped route, no order/fill or Live activation")
        chart_run=uuid.uuid4()
        other=register_live_observation_run(c,u,chart_run,**dict(run_args,
            strategy_id=uuid.UUID(mixed_saved["strategy_id"]),strategy_revision=mixed_saved["snapshot_hash"],
            chart_only=True))
        assert other["chart_only"] and other["execution_eligible"] is False
        _,_,_,chart_fence=_saved_market_scope(c,u,chart_run)
        def chart_feed(*args,audit_market_scope):
            accepted,fenced,minute=prepare_fixture(*args,audit_market_scope=audit_market_scope)
            return accepted,chart_fence,minute
        with patch("gb_backend.execution.live_reconciliation.prepare_saved_live_bundle",side_effect=chart_feed), \
             patch("gb_backend.execution.live_reconciliation.reserve_next_saved_live_action",
                   side_effect=AssertionError("chart must never enter the reservation coordinator")):
            observed=supervise_saved_live_run(host,u,chart_run)
        assert observed["state"]=="builder_entry_observed" and observed["candidate_count"]==0,observed
        assert read_live_run_state(c,u,chart_run)["recorded_attempts"]==0
        no_hit_run=uuid.uuid4()
        register_live_observation_run(c,u,no_hit_run,**dict(run_args,
            strategy_id=uuid.UUID(mixed_saved["strategy_id"]),strategy_revision=mixed_saved["snapshot_hash"],
            chart_only=True))
        _,_,_,no_hit_fence=_saved_market_scope(c,u,no_hit_run)
        def clean_feed(*args,audit_market_scope):
            accepted,_,minute=chart_feed(*args,audit_market_scope=audit_market_scope)
            class NoHitEngine:
                def __getattr__(self,key):return getattr(gb,key)
                def paper_eval(self,*args,**kwargs):return []
            return dict(accepted,engine=NoHitEngine()),no_hit_fence,minute
        with patch("gb_backend.execution.live_reconciliation.prepare_saved_live_bundle",side_effect=clean_feed):
            silent=supervise_saved_live_run(host,u,no_hit_run)
        assert silent["state"]=="builder_signal_unavailable",silent
        no_hit_spot,no_hit_markers=read_live_builder_signals(c,u,no_hit_run,captured_generation)
        assert no_hit_spot["exchange_token"]=="1" and no_hit_markers["state"]=="unavailable"
        assert not no_hit_markers["events"] and read_live_run_state(c,u,no_hit_run)["recorded_attempts"]==0
        try:stage_live_order_attempt(c,u,chart_run,uuid.uuid4(),uuid.uuid4(),0,original,catalog)
        except Denied as exc:assert str(exc)=="live_order_mutations_disabled_for_chart",exc
        else:raise AssertionError("chart accepted an order reservation")
        from gb_backend.execution.pg_order_lifecycle import require_active_live_run
        try:require_active_live_run(c,u,chart_run)
        except Denied as exc:assert str(exc)=="live_run_not_active",exc
        else:raise AssertionError("chart accepted active order authority")
        print("CHART-ONLY LIVE OBSERVE PG PASS: immutable chart mode, no coordinator/reservation/active authority")

        def next_action(when,limit=None,rows=None,spot=None,ds=None,contracts=None,selected_route=route):
            return reserve_next_saved_live_action(c,u,hedge_run,engine=gb,route=selected_route,now=when,
                catalog=hc,samples=rows or {},spot_samples=spot,dataset=ds,contracts=contracts,
                limit_evidence=limit)
        for i,candidate in enumerate(sorted(initial["candidates"],key=lambda x:(x["side"]!="buy",x["candidate_id"]))):
            when=decision+timedelta(seconds=3*i)
            preview=next_action(when,ds=hd,contracts=hcontracts)
            assert preview["state"]=="fresh_execution_limit_required",preview
            assert preview["candidate"]==dict(candidate,product="MIS"),preview
            assert read_live_run_state(c,u,hedge_run)["recorded_attempts"]==i
            price="10" if candidate["side"]=="buy" else ("100" if candidate["contract"]["option_type"]=="CE" else "50")
            limit=dict(account_id=str(account),contract=candidate["contract"],side=candidate["side"],
                quantity=candidate["quantity"],product="MIS",limit_price=price,observed_at=when)
            staged=next_action(when,limit,ds=hd,contracts=hcontracts)
            assert staged["state"]=="reserved_for_review",staged
            assert next_action(when,limit,ds=hd,contracts=hcontracts)["state"]=="pending_reconciliation"
            observe_fixture(uuid.UUID(staged["attempt_id"]),staged["terms"],int(staged["terms"]["limit_price"]),
                staged["terms"]["quantity"],when+timedelta(seconds=1))
        mstate=read_live_run_state(c,u,hedge_run)
        mids=[uuid.UUID(l["leg_id"]) for l in mstate["legs"]]
        mparent=next(l for l in mstate["legs"] if l["entry_side"]=="sell" and l["contract_identity"]["option_type"]=="PE")
        mold=mparent["contract_identity"];mk=(mold["exchange"],mold["groww_symbol"])
        mbase={(l["contract_identity"]["exchange"],l["contract_identity"]["groww_symbol"]):
            10 if l["entry_side"]=="buy" else 100 if l["contract_identity"]["option_type"]=="CE" else 50
            for l in mstate["legs"]}
        mmarks=[];mohlc={k:[] for k in mbase}
        def append_mixed(m,old_price,new_price=None):
            prices=dict(mbase);prices[mk]=old_price
            if new_price is not None:prices[("NSE","NSE-NIFTYPEIN")]=new_price
            mmarks.append((m,prices))
            for k,v in prices.items():mohlc.setdefault(k,[]).append((m,v,v,v,v))
        def mixed_review(when,**kwargs):
            return review_confirmed_basket_exit(c,u,hedge_run,engine=gb,settings=mixed,
                leg_ids=mids,bars=mmarks,leg_samples=mohlc,now=when,**kwargs)
        def action_rows():return {k:[(*row,10) for row in rows] for k,rows in mohlc.items()}
        def mixed_close(when,contract,qty,price):
            preview=next_action(when,rows=action_rows())
            assert preview["state"]=="fresh_execution_limit_required",preview
            assert preview["candidate"]["contract"]==contract and preview["candidate"]["quantity"]==qty
            return next_action(when,dict(account_id=str(account),contract=contract,side="buy",
                quantity=qty,limit_price=str(price),observed_at=when),rows=action_rows())
        mm=basket_minute+2;mt=decision+timedelta(minutes=2)
        append_mixed(mm,40)
        target=mixed_review(mt)
        assert target["state"]=="basket_exit_signal_review" and target["reason"]=="T1",target
        booked=mixed_close(mt,mold,1,45)
        assert booked["state"]=="reserved_for_review" and booked["target_tag"]=="T1",booked
        observe_fixture(uuid.UUID(booked["attempt_id"]),booked["terms"],45,1,mt+timedelta(seconds=1))
        append_mixed(mm+1,40);append_mixed(mm+2,30);append_mixed(mm+3,30)
        roll_time=mt+timedelta(minutes=3)
        signal=mixed_review(roll_time)
        assert signal["state"]=="basket_adjustment_signal_review" and signal["adjustment_leg_id"]==mparent["leg_id"],signal
        assert signal["adjustment_quantity"]==1 and signal["trigger_minute"]==mm+2,signal
        md=gb.Data();md.t=gb.np.arange(d*1440+555,mm+4,dtype="int64")
        md.o=md.c=gb.np.full(len(md.t),25000.);md.base=1;md._strict_paper=True
        def mseries(key,default):
            v=gb.np.full(len(md.t),float(default))
            for minute,prices in mmarks:
                if key in prices:v[int(gb.np.searchsorted(md.t,minute))]=float(prices[key])
            return md.t,v,v,v,v
        md.opt={(expiry,"CE",25000.):mseries(("NSE","NSE-NIFTYTEST"),100),
                (expiry,"PE",25000.):mseries(mk,50),
                (expiry,"CE",25100.):mseries(("NSE","NSE-NIFTYCEWING"),10),
                (expiry,"PE",24900.):mseries(("NSE","NSE-NIFTYPEWING"),10),
                (expiry,"PE",25100.):mseries(("NSE","NSE-NIFTYPEIN"),80)}
        md.strikes=hd.strikes.copy();md._basket_catalog_strikes=md.strikes.copy()
        md.opt_contract_lot={k:1 for k in md.opt}
        mrows=[(int(t),25000.,25001.,24999.,25000.,10) for t in md.t]
        mnew=_run_contract("N50",dict(exchange="NSE",segment="FNO",symbol="NIFTYPEIN",
            session_day="2026-12-03",quantity=1,limit_price="80"),hc)
        def mixed_roll(side,when=roll_time):
            limit=dict(account_id=str(account),contract=mold if side=="buy" else mnew,
                side=side,quantity=1,limit_price="30" if side=="buy" else "80",observed_at=when)
            if side=="sell":limit["product"]="MIS"
            preview=next_action(when,rows=action_rows(),spot=mrows,ds=md)
            assert preview["state"]=="fresh_execution_limit_required",preview
            assert preview["candidate"]["contract"]==limit["contract"] and preview["candidate"]["quantity"]==1,preview
            return next_action(when,limit,rows=action_rows(),spot=mrows,ds=md)
        closed=mixed_roll("buy")
        assert closed["state"]=="reserved_for_review" and closed["terms"]["quantity"]==1,closed
        observe_fixture(uuid.UUID(closed["attempt_id"]),closed["terms"],30,1,roll_time+timedelta(seconds=1))
        opened=mixed_roll("sell",roll_time+timedelta(seconds=3))
        assert opened["state"]=="reserved_for_review" and opened["terms"]["symbol"]=="NIFTYPEIN",opened
        observe_fixture(uuid.UUID(opened["attempt_id"]),opened["terms"],80,1,roll_time+timedelta(seconds=4))
        # Complete historical marks for both generations; the new contract
        # was not a position until its confirmed fill.
        new_key=("NSE","NSE-NIFTYPEIN")
        for _,prices in mmarks:prices[new_key]=80
        mohlc[new_key]=[(m,80,80,80,80) for m,_ in mmarks]
        append_mixed(mm+4,30,80);append_mixed(mm+5,30,100)
        stop_time=roll_time+timedelta(minutes=2)
        stop_signal=mixed_review(stop_time)
        assert stop_signal["state"]=="basket_exit_signal_review" and stop_signal["reason"]=="Leg SL",stop_signal
        assert stop_signal["legs"][0]["leg_id"]==opened["leg_id"] and stop_signal["legs"][0]["quantity"]==1,stop_signal
        settled=read_live_run_state(c,u,hedge_run)
        projection=project_confirmed_review(c,u,hedge_run,settled,
            {k:[(*row,10) for row in rows] for k,rows in mohlc.items()},stop_time,engine=gb)
        assert projection["state"]=="basket_exit_signal_review" and projection["candidates"][0]["leg_id"]==opened["leg_id"],projection
        stop=mixed_close(stop_time,mnew,1,100)
        assert stop["state"]=="reserved_for_review",stop
        observe_fixture(uuid.UUID(stop["attempt_id"]),stop["terms"],100,1,stop_time+timedelta(seconds=1))
        append_mixed(mm+6,30,100);append_mixed(mm+7,30,80)
        re_time=stop_time+timedelta(minutes=2)
        next_entry=mixed_review(re_time)
        assert next_entry["state"]=="basket_reentry_signal_review" and next_entry["reentry"]["parent"]==opened["leg_id"],next_entry
        assert next_entry["reentry"]["quantity"]==1,next_entry
        preview=next_action(re_time,rows=action_rows())
        assert preview["state"]=="fresh_execution_limit_required" and preview["candidate"]["parent"]==opened["leg_id"],preview
        new_generation=next_action(re_time,dict(account_id=str(account),contract=mnew,side="sell",
            quantity=1,product="MIS",limit_price="80",observed_at=re_time),rows=action_rows())
        assert new_generation["state"]=="reserved_for_review",new_generation
        observe_fixture(uuid.UUID(new_generation["attempt_id"]),new_generation["terms"],80,1,re_time+timedelta(seconds=1))
        append_mixed(mm+8,30,80);append_mixed(mm+9,30,100)
        after=mixed_review(re_time+timedelta(minutes=2))
        assert after["state"]=="basket_exit_signal_review" and after["legs"][0]["leg_id"]==new_generation["leg_id"],after
        assert after["legs"][0]["quantity"]==1
        assert next_action(re_time+timedelta(minutes=2),rows=action_rows(),selected_route={})["state"]=="route_binding_changed"
        assert sum(l["remaining_quantity"] for l in read_live_run_state(c,u,hedge_run)["legs"] if l["entry_side"]=="buy")==4
        # Actual first-roll review and two durable reservations. The broker
        # observations are disposable fixtures, not requests or inferred fills.
        from gb_backend.execution.basket_close_coordination import reserve_first_basket_roll
        roll_settings=dict(general=dict(tf=1,lots=2,size_mode="fixed",sqoff="15:20"),ind={},
            cases=[dict(on=True,trigger="time",entry_time="10:00",entry=[],exit=[],time_stop=9,basket=dict(adjust=True,adj_ratio=2,
                adj_delta=0,adj_max=2,adjust_search_steps=1),
                legs=[dict(action="SELL",opt="CE",sl=dict(mode="none"),tp=dict(mode="none")),
                      dict(action="SELL",opt="PE",sl=dict(mode="none"),tp=dict(mode="none"))])])
        roll_saved=save_strategy(c,u,"Confirmed roll fixture","N50",roll_settings)
        roll_run,roll_ce,roll_pe=uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
        roll_args=dict(run_args,strategy_id=uuid.UUID(roll_saved["strategy_id"]),
                       strategy_revision=roll_saved["snapshot_hash"])
        roll_snapshot=register_live_observation_run(c,u,roll_run,**roll_args)
        entry_review=review_initial_live_entry(c,u,roll_run,engine=gb,dataset=dataset,
            route=route,contracts=seq_contracts,now=decision)
        assert entry_review["state"]=="initial_entry_signal_review" and len(entry_review["candidates"])==2,entry_review
        roll_catalog=dict(basket_catalog)
        roll_catalog["NSE-NIFTYPELOW"]={**basket_catalog["NSE-NIFTYPE"],
            "exchange_token":"4","trading_symbol":"NIFTYPELOW","groww_symbol":"NSE-NIFTYPELOW","strike_price_raw":"24900"}
        roll_catalog["NSE-NIFTYPEHIGH"]={**basket_catalog["NSE-NIFTYPE"],
            "exchange_token":"5","trading_symbol":"NIFTYPEHIGH","groww_symbol":"NSE-NIFTYPEHIGH","strike_price_raw":"25100"}
        for lid,symbol in ((roll_ce,"NIFTYTEST"),(roll_pe,"NIFTYPE")):
            aid=uuid.uuid4()
            expected=dict(original,reference="GB"+aid.hex[:18].upper(),symbol=symbol,side="sell",quantity=2,limit_price="100")
            stage_live_order_attempt(c,u,roll_run,aid,lid,0,expected,roll_catalog)
            observe_fixture(aid,expected,100,2,stamp)
        rd=gb.Data();rd.t=gb.np.arange(d*1440+555,basket_minute+3,dtype="int64")
        rn=len(rd.t);rd.o=rd.c=gb.np.full(rn,25000.);rd.base=1;rd._strict_paper=True
        def roll_series(price):
            x=gb.np.full(rn,float(price))
            return rd.t,x,x,x,x
        rd.opt={(expiry,"CE",25000.):roll_series(100),(expiry,"PE",25000.):roll_series(40),
                (expiry,"PE",24900.):roll_series(100),(expiry,"PE",25100.):roll_series(150)}
        rd.strikes={(expiry,"PE"):gb.np.array([24900.,25000.,25100.]),
                    (expiry,"CE"):gb.np.array([25000.])}
        rd._basket_catalog_strikes=rd.strikes.copy();rd.opt_contract_lot={k:1 for k in rd.opt}
        roll_rows=[(int(t),25000.,25001.,24999.,25000.,10) for t in rd.t]
        roll_bars=[(m,{("NSE","NSE-NIFTYTEST"):100,("NSE","NSE-NIFTYPE"):40})
                   for m in (basket_minute+1,basket_minute+2)]
        roll_now=stamp+timedelta(minutes=3)
        roll_state=read_live_run_state(c,u,roll_run)
        old=next(l["contract_identity"] for l in roll_state["legs"] if l["leg_id"]==str(roll_pe))
        from gb_backend.execution.pg_order_lifecycle import _run_contract
        replacement=_run_contract("N50",dict(exchange="NSE",segment="FNO",symbol="NIFTYPELOW",
            session_day="2026-12-03",quantity=2,limit_price="100"),roll_catalog)
        def roll_reserve(side,when=roll_now,**changes):
            limit=dict(account_id=str(account),contract=old if side=="buy" else replacement,
                side=side,quantity=2,limit_price="45" if side=="buy" else "95",observed_at=when)
            if side=="sell":limit["product"]="MIS"
            limit.update(changes)
            return reserve_first_basket_roll(c,u,roll_run,engine=gb,settings=roll_settings,
                leg_ids=[roll_ce,roll_pe],bars=roll_bars,now=when,spot_samples=roll_rows,
                dataset=rd,route=route,limit_evidence=limit,catalog=roll_catalog)
        assert roll_reserve("buy",account_id=str(other))["state"]=="stale_or_mismatched_execution_limit"
        assert read_live_run_state(c,u,roll_run)["recorded_attempts"]==2
        first_roll=roll_reserve("buy")
        assert first_roll["state"]=="reserved_for_review" and first_roll["roll_phase"]=="close_reserved",first_roll
        assert register_live_observation_run(c,u,roll_run,**roll_args)==roll_snapshot
        assert roll_reserve("sell")["state"]=="pending_reconciliation"
        partial=c.begin_nested()
        observe_fixture(uuid.UUID(first_roll["attempt_id"]),first_roll["terms"],40,1,
                        roll_now+timedelta(seconds=1),"CANCELLED")
        assert roll_reserve("sell",roll_now+timedelta(seconds=3))["state"]=="roll_close_partial_requires_review"
        partial.rollback()
        observe_fixture(uuid.UUID(first_roll["attempt_id"]),first_roll["terms"],40,2,roll_now+timedelta(seconds=1))
        assert roll_reserve("sell",roll_now+timedelta(minutes=1))["state"]=="roll_window_expired"
        assert roll_reserve("sell",roll_now+timedelta(seconds=1))["state"]=="roll_observation_unavailable"
        assert roll_reserve("sell",roll_now+timedelta(seconds=3),contract=old)["state"]=="stale_or_mismatched_execution_limit"
        second_roll=roll_reserve("sell",roll_now+timedelta(seconds=3))
        assert second_roll["state"]=="reserved_for_review" and second_roll["roll_phase"]=="replacement_reserved",second_roll
        assert second_roll["terms"]["symbol"]=="NIFTYPELOW" and second_roll["terms"]["quantity"]==2
        assert roll_reserve("sell",roll_now+timedelta(seconds=4))["state"]=="pending_reconciliation"
        observe_fixture(uuid.UUID(second_roll["attempt_id"]),second_roll["terms"],100,2,roll_now+timedelta(seconds=4))
        rolled=roll_reserve("sell",roll_now+timedelta(minutes=1))
        assert rolled["state"]=="roll_confirmed" and rolled["post_roll_replay_required"],rolled
        assert not rolled["live_orders_enabled"] and read_live_run_state(c,u,roll_run)["recorded_attempts"]==4
        assert roll_reserve("sell",roll_now+timedelta(minutes=1))==rolled
        # A complete second cycle may reuse the old strike but never its leg ID.
        # Roll back the second cycle to retain the independent original time-stop test.
        second_cycle=c.begin_nested()
        second_now=roll_now+timedelta(minutes=3)
        rd2=gb.Data();rd2.t=gb.np.arange(d*1440+555,basket_minute+6,dtype="int64")
        rd2.o=rd2.c=gb.np.full(len(rd2.t),25000.);rd2.base=1;rd2._strict_paper=True
        def cycle_series(price):
            x=gb.np.full(len(rd2.t),float(price))
            return rd2.t,x,x,x,x
        rd2.opt={(expiry,"CE",25000.):cycle_series(100),(expiry,"PE",24900.):cycle_series(40),
                 (expiry,"PE",25000.):cycle_series(100),(expiry,"PE",25100.):cycle_series(150)}
        rd2.strikes=rd.strikes.copy();rd2._basket_catalog_strikes=rd2.strikes.copy()
        rd2.opt_contract_lot={k:1 for k in rd2.opt}
        rows2=[(int(t),25000.,25001.,24999.,25000.,10) for t in rd2.t]
        marks2=[(m,{("NSE","NSE-NIFTYTEST"):100,("NSE","NSE-NIFTYPELOW"):40})
                for m in (basket_minute+4,basket_minute+5)]
        lid2=uuid.UUID(rolled["replacement_leg_id"])
        def advance(side,when=second_now,**changes):
            evidence=dict(account_id=str(account),contract=replacement if side=="buy" else old,
                side=side,quantity=2,limit_price="40" if side=="buy" else "100",observed_at=when)
            if side=="sell":evidence["product"]="MIS"
            evidence.update(changes)
            return reserve_first_basket_roll(c,u,roll_run,engine=gb,settings=roll_settings,
                leg_ids=[roll_ce,lid2],bars=marks2,now=when,spot_samples=rows2,dataset=rd2,
                route=route,limit_evidence=evidence,catalog=roll_catalog,advance=True)
        closing2=advance("buy")
        assert closing2["state"]=="reserved_for_review" and closing2["leg_id"]==str(lid2),closing2
        assert advance("sell")["state"]=="pending_reconciliation"
        observe_fixture(uuid.UUID(closing2["attempt_id"]),closing2["terms"],40,2,second_now+timedelta(seconds=1))
        opening2=advance("sell",second_now+timedelta(seconds=3))
        assert opening2["state"]=="reserved_for_review" and opening2["leg_id"]!=str(roll_pe),opening2
        assert opening2["terms"]["symbol"]=="NIFTYPE"
        observe_fixture(uuid.UUID(opening2["attempt_id"]),opening2["terms"],100,2,second_now+timedelta(seconds=4))
        assert advance("sell",second_now+timedelta(seconds=6))["state"]=="roll_budget_exhausted"
        from gb_backend.execution.pg_order_lifecycle import review_confirmed_basket_exit
        review2=review_confirmed_basket_exit(c,u,roll_run,engine=gb,settings=roll_settings,
            leg_ids=[roll_ce,uuid.UUID(opening2["leg_id"])],
            bars=[(m,{("NSE","NSE-NIFTYTEST"):90,("NSE","NSE-NIFTYPE"):95})
                  for m in range(basket_minute+7,basket_minute+10)],now=stamp+timedelta(minutes=10))
        assert review2["state"]=="basket_exit_signal_review" and review2["completed_rolls"]==2,review2
        assert review2["gross"]=="270" and review2["trigger_minute"]==basket_minute+9,review2
        assert read_live_run_state(c,u,roll_run)["recorded_attempts"]==6
        assert register_live_observation_run(c,u,roll_run,**roll_args)==roll_snapshot
        second_cycle.rollback()
        # Reuse the same basket exit review/reservation after a fully observed
        # first roll. Time stop retains 10:00 origin, not 10:03 replacement.
        from gb_backend.execution.pg_order_lifecycle import review_confirmed_basket_exit
        from gb_backend.execution.confirmed_run_review import project_confirmed_review
        new_lid=uuid.UUID(rolled["replacement_leg_id"])
        live_ids=[roll_ce,new_lid]
        def after_marks(when):
            until=basket_minute+3+int((when-roll_now).total_seconds()//60)
            return [(m,{("NSE","NSE-NIFTYTEST"):90,("NSE","NSE-NIFTYPELOW"):95})
                    for m in range(basket_minute+4,until)]
        def after_review(when,marks=None):
            return review_confirmed_basket_exit(c,u,roll_run,engine=gb,settings=roll_settings,
                leg_ids=live_ids,bars=after_marks(when) if marks is None else marks,now=when)
        before_exit=roll_now+timedelta(minutes=6)
        assert after_review(before_exit)["state"]=="awaiting_basket_exit_signal"
        exit_now=roll_now+timedelta(minutes=7)
        review=after_review(exit_now)
        assert review["state"]=="basket_exit_signal_review" and review["reason"]=="Square-off",review
        assert review["trigger_minute"]==basket_minute+9 and review["gross"]=="150",review
        assert review["completed_rolls"]==1 and not review["live_orders_enabled"]
        assert {l["leg_id"] for l in review["legs"]}=={str(roll_ce),str(new_lid)}
        assert after_review(exit_now,[])["state"]=="incomplete_post_roll_marks"
        current=read_live_run_state(c,u,roll_run)
        samples={key:[(m,p,p,p,p,10) for m,prices in after_marks(exit_now) for p in [prices[key]]]
                 for key in after_marks(exit_now)[0][1]}
        projected=project_confirmed_review(c,u,roll_run,current,samples,exit_now,engine=gb)
        assert projected["state"]=="basket_exit_signal_review" and projected["completed_rolls"]==1,projected
        assert {l["leg_id"] for l in projected["candidates"]}=={str(roll_ce),str(new_lid)}
        def reserve_final(when,choice):
            evidence=dict(account_id=str(account),contract=choice["contract"],side=choice["side"],
                quantity=choice["quantity"],limit_price="90",observed_at=when)
            return reserve_next_basket_close(c,u,roll_run,engine=gb,settings=roll_settings,
                leg_ids=live_ids,bars=after_marks(when),now=when,limit_evidence=evidence,catalog=roll_catalog)
        final_first=reserve_final(exit_now,review["legs"][0])
        assert final_first["state"]=="reserved_for_review",final_first
        assert reserve_final(exit_now,review["legs"][0])["state"]=="pending_reconciliation"
        observe_fixture(uuid.UUID(final_first["attempt_id"]),final_first["terms"],90,1,
                        exit_now+timedelta(seconds=1),"CANCELLED")
        after_partial=exit_now+timedelta(minutes=1)
        residual=after_review(after_partial)
        assert residual["state"]=="basket_exit_signal_review" and residual["residual_review"],residual
        assert next(x["quantity"] for x in residual["legs"] if x["leg_id"]==final_first["leg_id"])==1
        close_clock=after_partial
        for _ in range(2):
            decision=after_review(close_clock)
            reserved=reserve_final(close_clock,decision["legs"][0])
            assert reserved["state"]=="reserved_for_review",reserved
            observe_fixture(uuid.UUID(reserved["attempt_id"]),reserved["terms"],90,
                            reserved["terms"]["quantity"],close_clock+timedelta(seconds=1))
            close_clock+=timedelta(minutes=1)
        assert after_review(close_clock)["state"]=="flat"
        assert read_live_run_state(c,u,roll_run)["realized_gross"]=="160"
        # One saved single-leg condition strategy, same confirmed ledger and
        # actual shared signal evaluator; signal at completed 10:00 spot bar
        # becomes an exit-review trigger at 10:01, not an order/fill.
        condition_run,condition_leg,condition_entry=uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
        condition_settings=dict(general=dict(tf=1,chart="spot"),ind={},
            cases=[dict(on=True,action="BUY",opt="CE",entry=[],
                exit=[dict(l="close",op="above",r="number",num=24010)],
                sl=dict(mode="none"),tp=dict(mode="none"))])
        cond_saved=save_strategy(c,u,"Condition review fixture","N50",condition_settings)
        register_live_observation_run(c,u,condition_run,**dict(run_args,
            strategy_id=uuid.UUID(cond_saved["strategy_id"]),strategy_revision=cond_saved["snapshot_hash"]))
        cond_terms=dict(original,reference="GB"+condition_entry.hex[:18].upper(),
                        symbol="NIFTYTEST",side="buy",quantity=2,limit_price="100")
        stage_live_order_attempt(c,u,condition_run,condition_entry,condition_leg,0,cond_terms,catalog)
        observe_fixture(condition_entry,cond_terms,100,2,stamp)
        from gb_backend.execution.confirmed_run_review import project_confirmed_review
        cond_now=stamp+timedelta(minutes=3)
        cond_state=read_live_run_state(c,u,condition_run)
        cond_spot=[]
        for m in range(basket_minute-45,basket_minute+3):
            p=24020. if m==basket_minute else 24000.
            cond_spot.append((m,p,p,p,p,None))
        cond_options={("NSE","NSE-NIFTYTEST"):[(m,100.,100.,100.,100.,1)
                      for m in range(basket_minute+1,basket_minute+3)]}
        result=project_confirmed_review(c,u,condition_run,cond_state,cond_options,cond_now,
                                       engine=gb,spot_samples=cond_spot)
        assert result["state"]=="exit_signal_review" and result["reason"]=="Signal Exit",result
        assert result["trigger_minute"]==basket_minute+1 and result["candidates"][0]["quantity"]==2
        assert result["condition_evidence"]=="completed_session_bars"
        assert read_live_run_state(c,u,condition_run)==cond_state
        assert project_confirmed_review(c,u,condition_run,cond_state,cond_options,cond_now,
            engine=gb,spot_samples=cond_spot[1:])["state"]=="condition_history_incomplete"
        # The trusted reservation path independently derives the same signal
        # from complete session samples and does not accept caller signal times.
        from gb_backend.execution.basket_close_coordination import reserve_single_leg_close
        cond_contract=cond_state["legs"][0]["contract_identity"]
        cond_bars=[row[:5] for row in cond_options[("NSE","NSE-NIFTYTEST")]]
        cond_limit=dict(account_id=cond_state["account_id"],contract=cond_contract,
            side="sell",quantity=2,limit_price="101",observed_at=cond_now)
        def reserve_condition(samples):
            return reserve_single_leg_close(c,u,condition_run,condition_leg,
                engine=gb,settings=condition_settings,contract=cond_contract,bars=cond_bars,
                now=cond_now,limit_evidence=cond_limit,catalog=catalog,condition_samples=samples)
        assert reserve_condition(None)["state"]=="condition_history_incomplete"
        assert reserve_condition(cond_spot[1:])["state"]=="condition_history_incomplete"
        assert read_live_run_state(c,u,condition_run)==cond_state
        cond_tx=c.begin_nested()
        reserved=reserve_condition(cond_spot)
        assert reserved["state"]=="reserved_for_review" and reserved["reason"]=="Signal Exit",reserved
        assert reserved["trigger_minute"]==basket_minute+1 and reserved["terms"]["quantity"]==2
        assert reserved["terms"]["limit_price"]=="101" and not reserved["live_orders_enabled"]
        assert reserve_condition(cond_spot)["state"]=="pending_reconciliation"
        assert read_live_run_state(c,u,condition_run)["legs"][0]["remaining_quantity"]==2
        cond_tx.rollback()
        assert read_live_run_state(c,u,condition_run)==cond_state
        marks=[(basket_minute+1,{("NSE","NSE-NIFTYTEST"):80,("NSE","NSE-NIFTYPE"):60}),
               (basket_minute+2,{("NSE","NSE-NIFTYTEST"):95,("NSE","NSE-NIFTYPE"):55})]
        def reserve(bars,when,evidence):
            return reserve_next_basket_close(c,u,basket_run,engine=gb,settings=basket_settings,
                leg_ids=[long_leg,short_leg],bars=bars,now=when,limit_evidence=evidence,catalog=basket_catalog)
        now=stamp+timedelta(minutes=3)
        from gb_backend.execution.confirmed_run_review import project_confirmed_review
        basket_state=read_live_run_state(c,u,basket_run)
        samples={key:[(minute,p[key],p[key],p[key],p[key],1) for minute,p in marks]
                 for key in marks[0][1]}
        reviewed=project_confirmed_review(c,u,basket_run,basket_state,samples,now,engine=gb)
        assert reviewed["state"]=="basket_exit_signal_review",reviewed
        assert [x["side"] for x in reviewed["candidates"]]==["buy","sell"]
        assert not reviewed["live_orders_enabled"] and read_live_run_state(c,u,basket_run)==basket_state
        assert project_confirmed_review(c,u,basket_run,basket_state,{},now,engine=gb)["state"]=="incomplete_post_fill_bars"
        # A second exact saved fixed basket has a whole-basket spot exit.
        # Use the same ledger, same-day completed spot history and option marks.
        import copy
        signal_basket=copy.deepcopy(basket_settings)
        signal_basket["cases"][0]["basket"]={}
        signal_basket["cases"][0]["exit"]=condition_settings["cases"][0]["exit"]
        sb=save_strategy(c,u,"Spot condition basket fixture","N50",signal_basket)
        sr,slid,llid=uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
        register_live_observation_run(c,u,sr,**dict(run_args,
            strategy_id=uuid.UUID(sb["strategy_id"]),strategy_revision=sb["snapshot_hash"]))
        for lid,symbol,side,price in ((slid,"NIFTYTEST","sell",100),(llid,"NIFTYPE","buy",50)):
            aid=uuid.uuid4()
            expected=dict(original,reference="GB"+aid.hex[:18].upper(),symbol=symbol,side=side,quantity=1,limit_price=str(price))
            stage_live_order_attempt(c,u,sr,aid,lid,0,expected,basket_catalog)
            observe_fixture(aid,expected,price,1,stamp)
        signal_state=read_live_run_state(c,u,sr)
        result=project_confirmed_review(c,u,sr,signal_state,samples,now,engine=gb,spot_samples=cond_spot)
        assert result["state"]=="basket_exit_signal_review" and result["reason"]=="Signal Exit",result
        assert result["trigger_minute"]==basket_minute+1 and result["condition_evidence"]=="completed_session_bars"
        assert [x["leg_id"] for x in result["candidates"]]==[str(slid),str(llid)]
        assert read_live_run_state(c,u,sr)==signal_state
        def signal_reserve(spot):
            return reserve_next_basket_close(c,u,sr,engine=gb,settings=signal_basket,
                leg_ids=[llid,slid],bars=marks,now=now,limit_evidence={},catalog=basket_catalog,spot_samples=spot)
        assert signal_reserve(None)["state"]=="condition_history_incomplete"
        result=signal_reserve(cond_spot)
        assert result["state"]=="fresh_execution_limit_required" and result["candidate"]["leg_id"]==str(slid)
        assert read_live_run_state(c,u,sr)==signal_state
        candidate=reserve(marks,now,{})
        assert candidate["state"]=="fresh_execution_limit_required",candidate
        assert candidate["candidate"]["leg_id"]==str(short_leg)
        limit=dict(account_id=str(account),contract=candidate["candidate"]["contract"],side="buy",quantity=1,
                   limit_price="95",observed_at=now)
        first=reserve(marks,now,limit)
        assert first["state"]=="reserved_for_review" and first["terms"]["symbol"]=="NIFTYTEST"
        assert reserve(marks,now,limit)["state"]=="pending_reconciliation"
        first_id=uuid.UUID(first["attempt_id"])
        observe_fixture(first_id,first["terms"],95,1,now)
        marks.extend([(basket_minute+3,{("NSE","NSE-NIFTYTEST"):80,("NSE","NSE-NIFTYPE"):60}),
                      (basket_minute+4,{("NSE","NSE-NIFTYTEST"):75,("NSE","NSE-NIFTYPE"):70})])
        now+=timedelta(minutes=2)
        candidate=reserve(marks,now,{})
        assert candidate["state"]=="fresh_execution_limit_required",candidate
        assert candidate["candidate"]["leg_id"]==str(long_leg)
        last=reserve(marks,now,dict(account_id=str(account),contract=candidate["candidate"]["contract"],
            side="sell",quantity=1,limit_price="70",observed_at=now))
        assert last["state"]=="reserved_for_review" and last["terms"]["symbol"]=="NIFTYPE"
        # A terminal zero-fill observation must not reserve a retry. Roll
        # back only this fixture branch, then verify the successful flat path.
        cancel_branch=c.begin_nested()
        observe_fixture(uuid.UUID(last["attempt_id"]),last["terms"],70,0,now,status="CANCELLED")
        later=now+timedelta(minutes=2)
        more_marks=marks+[(basket_minute+5,{("NSE","NSE-NIFTYTEST"):75,("NSE","NSE-NIFTYPE"):70}),
                          (basket_minute+6,{("NSE","NSE-NIFTYTEST"):75,("NSE","NSE-NIFTYPE"):70})]
        assert reserve(more_marks,later,{})["state"]=="zero_fill_exit_requires_review"
        cancelled=read_live_run_state(c,u,basket_run)
        assert not cancelled["pending_bindings"]
        assert next(l for l in cancelled["legs"] if l["leg_id"]==str(long_leg))["remaining_quantity"]==1
        assert c.execute(text("""SELECT count(*) FROM gb_private.broker_run_attempts
            WHERE owner_id=:u AND run_id=:r"""),{"u":u,"r":basket_run}).scalar_one()==4
        cancel_branch.rollback()
        # Explicit cancellation is journaled separately from the immutable
        # original order. Only independently observed cancellation permits
        # a fresh, recomputed closing-order replacement.
        from gb_backend.execution.live_dispatch import (
            claim_cancel,record_cancel_outcome,read_cancel_state,cancel_reserved_live_attempt)
        replace_branch=c.begin_nested()
        aid=uuid.UUID(last["attempt_id"])
        bterms=execution_binding(dict(last["terms"],order_id="B"+aid.hex[:20]))
        bind_observed_order(c,u,account,aid,bterms)
        open_obs=dict(actual,order_binding=bterms,reference=bterms["reference"],order_id=bterms["order_id"],
            quantity=1,filled_quantity=0,remaining_quantity=1,filled_notional="0",
            fills=[],broker_status="OPEN",state="accepted",observed_at=now.isoformat())
        record_observed_order(c,u,aid,account,open_obs)
        cancel_id=uuid.uuid4()
        try:claim_cancel(c,u,aid,cancel_id,now+timedelta(seconds=6),purpose="replace_exit")
        except Denied as exc:assert str(exc)=="cancel_observation_stale"
        else:raise AssertionError("stale cancellation evidence accepted")
        assert claim_cancel(c,u,aid,cancel_id,now,purpose="replace_exit")["terms"]==bterms
        assert read_cancel_state(c,u,aid)["state"]=="unknown"
        try:claim_cancel(c,u,aid,uuid.uuid4(),now,purpose="replace_exit")
        except Denied as exc:assert str(exc)=="cancel_already_claimed"
        else:raise AssertionError("duplicate cancellation claim")
        ack=dict(reference=bterms["reference"],order_id=bterms["order_id"],broker_status="CANCELLED",
            state="awaiting_reconciliation",confirmed_fill=False,execution_eligible=False)
        try:record_cancel_outcome(c,u,aid,cancel_id,dict(ack,order_id="OTHER"))
        except ValueError:pass
        else:raise AssertionError("wrong cancellation acknowledgement accepted")
        assert record_cancel_outcome(c,u,aid,cancel_id,ack)["outcome"]=="acknowledged"
        assert not read_cancel_state(c,u,aid)["replacement_review_allowed"]
        assert reserve(more_marks,later,{})["state"]=="pending_reconciliation"
        observe_fixture(aid,last["terms"],70,0,now,status="CANCELLED")
        cancel=read_cancel_state(c,u,aid)
        assert cancel["state"]=="cancelled_confirmed" and cancel["replacement_review_allowed"],cancel
        fresh=reserve(more_marks,later,dict(account_id=str(account),contract=candidate["candidate"]["contract"],
            side="sell",quantity=1,limit_price="75",observed_at=later))
        assert fresh["state"]=="reserved_for_review" and fresh["attempt_id"]!=last["attempt_id"],fresh
        assert fresh["terms"]["quantity"]==1 and fresh["terms"]["limit_price"]=="75"
        assert read_live_attempt(c,u,aid)["terms"]==last["terms"]
        try:cancel_reserved_live_attempt()
        except Denied as exc:assert str(exc)=="live_mutations_disabled"
        else:raise AssertionError("production cancellation enabled")
        replace_branch.rollback()
        observe_fixture(uuid.UUID(last["attempt_id"]),last["terms"],70,1,now)
        assert read_live_run_state(c,u,basket_run)["state"]=="flat"
        save.rollback()
    # Prior session history uses the original run route and no browser-supplied date.
    from unittest.mock import patch
    from groww_paper_candles import EPOCH
    fake.workspace=authenticated
    fake._run_observation_scope=lambda *args,**kwargs:ChartsMixin._run_observation_scope(fake,*args,**kwargs)
    minute=int((datetime(2026,12,3,10,0)-EPOCH).total_seconds()//60)
    def historical(session,token,ucc,**kwargs):
        assert session.trust_env is False and (token,ucc)==("fixture","FIXTURE")
        assert kwargs==dict(exchange="NSE",segment="CASH",groww_symbol="NSE-NIFTY",
                            now=datetime(2026,12,3,15,30,tzinfo=IST))
        return dict(rows=[(minute,24000.,24002.,23999.,24001.,None)],
                    expected_minutes=375,missing_minutes=374,continuity_verified=False,execution_eligible=False)
    with patch("gb_backend.workspace.shared.fetch_paper_candles",side_effect=historical) as reader:
        try:ChartsMixin.read_live_run_history(fake,"other",dict(run_id=str(run_id)))
        except Denied:pass
        else:raise AssertionError("cross-owner history allowed")
        reader.assert_not_called()
        history=ChartsMixin.read_live_run_history(fake,"owner",dict(run_id=str(run_id)))
        assert history["session_day"]=="2026-12-03" and history["data_account_id"]==str(account)
        assert history["missing_minutes"]==374
        assert history["matched_markers"]==sum(stamp.timestamp()*1000<=m["time_ms"]<stamp.timestamp()*1000+60000 for m in history["markers"])
        assert history["chart"]["closed"][0]["start_ms"]==int(stamp.timestamp()*1000)
        assert not history["continuity_verified"] and not history["live_orders_enabled"]
        assert len(history["markers"])==3 and reader.call_count==1
        assert history["payoff_basis"]["state"]=="flat"
        assert history["exit_review"]["state"]=="flat" and not history["exit_review"]["candidates"]
    with w.workspace(v) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_run_attempts")).scalar_one()==0
        for fn,ident in ((read_live_attempt,attempt_id),(read_chart,run_id)):
            try:fn(c,v,ident)
            except Denied:pass
            else:raise AssertionError("cross-owner live run evidence")
    for sql_statement in ("DELETE FROM gb_private.broker_dispatch_claims",
                          "UPDATE gb_private.broker_dispatch_outcomes SET outcome='unknown'",
                          "DELETE FROM gb_private.broker_run_attempts",
                          "UPDATE gb_private.broker_run_attempts SET event_index=0",
                          "UPDATE gb_private.strategy_runs SET status='running' WHERE execution_mode='live'"):
        try:
            with w.workspace(u) as c:c.execute(text(sql_statement))
        except DBAPIError:pass
        else:raise AssertionError("immutable evidence or live start accepted")
    with w._engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_run_attempts")).scalar_one()==0
    print("BROKER OBSERVATION LEDGER PASS: immutable binding, monotonic fills, terminal state, RLS, no Paper mutation",flush=True)


def exercise_schema_evidence(pools):
    """Real disposable DB: schema metadata ACLs and immutable source basis."""
    for service, (db, _, _) in SERVICES.items():
        pool = pools[service]
        ctx = pool.workspace(uuid.uuid4()) if service == 'workspace' else pool.transaction()
        with ctx as c:
            assert c.execute(text('SELECT version_num FROM public.alembic_version')).scalar_one() == required_revisions[db]
            for privilege in ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER'):
                assert not c.execute(text("SELECT has_table_privilege(current_user,'public.alembic_version',:p)"), {'p': privilege}).scalar_one()
        ctx = pool.workspace(uuid.uuid4()) if service == 'workspace' else pool.transaction()
        try:
            with ctx as c:
                c.execute(text('UPDATE public.alembic_version SET version_num=version_num'))
        except DBAPIError as exc:
            assert exc.orig.sqlstate in ('42501', '25006'), exc.orig.sqlstate
        else:
            raise AssertionError('Runtime schema metadata mutation accepted')
    with pools['ingest'].transaction() as c:
        # Existing synthetic market fixture from exercise_market, not production evidence.
        row = c.execute(text("SELECT instrument_id,trade_day,provider,observed_at FROM gb_market.daily_observations WHERE provider='yahoo' ORDER BY trade_day LIMIT 1")).mappings().one()
        binding = dict(row)
        c.execute(text("INSERT INTO gb_market.daily_price_basis(instrument_id,trade_day,provider,observed_at,basis) VALUES(:instrument_id,:trade_day,:provider,:observed_at,'auto_adjust_false')"), binding)
        try:
            with c.begin_nested():
                c.execute(text("INSERT INTO gb_market.daily_price_basis(instrument_id,trade_day,provider,observed_at,basis) VALUES(:instrument_id,:trade_day,:provider,:observed_at+interval '1 second','auto_adjust_false')"), binding)
        except DBAPIError as exc:
            assert exc.orig.sqlstate == '23503', exc.orig.sqlstate
        else:
            raise AssertionError('Orphan daily price basis accepted')
        try:
            with c.begin_nested():
                c.execute(text("""INSERT INTO gb_market.financial_facts(instrument_id,source,dataset,metric,period,observed_at,published_day,version,value)
                    VALUES(:instrument_id,'yahoo','info','schema_fixture',CURRENT_DATE,now(),CURRENT_DATE-1,repeat('0',64),1)"""), binding)
        except DBAPIError as exc:
            assert exc.orig.sqlstate == '23514', exc.orig.sqlstate
        else:
            raise AssertionError('Impossible filing chronology accepted')
    with pools['reader'].transaction() as c:
        assert c.execute(text('SELECT basis FROM gb_market.daily_price_basis')).scalars().all() == ['auto_adjust_false']
    for service in ('reader', 'ingest'):
        try:
            with pools[service].transaction() as c:
                c.execute(text('DELETE FROM gb_market.daily_price_basis'))
        except DBAPIError as exc:
            assert exc.orig.sqlstate in ('42501', '25006'), exc.orig.sqlstate
        else:
            raise AssertionError('Immutable price basis deletion accepted')
    print('SCHEMA EVIDENCE PASS: exact head, read-only revision, source basis FK, filing chronology, append-only ACLs', flush=True)


def exercise_runtime_privilege_drift(pools,admin_args):
    """Check fail-closed checkout and restore each ACL on the disposable cluster."""
    from sqlalchemy.exc import DisconnectionError,InvalidRequestError
    reader=pools["reader"]
    cases=(
        ("postgres","TEMPORARY ON DATABASE gb_market",
         "SELECT has_database_privilege('gb_reader_login','gb_market','TEMP')"),
        ("postgres","CONNECT ON DATABASE gb_core",
         "SELECT has_database_privilege('gb_reader_login','gb_core','CONNECT')"),
        ("gb_market","INSERT ON TABLE public.alembic_version",
         "SELECT has_table_privilege('gb_reader_login','public.alembic_version','INSERT')"),
    )
    for db,privilege,has_privilege in cases:
        assert reader.check_ready()
        with psycopg.connect(dbname=db,autocommit=True,**admin_args) as admin:
            assert admin.execute(has_privilege).fetchone()==(False,)
            admin.execute("GRANT "+privilege+" TO gb_reader_login")
            try:
                assert admin.execute(has_privilege).fetchone()==(True,)
                try:reader.check_ready()
                except (DisconnectionError,InvalidRequestError):pass
                else:raise AssertionError("Reader checkout accepted changed fixture ACL")
                assert pools["ingest"].check_ready()
            finally:
                admin.execute("REVOKE "+privilege+" FROM gb_reader_login")
            assert admin.execute(has_privilege).fetchone()==(False,)
        assert reader.check_ready()
    print("RUNTIME ACL PASS: drift rejected on checkout, other service unaffected, original grants restored",flush=True)


def exercise_calendar_supersession_upgrade(args):
    """Rollback-only populated Market014->015 on a separate fresh CI database.

    The actual deployed fork may also use a revision named Market015; this
    independently exercises only the canonical repo's exact migration chain.
    """
    db="gb_calendar_supersession_test"
    if (os.environ.get("GITHUB_ACTIONS")!="true"
            or os.environ.get("RUNNER_ENVIRONMENT")!="github-hosted"
            or os.environ.get("GB_PG_DISPOSABLE")!="yes"
            or args!=dict(host="127.0.0.1",port=5433,user="gb_admin",password="disposable-ci-fixture")):
        raise RuntimeError("Exact hosted disposable calendar upgrade required")
    created=False
    try:
        with psycopg.connect(dbname="postgres",autocommit=True,**args) as admin:
            assert 180000<=int(admin.execute("SHOW server_version_num").fetchone()[0])<190000
            assert {r[0] for r in admin.execute("SELECT datname FROM pg_database")}=={"postgres","template0","template1"}
            assert {r[0] for r in admin.execute("SELECT rolname FROM pg_roles WHERE left(rolname,3)<>'pg_'")}=={"gb_admin"}
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
            created=True
        fixture=create_engine(URL.create("postgresql+psycopg",username=args["user"],
            password=args["password"],host=args["host"],port=args["port"],database=db),hide_parameters=True)
        try:
            from test_calendar_supersession import seed_disposable_preupgrade,regression_disposable_postgres
            with fixture.connect() as c:
                tx=c.begin()
                try:
                    command.upgrade(config_for("market",c),"market_014")
                    seed_disposable_preupgrade(c)
                    command.upgrade(config_for("market",c),HEADS["market"])
                    regression_disposable_postgres(c,preseeded=True)
                finally:
                    # In addition to the fixture database rows, Market001's
                    # transaction-local cluster roles must not survive here.
                    tx.rollback()
        finally:
            fixture.dispose()
        print("MARKET015 CALENDAR SUPERSESSION disposable PostgreSQL PASS: populated upgrade, exact two-date history, provenance, generation, rollback, idempotence and permissions",flush=True)
    finally:
        if created:
            with psycopg.connect(dbname="postgres",autocommit=True,**args) as admin:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(db)))
                assert {r[0] for r in admin.execute("SELECT rolname FROM pg_roles WHERE left(rolname,3)<>'pg_'")}=={"gb_admin"}


def main():
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise SystemExit("Disposable CI cluster required")
    assert required_revisions == {database:HEADS[name] for name,database in DATABASES.items()}
    password=os.environ["GB_PG_FIXTURE_PASSWORD"]
    port=int(os.environ.get("GB_PG_PORT","5433"))
    args=dict(host="127.0.0.1",port=port,user="gb_admin",password=password)
    exercise_calendar_supersession_upgrade(args)
    with psycopg.connect(dbname="postgres",autocommit=True,**args) as c:
        for db in ("gb_core","gb_market"):
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
    for target,db in (("core","gb_core"),("market","gb_market")):
        engine=create_engine(URL.create("postgresql+psycopg",username="gb_admin",password=password,host="127.0.0.1",port=port,database=db),hide_parameters=True)
        if target=='core':
            with engine.begin() as c:command.upgrade(config_for(target,c),'core_001')
            with engine.begin() as c:command.upgrade(config_for(target,c),'core_100')
            from test_completed_backtest_pg import exercise_core_100_upgrade
            exercise_core_100_upgrade(engine)
            with engine.begin() as c:command.upgrade(config_for(target,c),'core_105')
            from pg_multicase_observation_ci import exercise_core_105_observation_upgrade
            exercise_core_105_observation_upgrade(engine)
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
        exercise_runtime_privilege_drift(pools,args)
        # A brand-new empty migrated database must serve canonical HTTPS startup
        # without legacy SQLite, owner rows or provider data.
        from unittest.mock import patch
        from starlette.testclient import TestClient
        from gb_backend.web.pg_identity_api import app_factory
        with patch.dict(os.environ,{"GB_AUTH_ORIGIN":"https://desk.example",
                  "GB_RUNTIME_DIR":str(directory),"GB_PG_PORT":str(port),
                  "GB_LIVE_EXECUTION":"","GB_PAPER_RECOVERY":"","GB_LIVE_RECONCILIATION":"",
                  "GB_LIVE_STRATEGY_REVIEW":"","GB_STRESS_OBSERVER":""}):
            with TestClient(app_factory(),base_url="https://desk.example"):
                pass
        print("EMPTY POSTGRES STARTUP PASS: all canonical HTTPS service pools",flush=True)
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
        from test_private_upstox_archive import exercise_private_upstox_archive
        archive_owner,archive_stranger=uuid.uuid4(),uuid.uuid4()
        with pools["identity"].transaction() as c:
            for uid,name in ((archive_owner,"upx_archive_owner"),(archive_stranger,"upx_archive_stranger")):
                c.execute(text("INSERT INTO gb_identity.users(uid,username,password_hash,password_salt,password_iterations,role) VALUES(:u,:n,:h,:s,600000,'trader')"),
                          dict(u=uid,n=name,h=bytes(32),s=bytes(32)))
        exercise_private_upstox_archive(pools,archive_owner,archive_stranger)
        exercise_observed_orders(pools,u,v)
        from pg_kotak_recovery_ci import exercise_kotak_recovery
        # Dedicated two-connection test pool only for the actual advisory-lock race.
        kotak_race_pool=RuntimePool("workspace",pw["workspace"],port=port,pool_size=2)
        try:
            exercise_kotak_recovery(pools,kotak_race_pool)
        finally:
            kotak_race_pool.dispose()
        from pg_multicase_observation_ci import exercise_multicase_observation
        exercise_multicase_observation(pools)
        from pg_paper_receipt_ci import exercise_paper_receipt
        exercise_paper_receipt(pools)

        from pg_multicase_coordination_review_ci import exercise_multicase_coordination_review
        exercise_multicase_coordination_review(pools)

        from pg_workspace_ci import exercise_workspace
        quota_admin=create_engine(URL.create("postgresql+psycopg",username="gb_admin",password=password,
            host="127.0.0.1",port=port,database="gb_core"),hide_parameters=True)
        # Normal fixture services stay pool_size=1. The quota race needs
        # two simultaneous real workspace-role sessions, solely in this test.
        quota_race_pool=RuntimePool("workspace",pw["workspace"],port=port,pool_size=2)
        try:
            exercise_workspace(pools,directory,quota_admin,quota_race_pool)
        finally:
            quota_race_pool.dispose()
            quota_admin.dispose()
        from pg_daily_portfolio_ci import exercise_daily_portfolio
        exercise_daily_portfolio(pools)
        # Isolate the market suite from prior suites' deliberate login-throttling tests.
        # This runner is restricted to a disposable CI database; production limits are unchanged.
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_market_ci import exercise_market
        exercise_market(pools,Path(tmp.name))
        exercise_schema_evidence(pools)
        audit = reconcile(directory, port)
        assert audit['schema'] == required_revisions and audit['roles_verified']
        assert audit['read_only'] and not audit['coverage_verified'] and audit['import_receipts'], audit
        core_structure=audit["structure"]["core"]
        market_structure=audit["structure"]["market"]
        attachments=next(x for x in core_structure["tables"] if x["table_name"]=="lab_attachments")
        assert attachments["rls"] and attachments["force_rls"] and attachments["owner_scoped"]
        assert attachments["foreign_keys"]==3 and attachments["primary_keys"]==1
        assert not attachments["public_table_grant"] and not attachments["invalid_indexes"]
        assert market_structure["totals"]["tables"]>0 and market_structure["totals"]["foreign_keys"]>0
        assert any(x["table"]=="gb_market.financial_facts" and x["issue"]=="unvalidated_constraints"
                   for x in market_structure["issues"])
        print("POSTGRES STRUCTURE AUDIT PASS: actual constraints, indexes and owner RLS",flush=True)
        from pg_index_minutes_ci import exercise_minutes
        exercise_minutes(pools,Path(tmp.name))
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_reference_ci import exercise_reference
        exercise_reference(pools,Path(tmp.name))
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_derivative_ci import exercise_derivatives
        exercise_derivatives(pools,Path(tmp.name))
        from test_backtest_model_snapshot_pg import exercise_model_snapshot_storage
        fixture_admin=create_engine(URL.create("postgresql+psycopg",username="gb_admin",password=password,
            host="127.0.0.1",port=port,database="gb_core"),hide_parameters=True)
        try:
            exercise_model_snapshot_storage(pools,fixture_admin)
            from test_long_backtest_worker_pg import exercise_long_worker
            exercise_long_worker(pools,fixture_admin,port,pw["workspace"],pw["reader"],tmp.name)
        finally:
            fixture_admin.dispose()
        # Earlier HTTP suites intentionally exercise login throttling and
        # repeated sign-ins. The browser suite gets its own quota on this
        # disposable cluster only; production rate limits are unchanged.
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_reference_ci import exercise_spot_acquisition
        exercise_spot_acquisition(pools,Path(tmp.name))
        from pg_setup_source_ci import exercise_setup_source
        exercise_setup_source(pools)
        from pg_premium_context_ci import exercise_premium_context
        exercise_premium_context(pools,Path(tmp.name))
        from pg_setup_eligibility_ci import exercise_setup_eligibility
        exercise_setup_eligibility(pools)
        from pg_mapped_setup_ci import exercise_mapped_setup
        exercise_mapped_setup(pools,Path(tmp.name))
        from pg_setup_reproduction_ci import exercise_setup_reproduction
        exercise_setup_reproduction(pools)
        from pg_workspace_browser import exercise_browser
        exercise_browser(pools,directory,Path(tmp.name))
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_project_package_ci import exercise_project_package
        exercise_project_package(pools)
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_project_package_browser import exercise_project_package_browser
        exercise_project_package_browser(pools,directory,Path(tmp.name))
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from test_fault_injection import exercise_guardian_notice_recovery
        exercise_guardian_notice_recovery(pools,directory)
        from pg_reference_ci import exercise_a02_acquisition,exercise_a03_calendar
        exercise_a02_acquisition(pools,Path(tmp.name))
        exercise_a03_calendar(pools,Path(tmp.name))
        # Commits a real complete-universe snapshot (delists unrelated fixtures): must run after browser/other tests.
        from pg_reference_ci import exercise_universe_snapshot
        exercise_universe_snapshot(pools,Path(tmp.name))
        from legacy_history_ci import exercise_coordinated_import
        exercise_coordinated_import(pools,Path(tmp.name))
        from test_notification_delivery import exercise_delivery
        exercise_delivery(pools,directory)
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_market_ci import exercise_calendar_chart
        exercise_calendar_chart(pools)
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_portfolio_scenario_risk_ci import exercise_portfolio_scenario_risk
        exercise_portfolio_scenario_risk(pools)
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_portfolio_scenario_risk_browser import exercise_portfolio_scenario_risk_browser
        exercise_portfolio_scenario_risk_browser(pools,directory,Path(tmp.name))
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))

        from pg_historical_stress_browser import exercise_historical_stress_browser
        exercise_historical_stress_browser(pools,directory,Path(tmp.name))
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_workspace_browser import exercise_calendar_browser
        exercise_calendar_browser(pools,directory,Path(tmp.name))
        # Saved scan alerts use their own reviewed latest-day fixture and
        # bounded owner sweep. Keep this after calendar and other market UI
        # fixtures so it cannot change their expected notification inventory.
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_saved_scan_alert_ci import exercise_saved_scan_alerts
        exercise_saved_scan_alerts(pools)
        # Separate synthetic blind research fixture; reset disposable login
        # throttling as for other authenticated fixture suites.
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_blind_calibration_ci import exercise_blind_calibration
        exercise_blind_calibration(pools)
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_retained_index_stress_ci import exercise_retained_index_stress
        exercise_retained_index_stress(pools)
        from pg_retained_index_stress_ci import exercise_retained_index_stress_browser
        exercise_retained_index_stress_browser(pools,directory,Path(tmp.name))
        from pg_stress_scenario_rehearsal_ci import exercise_stress_scenario_notices
        exercise_stress_scenario_notices(pools)
        # This fixture appends exact index minutes, so it follows the existing
        # archive suites that assert an initially empty market/minute history.
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_workspace_ci import exercise_paired_workspace
        exercise_paired_workspace(pools,directory)
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_sheet_model_iv_ci import exercise_sheet_model_iv
        model_iv_fixture_series=exercise_sheet_model_iv(pools,Path(tmp.name))
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_sheet_model_iv_browser import exercise_sheet_model_iv_browser
        exercise_sheet_model_iv_browser(pools,directory,Path(tmp.name),model_iv_fixture_series)
        with pools["identity"].transaction() as c:
            c.execute(text("DELETE FROM gb_identity.attempts"))
        from pg_visible_workbook_browser import exercise_visible_workbook_browser
        exercise_visible_workbook_browser(pools,directory,Path(tmp.name))
        from test_backtest_source_generation_pg import exercise_backtest_source_generation
        market_fixture_admin=create_engine(URL.create("postgresql+psycopg",username="gb_admin",password=password,
            host="127.0.0.1",port=port,database="gb_market"),hide_parameters=True)
        try:
            exercise_backtest_source_generation(market_fixture_admin,pools["reader"],pools["ingest"])
        finally:
            market_fixture_admin.dispose()
        # Recovery fixture imports an exact independently reviewed synthetic session.
        # It runs last because earlier calendar tests assert an initially empty catalog.
        from test_kotak_recovery_runtime_pg import exercise_kotak_recovery_runtime
        wire_race_pool=RuntimePool("workspace",pw["workspace"],port=port,pool_size=2)
        try:
            exercise_kotak_recovery_runtime(dict(pools,workspace=wire_race_pool))
        finally:
            wire_race_pool.dispose()
        # Exact historical repair seeds its own calendar and index bars;
        # run after fixtures with whole-table assertions, before backup.
        from pg_index_minutes_ci import exercise_exact_spot_repair
        exercise_exact_spot_repair(pools)
        # Active archive witness uses its own disposable account route and
        # reviewed synthetic session, after all exact earlier count assertions.
        from test_private_upstox_active import exercise_active_archive
        exercise_active_archive(pools,archive_owner,archive_stranger)
        # All suites above have stopped writing. Use the same backup CLI code
        # and PostgreSQL major-version clients on the disposable cluster.
        from gb_backend.database import pg_backup
        backup=Path(tmp.name)/"pg-backup"
        receipt=pg_backup.create(backup,password,port=port,timeout=90,confirm_quiesced=True)
        assert pg_backup.verify(backup,timeout=90)==receipt
        # Verify a real retained attachment in the restored copy, in addition
        # to the full schema fingerprint. No data from the archive is exposed.
        from unittest.mock import patch
        original_inspect=pg_backup.inspect_schema
        # Capture only disposable fixture catalog definitions, not stored data.
        # Report the precise object difference if logical restore is unequal.
        source_sections={}
        from gb_backend.database import private_upstox_active_preflight as active_preflight
        from test_private_upstox_active_preflight import fixture_archive_rows,assert_restored_catalogue
        source_active_catalogue={};restored_active_catalogue={}
        source_active_rows=None
        generation_query="""SELECT domain,scope,day,generation
            FROM gb_market.backtest_source_generations ORDER BY domain,scope,day"""
        source_generations=None
        for target,dbname in DATABASES.items():
            with psycopg.connect(dbname=dbname,**args) as source:
                source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                source_sections[target]=pg_backup.schema_sections(source,target)
                source_active_catalogue[target]=active_preflight.inspect_catalogue(source,target)
                if target=="core":
                    source_active_rows=fixture_archive_rows(source,archive_owner)
                if target=="market":
                    source_generations=source.execute(generation_query).fetchall()
        assert source_generations
        def inspect_restore(conn,target,database,revision=None):
            result=original_inspect(conn,target,database,revision)
            if database.startswith("gb_rehearsal_") and result!=receipt["databases"][target]["schema_sha256"]:
                actual=pg_backup.schema_sections(conn,target)
                for section,expected in source_sections[target].items():
                    if actual[section]!=expected:
                        before={pg_backup.canonical(row) for row in expected}
                        after={pg_backup.canonical(row) for row in actual[section]}
                        print("RESTORE SCHEMA DIFF",target,section,
                              "source only",sorted(before-after)[:5],
                              "restored only",sorted(after-before)[:5],flush=True)
            if database.startswith("gb_rehearsal_"):
                restored_active_catalogue[target]=active_preflight.inspect_catalogue(conn,target)
                if target=="core":
                    assert fixture_archive_rows(conn,archive_owner)==source_active_rows
            if target=="market" and database.startswith("gb_rehearsal_"):
                assert conn.execute(generation_query).fetchall()==source_generations
            if target=="core" and database.startswith("gb_rehearsal_"):
                rows=conn.execute("""SELECT content,size_bytes,sha256 FROM gb_private.lab_attachments
                    WHERE filename='evidence.txt'""").fetchall()
                import hashlib
                raw=b"fixture research evidence"
                assert rows==[(raw,len(raw),hashlib.sha256(raw).hexdigest())],rows
            return result
        with patch.object(pg_backup,"inspect_schema",side_effect=inspect_restore):
            restored=pg_backup.rehearse(backup,password,port=port,timeout=90,confirm_scratch=True)
        assert restored["restore_rehearsal"]=="passed" and not restored["restored_to_production"]
        assert_restored_catalogue(source_active_catalogue,restored_active_catalogue)
        print("ACTIVE ARCHIVE DEPLOYMENT PREFLIGHT PASS: read-only exact catalogues, populated old/new rows preserved in restore; fork/artifact blockers remain fail-closed",flush=True)
        with psycopg.connect(dbname="postgres",**args) as c:
            assert not c.execute("SELECT 1 FROM pg_database WHERE datname LIKE 'gb_rehearsal_%'").fetchone()
        # The same authorized services remain connected to original databases.
        verify(directory,port)
        print("POSTGRES BACKUP PASS: both logical archives, checksums, real restored schema and ACL fingerprints",flush=True)
        print("POSTGRES RUNTIME PASS: five real service logins, RLS commit/rollback reset, account isolation, reader denied write",flush=True)
    finally:
        for pool in pools.values():pool.dispose()
        tmp.cleanup()

if __name__=="__main__":main()
