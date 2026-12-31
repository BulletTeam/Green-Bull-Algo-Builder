"""Initial Live entry review uses the real bound-feed Builder evaluator, no broker transport."""
import unittest
import json
from datetime import datetime,timedelta
from unittest.mock import patch,MagicMock
from uuid import uuid4
import test_groww_paper_runtime as runtime
from groww_paper_candles import IST
from gb_backend.execution import pg_order_lifecycle as ledger
from gb_backend.execution.strategy_model_orders import review_initial_live_entry, reserve_initial_live_entry

gb=runtime.gb


class InitialEntryReviewTests(unittest.TestCase):
    def setUp(self):
        fixture=runtime.GrowwBuilderTests()
        fixture.setUp()
        self.raw=dict(general=dict(tf=1,win_from="09:15",win_to="09:20",
            sqoff="15:15",max_trades=1,lots=1,size_mode="fixed"),
            cases=[dict(trigger="time",entry_time="09:16",action="BUY",opt="CE",
                strike=dict(mode="offset",off=0),sl=dict(mode="none"),tp=dict(mode="none"),
                entry=[],exit=[])])
        self.assertTrue(fixture.state.refresh(fixture.minute))
        history=gb.Data()
        history.t=gb.np.array([fixture.minute-1442,fixture.minute-1441],dtype="int64")
        history.o=history.c=gb.np.array([24000.,24000.])
        history.h=history.o+1;history.l=history.o-1
        history.v=gb.np.array([10.,10.]);history.day=history.t//1440;history.base=1
        self.dataset=fixture.state.build(history,fixture.minute)
        self.now=datetime(2026,12,3,9,17,tzinfo=IST)
        self.minute=fixture.minute
        self.owner,self.run,self.account,self.strategy=uuid4(),uuid4(),uuid4(),uuid4()
        self.route={"scope":"fixture"}
        self.row=dict(instrument="N50",route_binding=self.route,settings=self.raw,
                      strategy_id=self.strategy,strategy_revision="a"*64)
        self.state=dict(pending_bindings=[],recorded_attempts=0,legs=[],session_day="2026-12-03",
                        account_id=str(self.account))
        self.contracts=[dict(expiry="2026-12-10",option_type="CE",strike="24000",
            lot_size=65,tick_size=".05",groww_symbol="NSE-FIXTURE-CE",exchange_token="100")]
        self.db=MagicMock()
        self.db.mappings.return_value.first.return_value=self.row

    def review(self,**kw):
        args=dict(engine=gb,dataset=self.dataset,route=self.route,contracts=self.contracts,now=self.now)
        args.update(kw)
        with patch.object(ledger,"_live_run"),patch.object(ledger,"q",return_value=self.db), \
                patch.object(ledger,"_confirmed_review_state",return_value=self.state), \
                patch.object(ledger,"stage_live_order_attempt") as stage:
            result=review_initial_live_entry(None,self.owner,self.run,**args)
            stage.assert_not_called()
            return result

    def test_latest_entry_matches_paper_without_price_or_fill(self):
        st,_=ledger._normalized_review_settings(gb,self.raw)
        trades=gb.paper_eval(self.dataset,st,self.minute)
        self.assertEqual(len(trades),1)
        result=self.review()
        self.assertEqual(result["state"],"initial_entry_signal_review",result)
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["execution_eligible"])
        candidate=result["candidates"][0]
        self.assertEqual(candidate["quantity"],trades[0]["qty"])
        self.assertEqual(candidate["contract"]["strike"],"24000")
        self.assertEqual(candidate["signal_minute"],self.minute-1)
        self.assertNotIn("price",candidate)
        self.assertNotIn("_case_binding",result)
        self.assertEqual(result,self.review())

    def test_missing_history_route_and_existing_attempts_block(self):
        self.assertEqual(self.review(route={})["state"],"route_binding_changed")
        self.assertEqual(self.review(now=self.now+timedelta(minutes=1))["state"],"entry_history_incomplete")
        self.state["recorded_attempts"]=1
        self.assertEqual(self.review()["state"],"initial_entry_requires_empty_ledger")
        self.state["pending_bindings"]=["pending"]
        self.assertEqual(self.review()["state"],"pending_reconciliation")
        self.db.mappings.return_value.first.return_value=None
        self.assertEqual(self.review()["state"],"active_saved_revision_required")

    def test_partial_or_duplicate_minute_never_reaches_evaluator(self):
        from copy import copy
        for unexpected in (self.minute, self.minute-1):
            with self.subTest(unexpected=unexpected):
                dataset=copy(self.dataset)
                dataset.t=gb.np.append(dataset.t,unexpected)
                with patch.object(gb,"paper_eval") as evaluate:
                    result=self.review(dataset=dataset)
                evaluate.assert_not_called()
                self.assertEqual(result["state"],"entry_history_incomplete")
                self.assertFalse(result["execution_eligible"])
                self.assertFalse(result.get("candidates"))

    def test_model_does_not_substitute_an_expiry_or_choose_an_ambiguous_contract(self):
        near=self.contracts[0]
        far=dict(near,expiry="2026-12-17",groww_symbol="NSE-FAR-CE",exchange_token="200")
        for candidates in ([far], [near,dict(near,exchange_token="999")]):
            with self.subTest(candidates=candidates):
                result=self.review(contracts=candidates)
                self.assertEqual(result["state"],"entry_model_evidence_unavailable")
                self.assertFalse(result.get("candidates"))
                self.assertFalse(result["live_orders_enabled"])
        self.assertEqual(
            self.review(contracts=[far,near])["candidates"][0]["contract"]["exchange_token"],"100")

    def test_historical_model_not_replayed(self):
        st,_=ledger._normalized_review_settings(gb,self.raw)
        trades=gb.clean(gb.paper_eval(self.dataset,st,self.minute))
        trades[0]["entry_minute"]-=1
        with patch.object(gb,"paper_eval",return_value=trades):
            self.assertEqual(self.review()["state"],"historical_or_competing_model_trade")


    def test_reservation_uses_independent_fresh_limit_and_exact_catalog(self):
        account=self.account
        model=self.review()["candidates"][0]
        limit=dict(account_id=str(account),contract=model["contract"],side=model["side"],
                   quantity=model["quantity"],product="MIS",limit_price="101.05",observed_at=self.now)
        master=runtime.catalog()
        with patch.object(ledger,"_live_run",return_value=dict(execution_account_id=account,instrument="N50")), \
                patch.object(ledger,"q",return_value=self.db), \
                patch.object(ledger,"_confirmed_review_state",return_value=self.state), \
                patch.object(ledger,"stage_live_order_attempt",side_effect=lambda *a,**k:dict(terms=a[6])) as stage:
            def reserve(evidence,cat=master):
                return reserve_initial_live_entry(None,self.owner,self.run,
                    engine=gb,dataset=self.dataset,route=self.route,contracts=self.contracts,
                    now=self.now,limit_evidence=evidence,catalog=cat)
            self.assertEqual(reserve({})["state"],"fresh_execution_limit_required")
            for change in (dict(observed_at=self.now-timedelta(seconds=6)),
                           dict(account_id=str(uuid4())),dict(side="sell"),
                           dict(quantity=130),dict(product="NRML")):
                self.assertEqual(reserve(dict(limit,**change))["state"],"stale_or_mismatched_execution_limit")
            wrong={k:dict(v) for k,v in master.items()}
            wrong["NSE-FIXTURE-CE"]["exchange_token"]="999"
            self.assertEqual(reserve(limit,wrong)["state"],"execution_contract_identity_mismatch")
            self.assertEqual(stage.call_count,0)
            result=reserve(limit)
            self.assertEqual(result["state"],"reserved_for_review")
            self.assertEqual(result["terms"]["limit_price"],"101.05")
            self.assertEqual(result["terms"]["symbol"],"FIXTURECE")
            self.assertEqual(result["terms"]["quantity"],65)
            self.assertFalse(result["live_orders_enabled"])
            self.assertEqual(stage.call_args.args[5],0)
            self.assertEqual(stage.call_count,1)
            self.state["recorded_attempts"]=1
            self.state["pending_bindings"]=[result["attempt_id"]]
            self.assertEqual(reserve(limit)["state"],"pending_reconciliation")
            self.assertEqual(stage.call_count,1)


    def test_initial_case_pin_follows_staging_in_the_same_owner_revision_transaction(self):
        preview=self.review()["candidates"][0]
        master=runtime.catalog()
        limit=dict(account_id=str(self.account),contract=preview["contract"],side=preview["side"],
                   quantity=preview["quantity"],product="MIS",limit_price="101.05",observed_at=self.now)
        connection=object()
        timeline=[]
        def query(c,statement,**kw):
            self.assertIs(c,connection)
            if "UPDATE gb_private.strategy_runs" in statement:
                timeline.append("pin")
                self.assertIn("execution_account_id=CAST(:a AS uuid)",statement)
                self.assertIn("strategy_revision=:revision",statement)
                self.assertIn("a.attempt_id=CAST(:attempt AS uuid)",statement)
                self.assertIn("a.event_index=0",statement)
                self.assertIn("NOT (snapshot ? '_confirmed_case_binding')",statement)
                self.assertEqual((kw["u"],kw["r"],kw["a"],kw["s"],kw["revision"]),
                    (self.owner,self.run,str(self.account),str(self.strategy),self.row["strategy_revision"]))
                binding=json.loads(kw["binding"])
                self.assertEqual((binding["version"],binding["owner_id"],binding["run_id"],
                                  binding["account_id"],binding["case_index"]),
                    (1,str(self.owner),str(self.run),str(self.account),0))
                self.assertEqual(binding["strategy_revision"],self.row["strategy_revision"])
                leg_id,=binding["legs"]
                self.assertEqual(kw["leg"],leg_id)
                leg=binding["legs"][leg_id]
                self.assertEqual((leg["contract"],leg["side"],leg["quantity"],leg["signal_minute"]),
                                 (preview["contract"],preview["side"],preview["quantity"],self.minute-1))
                self.assertEqual(json.loads(leg["trade_key"])[:2],[self.minute-1,0])
            return self.db
        def stage(c,owner,run,*args):
            self.assertIs(c,connection)
            self.assertEqual((owner,run),(self.owner,self.run))
            timeline.append("stage")
            return dict(terms=args[3])
        def reserve():
            return reserve_initial_live_entry(connection,self.owner,self.run,
                engine=gb,dataset=self.dataset,route=self.route,contracts=self.contracts,
                now=self.now,limit_evidence=limit,catalog=master)
        run=dict(execution_account_id=self.account,instrument="N50",snapshot={})
        with patch.object(ledger,"_live_run",return_value=run), \
                patch.object(ledger,"q",side_effect=query), \
                patch.object(ledger,"_confirmed_review_state",return_value=self.state), \
                patch.object(ledger,"stage_live_order_attempt",side_effect=stage):
            self.assertEqual(reserve()["state"],"reserved_for_review")
            self.assertEqual(timeline,["stage","pin"])
            self.db.scalar.return_value=None
            with self.assertRaisesRegex(ValueError,"initial case checkpoint conflict"):
                reserve()
            self.assertEqual(timeline,["stage","pin","stage","pin"])

    def test_legacy_or_malformed_basket_case_binding_cannot_continue(self):
        minute=self.minute
        old=dict(decision_minute=minute,reserved_at=self.now.isoformat(),digest="old",total_legs=2)
        run=dict(execution_account_id=self.account,instrument="N50",snapshot={"_initial_basket_plan":old})
        with patch.object(ledger,"_live_run",return_value=run), \
                patch.object(ledger,"q",return_value=self.db), \
                patch.object(ledger,"_confirmed_review_state",return_value=self.state), \
                patch.object(ledger,"stage_live_order_attempt") as stage:
            def reserve():
                return reserve_initial_live_entry(None,self.owner,self.run,engine=gb,dataset=self.dataset,
                    route=self.route,contracts=self.contracts,now=self.now,limit_evidence={},catalog={})
            self.assertEqual(reserve()["state"],"legacy_case_binding_unavailable")
            run["snapshot"]["_confirmed_case_binding"]={"version":True,"owner":str(uuid4())}
            self.assertEqual(reserve()["state"],"initial_case_binding_changed")
            run["snapshot"]["_initial_basket_plan"]={"reserved_at":"no-timezone-or-valid-time"}
            self.assertEqual(reserve()["state"],"initial_case_binding_changed")
            stage.assert_not_called()

    def test_multiple_enabled_cases_still_cannot_reserve(self):
        self.raw["cases"].append(dict(self.raw["cases"][0],name="Other case"))
        # The canonical serial model only selects the first competing single
        # case. Read-only grouping is a model review, not permission to reserve.
        review=self.review()
        self.assertEqual(review["state"],"multi_case_initial_model_review")
        self.assertEqual(review["candidates"],[])
        self.assertEqual([x["case_index"] for x in review["case_reviews"]],[0])
        self.assertFalse(review["execution_eligible"] or review["live_orders_enabled"])
        # Exercise the actual reservation function, not the read-only wrapper.
        with patch.object(ledger,"_live_run",return_value={"snapshot":{}}), \
             patch.object(ledger,"q",return_value=self.db) as query, \
             patch.object(ledger,"_confirmed_review_state",return_value=self.state), \
             patch.object(ledger,"stage_live_order_attempt") as stage:
            reserved=reserve_initial_live_entry(None,self.owner,self.run,engine=gb,dataset=self.dataset,
                route=self.route,contracts=self.contracts,now=self.now,limit_evidence={},catalog={})
            self.assertEqual(reserved["state"],"initial_fixed_case_required")
            stage.assert_not_called()
            self.assertTrue(all("SELECT" in c.args[1] for c in query.call_args_list))


    def test_case_binding_keeps_original_index_when_earlier_case_is_disabled(self):
        from gb_backend.execution.strategy_model_orders import _review_initial_live_entry

        self.raw["cases"].insert(0,dict(self.raw["cases"][0],on=False,name="Disabled"))
        with patch.object(ledger,"_live_run"),patch.object(ledger,"q",return_value=self.db), \
                patch.object(ledger,"_confirmed_review_state",return_value=self.state):
            review=_review_initial_live_entry(None,self.owner,self.run,engine=gb,
                dataset=self.dataset,route=self.route,contracts=self.contracts,
                now=self.now,include_case_binding=True)
        self.assertEqual(review["state"],"initial_entry_signal_review")
        binding=review["_case_binding"]
        self.assertEqual(binding["case_index"],1)
        leg,=binding["legs"].values()
        self.assertEqual(json.loads(leg["trade_key"])[1],1)
