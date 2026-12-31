"""Disposable PG proof over the existing stopped multicase synthetic ledger.

Use the original fixture's exact retained evidence, not new provider calls.
Terminal/abort changes and risk-policy values are savepoint-only alternatives.
"""
from datetime import datetime,timedelta
from decimal import Decimal
from unittest.mock import Mock
from uuid import UUID

from sqlalchemy import text
from desk_auth import Denied
from groww_paper_candles import IST

from gb_backend.execution.multicase_coordination_review import (
    coordination_review,evaluate_supplied_account_book,
)
from gb_backend.execution.confirmed_run_review import review_scope,project_confirmed_review
from gb_backend.execution.live_reconciliation import reserve_next_saved_live_action
from gb_backend.execution.pg_order_lifecycle import (
    _live_run,read_live_run_state,live_account_risk_scope,read_observed_order,record_observed_order,
)


def exercise_multicase_coordination_review(pools):
    with pools["identity"].transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='ci_multicase_owner'")).scalar_one()
        stranger=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='ci_multicase_other'")).scalar_one()
    w=pools["workspace"];now=datetime(2026,12,9,9,22,tzinfo=IST);day=now.date().isoformat()
    with w.workspace(owner) as c:
        run=c.execute(text("""SELECT run_id FROM gb_private.strategy_runs WHERE owner_id=:u
            AND snapshot->'_multicase_observation_only'='true'::jsonb"""),dict(u=owner)).scalar_one()
        state=read_live_run_state(c,owner,run)
        route=_live_run(c,owner,run)["route_binding"]
        account=UUID(state["account_id"])
        proof=coordination_review(state,now)
        assert [g["case_index"] for g in proof["groups"]]==[0,2]
        assert (proof["confirmed_long_open_units"],proof["confirmed_short_open_units"])==(15,10)
        assert Decimal(proof["confirmed_remaining_premium_basis"])==2501
        assert Decimal(proof["confirmed_realized_gross"])==51
        assert proof["group_state"]=="pending_reconciliation" and proof["pending_bindings"]==1
        assert not proof["complete_account_position"] and not proof["execution_eligible"]
        try:live_account_risk_scope(c,owner,account,run,day)
        except Denied as exc:assert str(exc)=="account_pending_reconciliation"
        else:raise AssertionError("pending account evidence accepted")
        engine=Mock(side_effect=AssertionError("observation-only coordinator must not evaluate active actions"))
        denied=reserve_next_saved_live_action(c,owner,run,engine=engine,route=route,now=now,catalog={},samples={})
        assert denied["state"]=="multicase_observation_only" and denied["coordination"]==proof and denied["candidates"]==[]
        engine.assert_not_called()
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_dispatch_claims WHERE owner_id=:u"),dict(u=owner)).scalar_one()==0
    w.dispose()
    with w.workspace(owner) as c:
        reread=read_live_run_state(c,owner,run)
        assert coordination_review(reread,now)==proof
        # Global abort is visible even with pending/flat observations and
        # cannot reach a recovery reservation on this stopped ledger.
        tx=c.begin_nested()
        try:
            c.execute(text("""UPDATE gb_private.strategy_runs SET snapshot=jsonb_set(snapshot,'{_basket_abort}',
                jsonb_build_object('reason','fixture_abort','requested_at',CAST(:at AS text)))
                WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=run,at=now.isoformat()))
            abort=read_live_run_state(c,owner,run)
            assert review_scope(abort,now)=="basket_recovery_required"
            review=project_confirmed_review(c,owner,run,abort,{},now)
            assert review["coordination"]["global_holds"][:2]==["global_abort_latched","pending_reconciliation"]
            assert review["candidates"]==[]
            again=reserve_next_saved_live_action(c,owner,run,engine=engine,route=route,now=now,catalog={},samples={})
            assert again["state"]=="multicase_observation_only" and again["coordination"]["global_holds"][0]=="global_abort_latched"
            assert again["coordination"]["evidence_digest"]!=proof["evidence_digest"]
        finally:tx.rollback()
        # Terminal fake cancellation retains the actual partial fill; only
        # the unknown order hold is removed. It is not a fill or flatten.
        tx=c.begin_nested()
        try:
            binding=UUID(reread["pending_bindings"][0])
            old=read_observed_order(c,owner,binding)["observation"]
            cancelled=dict(old,broker_status="CANCELLED",state="cancelled",
                observed_at=(datetime.fromisoformat(old["observed_at"])+timedelta(seconds=1)).isoformat())
            record_observed_order(c,owner,binding,account,cancelled)
            confirmed=read_live_run_state(c,owner,run)
            settled=coordination_review(confirmed,now)
            assert settled["group_state"]=="observed_open" and settled["pending_bindings"]==0
            assert settled["confirmed_long_open_units"]==15 and settled["confirmed_short_open_units"]==10
            assert settled["evidence_digest"]!=proof["evidence_digest"] and "account_risk_unavailable" in settled["global_holds"]
            c.execute(text("""UPDATE gb_private.execution_safety SET max_account_gross=500,max_daily_loss=100,
                daily_cost_reserve=10,max_spread_bps=100 WHERE owner_id=:u AND account_id=:a"""),dict(u=owner,a=account))
            journal=live_account_risk_scope(c,owner,account,run,day)
            orders=[];net={};cash=Decimal(0)
            for row in journal["observations"]:
                terms,obs=row["terms"],row["observation"]
                n=obs["filled_quantity"];sign=1 if terms["side"]=="buy" else -1
                key=(terms["exchange"],terms["symbol"])
                net[key]=net.get(key,0)+sign*n
                cash-=sign*Decimal(obs["filled_notional"])
                orders.append(dict(order_id=terms["order_id"],symbol=terms["symbol"],segment="FNO",
                    quantity=terms["quantity"],filled_quantity=n,status=obs["broker_status"]))
            net={k:v for k,v in net.items() if v}
            positions=[dict(exchange=k[0],trading_symbol=k[1],segment="FNO",product="MIS",quantity=n,
                net_carry_forward_quantity=0,carry_forward_credit_quantity=0,carry_forward_debit_quantity=0)
                for k,n in net.items()]
            marks={k:dict(bid="90",ask="91") for k in net}
            args=dict(account_id=str(account),session_day=day,orders=orders,positions=positions,marks=marks)
            book=evaluate_supplied_account_book(confirmed,now,journal,**args)
            expected_gross=sum(abs(n)*Decimal(91) for n in net.values())
            expected_pnl=cash+sum(n*Decimal(90 if n>0 else 91) for n in net.values())
            assert Decimal(book["gross_at_supplied_asks"])==expected_gross
            assert Decimal(book["liquidation_gross_pnl"])==expected_pnl
            assert "account_gross_limit_exceeded" in book["policy_holds"]
            assert not book["external_book_completeness_verified"] and not book["execution_eligible"] and book["candidates"]==[]
            for bad in (dict(args,account_id=str(stranger)),dict(args,marks={}),
                        dict(args,orders=orders+[dict(orders[0],order_id="FAKE_MANUAL")])):
                try:evaluate_supplied_account_book(confirmed,now,journal,**bad)
                except ValueError:pass
                else:raise AssertionError("mismatched account book accepted")
        finally:tx.rollback()
        assert coordination_review(read_live_run_state(c,owner,run),now)==proof
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_dispatch_claims WHERE owner_id=:u"),dict(u=owner)).scalar_one()==0
    with w.workspace(stranger) as c:
        try:read_live_run_state(c,stranger,run)
        except Denied as exc:assert str(exc)=="not_found"
        else:raise AssertionError("cross-owner coordination evidence read")
    print("MULTICASE DRY COORDINATION PG PASS: persisted case units and non-netted premium basis, restart digest, global abort/pending fence, terminal fake partial, exact supplied account book and risk holds, RLS, no dispatch",flush=True)
