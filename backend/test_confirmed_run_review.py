"""Confirmed exit review projection regressions without broker transport."""
import unittest
from datetime import datetime,timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from groww_paper_candles import IST,EPOCH
from gb_backend.execution import confirmed_run_review as review


class ConfirmedRunReviewTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.run,self.leg,self.account=(uuid4() for _ in range(4))
        self.entry=datetime(2026,12,3,10,0,tzinfo=IST)
        self.now=self.entry+timedelta(minutes=3)
        self.contract=dict(exchange="NSE",groww_symbol="NSE-TEST",trading_symbol="TEST",
                           option_type="CE",lot_size=1)
        self.state=dict(source="live_run_broker_evidence",execution_mode="live",
            run_id=str(self.run),account_id=str(self.account),session_day="2026-12-03",
            pending_bindings=[],legs=[dict(leg_id=str(self.leg),entry_side="buy",
                remaining_quantity=2,contract_identity=self.contract)],
            markers=[dict(kind="entry",timestamp=self.entry.isoformat())])
        first=int((self.entry.replace(tzinfo=None)-EPOCH).total_seconds()//60)+1
        self.samples={("NSE","NSE-TEST"):[(first+i,100.,110.,99.,108.,1) for i in range(2)]}
        self.cases=[dict(exit=[],legs=[dict(action="BUY",opt="CE")])]
        self.settings={"fixture":True}
        self.decision=dict(state="exit_signal_review",side="sell",quantity=1,reason="T1",
            trigger_minute=first,target_tag="T1",target_quantity=1,model_threshold=109)

    def run_review(self):
        with patch.object(review,"q") as q,patch.object(review,"_normalized_review_settings",
                return_value=({},self.cases)),patch.object(review,"review_confirmed_single_leg_exit",
                return_value=self.decision) as evaluator:
            q.return_value.scalar.return_value=self.settings
            result=review.project_confirmed_review(None,self.owner,self.run,self.state,
                self.samples,self.now,engine=SimpleNamespace())
            return result,evaluator.call_count,q.call_count

    def test_scoped_candidate_and_no_model_price(self):
        r,n,q=self.run_review()
        self.assertEqual((r["state"],n,q),("exit_signal_review",1,1))
        self.assertEqual(r["candidates"],[dict(leg_id=str(self.leg),side="sell",
            quantity=1,target_tag="T1",target_quantity=1,symbol="TEST")])
        self.assertNotIn("model_threshold",r)
        self.assertEqual(r["condition_evidence"],"not_required")
        self.assertFalse(r["execution_eligible"])

    def test_inconsistent_candle_cannot_trigger_review(self):
        rows = self.samples[("NSE","NSE-TEST")]
        minute = rows[0][0]
        rows[0] = (minute,100.,95.,99.,108.,1)
        result,calls,_=self.run_review()
        self.assertEqual(result["state"],"review_evidence_unavailable")
        self.assertEqual(calls,0)

    def test_review_monitor_fences_future_or_cross_session_broker_marks(self):
        self.state["markers"].append(dict(kind="exit",timestamp=(self.now+timedelta(seconds=1)).isoformat()))
        result,calls,queries=self.run_review()
        self.assertEqual((result["state"],calls,queries),("broker_fill_timeline_conflict",0,1))
        self.state["markers"].pop()
        result,calls,_=self.run_review()
        self.assertEqual(calls,1)
        self.assertEqual(result["monitor"]["open_legs"],1)
        self.assertEqual(result["monitor"]["entry_fill_markers"],1)
        self.assertEqual(result["monitor"]["broker_evidence_age_seconds"],180)
        self.assertFalse(result["monitor"]["execution_eligible"])

    def test_pending_and_prior_session_skip_lookup(self):
        self.state["pending_bindings"]=["pending"]
        r,n,q=self.run_review()
        self.assertEqual((r["state"],n,q),("pending_reconciliation",0,0))
        self.state["pending_bindings"]=[]
        self.now+=timedelta(days=1)
        r,n,q=self.run_review()
        self.assertEqual((r["state"],n,q),("session_changed",0,0))

    def test_ambiguous_or_incomplete_data_never_evaluated(self):
        rows=self.samples[("NSE","NSE-TEST")]
        rows.append(rows[0])
        r,n,q=self.run_review()
        self.assertEqual((r["state"],n),("review_evidence_unavailable",0))
        rows.pop()
        rows.pop()
        r,n,q=self.run_review()
        self.assertEqual((r["state"],n),("incomplete_post_fill_bars",0))
        self.cases[0]["exit"]=[dict(on=True)]
        r,n,q=self.run_review()
        self.assertEqual((r["state"],n),("condition_exit_evidence_required",0))


    def test_multileg_review_preserves_case_order_and_exact_contract_minutes(self):
        other=uuid4()
        pe=dict(self.contract,groww_symbol="NSE-OTHER",trading_symbol="OTHER",option_type="PE")
        self.state["legs"].insert(0,dict(leg_id=str(other),entry_side="sell",
                                        remaining_quantity=2,contract_identity=pe))
        self.cases=[dict(exit=[],basket={},legs=[dict(action="BUY",opt="CE"),
                                                dict(action="SELL",opt="PE")])]
        first=self.samples[("NSE","NSE-TEST")][0][0]
        self.samples[("NSE","NSE-OTHER")]=[(first+i,60.,65.,59.,62.+i,1) for i in range(2)]
        outcome=dict(state="basket_exit_signal_review",reason="T1",trigger_minute=first,
                     legs=[dict(leg_id=str(self.leg),contract=self.contract,side="sell",quantity=1,
                                target_tag="T1",target_quantity=1),
                           dict(leg_id=str(other),contract=pe,side="buy",quantity=2)])
        engine=SimpleNamespace()
        with patch.object(review,"q") as q,patch.object(review,"_normalized_review_settings",
                return_value=({},self.cases)),patch.object(review,"review_confirmed_basket_exit",
                return_value=outcome) as evaluator:
            q.return_value.scalar.return_value=self.settings
            result=review.project_confirmed_review(None,self.owner,self.run,self.state,
                                                   self.samples,self.now,engine=engine)
            self.assertEqual(result["state"],"basket_exit_signal_review")
            self.assertEqual(result["candidates"],[
                dict(leg_id=str(self.leg),side="sell",quantity=1,target_tag="T1",target_quantity=1,symbol="TEST"),
                dict(leg_id=str(other),side="buy",quantity=2,symbol="OTHER")])
            self.assertFalse(result["execution_eligible"])
            self.assertFalse(result["live_orders_enabled"])
            args=evaluator.call_args.kwargs
            self.assertEqual(args["leg_ids"],[self.leg,other])
            self.assertEqual(args["bars"],[(first+i,{("NSE","NSE-TEST"):108.,
                                                    ("NSE","NSE-OTHER"):62.+i}) for i in range(2)])
            self.assertEqual(args["leg_samples"][("NSE","NSE-OTHER")][0],(first,60.,65.,59.,62.))
            self.samples[("NSE","NSE-OTHER")].pop()
            evaluator.reset_mock()
            result=review.project_confirmed_review(None,self.owner,self.run,self.state,
                                                   self.samples,self.now,engine=engine)
            self.assertEqual(result["state"],"incomplete_post_fill_bars")
            self.assertEqual(result["candidates"],[])
            evaluator.assert_not_called()

    def test_unresolved_multi_case_and_basket_abort_never_make_candidates(self):
        self.cases.append(dict(self.cases[0]))
        result,calls,lookups=self.run_review()
        self.assertEqual((result["state"],calls,lookups),("case_leg_mapping_unavailable",0,1))
        self.assertEqual(result["candidates"],[])
        self.state["basket_abort_requested"]=True
        result,calls,lookups=self.run_review()
        self.assertEqual((result["state"],calls,lookups),("basket_recovery_required",0,0))
        self.assertEqual(result["candidates"],[])
        self.assertFalse(result["execution_eligible"])

    def test_pending_run_review_and_monitor_agree_without_order_authority(self):
        from gb_backend.workspace.run_diagnostics import shared_run_monitor
        self.state.update(pending_bindings=["fixture-pending"],dispatch_states={"fixture":"unknown"},
                          recorded_attempts=1,state="partial",realized_gross="0")
        result,calls,lookups=self.run_review()
        monitor=shared_run_monitor(self.state,True)
        self.assertEqual((result["state"],calls,lookups),("pending_reconciliation",0,0))
        self.assertEqual(monitor["reconciliation"]["state"],"pending")
        self.assertEqual(monitor["orders"]["pending_reconciliation"],1)
        self.assertTrue(monitor["emergency"]["stop_requested"])
        self.assertIsNone(monitor["emergency"]["worker_acknowledged"])
        self.assertFalse(monitor["execution_eligible"])
        self.assertFalse(result["live_orders_enabled"])

    def test_pinned_model_order_distinguishes_same_side_and_option_legs(self):
        from gb_backend.execution.pg_order_lifecycle import pinned_static_case_order
        other,hedge=uuid4(),uuid4()
        self.state["legs"][0]["entry_side"]="sell"
        other_contract=dict(self.contract,groww_symbol="NSE-OTHER",trading_symbol="OTHER")
        hedge_contract=dict(self.contract,groww_symbol="NSE-HEDGE",trading_symbol="HEDGE")
        self.state["legs"]=[
            dict(leg_id=str(other),entry_side="sell",remaining_quantity=2,contract_identity=other_contract),
            dict(leg_id=str(hedge),entry_side="buy",remaining_quantity=2,contract_identity=hedge_contract),
            self.state["legs"][0]]
        # Saved order is SELL, BUY, SELL; model order is BUY, SELL, SELL.
        case=dict(on=True,exit=[],basket={},legs=[dict(action="SELL",opt="CE"),
                 dict(action="BUY",opt="CE"),dict(action="SELL",opt="CE")])
        st={"cases":[{"on":False},case]}
        self.state["confirmed_case_scope"]=dict(case_index=1,initial_legs=[
            dict(leg_id=str(other),model_index=2),dict(leg_id=str(self.leg),model_index=1),
            dict(leg_id=str(hedge),model_index=0)])
        expected=[str(self.leg),str(hedge),str(other)]
        self.assertEqual(pinned_static_case_order(self.state,st),expected)
        for symbol in ("NSE-OTHER","NSE-HEDGE"):
            self.samples["NSE",symbol]=list(self.samples["NSE","NSE-TEST"])
        with patch.object(review,"q") as q,patch.object(review,"_normalized_review_settings",return_value=(st,[case])),patch.object(review,"review_confirmed_basket_exit",return_value={"state":"awaiting_basket_exit_signal","legs":[]}) as evaluator:
            q.return_value.scalar.return_value=self.settings
            result=review.project_confirmed_review(None,self.owner,self.run,self.state,self.samples,self.now,engine=SimpleNamespace())
            self.assertEqual(result["state"],"awaiting_basket_exit_signal")
            self.assertEqual([str(x) for x in evaluator.call_args.kwargs["leg_ids"]],expected)
            self.assertFalse(result["execution_eligible"])
            evaluator.reset_mock()
            self.state["confirmed_case_scope"]["initial_legs"][0]["model_index"]=1
            result=review.project_confirmed_review(None,self.owner,self.run,self.state,self.samples,self.now,engine=SimpleNamespace())
            self.assertEqual(result["state"],"case_leg_mapping_unavailable")
            evaluator.assert_not_called()
            self.assertEqual(result["candidates"],[])
