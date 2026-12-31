"""Fixture proof of the full Kotak read-only readiness path."""
import datetime as dt
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from gb_backend.execution.kotak_readiness import review_flat_limit_candidate
from kotak_readonly import NeoError

REVIEW_REQUEST="gb_backend.execution.kotak_readiness.request"
PREFLIGHT_REQUEST="gb_backend.brokers.kotak.kotak_preflight.request"


class KotakReadinessTests(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.terms=dict(exchange="NSE",segment="FNO",symbol="GB-NIFTY-OPTION",side="buy",
                        quantity=50,limit_price="100.05",product="MIS",session_day="2026-12-09",
                        reference="GB0123456789ABCDEF12")
        self.catalog={("NSE","GB-NIFTY-OPTION"):dict(provider="kotak",exchange="NSE",segment="FNO",
            underlying_symbol="NIFTY",option_type="CE",instrument_key="321",trading_symbol="TEST-OPTION",
            lot_size=50,freeze_quantity=1000,expiry="2026-12-15",master_day="2026-12-09",
            broker_tick_raw="5",broker_price_precision=2,execution_eligible=False,live_orders_enabled=False)}
        self.policy=dict(max_account_gross="100000",max_daily_loss="10000",daily_cost_reserve="100",max_spread_bps="20")
        self.empty=dict(stat="Not_Ok",stCode=5203)
        self.margin=dict(stat="Ok",stCode=200,rmsVldtd="OK",reqdMrgn="20",avlMrgn="100",insufFund="0")
        self.market=[dict(exchange="nse_fo",exchange_token="321",display_symbol="TEST-OPTION",
            lstup_time=str(int(self.now.timestamp())),depth={"buy":[dict(price="100",quantity="50")],
                                                          "sell":[dict(price="100.05",quantity="50")]})]
        self.verify=Mock(return_value=True)

    def review(self):
        return review_flat_limit_candidate(Mock(),"https://cis.kotaksecurities.com","fake-consumer",
            {"Auth":"fake-auth","Sid":"fake-sid"},account_id=UUID(int=1),account_ucc="UCC123",
            observations=[],catalog=self.catalog,terms=self.terms,policy=self.policy,
            verify_account=self.verify,clock=lambda:self.now)

    def test_composes_real_validation_and_only_read_or_estimate_calls(self):
        with patch(REVIEW_REQUEST,return_value=self.empty) as book,patch(PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]) as preflight:
            result=self.review()
        self.assertEqual(result["state"],"review_passed")
        self.assertTrue(result["contract"]["tick_size_verified"])
        self.assertEqual(result["risk"]["blockers"],[])
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["execution_eligible"])
        self.assertEqual(result["oldest_broker_observed_at"],self.now.isoformat())
        self.assertEqual(book.call_count,6)
        self.assertTrue(all(c.args[1]=="GET" for c in book.call_args_list))
        self.assertEqual([c.args[1] for c in preflight.call_args_list],["POST","GET"])
        self.assertTrue(preflight.call_args_list[0].args[2].endswith("/quick/user/check-margin"))
        self.assertEqual(self.verify.call_count,3)

    def test_account_policy_denial_stays_explicit(self):
        self.policy["max_account_gross"]="100"
        with patch(REVIEW_REQUEST,return_value=self.empty),patch(PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]):
            result=self.review()
        self.assertEqual(result["state"],"blocked")
        self.assertIn("account_gross_limit_exceeded",result["risk"]["blockers"])
        self.assertFalse(result["execution_eligible"])

    def test_order_appearing_between_reads_prevents_clean_result(self):
        unexpected=dict(stat="Ok",stCode=200,data=[dict(exSeg="nse_fo",prod="MIS",trdSym="TEST-OPTION",
                                                       ordDtTm="09-Dec-2026 10:29:00",nOrdNo="UNKNOWN")])
        with patch(REVIEW_REQUEST,side_effect=[self.empty,self.empty,self.empty,unexpected,self.empty,self.empty]),patch(
                PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]):
            with self.assertRaisesRegex(NeoError,"untracked_kotak_order"):self.review()

    def test_changed_session_and_off_grid_prices_cannot_pass(self):
        self.verify.side_effect=[True,True,False]
        with patch(REVIEW_REQUEST,return_value=self.empty),patch(PREFLIGHT_REQUEST,side_effect=[self.margin,self.market]):
            with self.assertRaisesRegex(NeoError,"kotak_review_account_unverified"):self.review()
        self.terms["limit_price"]="100.03"
        with patch(REVIEW_REQUEST) as book,patch(PREFLIGHT_REQUEST) as preflight:
            with self.assertRaisesRegex(NeoError,"kotak_limit_off_tick"):self.review()
            book.assert_not_called()
            preflight.assert_not_called()


class SavedKotakCandidateTests(unittest.TestCase):
    def setUp(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from gb_backend.execution.kotak_readiness import review_saved_kotak_strategy_candidate

        self.review_candidate=review_saved_kotak_strategy_candidate
        self.owner,self.account,self.run=(UUID(int=n) for n in (1,2,3))
        self.now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.day=self.now.date().isoformat()
        self.terms=dict(exchange="NSE",segment="FNO",symbol="CANONICAL",side="buy",quantity=50,
            limit_price="100.050000",product="MIS",session_day=self.day,reference="GB0123456789ABCDEF12")
        self.canonical=dict(exchange="NSE",trading_symbol="CANONICAL")
        self.route=dict(execution_account_id=str(self.account),providers={
            "execution_account_id":"kotak","data_account_id":"groww"})
        self.row=dict(execution_account_id=self.account,route_binding=self.route)
        self.risk=dict(policy={"max_spread_bps":"25"},observations=[],digest="d"*64)
        self.result=dict(account_id=str(self.account),session_day=self.day,observed_at=self.now.isoformat(),
            state="review_passed",execution_eligible=False,live_orders_enabled=False)

        @contextmanager
        def workspace(actor):
            self.assertEqual(actor,self.owner)
            yield "workspace"
        self.auth=SimpleNamespace(paper_worker_workspace=workspace,
            review_bound_kotak_candidate=Mock(return_value=self.result))

    def call_review(self):
        return self.review_candidate(self.auth,self.owner,self.run,canonical_contract=self.canonical,
            terms=self.terms,clock=lambda:self.now)

    def test_saved_owner_account_and_risk_digest_surround_the_review(self):
        from gb_backend.execution import live_reconciliation,pg_order_lifecycle

        with patch.object(live_reconciliation,"_active_execution_provider",return_value="kotak"),patch.object(
                pg_order_lifecycle,"_live_run",return_value=self.row),patch.object(
                pg_order_lifecycle,"live_account_risk_scope",return_value=self.risk) as risk:
            review=self.call_review()
        self.assertEqual(risk.call_count,2)
        self.assertEqual(risk.call_args.args,("workspace",self.owner,self.account,self.run,self.day))
        call=self.auth.review_bound_kotak_candidate.call_args
        self.assertEqual(call.args,(self.owner,self.account))
        self.assertEqual(call.kwargs["terms"]["limit_price"],"100.05")
        self.assertEqual(call.kwargs["canonical_contract"],self.canonical)
        self.assertEqual(review["account_risk_digest"],self.risk["digest"])
        self.assertFalse(review["execution_eligible"])

    def test_wrong_provider_never_calls_the_saved_broker(self):
        from desk_auth import Denied
        from gb_backend.execution import live_reconciliation,pg_order_lifecycle

        with patch.object(live_reconciliation,"_active_execution_provider",return_value="groww"),patch.object(
                pg_order_lifecycle,"_live_run",return_value=self.row):
            with self.assertRaisesRegex(Denied,"kotak_strategy_execution_account_required"):
                self.call_review()
        self.auth.review_bound_kotak_candidate.assert_not_called()

    def test_risk_race_and_stale_candidate_fail_closed(self):
        from desk_auth import Denied
        from gb_backend.execution import live_reconciliation,pg_order_lifecycle

        with patch.object(live_reconciliation,"_active_execution_provider",return_value="kotak"),patch.object(
                pg_order_lifecycle,"_live_run",return_value=self.row),patch.object(
                pg_order_lifecycle,"live_account_risk_scope",side_effect=[self.risk,dict(self.risk,digest="e"*64)]):
            with self.assertRaisesRegex(Denied,"kotak_strategy_account_evidence_changed"):
                self.call_review()
        self.result["observed_at"]=(self.now-dt.timedelta(seconds=6)).isoformat()
        with patch.object(live_reconciliation,"_active_execution_provider",return_value="kotak"),patch.object(
                pg_order_lifecycle,"_live_run",return_value=self.row),patch.object(
                pg_order_lifecycle,"live_account_risk_scope",return_value=self.risk):
            with self.assertRaisesRegex(Denied,"kotak_strategy_review_stale"):
                self.call_review()


class HeldKotakPositionReviewTests(unittest.TestCase):
    def setUp(self):
        self.account=UUID(int=1)
        self.now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.day="2026-12-09"
        self.held=dict(order_id="O1",symbol="GB-CE",exchange="NSE",segment="FNO",product="MIS",
            side="buy",quantity=50,limit_price="100.10",reference="GB0123456789ABCDEF12",session_day=self.day)
        self.exit=dict(self.held,side="sell",quantity=25,limit_price="100",reference="GB001122334455667788")
        self.exit.pop("order_id")
        self.catalog={("NSE","GB-CE"):dict(provider="kotak",exchange="NSE",segment="FNO",
           underlying_symbol="NIFTY",option_type="CE",instrument_key="321",trading_symbol="NEO-CE",
           lot_size=25,freeze_quantity=1000,expiry="2026-12-15",master_day=self.day,
           broker_tick_raw="5",broker_price_precision=2,execution_eligible=False)}
        self.observations=[dict(terms=self.held,observation=dict(account_id=str(self.account),
            source="kotak_order_trade_observation",order_binding=self.held,broker_status="CANCELLED",
            state="cancelled",filled_quantity=25,filled_notional="2500.00",
            fills=[dict(exchange_trade_id="F1",exchange_order_id="E1",quantity=25,price="100.00",timestamp="2026-12-09T04:59:00+00:00")]))]
        common=dict(trdSym="NEO-CE",exSeg="nse_fo",prod="MIS")
        self.order=dict(common,nOrdNo="O1",tok="321",GuiOrdId=self.held["reference"],ordSt="cancelled",
            ordDtTm="09-Dec-2026 10:29:05",trnsTp="B",vldt="DAY",prcTp="L",prc="100.10",qty=50,fldQty=25)
        self.trade=dict(common,nOrdNo="O1",GuiOrdId=self.held["reference"],tok="",flId="F1",exOrdId="E1",
            flDt="09-Dec-2026",flTm="10:29:00",trnsTp="B",prcTp="L",rptTp="fill",fldQty=25,avgPrc="100.00")
        self.position=dict(common,flBuyQty="25",flSellQty="0",cfBuyQty="0",cfSellQty="0")
        self.policy=dict(max_account_gross="100",max_daily_loss="1000",daily_cost_reserve="10",max_spread_bps="25")
        self.margin=dict(stat="Ok",stCode=200,rmsVldtd="OK",reqdMrgn="20",avlMrgn="100",insufFund="0")
        self.depth=[dict(exchange="nse_fo",exchange_token="321",display_symbol="NEO-CE",
            lstup_time=str(int(self.now.timestamp())),depth={"buy":[dict(price="100",quantity="50")],
                                                          "sell":[dict(price="100.05",quantity="50")]})]

    def review(self):
        return review_flat_limit_candidate(Mock(),"https://cis.kotaksecurities.com","fixture-consumer",
            {"Auth":"fixture","Sid":"fixture"},account_id=self.account,account_ucc="UCC123",
            observations=self.observations,catalog=self.catalog,terms=self.exit,policy=self.policy,
            verify_account=lambda *_:True,clock=lambda:self.now,allow_position_risk=True,
            select_bounded_limit=True)

    def books(self,*_args):
        return [dict(stat="Ok",stCode=200,data=[row]) for row in (self.order,self.trade,self.position)]

    def test_partial_filled_position_can_be_reviewed_for_an_exact_risk_reducing_exit(self):
        with patch(REVIEW_REQUEST,side_effect=self.books()*2) as books,patch(
                PREFLIGHT_REQUEST,side_effect=[self.depth,self.depth,self.margin,self.depth]) as wire:
            result=self.review()
        self.assertEqual(result["state"],"review_passed")
        self.assertTrue(result["risk"]["risk_reducing"])
        self.assertEqual(result["risk"]["projected_gross"],"0.00")
        self.assertFalse(result["live_orders_enabled"])
        self.assertEqual(len(books.call_args_list),6)
        self.assertEqual([k.args[1] for k in wire.call_args_list],["GET","GET","POST","GET"])
        self.assertTrue(wire.call_args_list[2].args[2].endswith("/quick/user/check-margin"))

    def test_missing_liquidation_depth_or_an_unknown_position_never_approves_an_exit(self):
        self.depth[0]["depth"]["buy"][0]["quantity"]="20"
        with patch(REVIEW_REQUEST,side_effect=self.books()),patch(PREFLIGHT_REQUEST,return_value=self.depth):
            with self.assertRaisesRegex(NeoError,"kotak_liquidation_depth_insufficient"):self.review()
        self.position["flBuyQty"]="30"
        with patch(REVIEW_REQUEST,side_effect=self.books()),patch(PREFLIGHT_REQUEST) as wire:
            with self.assertRaisesRegex(NeoError,"kotak_account_risk_reconciliation_failed"):self.review()
            wire.assert_not_called()

    def test_unexplained_offsetting_position_turnover_blocks_before_preflight(self):
        self.position["flBuyQty"] = "26"
        self.position["flSellQty"] = "1"
        with patch(REVIEW_REQUEST, side_effect=self.books()*2) as books, patch(
                PREFLIGHT_REQUEST, side_effect=[self.depth, self.depth, self.margin, self.depth]) as wire:
            with self.assertRaisesRegex(NeoError, "kotak_account_position_turnover_mismatch"):
                self.review()
            self.assertEqual(books.call_count, 3)
            wire.assert_not_called()

    def test_oldest_held_mark_is_preserved_in_read_only_review(self):
        from gb_backend.execution.kotak_readiness import kotak_broker_evidence_fresh
        old_depth=[dict(self.depth[0],lstup_time=str(int(self.now.timestamp())-2))]
        with patch(REVIEW_REQUEST,side_effect=self.books()*2),patch(
                PREFLIGHT_REQUEST,side_effect=[old_depth,self.depth,self.margin,self.depth]):
            result=self.review()
        self.assertEqual(result["oldest_broker_observed_at"],(self.now-dt.timedelta(seconds=2)).isoformat())
        self.assertTrue(kotak_broker_evidence_fresh(result,self.now+dt.timedelta(seconds=3)))
        self.assertFalse(kotak_broker_evidence_fresh(result,self.now+dt.timedelta(seconds=4)))
        for damaged in (dict(result,oldest_broker_observed_at=None),
                        dict(result,oldest_broker_observed_at="2026-12-09T05:00:00"),
                        dict(result,oldest_broker_observed_at=(self.now+dt.timedelta(seconds=1)).isoformat()),
                        dict(result,preflight={**result["preflight"],"broker_observed_at":None})):
            self.assertFalse(kotak_broker_evidence_fresh(damaged,self.now))

    def test_changed_confirmed_fill_instant_blocks_before_read_only_preflight(self):
        self.trade["flTm"]="10:29:01"
        with patch(REVIEW_REQUEST,side_effect=self.books()) as books,patch(PREFLIGHT_REQUEST) as wire:
            with self.assertRaisesRegex(NeoError,"kotak_trade_book_mismatch"):
                self.review()
            self.assertEqual(books.call_count,3)
            wire.assert_not_called()
