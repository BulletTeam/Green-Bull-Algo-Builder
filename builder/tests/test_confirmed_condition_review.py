"""Same-session exit-condition evidence uses the actual Builder evaluator."""
import sys
import unittest
from pathlib import Path
from datetime import date
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"builder"))
sys.path.insert(0,str(ROOT/"backend"))
import algo_builder as gb
from gb_backend.execution.confirmed_run_review import completed_condition_minutes
from gb_backend.execution.pg_order_lifecycle import _normalized_review_settings


class CompletedConditionTests(unittest.TestCase):
    def setUp(self):
        self.day=(date(2026,12,3)-date(1970,1,1)).days*1440
        self.opening=self.day+555
        self.cutoff=self.opening+8
        self.rows=[(self.opening+i,p,p,p,p,None)
                   for i,p in enumerate([100.,100.,110.,100.,100.,110.,110.,110.])]
        self.raw=dict(general=dict(tf=1,chart="spot"),ind={},
            cases=[dict(on=True,entry=[],exit=[dict(l="close",op="above",r="number",num=105)])])

    def evaluate(self,first=None):
        st,cases=_normalized_review_settings(gb,self.raw)
        return completed_condition_minutes(gb,st,cases[0],self.rows,self.day,
                                           self.opening+1 if first is None else first,self.cutoff)

    def test_exact_completed_minutes_and_tf_boundary(self):
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))
        self.raw["general"]["tf"]=3
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6}))
        # The last partial TF bucket never yields a signal.
        self.assertEqual(self.evaluate(self.opening+7),(None,set()))

    def test_missing_history_unknown_volume_and_prior_session(self):
        self.rows.pop(0)
        self.assertEqual(self.evaluate()[0],"condition_history_incomplete")
        self.rows.insert(0,(self.opening,100.,100.,100.,100.,None))
        slot=self.raw["cases"][0]["exit"][0]
        slot.update(l="volume")
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        self.rows=[(*r[:5],200) for r in self.rows]
        self.assertEqual(self.evaluate()[0],None)
        self.raw["general"]["chart"]="prem"
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        slot.update(l="close",op="cross_above",ls=1)
        self.assertEqual(self.evaluate()[0],"condition_prior_session_required")

    def test_formula_exact_completed_minutes_and_unknown_operand_fail_closed(self):
        slot=self.raw["cases"][0]["exit"][0]
        slot.update(left_formula="close * 2",num=210)
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))
        slot.update(left_formula="close / (high-low)",num=1)
        self.assertEqual(self.evaluate(),("condition_formula_operands_unknown",set()))
        slot.update(left_formula="close * 2",num=210,ls=1)
        self.assertEqual(self.evaluate(),("condition_prior_session_required",set()))
        slot.update(ls=0,left_formula="volume/close")
        self.assertEqual(self.evaluate(),("condition_volume_unavailable",set()))

    def test_recursive_indicator_explicitly_unavailable(self):
        self.raw["cases"][0]["exit"][0].update(l="rsi")
        self.assertEqual(self.evaluate()[0],"condition_source_requires_warmup")
        self.raw["cases"][0]["exit"][0].update(l="close")
        self.raw["general"]["chart"]="prem"
        self.assertEqual(self.evaluate()[0],None)

    def test_configured_finite_windows_use_only_completed_signal_bars(self):
        self.raw["ind"]={"ma1":{"type":"sma","len":2,"tf":2,"src":"close"}}
        slot=self.raw["cases"][0]["exit"][0]
        slot.update(l="ma1",num=104)
        self.assertEqual(self.evaluate()[0],"condition_source_requires_warmup")
        self.assertEqual(self.evaluate(self.opening+4),(None,{self.opening+6,self.opening+7}))
        slot.update(op="rising")
        self.assertEqual(self.evaluate(self.opening+4)[0],"condition_source_requires_warmup")
        self.assertEqual(self.evaluate(self.opening+5),(None,{self.opening+6}))

    def test_rolling_volume_needs_observed_volume_and_complete_window(self):
        self.raw["ind"]={"vol":{"len":3}}
        self.raw["cases"][0]["exit"][0].update(l="rvol",num=0)
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        self.rows=[(*row[:5],10) for row in self.rows]
        self.assertEqual(self.evaluate(self.opening+2)[0],"condition_source_requires_warmup")
        self.assertEqual(self.evaluate(self.opening+3),(None,set(range(self.opening+3,self.cutoff))))

    def test_nested_exit_conditions_use_identical_completed_bar_evaluation(self):
        # A OR (B AND C) differs from legacy (A OR B) AND C.
        a=dict(l="close",op="above",r="number",num=105)
        b=dict(l="close",op="below",r="number",num=105,join="OR",group_open=1)
        c=dict(l="close",op="above",r="number",num=105,join="AND",group_close=1)
        self.raw["cases"][0]["exit"]=[a,b,c]
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))
        b.pop("group_open");c.pop("group_close")
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))
        # Make C false for all bars; explicit group must preserve A.
        c["num"]=120
        self.assertEqual(self.evaluate(),(None,set()))
        b["group_open"]=1;c["group_close"]=1
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))

    def test_grouped_conditions_fail_closed_on_unknown_volume(self):
        self.raw["cases"][0]["exit"]=[
            dict(l="close",op="above",r="number",num=105),
            dict(l="volume",op="above",r="number",num=0,join="OR",group_open=1),
            dict(l="close",op="above",r="number",num=105,group_close=1)]
        self.assertEqual(self.evaluate()[0],"condition_volume_unavailable")
        self.rows=[(*row[:5],200) for row in self.rows]
        self.assertEqual(self.evaluate(),(None,{self.opening+3,self.opening+6,self.opening+7}))


    def test_completed_signal_evidence_rejects_future_duplicate_and_bad_price(self):
        original=list(self.rows)
        expected=self.evaluate()
        for rows in (
            original+[(self.cutoff,999.,999.,999.,999.,None)],
            original[:3]+[original[2]]+original[4:],
            original[:3]+[(original[3][0],100.,99.,98.,100.,None)]+original[4:],
        ):
            with self.subTest(rows=rows):
                self.rows=rows
                self.assertEqual(self.evaluate(),("condition_history_incomplete",set()))
        self.rows=original
        self.assertEqual(self.evaluate(),expected)

    def test_spot_and_premium_price_only_conditions_share_signal_minutes(self):
        from unittest.mock import patch
        for tf in (1,2,3):
            self.raw["general"]["tf"]=tf
            self.raw["general"]["chart"]="spot"
            before=gb.BASE_TF
            with patch.object(gb,"eval_cond",wraps=gb.eval_cond) as canonical:
                spot=self.evaluate()
                self.raw["general"]["chart"]="prem"
                premium=self.evaluate()
                self.assertEqual(spot,premium)
                self.assertIsNone(spot[0])
                self.assertEqual(canonical.call_count,2)
            self.assertEqual(gb.BASE_TF,before)
            self.assertTrue(all(self.opening<minute<self.cutoff for minute in spot[1]))

    def test_engine_failure_restores_shared_timeframe(self):
        from unittest.mock import patch
        st,cases=_normalized_review_settings(gb,self.raw)
        original=gb.BASE_TF
        with patch.object(gb,"eval_cond",side_effect=RuntimeError("fixture evaluator failure")):
            with self.assertRaisesRegex(RuntimeError,"fixture evaluator failure"):
                completed_condition_minutes(gb,st,cases[0],self.rows,self.day,
                                           self.opening+1,self.cutoff)
        self.assertEqual(gb.BASE_TF,original)


class ConditionGrammarTests(unittest.TestCase):
    def setUp(self):
        self.S={k:gb.np.array(v,dtype=float) for k,v in {
            "close":[1,1,0,0,1,0,1,0],
            "open":[0,1,1,0,1,0,0,1],
            "high":[0,0,1,1,1,0,1,1],
            "low":[0,1,0,1,0,1,1,0]}.items()}
        self.n=8

    def row(self,source,join="AND",**kw):
        return dict(gb.slot(source,"above","number",.5,join=join),**kw)

    def test_nested_groups_and_legacy_left_to_right(self):
        a,b,c,d=(self.S[k]>.5 for k in ("close","open","high","low"))
        flat=[self.row("close"),self.row("open","OR"),self.row("high"),self.row("low","OR")]
        gb.np.testing.assert_array_equal(gb.eval_cond(self.S,flat,self.n),((a|b)&c)|d)
        grouped=[self.row("close"),self.row("open","OR",group_open=1),
                 self.row("high",group_open=1),self.row("low","OR",group_close=2)]
        gb.np.testing.assert_array_equal(gb.eval_cond(self.S,grouped,self.n),a|(b&(c|d)))

    def test_disabled_rows_do_not_move_group_boundaries(self):
        a,b=self.S["close"]>.5,self.S["open"]>.5
        rows=[self.row("high",on=False),self.row("close",group_open=1),
              self.row("low","OR",on=False),self.row("open",group_close=1)]
        gb.np.testing.assert_array_equal(gb.eval_cond(self.S,rows,self.n),a&b)
        self.assertIsNone(gb.eval_cond(self.S,[self.row("close",on=False)],self.n))
        self.assertIsNone(gb.eval_cond(self.S,[],self.n))

    def test_invalid_group_shapes_rejected_before_evaluation(self):
        for row in (self.row("close",group_open=1),self.row("close",group_close=1),
                    self.row("close",group_open=9,group_close=9),
                    self.row("close",group_open=True,group_close=1),
                    self.row("close",group_open=1.0,group_close=1),
                    self.row("close",group_open=-1),
                    self.row("close",on=False,group_open=1,group_close=1),
                    self.row("close","XOR")):
            with self.subTest(row=row),self.assertRaises(ValueError):
                gb.eval_cond(self.S,[row],self.n)

    def test_normalization_preserves_group_fields_in_saved_and_replayed_settings(self):
        grouped=[self.row("close",group_open=1),self.row("open","OR",group_close=1)]
        raw={"general":{"tf":1},"cases":[{"entry":grouped,"exit":grouped}]}
        st,_=_normalized_review_settings(gb,raw)
        case=st["cases"][0]
        self.assertEqual(case["entry"],case["exit"])
        self.assertEqual(case["entry"][0]["group_open"],1)
        self.assertEqual(case["entry"][1]["group_close"],1)
        gb.np.testing.assert_array_equal(gb.eval_cond(self.S,case["entry"],self.n),
                                         gb.eval_cond(self.S,grouped,self.n))
        bad={"general":{"tf":1},"cases":[{"entry":[self.row("close",group_open=1)]}]}
        with self.assertRaises(ValueError):_normalized_review_settings(gb,bad)



class ConfirmedPaperExitParityTests(unittest.TestCase):
    """Exercise the real Paper evaluator and confirmed, non-mutating review."""

    def setUp(self):
        from datetime import datetime
        from uuid import uuid4
        from groww_paper_candles import IST

        self.owner,self.run,self.leg,self.account=(uuid4() for _ in range(4))
        self.entry=datetime(2026,12,3,9,16,tzinfo=IST)
        day=gb.day_int("2026-12-03")
        self.opening=day*1440+555
        self.raw=dict(general=dict(tf=1,chart="spot",win_from="09:15",win_to="09:21",
            lots=2,sqoff="15:15",max_trades=1,size_mode="fixed"),
            cases=[dict(name="Fixture",trigger="time",entry_time="09:16",action="BUY",opt="CE",
                strike=dict(mode="offset",off=0),sl=dict(mode="none"),tp=dict(mode="none"),
                entry=[],exit=[dict(l="close",op="above",r="number",num=24050)])])
        self.settings,_=_normalized_review_settings(gb,self.raw)
        data=self.data=gb.Data()
        data.t=gb.np.arange(self.opening,self.opening+8,dtype="int64")
        data.o=data.c=gb.np.array([24000.,24000.,24000.,24000.,24100.,24100.,24000.,24000.])
        data.h=data.o+1
        data.l=data.o-1
        data.v=gb.np.full(8,10.)
        data._bars={};data._cache={}
        gb._spot_finish(data,lambda *_:None,view=True)
        data.base=1
        expiry=gb.day_int("2026-12-10")
        key=(expiry,"CE",24000.)
        data.opt={key:(data.t,gb.np.full(8,100.),gb.np.full(8,101.),
                          gb.np.full(8,99.),gb.np.full(8,100.))}
        data.opt_liq={key:(gb.np.full(8,100.),None,1)}
        data.opt_contract_lot={key:65}
        data.exp_lot={expiry:65}
        data.exp_range={expiry:(self.opening,self.opening+7)}
        data.strikes={}
        gb._opt_finish(data,lambda *_:None)
        data._strict_paper=True
        contract=dict(exchange="NSE",groww_symbol="NSE-FIXTURE",trading_symbol="FIXTURE",
                      option_type="CE",lot_size=65)
        self.state=dict(source="live_run_broker_evidence",execution_mode="live",
            run_id=str(self.run),account_id=str(self.account),session_day="2026-12-03",
            pending_bindings=[],legs=[dict(leg_id=str(self.leg),entry_side="buy",
                entry_quantity=130,closed_quantity=0,remaining_quantity=130,average_entry_price="100",
                contract_identity=contract,target_progress={},exit_attempts=[])],
            markers=[dict(leg_id=str(self.leg),kind="entry",timestamp=self.entry.isoformat())])

    def confirmed(self,offset):
        from datetime import timedelta
        from types import SimpleNamespace
        from unittest.mock import patch
        from gb_backend.execution import confirmed_run_review as approval
        from gb_backend.execution import pg_order_lifecycle as ledger

        now=self.entry+timedelta(minutes=offset-1)
        rows=[(int(t),float(p),float(p+1),float(p-1),float(p),10)
              for t,p in zip(self.data.t[:offset],self.data.c[:offset])]
        samples={("NSE","NSE-FIXTURE"):[(self.opening+i,100.,101.,99.,100.,10)
                                        for i in range(2,offset)]}
        with patch.object(approval,"q",return_value=SimpleNamespace(scalar=lambda:self.raw)), \
                patch.object(ledger,"_confirmed_review_state",return_value=self.state), \
                patch.object(ledger,"_confirmed_observations_at",return_value=True), \
                patch.object(ledger,"stage_live_order_attempt") as stage:
            result=approval.project_confirmed_review(None,self.owner,self.run,self.state,samples,
                                                       now,engine=gb,spot_samples=rows)
            stage.assert_not_called()
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["live_orders_enabled"])
        return result

    def paper(self,offset):
        trade,=gb.paper_eval(self.data,self.settings,self.opening+offset)
        return trade

    def test_completed_bar_matches_paper_and_reconciled_live_residual(self):
        # The forming spot bar crosses the threshold but cannot decide an exit.
        self.assertTrue(self.paper(4)["open"])
        self.assertFalse(self.confirmed(4)["candidates"])
        paper=self.paper(5)
        self.assertFalse(self.confirmed(5)["candidates"])  # no verified option bar for the modeled next open
        live=self.confirmed(6)
        self.assertFalse(paper["open"])
        self.assertEqual((paper["reason"],paper["out"]),("Signal Exit","09:20"))
        self.assertEqual((live["state"],live["reason"],live["trigger_minute"]),
                         ("exit_signal_review",paper["reason"],self.opening+5))
        self.assertEqual(live["candidates"],[dict(leg_id=str(self.leg),symbol="FIXTURE",
                                                  side="sell",quantity=paper["qty"])])
        # Replay after a confirmed reduction may review only the actual residual,
        # never the model's original quantity or an unknown outstanding attempt.
        self.state["legs"][0].update(closed_quantity=65,remaining_quantity=65)
        self.assertEqual(self.confirmed(6)["candidates"][0]["quantity"],65)
        self.state["pending_bindings"]=["unresolved-fixture-attempt"]
        result=self.confirmed(6)
        self.assertEqual((result["state"],result["candidates"]),("pending_reconciliation",[]))

    def test_feed_stop_preserves_original_paper_position_until_reconciliation(self):
        from unittest.mock import patch

        open_trade=self.paper(4)
        self.assertTrue(open_trade["open"])
        sess=dict(status="running",now=self.opening+4,today=[open_trade],
                  open=open_trade,closed=[],events=[],_slot={"stop":False})
        with patch.object(gb,"paper_finalize_day") as finalize:
            gb.paper_kill_finish(sess,sess["today"],"fixture feed unavailable")
        self.assertEqual(sess["status"],"interrupted")
        self.assertEqual(sess["stop_disposition"],"unresolved_model_position")
        self.assertTrue(sess["_slot"]["stop"])
        self.assertTrue(sess["open"]["open"])
        self.assertEqual(sess["closed"],[])
        finalize.assert_not_called()
        self.state["pending_bindings"]=["unresolved-fixture"]
        result=self.confirmed(5)
        self.assertEqual((result["state"],result["candidates"]),("pending_reconciliation",[]))


class ConditionFiniteHistoryTest(unittest.TestCase):
    def test_crosses_require_both_previous_observations(self):
        source={"close":[98,101,98,102,float("inf")],"ema1":[float("nan"),100,100,100,100]}
        condition=dict(l="close",r="ema1",op="cross_above")
        self.assertEqual(gb.eval_slot(source,condition,5).tolist(),[False,False,False,True,False])
        source["close"][-2]=102
        self.assertFalse(gb.eval_slot(source,dict(condition,op="above"),5)[-1])

    def test_series_alignment_and_future_shifts_are_rejected(self):
        slot=dict(l="close",r="number",num=0,op="above")
        with self.assertRaisesRegex(ValueError,"Condition series length mismatch"):
            gb.eval_slot({"close":[10]},slot,2)
        with self.assertRaisesRegex(ValueError,"nonnegative integer"):
            gb.eval_slot({"close":[9,10]},dict(slot,ls=-1),2)
