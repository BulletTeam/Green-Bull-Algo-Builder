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
        self.assertEqual((result["state"],calls,queries),("broker_fill_timeline_conflict",0,0))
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
