"""Serial residual close reservation, with no broker transport."""
import unittest
from datetime import date,datetime,timedelta
from uuid import uuid4
from unittest.mock import patch
from groww_paper_candles import IST
from gb_backend.execution import basket_close_coordination as coord


class BasketCloseCoordinationTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.run,self.short,self.long,self.account=(uuid4() for _ in range(5))
        self.now=datetime(2026,12,3,10,0,tzinfo=IST)
        self.contract=dict(trading_symbol="NIFTYTEST",exchange="NSE",segment="FNO")
        self.leg=dict(leg_id=str(self.short),contract=dict(symbol="NIFTYTEST",exchange="NSE",segment="FNO",product="MIS"),exit_attempts=[],remaining_quantity=10,entry_side="sell")
        self.state=dict(account_id=str(self.account),session_day="2026-12-03",pending_bindings=[],
                        legs=[self.leg])
        self.candidate=dict(leg_id=str(self.short),contract=self.contract,side="buy",quantity=10)
        self.review=dict(state="basket_exit_signal_review",legs=[self.candidate],trigger_minute=600,
                         reason="Basket SL")
        self.limit=dict(account_id=str(self.account),contract=self.contract,side="buy",quantity=10,
                        limit_price="101.05",observed_at=self.now)

    def reserve(self,limit=None):
        with patch.object(coord,"_live_run"),patch.object(coord,"read_live_run_state",return_value=self.state), \
                patch.object(coord,"review_confirmed_basket_exit",return_value=self.review), \
                patch.object(coord,"stage_live_order_attempt",side_effect=lambda *a,**k:dict(terms=a[6])) as stage:
            result=coord.reserve_next_basket_close(None,self.owner,self.run,engine=None,
                settings={},leg_ids=[self.short,self.long],bars=[],now=self.now,
                limit_evidence=self.limit if limit is None else limit,catalog={})
            return result,stage.call_count

    def test_deterministic_reference_and_separate_limit(self):
        a,n=self.reserve()
        self.assertEqual((a["state"],n),("reserved_for_review",1))
        self.assertEqual(a["terms"]["limit_price"],"101.05")
        self.assertEqual(a["terms"]["quantity"],10)
        self.assertEqual(a["terms"]["side"],"buy")
        self.assertEqual(len(a["terms"]["reference"]),20)
        self.assertEqual(a,self.reserve()[0])
        self.assertFalse(a["live_orders_enabled"])
        self.leg["exit_attempts"]=[dict(binding_id=str(uuid4()),filled_quantity=5)]
        self.candidate["quantity"]=5
        self.limit["quantity"]=5
        b,n=self.reserve()
        self.assertEqual(b["event_index"],2)
        self.assertNotEqual(a["attempt_id"],b["attempt_id"])
        self.assertEqual(b["terms"]["quantity"],5)

    def test_review_must_match_confirmed_residual_and_session(self):
        for changes,status in (
            ({"remaining_quantity":5},"confirmed_exit_quantity_changed"),
            ({"entry_side":"buy"},"confirmed_exit_side_mismatch"),
            ({"contract_identity":{"exchange":"BSE"}},"confirmed_exit_contract_changed"),
        ):
            with self.subTest(status=status), patch.dict(self.leg,changes):
                self.assertEqual(self.reserve()[0]["state"],status)
                self.assertEqual(self.reserve()[1],0)
        self.state["session_day"]="2026-12-02"
        self.assertEqual((self.reserve()[0]["state"],self.reserve()[1]),("session_changed",0))
        self.state["session_day"]="2026-12-03"
        self.review["legs"]=[]
        self.assertEqual((self.reserve()[0]["state"],self.reserve()[1]),
                         ("basket_exit_evidence_unavailable",0))

    def test_pending_and_zero_fill_never_reserve(self):
        self.state["pending_bindings"]=["pending"]
        a,n=self.reserve()
        self.assertEqual((a["state"],n),("pending_reconciliation",0))
        self.state["pending_bindings"]=[]
        self.leg["exit_attempts"]=[dict(binding_id=str(uuid4()),filled_quantity=0)]
        a,n=self.reserve()
        self.assertEqual((a["state"],n),("zero_fill_exit_requires_review",0))

    def test_confirmed_cancel_replacement_requires_explicit_purpose(self):
        binding=str(uuid4())
        self.leg["exit_attempts"]=[dict(binding_id=binding,filled_quantity=0)]
        for state,allowed,expected,n in (
                ("unknown",False,"zero_fill_exit_requires_review",0),
                ("acknowledged",False,"zero_fill_exit_requires_review",0),
                ("cancelled_confirmed",False,"operator_cancelled_exit_requires_review",0),
                ("cancelled_confirmed",True,"reserved_for_review",1)):
            self.state["cancel_states"]={binding:dict(state=state,replacement_review_allowed=allowed)}
            result,count=self.reserve()
            self.assertEqual((result["state"],count),(expected,n))
        self.leg["exit_attempts"][0]["filled_quantity"]=5
        self.candidate["quantity"]=self.limit["quantity"]=5
        self.state["cancel_states"][binding]["replacement_review_allowed"]=False
        self.assertEqual(self.reserve()[0]["state"],"operator_cancelled_exit_requires_review")
        self.state["cancel_states"][binding]["replacement_review_allowed"]=True
        self.assertEqual(self.reserve()[0]["terms"]["quantity"],5)

    def test_immutable_broker_contract_required(self):
        self.leg["contract"]["symbol"]="OTHER"
        with self.assertRaisesRegex(ValueError,"contract scope mismatch"):
            self.reserve()

    def test_fresh_scoped_limit_required(self):
        for changed in (dict(observed_at=self.now-timedelta(seconds=6)),
                        dict(account_id=str(uuid4())),dict(quantity=20),dict(side="sell"),
                        dict(contract={"trading_symbol":"OTHER"})):
            a,n=self.reserve(dict(self.limit,**changed))
            self.assertEqual((a["state"],n),("stale_or_mismatched_execution_limit",0))
        a,n=self.reserve({})
        self.assertEqual((a["state"],n),("fresh_execution_limit_required",0))
        self.review={"state":"awaiting_basket_exit_signal"}
        a,n=self.reserve()
        self.assertEqual((a["state"],n),("awaiting_basket_exit_signal",0))

    def test_single_leg_uses_shared_reservation_and_evaluator_target(self):
        review=dict(state="exit_signal_review",side="buy",quantity=10,trigger_minute=600,
                    reason="T1",target_tag="T1",target_quantity=20)
        with patch.object(coord,"_live_run"),patch.object(coord,"read_live_run_state",return_value=self.state), \
                patch.object(coord,"_normalized_review_settings",return_value=({},[])), \
                patch.object(coord,"review_confirmed_single_leg_exit",return_value=review) as evaluator, \
                patch.object(coord,"stage_live_order_attempt",side_effect=lambda *a,**k:dict(terms=a[6])) as stage:
            def run(limit):
                return coord.reserve_single_leg_close(None,self.owner,self.run,self.short,engine=None,
                    settings={},contract=self.contract,bars=[],now=self.now,limit_evidence=limit,
                    catalog={})
            self.assertEqual(run({})["state"],"fresh_execution_limit_required")
            self.assertEqual(stage.call_count,0)
            a=run(self.limit)
            self.assertEqual(a["state"],"reserved_for_review")
            self.assertEqual(stage.call_args.kwargs,dict(target_tag="T1",target_quantity=20))
            self.assertEqual(a["target_quantity"],20)
            self.assertIsNone(evaluator.call_args.kwargs["exit_signal_minutes"])
            self.state["pending_bindings"]=["pending"]
            self.assertEqual(run(self.limit)["state"],"pending_reconciliation")
            self.assertEqual(stage.call_count,1)
            self.state["pending_bindings"]=[]
            self.leg["exit_attempts"]=[dict(binding_id=str(uuid4()),filled_quantity=0)]
            self.assertEqual(run(self.limit)["state"],"zero_fill_exit_requires_review")
            self.state["legs"].append(dict(leg_id=str(self.long)))
            self.assertEqual(run(self.limit)["state"],"single_leg_run_required")
            self.assertEqual(stage.call_count,1)

    def test_single_leg_conditions_use_completed_session_evidence(self):
        from gb_backend.execution import confirmed_run_review
        day=(self.now.date()-date(1970,1,1)).days*1440
        cutoff=day+600
        first=cutoff-2
        bars=[(m,100.,101.,99.,100.) for m in range(first,cutoff)]
        rows=[(m,100.,101.,99.,100.,None) for m in range(day+555,cutoff)]
        case=dict(legs=[{}],exit=[dict(on=True)])
        settings=dict(general=dict(chart="spot"))
        review=dict(state="exit_signal_review",side="buy",quantity=10,trigger_minute=first,
                    reason="Signal Exit")
        with patch.object(coord,"_live_run"),patch.object(coord,"read_live_run_state",return_value=self.state), \
                patch.object(coord,"_normalized_review_settings",return_value=(settings,[case])), \
                patch.object(confirmed_run_review,"completed_condition_minutes",return_value=(None,{first})) as signals, \
                patch.object(coord,"review_confirmed_single_leg_exit",return_value=review) as evaluator, \
                patch.object(coord,"stage_live_order_attempt",side_effect=lambda *a,**k:dict(terms=a[6])) as stage:
            def run(samples,post_fill=bars):
                return coord.reserve_single_leg_close(None,self.owner,self.run,self.short,engine=None,
                    settings={},contract=self.contract,bars=post_fill,now=self.now,
                    limit_evidence=self.limit,catalog={},condition_samples=samples)
            signals.return_value=("condition_history_incomplete",set())
            self.assertEqual(run(None)["state"],"condition_history_incomplete")
            self.assertEqual(stage.call_count,0)
            self.assertEqual(evaluator.call_count,0)
            signals.return_value=(None,{first})
            self.assertEqual(run(rows,[])["state"],"incomplete_post_fill_bars")
            self.assertEqual(run(rows)["state"],"reserved_for_review")
            self.assertEqual(signals.call_args.args[3:],(rows,day,first,cutoff))
            self.assertEqual(evaluator.call_args.kwargs["exit_signal_minutes"],{first})
            settings["general"]["chart"]="prem"
            altered=rows[:-1]+[(cutoff-1,100.,110.,99.,109.,None)]
            self.assertEqual(run(altered)["state"],"condition_premium_series_mismatch")
            self.assertEqual(stage.call_count,1)
            self.assertEqual(run(rows)["state"],"reserved_for_review")
            self.assertEqual(stage.call_count,2)

    def test_basket_monitor_waits_for_partial_then_reserves_only_residual(self):
        """Simulate broker-independent confirmed state transitions, not transport."""
        short=self.leg
        long_contract=dict(trading_symbol="NIFTYHEDGE",exchange="NSE",segment="FNO")
        long=dict(short,entry_side="buy",leg_id=str(self.long),contract_identity=long_contract,
                  contract=dict(symbol="NIFTYHEDGE",exchange="NSE",segment="FNO",product="MIS"),
                  exit_attempts=[])
        long_candidate=dict(leg_id=str(self.long),side="sell",quantity=10,contract=long_contract)
        self.state["legs"]=[long,short]
        self.review["legs"]=[self.candidate,long_candidate]
        first,count=self.reserve()
        self.assertEqual((first["leg_id"],first["terms"]["quantity"],count),(str(self.short),10,1))
        self.assertFalse(first["execution_eligible"])
        self.state["pending_bindings"]=[first["attempt_id"]]
        pending,count=self.reserve()
        self.assertEqual((pending["state"],pending["pending_bindings"],count),
                         ("pending_reconciliation",[first["attempt_id"]],0))
        self.state["pending_bindings"]=[]
        short.update(remaining_quantity=5,exit_attempts=[
            {"binding_id":first["attempt_id"],"filled_quantity":5}])
        blocked,count=self.reserve()
        self.assertEqual((blocked["state"],count),("confirmed_exit_quantity_changed",0))
        self.candidate["quantity"]=self.limit["quantity"]=5
        residual,count=self.reserve()
        self.assertEqual((residual["event_index"],residual["terms"]["quantity"],count),(2,5,1))
        self.assertNotEqual(first["attempt_id"],residual["attempt_id"])
        short["remaining_quantity"]=0
        self.review["legs"]=[long_candidate]
        hedge,count=self.reserve(dict(self.limit,side="sell",quantity=10,contract=long_contract))
        self.assertEqual((hedge["leg_id"],hedge["terms"]["side"],count),(str(self.long),"sell",1))
        self.state["basket_abort_requested"]=True
        stopped,count=self.reserve()
        self.assertEqual((stopped["state"],count),("basket_recovery_required",0))

    def test_abort_recovery_reserves_short_before_hedge(self):
        short=dict(self.leg,entry_side="sell",contract_identity=dict(self.contract,lot_size=5))
        long=dict(self.leg,leg_id=str(self.long),entry_side="buy",
                  contract_identity=dict(self.contract,lot_size=5))
        self.state.update(legs=[long,short],markers=[])
        snapshot=dict(session_day="2026-12-03",_basket_abort=dict(requested_at=self.now.isoformat()))
        with patch.object(coord,"_live_run",return_value={"snapshot":snapshot}), \
                patch.object(coord,"read_live_run_state",return_value=self.state), \
                patch.object(coord,"_confirmed_observations_at",return_value=True), \
                patch.object(coord,"stage_live_order_attempt",side_effect=lambda *a,**k:dict(terms=a[6])) as stage:
            def run(limit):
                return coord.reserve_basket_recovery_close(None,self.owner,self.run,now=self.now,
                    limit_evidence=limit,catalog={})
            self.assertEqual(run({})["candidate"]["leg_id"],str(self.short))
            limit=dict(self.limit,contract=short["contract_identity"])
            self.assertEqual(run(limit)["state"],"reserved_for_review")
            self.assertEqual(stage.call_count,1)
            self.state["pending_bindings"]=["unresolved"]
            self.assertEqual(run(limit)["state"],"pending_reconciliation")
            self.state["pending_bindings"]=[]
            short["exit_attempts"]=[dict(binding_id=str(uuid4()),filled_quantity=0)]
            self.assertEqual(run(limit)["state"],"zero_fill_exit_requires_review")
            short["remaining_quantity"]=0
            self.assertEqual(run({})["candidate"]["leg_id"],str(self.long))
            long["remaining_quantity"]=0
            self.assertEqual(run({})["state"],"basket_recovery_flat")
            self.assertEqual(stage.call_count,1)
