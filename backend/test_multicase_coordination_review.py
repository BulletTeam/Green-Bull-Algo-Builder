"""Deterministic stopped multicase global fence and separate fake account book."""
from copy import deepcopy
from datetime import datetime,timedelta
from decimal import Decimal
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4

from groww_paper_candles import IST
from gb_backend.execution.multicase_coordination_review import (
    coordination_review,safe_coordination_review,evaluate_supplied_account_book,
)
from gb_backend.execution.confirmed_run_review import review_scope,project_confirmed_review
from gb_backend.execution import live_reconciliation


class Coordination(TestCase):
    def setUp(self):
        self.owner,self.run,self.account,self.strategy=(uuid4() for _ in range(4))
        self.now=datetime(2026,12,9,9,20,tzinfo=IST)
        self.day=self.now.date().isoformat()
        self.state=dict(source="live_run_broker_evidence",execution_mode="live",multicase_observation_only=True,
            checkpoint_status="interrupted",stop_requested=True,execution_eligible=False,live_orders_enabled=False,
            basket_abort_requested=False,run_id=str(self.run),account_id=str(self.account),session_day=self.day,
            pending_bindings=[],legs=[],confirmed_case_groups=[])
        contract=dict(exchange="NSE",segment="FNO",groww_symbol="NSE-SAME",trading_symbol="SAME")
        for idx,side in ((0,"buy"),(2,"sell")):
            leg=dict(leg_id=str(uuid4()),entry_side=side,entry_quantity=10,closed_quantity=0,remaining_quantity=10,
                     remaining_cost="1000",realized_gross="0",contract_identity=contract,pending_bindings=[])
            self.state["legs"].append(leg)
            self.state["confirmed_case_groups"].append(dict(case_index=idx,strategy_id=str(self.strategy),
                strategy_revision="a"*64,account_id=str(self.account),execution_eligible=False,live_orders_enabled=False,
                initial_leg_ids=[leg["leg_id"]],missing_leg_ids=[],legs=[deepcopy(leg)],pending_bindings=[]))

    def pending(self):
        binding=str(uuid4());self.state["pending_bindings"]=[binding]
        self.state["legs"][1]["pending_bindings"]=[binding]
        self.state["confirmed_case_groups"][1]["legs"][0]["pending_bindings"]=[binding]
        self.state["confirmed_case_groups"][1]["pending_bindings"]=[binding]

    def test_shared_token_is_not_netted_between_cases(self):
        proof=coordination_review(self.state,self.now)
        self.assertEqual(proof["group_state"],"observed_open")
        self.assertEqual((proof["confirmed_long_open_units"],proof["confirmed_short_open_units"]),(10,10))
        self.assertEqual(Decimal(proof["confirmed_remaining_premium_basis"]),2000)
        self.assertEqual([g["case_index"] for g in proof["groups"]],[0,2])
        self.assertEqual(proof["evidence_digest"],coordination_review(deepcopy(self.state),self.now+timedelta(minutes=1))["evidence_digest"])
        self.assertIn("account_risk_unavailable",proof["global_holds"])
        self.assertFalse(proof["complete_account_position"] or proof["execution_eligible"] or proof["live_orders_enabled"])
        self.assertEqual(proof["candidates"],[])

    def test_unobserved_is_never_flat_and_abort_outranks_pending(self):
        empty=dict(self.state,legs=[],confirmed_case_groups=[])
        self.assertEqual(review_scope(empty,self.now),"awaiting_observation")
        self.assertEqual(coordination_review(empty,self.now)["group_state"],"unobserved")
        self.assertEqual(project_confirmed_review(None,self.owner,self.run,empty,{},self.now)["state"],"awaiting_observation")
        incomplete=deepcopy(self.state);incomplete["legs"].pop()
        group=incomplete["confirmed_case_groups"][1]
        group["missing_leg_ids"]=group["initial_leg_ids"];group["legs"]=[]
        self.assertIn("case_observations_incomplete",coordination_review(incomplete,self.now)["global_holds"])
        self.assertEqual(review_scope(incomplete,self.now),"awaiting_observation")
        self.pending()
        self.assertEqual(review_scope(self.state,self.now),"pending_reconciliation")
        self.state["basket_abort_requested"]=True
        proof=coordination_review(self.state,self.now)
        self.assertEqual(proof["global_holds"][:2],["global_abort_latched","pending_reconciliation"])
        self.assertEqual(review_scope(self.state,self.now),"basket_recovery_required")

    def test_only_exact_all_observed_zero_units_is_group_flat(self):
        for leg in self.state["legs"]+[g["legs"][0] for g in self.state["confirmed_case_groups"]]:
            leg.update(remaining_quantity=0,closed_quantity=10,remaining_cost="0",realized_gross="7")
        proof=coordination_review(self.state,self.now)
        self.assertEqual(proof["group_state"],"observed_groups_flat")
        self.assertEqual(Decimal(proof["confirmed_realized_gross"]),14)
        self.assertFalse(proof["complete_account_position"])
        self.assertEqual(review_scope(self.state,self.now),"flat")
        self.state["basket_abort_requested"]=True
        self.assertEqual(review_scope(self.state,self.now),"basket_recovery_required")

    def test_conflicting_group_reduction_is_unavailable(self):
        changed=deepcopy(self.state)
        changed["confirmed_case_groups"][1]["legs"][0]["remaining_cost"]="999"
        with self.assertRaises(ValueError):coordination_review(changed,self.now)
        self.assertEqual(safe_coordination_review(changed,self.now)["state"],"unavailable")
        changed=deepcopy(self.state)
        changed["confirmed_case_groups"][1]["initial_leg_ids"]=changed["confirmed_case_groups"][0]["initial_leg_ids"]
        with self.assertRaises(ValueError):coordination_review(changed,self.now)

    def test_observation_abort_cannot_enter_reservation_or_recovery(self):
        self.state["basket_abort_requested"]=True
        engine=Mock()
        with patch.object(live_reconciliation,"_saved_action_scope",return_value=({},None,self.state,("fence","digest"))), \
             patch("gb_backend.execution.basket_close_coordination.reserve_basket_recovery_close") as recovery, \
             patch("gb_backend.execution.strategy_model_orders.reserve_initial_live_entry") as entry:
            result=live_reconciliation.reserve_next_saved_live_action(None,self.owner,self.run,engine=engine,
                route={},now=self.now,catalog={},samples={})
        self.assertEqual(result["state"],"multicase_observation_only")
        self.assertEqual(result["coordination"]["global_holds"][0],"global_abort_latched")
        self.assertEqual(result["candidates"],[])
        recovery.assert_not_called();entry.assert_not_called();engine.assert_not_called()

    def journal(self):
        terms=dict(order_id="FAKE1",symbol="SAME",exchange="NSE",segment="FNO",product="MIS",
                   side="buy",quantity=10,session_day=self.day)
        observation=dict(order_binding=terms,state="filled",filled_quantity=10,broker_status="COMPLETED",
            filled_notional="1000",fills=[dict(exchange_trade_id="F1",quantity=10,price="100")],
            account_id=str(self.account),account_ucc_matched=True)
        bundle=dict(policy=dict(emergency_latched=False,max_account_gross="500",max_daily_loss="100",
                                 daily_cost_reserve="10",max_spread_bps="100"),
                    observations=[dict(terms=terms,observation=observation)])
        digest=sha256(json.dumps(bundle,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        order=dict(order_id="FAKE1",symbol="SAME",segment="FNO",quantity=10,filled_quantity=10,status="COMPLETED")
        position=dict(exchange="NSE",segment="FNO",product="MIS",trading_symbol="SAME",quantity=10,
                      net_carry_forward_quantity=0,carry_forward_credit_quantity=0,carry_forward_debit_quantity=0)
        return dict(bundle,digest=digest),[order],[position]

    def test_supplied_account_book_uses_canonical_reconciliation_without_authority(self):
        journal,orders,positions=self.journal()
        args=dict(account_id=str(self.account),session_day=self.day,orders=orders,positions=positions,
                  marks={("NSE","SAME"):dict(bid="90",ask="91")})
        out=evaluate_supplied_account_book(self.state,self.now,journal,**args)
        self.assertEqual(Decimal(out["gross_at_supplied_asks"]),910)
        self.assertEqual(Decimal(out["liquidation_gross_pnl"]),-100)
        self.assertEqual(Decimal(out["loss_with_cost_reserve"]),110)
        self.assertEqual(out["policy_holds"],["account_gross_limit_exceeded","daily_loss_limit_reached"])
        self.assertFalse(out["external_book_completeness_verified"] or out["freshness_verified"] or out["execution_eligible"])
        for bad in (dict(args,account_id=str(uuid4())),dict(args,marks={}),dict(args,positions=[]),
                    dict(args,orders=orders+[dict(orders[0],order_id="MANUAL")])):
            with self.assertRaises(ValueError):evaluate_supplied_account_book(self.state,self.now,journal,**bad)
        with self.assertRaisesRegex(ValueError,"digest changed"):
            evaluate_supplied_account_book(self.state,self.now,dict(journal,digest="0"*64),**args)
