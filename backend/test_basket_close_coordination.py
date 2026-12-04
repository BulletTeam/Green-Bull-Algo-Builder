"""Serial residual close reservation, with no broker transport."""
import unittest
from datetime import datetime,timedelta
from uuid import uuid4
from unittest.mock import patch
from groww_paper_candles import IST
from gb_backend.execution import basket_close_coordination as coord


class BasketCloseCoordinationTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.run,self.short,self.long,self.account=(uuid4() for _ in range(5))
        self.now=datetime(2026,12,3,10,0,tzinfo=IST)
        self.contract=dict(trading_symbol="NIFTYTEST",exchange="NSE",segment="FNO")
        self.leg=dict(leg_id=str(self.short),contract=dict(symbol="NIFTYTEST",exchange="NSE",segment="FNO",product="MIS"),exit_attempts=[])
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
        self.leg["exit_attempts"]=[dict(filled_quantity=5)]
        self.candidate["quantity"]=5
        self.limit["quantity"]=5
        b,n=self.reserve()
        self.assertEqual(b["event_index"],2)
        self.assertNotEqual(a["attempt_id"],b["attempt_id"])
        self.assertEqual(b["terms"]["quantity"],5)

    def test_pending_and_zero_fill_never_reserve(self):
        self.state["pending_bindings"]=["pending"]
        a,n=self.reserve()
        self.assertEqual((a["state"],n),("pending_reconciliation",0))
        self.state["pending_bindings"]=[]
        self.leg["exit_attempts"]=[dict(filled_quantity=0)]
        a,n=self.reserve()
        self.assertEqual((a["state"],n),("zero_fill_exit_requires_review",0))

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
                patch.object(coord,"review_confirmed_single_leg_exit",return_value=review) as evaluator, \
                patch.object(coord,"stage_live_order_attempt",side_effect=lambda *a,**k:dict(terms=a[6])) as stage:
            def run(limit):
                return coord.reserve_single_leg_close(None,self.owner,self.run,self.short,engine=None,
                    settings={},contract=self.contract,bars=[],now=self.now,limit_evidence=limit,
                    catalog={},exit_signal_minutes=[600])
            self.assertEqual(run({})["state"],"fresh_execution_limit_required")
            self.assertEqual(stage.call_count,0)
            a=run(self.limit)
            self.assertEqual(a["state"],"reserved_for_review")
            self.assertEqual(stage.call_args.kwargs,dict(target_tag="T1",target_quantity=20))
            self.assertEqual(a["target_quantity"],20)
            self.assertEqual(evaluator.call_args.kwargs["exit_signal_minutes"],[600])
            self.state["pending_bindings"]=["pending"]
            self.assertEqual(run(self.limit)["state"],"pending_reconciliation")
            self.assertEqual(stage.call_count,1)
            self.state["pending_bindings"]=[]
            self.leg["exit_attempts"]=[dict(filled_quantity=0)]
            self.assertEqual(run(self.limit)["state"],"zero_fill_exit_requires_review")
            self.state["legs"].append(dict(leg_id=str(self.long)))
            self.assertEqual(run(self.limit)["state"],"single_leg_run_required")
            self.assertEqual(stage.call_count,1)
