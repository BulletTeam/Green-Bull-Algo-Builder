import json
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4,uuid5
from gb_backend.execution import pg_order_lifecycle as ledger


class RunLedgerRouteProjection(TestCase):
    def setUp(self):
        self.owner,self.run,self.account,self.leg,self.attempt=(uuid4() for _ in range(5))
        self.scope=dict(execution_account_id=self.account,status="interrupted",stop_requested=True,
                        route_binding={"providers":{"execution_account_id":"kotak"}},
                        snapshot=dict(source="live_observation_only",session_day="2026-12-04"))
        self.row=dict(attempt_id=self.attempt,leg_id=self.leg,event_index=0,
                      original={"fields":"opaque pending fixture"},contract={"instrument":"fixture"},
                      target_tag=None,target_quantity=None,terms=None,account_id=None,provider=None,
                      version=None,observation=None,dispatch_claim=None,dispatch_outcome=None,local_retired_at=None)
        self.projected=dict(legs=[dict(leg_id=str(self.leg),exit_attempts=[])],markers=[],pending_bindings=[str(self.attempt)])

    def state(self):
        query=Mock()
        query.return_value.mappings.return_value.all.return_value=[self.row]
        with patch.object(ledger,"_live_run",return_value=self.scope),patch.object(ledger,"q",query), \
                patch("gb_backend.execution.order_intents.project_observed_basket",return_value=self.projected) as project:
            state=ledger.read_live_run_state(None,self.owner,self.run)
            return state,project.call_args.args[1][0]["entry"]

    def test_pending_position_never_guesses_provider(self):
        state,entry=self.state()
        self.assertEqual((state["execution_provider"],entry["provider"]),("kotak","kotak"))
        self.assertTrue(state["stop_requested"])
        self.assertEqual(state["pending_bindings"],[str(self.attempt)])

    def test_missing_and_mismatched_provider_are_not_fallback(self):
        self.row["provider"]="groww"
        with self.assertRaisesRegex(ValueError,"provider scope mismatch"):
            self.state()
        self.row["provider"]=None
        self.scope["route_binding"]={}
        with self.assertRaisesRegex(ValueError,"run execution provider unavailable"):
            self.state()

    def test_recorded_route_and_case_binding_are_both_required(self):
        """Matching the pinned provider cannot excuse a changed initial leg."""
        minute,index=29821000,0
        symbol,expiry="FIXTURECE","2026-12-10"
        identity=json.dumps([minute,index,"BUY",symbol,expiry],separators=(",",":"))
        self.leg=uuid5(self.run,identity+":0")
        self.row["leg_id"]=self.leg
        self.projected["legs"][0]["leg_id"]=str(self.leg)
        contract=dict(instrument="fixture",groww_symbol=symbol,expiry=expiry)
        strategy,revision=uuid4(),"a"*64
        snapshot=self.scope["snapshot"]
        snapshot["_confirmed_case_binding"]=dict(version=1,owner_id=str(self.owner),run_id=str(self.run),
            account_id=str(self.account),strategy_id=str(strategy),strategy_revision=revision,case_index=index,
            legs={str(self.leg):dict(side="buy",quantity=50,trade_key=identity,signal_minute=minute,
                                     contract=dict(contract,data_provider="upstox"))})
        # The real _live_run validates the persisted binding before projecting it.
        # Our run stub deliberately bypasses the DB, so verify the fixture here.
        ledger._require_pinned_case_scope(snapshot,self.owner,self.run,self.account,strategy,revision)
        self.row["original"]={"side":"buy","quantity":50}
        self.row["contract"]=contract
        self.row["provider"]="kotak"
        matched,_=self.state()
        self.assertEqual(matched["execution_provider"],"kotak")
        self.assertEqual(matched["confirmed_case_scope"],
                         dict(case_index=index,initial_legs=[dict(leg_id=str(self.leg),model_index=None)]))

        self.row["original"]["quantity"]=100
        with self.assertRaisesRegex(ValueError,"case attempt binding mismatch"):
            self.state()
        self.row["original"]["quantity"]=50
        self.row["contract"]={"instrument":"mismatched"}
        with self.assertRaisesRegex(ValueError,"case attempt binding mismatch"):
            self.state()
        self.row["contract"]=contract
        self.row["provider"]="groww"
        with self.assertRaisesRegex(ValueError,"provider scope mismatch"):
            self.state()
