"""Disposable PG only: exact multi-case model identities and observed positions.

No broker request, active reservation, or mutation claim. This is the stopped
observation ledger prerequisite for later per-case execution coordination.
"""
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sys
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from desk_auth import Denied
from groww_paper_candles import IST
from routing_preferences import public
from gb_backend.execution.pg_order_lifecycle import (
    bind_observed_order, pin_multicase_observation_model, read_live_run_state,
    register_live_observation_run, require_active_live_run, record_observed_order,
    stage_live_order_attempt,
)
from gb_backend.execution.live_dispatch import _dispatch_once, _cancel_once, claim_dispatch, claim_cancel
from gb_backend.strategy.pg_strategy_library import save


def _deny(call, expected, kind=Denied):
    try:
        call()
    except kind as exc:
        assert str(exc)==expected, (str(exc), expected)
    else:
        raise AssertionError("unexpected acceptance: "+expected)


def exercise_multicase_observation(pools):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
    import algo_builder as gb
    owner,stranger,account,run,legacy=(uuid4() for _ in range(5))
    day="2026-12-09";now=datetime(2026,12,9,9,17,tzinfo=IST)
    start=gb.day_int(day)*1440+555
    data=gb.Data()
    data.t=gb.np.arange(start,start+2,dtype="int64")
    data.o=data.h=data.l=data.c=gb.np.full(2,24000.)
    data.v=gb.np.full(2,100.)
    data._bars,data._cache={},{}
    expiries=[gb.day_int(x) for x in ("2026-12-10","2026-12-17")]
    data.exp_range={x:(start,start+1) for x in expiries}
    data.exp_lot={x:10 for x in expiries}
    data.opt,data.opt_liq,data.opt_contract_lot,data.strikes={},{},{},{}
    contracts=[]
    catalog={"NSE-NIFTY":dict(exchange="NSE",segment="CASH",exchange_token="1",
        trading_symbol="NIFTY",groww_symbol="NSE-NIFTY",instrument_type="INDEX")}
    for expiry in expiries:
        for opt in ("CE","PE"):
            i=len(contracts)+2
            key=expiry,opt,24000.
            px=gb.np.full(2,100.)
            data.opt[key]=(data.t,px.copy(),px.copy(),px.copy(),px.copy())
            data.opt_contract_lot[key]=10
            data.opt_liq[key]=(gb.np.full(2,100),gb.np.ones(2),1)
            symbol="NIFTYMC"+str(i);name="NSE-"+symbol
            contracts.append(dict(expiry=gb.day_str(expiry),option_type=opt,strike="24000",
                lot_size=10,tick_size="0.05",groww_symbol=name,exchange_token=str(i)))
            catalog[name]=dict(exchange="NSE",segment="FNO",exchange_token=str(i),
                trading_symbol=symbol,groww_symbol=name,instrument_type=opt,underlying_symbol_raw="NIFTY",
                underlying_exchange_token_raw="1",expiry_date_raw=gb.day_str(expiry),
                strike_price_raw="24000",lot_size_raw="10",tick_size_raw="0.05")
    gb._spot_finish(data,lambda _:None)
    gb._opt_finish(data,lambda _:None)
    data._strict_paper=True
    data._basket_catalog_strikes=data.strikes.copy()
    a=dict(on=True,name="Case A",entry=[],exit=[],trigger="time",entry_time="09:16",
        basket=dict(mtm_tp=20),legs=[dict(action="BUY",opt="CE",role="hedge",exp="near",
                               strike=dict(mode="fixed",fixed=24000)),
                         dict(action="SELL",opt="PE",role="main",exp="near",
                               strike=dict(mode="fixed",fixed=24000))])
    b=deepcopy(a);b.update(name="Case B");b["basket"]["mtm_tp"]=100
    b["legs"][0]["exp"]="next"
    settings=dict(general=dict(tf=1,win_from="09:15",sqoff="09:20",slip=0,brokerage=0,
                    charges_pct=0,**{"from":day,"to":day}),ind={},cases=[a,dict(on=False),b])
    w=pools["workspace"]
    for uid,name in ((owner,"ci_multicase_owner"),(stranger,"ci_multicase_other")):
        with pools["identity"].transaction() as c:
            c.execute(text("""INSERT INTO gb_identity.users
                (uid,username,password_hash,password_salt,password_iterations,role)
                VALUES(:u,:n,:h,:s,600000,'trader')"""),
                dict(u=uid,n=name,h=bytes(32),s=bytes(32)))
    with pools["account"].transaction() as c:
        c.execute(text("""INSERT INTO gb_private.broker_accounts
            (owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
            VALUES(:u,:a,'groww','CIMULTICASE',:u,clock_timestamp())"""),dict(u=owner,a=account))
    route=dict(public(dict(data_mode="own",data_account_id=account,backup_account_id=None,
                           execution_account_id=account,revision=1)),source_role="primary",
               scope="saved_default",providers={"data_account_id":"groww","execution_account_id":"groww"})

    with w.workspace(owner) as c, patch.object(gb,"make_feed",side_effect=AssertionError("no broker feed")):
        saved=save(c,owner,"Multicase model observation fixture","N50",settings)
        args=dict(strategy_id=UUID(saved["strategy_id"]),strategy_revision=saved["snapshot_hash"],
            dataset_digest="d"*64,instrument="N50",name="Multi case observation fixture",
            route=route,session_day=day)
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
            VALUES(:u,:a,100,50000)"""),dict(u=owner,a=account))
        register_live_observation_run(c,owner,legacy,**args)
        _deny(lambda:register_live_observation_run(c,owner,legacy,**args,multicase_observation=True),
              "run identity conflict",ValueError)
        _deny(lambda:pin_multicase_observation_model(c,owner,legacy,engine=gb,dataset=data,
                            route=route,contracts=contracts,now=now),"multicase_observation_required")
        initial=register_live_observation_run(c,owner,run,**args,multicase_observation=True)
        assert initial["_multicase_observation_only"] is True and not initial["live_orders_enabled"]
        _deny(lambda:register_live_observation_run(c,owner,run,**args),"run identity conflict",ValueError)
        _deny(lambda:register_live_observation_run(c,owner,run,**args,active=True),
              "run identity conflict",ValueError)
        _deny(lambda:register_live_observation_run(c,owner,run,**args,active=True,multicase_observation=True),
              "invalid live run mode",ValueError)
        groups=pin_multicase_observation_model(c,owner,run,engine=gb,dataset=data,
                                    route=route,contracts=contracts,now=now)
        assert [g["case_index"] for g in groups]==[0,2],groups
        assert pin_multicase_observation_model(c,owner,run,engine=gb,dataset=data,
                                    route=route,contracts=contracts,now=now)==groups
        assert register_live_observation_run(c,owner,run,**args,multicase_observation=True)==initial
        _deny(lambda:require_active_live_run(c,owner,run),"live_run_not_active")
        model_scope=read_live_run_state(c,owner,run)
        assert model_scope["multicase_observation_only"] and model_scope["recorded_attempts"]==0
        assert all(case["state"]=="awaiting_observation" and len(case["missing_leg_ids"])==2
                   and not case["markers"] for case in model_scope["confirmed_case_groups"])
        # Core106 protects mode and immutable scope even from direct runtime SQL.
        def refused_sql(sql,params,code="23514"):
            try:
                with c.begin_nested():c.execute(text(sql),params)
            except DBAPIError as exc:assert exc.orig.sqlstate==code,str(exc)
            else:raise AssertionError("runtime mutation unexpectedly accepted")
        for expression in ("jsonb_set(snapshot,'{_multicase_observation_only}','false')",
                           "snapshot - '_multicase_observation_only'",
                           "snapshot - '_multicase_observation_only' - '_confirmed_case_groups'",
                           "jsonb_set(snapshot,'{_confirmed_case_groups,0,case_index}','2')",
                           "jsonb_set(snapshot,'{session_day}',to_jsonb('2026-12-10'::text))"):
            refused_sql("UPDATE gb_private.strategy_runs SET snapshot="+expression+
                       " WHERE owner_id=:u AND run_id=:r",dict(u=owner,r=run))
        refused_sql("UPDATE gb_private.strategy_runs SET snapshot=jsonb_set(snapshot,'{source}',to_jsonb('live_supervisor'::text)),"
                    "status='running',stop_requested=false WHERE owner_id=:u AND run_id=:r",dict(u=owner,r=run))
        refused_sql("UPDATE gb_private.strategy_runs SET snapshot=jsonb_set(snapshot,'{_multicase_observation_only}','true')"
                    " WHERE owner_id=:u AND run_id=:r",dict(u=owner,r=legacy))
        assert read_live_run_state(c,owner,run)==model_scope

    def terms(pin,i,*,side=None,price="100.05"):
        return dict(reference="GBMULTICASE%08d"%i,symbol=catalog[pin["contract"]["groww_symbol"]]["trading_symbol"],
            exchange="NSE",segment="FNO",product="MIS",side=side or pin["side"],quantity=pin["quantity"],
            limit_price=price,session_day=day)

    def observed(c,attempt,original,i,*,partial=False,price="100.00"):
        binding=dict(original,order_id="MCORDER"+str(i))
        fillqty=5 if partial else original["quantity"]
        result=dict(source="groww_order_trade_observation",account_ucc_matched=True,
            account_id=str(account),order_binding=binding,order_id=binding["order_id"],
            reference=binding["reference"],broker_status="OPEN" if partial else "COMPLETED",
            state="partially_filled" if partial else "filled",quantity=original["quantity"],
            filled_quantity=fillqty,remaining_quantity=original["quantity"]-fillqty,
            filled_notional=format((Decimal(price)*fillqty).normalize(),"f"),
            fills=[dict(fill_id="MCFILL"+str(i),exchange_trade_id="MCTRADE"+str(i),
                exchange_order_id="MCEX"+str(i),quantity=fillqty,price=price,
                timestamp=(now-timedelta(seconds=1)).isoformat())],observed_at=now.isoformat(),
            atomic_snapshot=False,execution_eligible=False,live_orders_enabled=False)
        # All reported amounts and IDs are synthetic fixture observations.
        bind_observed_order(c,owner,account,attempt,binding)
        return record_observed_order(c,owner,attempt,account,result)

    a_ce=next((lid,p) for lid,p in groups[0]["legs"].items() if p["contract"]["option_type"]=="CE")
    b_ce=next((lid,p) for lid,p in groups[1]["legs"].items() if p["contract"]["option_type"]=="CE")
    a_pe=next((lid,p) for lid,p in groups[0]["legs"].items() if p["contract"]["option_type"]=="PE")
    b_pe=next((lid,p) for lid,p in groups[1]["legs"].items() if p["contract"]["option_type"]=="PE")
    assert a_pe[1]["contract"]==b_pe[1]["contract"] and a_pe[0]!=b_pe[0]
    transport=Mock(side_effect=AssertionError("multicase observation transport forbidden"))
    staged=[]
    with w.workspace(owner) as c:
        _deny(lambda:stage_live_order_attempt(c,owner,run,uuid4(),UUID(b_ce[0]),0,terms(a_ce[1],90),catalog),
              "multicase observation attempt binding mismatch",ValueError)
        _deny(lambda:stage_live_order_attempt(c,owner,run,uuid4(),uuid4(),0,terms(a_ce[1],91),catalog),
              "multicase observation attempt binding mismatch",ValueError)
        for i,(lid,pin) in enumerate((a_ce,a_pe,b_ce,b_pe),1):
            attempt=uuid4();original=terms(pin,i)
            stage_live_order_attempt(c,owner,run,attempt,UUID(lid),0,original,catalog)
            _deny(lambda:claim_dispatch(c,owner,attempt,uuid4(),now),"multicase_observation_only")
            staged.append((attempt,original,i))
    _deny(lambda:_dispatch_once(w.workspace,owner,staged[0][0],transport,lambda:now),"multicase_observation_only")
    with w.workspace(owner) as c:
        for attempt,original,i in staged:
            observed(c,attempt,original,i,partial=(i==3),price="100.00" if original["side"]=="buy" else "100.10")
        _deny(lambda:claim_cancel(c,owner,staged[2][0],uuid4(),now),"multicase_observation_only")
    _deny(lambda:_cancel_once(w.workspace,owner,staged[2][0],transport,lambda:now),"multicase_observation_only")
    transport.assert_not_called()
    w.dispose()
    with w.workspace(owner) as c:
        state=read_live_run_state(c,owner,run)
        assert [g["case_index"] for g in state["confirmed_case_groups"]]==[0,2]
        a_view,b_view=state["confirmed_case_groups"]
        assert not a_view["missing_leg_ids"] and not b_view["missing_leg_ids"]
        assert {l["leg_id"]:l["remaining_quantity"] for l in a_view["legs"]}=={a_ce[0]:10,a_pe[0]:10}
        assert {l["leg_id"]:l["remaining_quantity"] for l in b_view["legs"]}=={b_ce[0]:5,b_pe[0]:10}
        # Confirmed case A and B share a PE token, but evaluate each case's
        # distinct pinned risk rules from the same exact observed prefix.
        # B has a pending actual partial and must not create an exit review.
        from gb_backend.execution.pg_order_lifecycle import review_multicase_observation_exits
        from gb_backend.execution.confirmed_run_review import project_confirmed_review
        samples={}
        for group in groups:
            for pin in group["legs"].values():
                contract=pin["contract"];px=105. if contract["option_type"]=="CE" else 100.
                samples[(contract["exchange"],contract["groww_symbol"])]=[
                    (m,px,px,px,px,1) for m in (start+2,start+3)]
        reviewed_at=now+timedelta(minutes=2)
        review=review_multicase_observation_exits(c,owner,run,engine=gb,settings=settings,
                                                  samples=samples,now=reviewed_at)
        assert [x["state"] for x in review["case_reviews"]]==["observed_case_exit_signal","pending_reconciliation"],review
        assert review["case_reviews"][0]["reason"]=="Basket TP"
        assert review["case_reviews"][0]["trigger_minute"]==start+2
        assert review["candidates"]==[] and not review["live_orders_enabled"]
        changed=deepcopy(settings);changed["cases"][0]["basket"]["mtm_tp"]=999
        _deny(lambda:review_multicase_observation_exits(c,owner,run,engine=gb,settings=changed,
                         samples=samples,now=reviewed_at),"strategy revision mismatch",ValueError)
        projected=project_confirmed_review(c,owner,run,state,samples,reviewed_at,engine=gb)
        assert projected["source"]=="confirmed_run_exit_review" and projected["case_reviews"]==review["case_reviews"]
        assert projected["candidates"]==[]
        from gb_backend.execution.pg_order_lifecycle import record_live_review_checkpoint
        from gb_backend.execution.multicase_review_journal import latest_observation_reviews
        from gb_backend.strategy.pg_paper_checkpoints import read_chart
        assert all(x["evidence_state"]=="not_reviewed" for x in read_chart(c,owner,run)["case_review_journal"])
        table="gb_private.multicase_observation_review_events"
        def count():return c.execute(text("SELECT count(*) FROM "+table+" WHERE owner_id=:u AND run_id=:r"),
                         dict(u=owner,r=run)).scalar_one()
        assert record_live_review_checkpoint(c,owner,run,state,projected)
        assert count()==2
        assert record_live_review_checkpoint(c,owner,run,state,projected) and count()==2
        same_time=deepcopy(projected);same_time["case_reviews"][0]["reason"]="conflicting reason"
        _deny(lambda:record_live_review_checkpoint(c,owner,run,state,same_time),
              "case journal review conflict",ValueError)
        assert count()==2
        newer=dict(projected,reviewed_at=(reviewed_at+timedelta(seconds=1)).isoformat())
        assert record_live_review_checkpoint(c,owner,run,state,newer) and count()==2
        forged=deepcopy(newer);forged["case_reviews"][0]["case_evidence_sha256"]="0"*64
        _deny(lambda:record_live_review_checkpoint(c,owner,run,state,forged),
              "invalid case journal identity or provenance",ValueError)
        conflicting=deepcopy(projected);conflicting["case_reviews"][0]["reason"]="forged"
        # The generic checkpoint is already newer, so old review is refused.
        assert not record_live_review_checkpoint(c,owner,run,state,conflicting)
        before=read_chart(c,owner,run)["case_review_journal"]
        assert [x["evidence_state"] for x in before]==["current","current"]
        assert before[0]["reason"]=="Basket TP" and before[0]["market_evidence_sha256"]
        assert before[1]["decision_state"]=="pending_reconciliation" and before[1]["market_evidence_sha256"] is None
        def denied_statement(sql,params,code):
            try:
                with c.begin_nested():c.execute(text(sql),params)
            except DBAPIError as exc:assert exc.orig.sqlstate==code,str(exc)
            else:raise AssertionError("journal mutation unexpectedly accepted")
        params=dict(u=owner,r=run,s=UUID(saved["strategy_id"]),rev=args["strategy_revision"],t=reviewed_at,
                    digest="0"*64)
        insert="INSERT INTO "+table+" (owner_id,run_id,strategy_id,strategy_revision,case_index,reviewed_at,run_evidence_sha256,case_evidence_sha256,decision_state) "
        denied_statement(insert+"VALUES(:u,:r,:s,:rev,1,:t,:digest,:digest,'flat')",params,"23514")
        denied_statement(insert+"VALUES(:u,:r,:s,:digest,0,:t,:digest,:digest,'flat')",params,"23514")
        denied_statement("UPDATE "+table+" SET reason='edited' WHERE owner_id=:u AND run_id=:r",params,"42501")
        denied_statement("DELETE FROM "+table+" WHERE owner_id=:u AND run_id=:r",params,"42501")
        assert count()==2
        from test_multicase_exit_review_ui import exercise_multicase_exit_review_payload
        exercise_multicase_exit_review_payload(dict(run_id=str(run),execution_account_id=str(account),
            session_day=day,strategy_revision=args["strategy_revision"],exit_review=projected))
        print("MULTICASE PG STATIC REVIEW PASS: exact full revision, distinct case risk, "
              "one actual trigger / pending case denied, no actionable terms",flush=True)
        # Close the exact confirmed A PE only; overlapping B PE stays separate.
        exit_id=uuid4();exit_terms=terms(a_pe[1],5,side="buy",price="95.05")
        _deny(lambda:stage_live_order_attempt(c,owner,run,uuid4(),UUID(a_pe[0]),1,
                         terms(a_ce[1],6,side="buy",price="95.05"),catalog),
              "live exit contract or side mismatch",ValueError)
        stage_live_order_attempt(c,owner,run,exit_id,UUID(a_pe[0]),1,exit_terms,catalog)
        # An otherwise identical-token attempt cannot be reassigned to B.
        _deny(lambda:stage_live_order_attempt(c,owner,run,exit_id,UUID(b_pe[0]),1,exit_terms,catalog),
              "live attempt identity conflict",ValueError)
        observed(c,exit_id,exit_terms,5,price="95.00")
        state=read_live_run_state(c,owner,run)
        a_view,b_view=state["confirmed_case_groups"]
        assert {l["leg_id"]:l["remaining_quantity"] for l in a_view["legs"]}[a_pe[0]]==0
        assert {l["leg_id"]:l["remaining_quantity"] for l in b_view["legs"]}[b_pe[0]]==10
        assert Decimal(a_view["realized_gross"])==51 and Decimal(b_view["realized_gross"])==0,(a_view,b_view)
        assert not state["live_orders_enabled"] and not state["execution_eligible"]
        # Existing owner-scoped Run Chart payload retains case groups. No
        # provider fetch: read_chart only consumes persisted observations.
        from gb_backend.strategy.pg_paper_checkpoints import read_chart
        chart=read_chart(c,owner,run)
        assert chart["execution_evidence"]["confirmed_case_groups"]==state["confirmed_case_groups"]
        assert len(chart["markers"])==5 and chart["bars"]==[] and not chart["live_orders_enabled"]
        journal=chart["case_review_journal"]
        assert [x["evidence_state"] for x in journal]==["stale","current"],journal
        assert journal[0]["reason"]=="Basket TP" and journal[0]["reviewed_at"]==before[0]["reviewed_at"]
        assert journal[1]==before[1]
        assert count()==2
        print("MULTICASE PG JOURNAL PASS: append-only exact reason, per-case dedup, stale A / unchanged B, runtime immutable mode and RLS",flush=True)
        # Drive the actual owner workspace chart method and feed its exact
        # disposable-PG reply to the normal stored-checkpoint button handler.
        from contextlib import nullcontext
        from types import SimpleNamespace
        from gb_backend.workspace.trading import TradingMixin
        from gb_backend.strategy.pg_paper_checkpoints import list_runs
        from test_quant_live_checkpoint_ui import exercise_multicase_checkpoint_payload
        host=SimpleNamespace(workspace=lambda token:nullcontext((c,owner)))
        receipt=TradingMixin.bound_paper_chart(host,"fixture-owner",{"run_id":str(run)})
        item=next(row for row in list_runs(c,owner)["items"] if row["run_id"]==str(run))
        assert receipt["strategy_revision"]==args["strategy_revision"]
        exercise_multicase_checkpoint_payload(item,receipt)
        print("MULTICASE PG TO QUANT CHECKPOINT UI PASS: actual owner-scoped receipt, exact revision and case quantities, no order requests",flush=True)
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_dispatch_claims WHERE owner_id=:u"),
                         dict(u=owner)).scalar_one()==0
    w.dispose()
    with w.workspace(owner) as c:
        reopened=read_chart(c,owner,run)["case_review_journal"]
        assert reopened==journal
    with w.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.multicase_observation_review_events WHERE owner_id=:u AND run_id=:r"),
                         dict(u=owner,r=run)).scalar_one()==0
        try:
            with c.begin_nested():
                c.execute(text("""INSERT INTO gb_private.multicase_observation_review_events
                    (owner_id,run_id,strategy_id,strategy_revision,case_index,reviewed_at,
                     run_evidence_sha256,case_evidence_sha256,decision_state)
                    VALUES(:u,:r,:s,:rev,0,:t,:digest,:digest,'flat')"""),
                    dict(u=owner,r=run,s=UUID(saved["strategy_id"]),rev=args["strategy_revision"],
                         t=reviewed_at+timedelta(seconds=3),digest="0"*64))
        except DBAPIError as exc:assert exc.orig.sqlstate in ("42501","23514")
        else:raise AssertionError("cross-owner journal insert accepted")
        _deny(lambda:read_live_run_state(c,stranger,run),"not_found")
        _deny(lambda:read_chart(c,stranger,run),"not_found")
    print("MULTICASE PG OBSERVATION PASS: immutable case groups, overlapping token separated, "
          "partial and independent close readback, RLS, no submit/cancel claim, no active promotion",flush=True)


def exercise_core_105_observation_upgrade(engine):
    """Upgrade retained grouped and legacy observations in a rolled-back fixture."""
    import json
    from uuid import uuid5
    from alembic import command
    from alembic.runtime.migration import MigrationContext
    from pg_migrate import config_for,migrate
    from gb_backend.strategy.pg_paper_checkpoints import read_chart
    owner,account,run,legacy=uuid4(),uuid4(),uuid4(),uuid4()
    day="2026-12-09"
    # Model minutes are naive IST calendar epoch minutes, independent of host TZ.
    from datetime import date
    minute=(date.fromisoformat(day)-date(1970,1,1)).days*1440+556
    with engine.connect() as c:
        tx=c.begin()
        try:
            assert MigrationContext.configure(c).get_current_revision()=="core_105"
            c.execute(text("""INSERT INTO gb_identity.users
                (uid,username,password_hash,password_salt,password_iterations,role)
                VALUES(:u,'ci_core105_multicase',:z,:z,600000,'trader')"""),dict(u=owner,z=bytes(32)))
            c.execute(text("""INSERT INTO gb_private.broker_accounts
                (owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
                VALUES(:u,:a,'groww','CI105MC',:u,clock_timestamp())"""),dict(u=owner,a=account))
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            settings=dict(general=dict(tf=1),ind={},cases=[dict(on=True),dict(on=False),dict(on=True)])
            saved=save(c,owner,"Existing 105 revision","N50",settings)
            strategy=UUID(saved["strategy_id"]);revision=saved["snapshot_hash"]
            route=dict(public(dict(data_mode="own",data_account_id=account,backup_account_id=None,
                    execution_account_id=account,revision=1)),source_role="primary",
                    scope="saved_default",providers={"data_account_id":"groww","execution_account_id":"groww"})
            args=dict(strategy_id=strategy,strategy_revision=revision,dataset_digest="b"*64,
                      instrument="N50",name="Prior observation",route=route,session_day=day)
            register_live_observation_run(c,owner,legacy,**args)
            register_live_observation_run(c,owner,run,**args,multicase_observation=True)
            groups=[]
            for idx in (0,2):
                contract=dict(groww_symbol="NSE-TEST",expiry="2026-12-10")
                key=json.dumps([minute,idx,"BUY",contract["groww_symbol"],contract["expiry"]],separators=(",",":"))
                groups.append(dict(version=1,owner_id=str(owner),run_id=str(run),account_id=str(account),
                    strategy_id=str(strategy),strategy_revision=revision,case_index=idx,
                    legs={str(uuid5(run,key+":0")):dict(trade_key=key,side="buy",quantity=1,
                                                       signal_minute=minute,contract=contract)}))
            # Synthetic exact identity persisted before the new schema existed.
            c.execute(text("""UPDATE gb_private.strategy_runs SET snapshot=jsonb_set(snapshot,
                '{_confirmed_case_groups}',CAST(:g AS jsonb)) WHERE owner_id=:u AND run_id=:r"""),
                dict(g=json.dumps(groups),u=owner,r=run))
            before=read_live_run_state(c,owner,run)
            old=read_live_run_state(c,owner,legacy)
            c.execute(text("RESET ROLE"))
            command.upgrade(config_for("core",connection=c),"core_106")
            assert MigrationContext.configure(c).get_current_revision()=="core_106"
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            assert read_live_run_state(c,owner,run)==before
            assert read_live_run_state(c,owner,legacy)==old
            chart=read_chart(c,owner,run)
            assert [x["evidence_state"] for x in chart["case_review_journal"]]==["not_reviewed","not_reviewed"]
            assert "case_review_journal" not in read_chart(c,owner,legacy)
            try:
                with c.begin_nested():
                    c.execute(text("""UPDATE gb_private.strategy_runs SET snapshot=snapshot
                        - '_multicase_observation_only' - '_confirmed_case_groups'
                        WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=run))
            except DBAPIError as exc:assert exc.orig.sqlstate=="23514"
            else:raise AssertionError("upgraded observation scope was erasable")
            # Prove current head preserves this exact 105 → 106 witness;
            # the dedicated chart history upgrade checks the new 107 scope.
            c.execute(text("RESET ROLE"))
            assert migrate(c,"core")=="core_108"
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            assert read_live_run_state(c,owner,run)==before
            assert read_live_run_state(c,owner,legacy)==old
            assert read_chart(c,owner,run)==chart
            assert "case_review_journal" not in read_chart(c,owner,legacy)
            try:
                with c.begin_nested():
                    c.execute(text("""UPDATE gb_private.strategy_runs SET snapshot=snapshot
                        - '_multicase_observation_only' - '_confirmed_case_groups'
                        WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=run))
            except DBAPIError as exc:assert exc.orig.sqlstate=="23514"
            else:raise AssertionError("current observation scope was erasable")
        finally:tx.rollback()
    print("CORE 105 THROUGH 106 TO 107 OBSERVATION UPGRADE PASS: retained grouped and legacy exact state; no invented reasons; immutable upgraded mode",flush=True)
