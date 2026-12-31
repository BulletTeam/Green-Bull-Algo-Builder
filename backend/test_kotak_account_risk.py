import datetime as dt
from decimal import Decimal
import unittest
from uuid import UUID

from kotak_readonly import NeoError
from gb_backend.brokers.kotak.kotak_account_risk import reconcile_intraday_basis


class KotakAccountRiskTests(unittest.TestCase):
    day=dt.date(2026,12,8)
    account=UUID(int=1)

    def setUp(self):
        self.terms=dict(order_id="O1",symbol="GB-CANONICAL-CE",exchange="NSE",segment="FNO",
            session_day=self.day.isoformat(),product="MIS",side="buy",quantity=50,limit_price="100.10",
            reference="GB0123456789ABCDEF12")
        self.catalog={("NSE","GB-CANONICAL-CE"):{"provider":"kotak","exchange":"NSE","segment":"FNO",
            "master_day":self.day.isoformat(),"instrument_key":"321","trading_symbol":"KOTAK-TEST-CE"}}
        self.observations=[dict(terms=self.terms,observation=dict(account_id=str(self.account),
            source="kotak_order_trade_observation",order_binding=self.terms,broker_status="CANCELLED",
            state="cancelled",filled_quantity=20,filled_notional="2000.00",
            fills=[dict(exchange_trade_id="F1",exchange_order_id="E1",quantity=20,price="100.00",timestamp="2026-12-08T04:59:00+00:00")]))]
        common=dict(trdSym="KOTAK-TEST-CE",exSeg="nse_fo",prod="MIS")
        order=dict(common,nOrdNo="O1",tok="321",GuiOrdId=self.terms["reference"],ordSt="cancelled",
            ordDtTm="08-Dec-2026 10:29:05",trnsTp="B",vldt="DAY",prcTp="L",prc="100.10",qty=50,fldQty=20)
        trade=dict(common,nOrdNo="O1",GuiOrdId=self.terms["reference"],tok="",flId="F1",exOrdId="E1",
            flDt="08-Dec-2026",flTm="10:29:00",trnsTp="B",prcTp="L",rptTp="fill",fldQty=20,avgPrc="100.00")
        position=dict(common,flBuyQty="20",flSellQty="0",cfBuyQty="0",cfSellQty="0")
        self.books=dict(orders=self.report(order),trades=self.report(trade),positions=self.report(position))

    @staticmethod
    def report(*rows):
        return dict(stat="Ok",stCode=200,data=list(rows))

    def reconcile(self,**books):
        return reconcile_intraday_basis(self.account,self.day,self.observations,self.catalog,
                                        **{**self.books,**books})

    def changed(self,name,**changes):
        return self.report({**self.books[name]["data"][0],**changes})

    def test_keeps_partial_confirmed_fill_after_cancellation_without_symbol_substitution(self):
        self.assertEqual(self.reconcile(),({("NSE","GB-CANONICAL-CE"):20},Decimal("-2000.00")))

    def test_documented_empty_books_do_not_erase_known_fills(self):
        blank=dict(stat="Not_Ok",stCode=5203)
        with self.assertRaisesRegex(NeoError,"kotak_trade_book_mismatch"):
            self.reconcile(trades=blank)
        self.observations=[]
        self.assertEqual(self.reconcile(orders=blank,trades=blank,positions=blank),({},Decimal(0)))
        with self.assertRaisesRegex(NeoError,"kotak_account_book_incomplete"):
            self.reconcile(orders=dict(blank,data=[{"unexpected":True}]),trades=blank,positions=blank)

    def test_untracked_nonterminal_or_different_terms_do_not_pass(self):
        for change,error in (({"nOrdNo":"OTHER"},"untracked_kotak_order"),
                             ({"ordSt":"cancel pending"},"kotak_order_evidence_mismatch"),
                             ({"tok":"322"},"kotak_order_evidence_mismatch"),
                             ({"prc":"100.15"},"kotak_order_evidence_mismatch"),
                             ({"exSeg":"nse_cm"},"outside_kotak_dedicated_intraday_scope"),
                             ({"ordDtTm":"07-Dec-2026 10:29:05"},"kotak_account_session_changed")):
            with self.subTest(change=change),self.assertRaisesRegex(NeoError,error):
                self.reconcile(orders=self.changed("orders",**change))

    def test_manual_trade_wrong_fill_or_bad_position_is_rejected(self):
        with self.assertRaisesRegex(NeoError,"untracked_kotak_trade"):
            self.reconcile(trades=self.changed("trades",nOrdNo="OTHER"))
        with self.assertRaisesRegex(NeoError,"kotak_trade_book_mismatch"):
            self.reconcile(trades=self.changed("trades",avgPrc="100.01"))
        with self.assertRaisesRegex(NeoError,"outside_kotak_dedicated_intraday_scope"):
            self.reconcile(positions=self.changed("positions",cfSellQty="1"))
        with self.assertRaisesRegex(NeoError,"kotak_account_risk_reconciliation_failed"):
            self.reconcile(positions=self.changed("positions",flBuyQty="21"))

    def test_wrong_account_and_ambiguous_native_symbols_cannot_pass(self):
        self.observations[0]["observation"]["account_id"]=str(UUID(int=2))
        with self.assertRaisesRegex(NeoError,"invalid_kotak_ledger_evidence"):self.reconcile()
        self.catalog[("NSE","OTHER-CANONICAL")]=self.catalog[("NSE","GB-CANONICAL-CE")].copy()
        with self.assertRaisesRegex(NeoError,"kotak_account_contract_ambiguous"):self.reconcile()

    def test_position_turnover_must_match_confirmed_fills_even_when_net_matches(self):
        for buy, sell in (("21", "1"), ("50", "30")):
            with self.subTest(buy=buy, sell=sell), self.assertRaisesRegex(
                    NeoError, "kotak_account_position_turnover_mismatch"):
                self.reconcile(positions=self.changed("positions", flBuyQty=buy, flSellQty=sell))

    def test_offsetting_position_without_any_confirmed_fills_is_rejected(self):
        blank = dict(stat="Not_Ok", stCode=5203)
        self.observations = []
        with self.assertRaisesRegex(NeoError, "kotak_account_position_turnover_mismatch"):
            self.reconcile(orders=blank, trades=blank, positions=self.changed(
                "positions", flBuyQty="1", flSellQty="1"))

    def test_confirmed_offsetting_fills_keep_exact_turnover_and_allow_omitted_flat_row(self):
        sell_terms = dict(self.terms, order_id="O2", side="sell", quantity=20,
                          reference="GB0123456789ABCDEF13")
        self.observations.append(dict(terms=sell_terms, observation=dict(
            account_id=str(self.account), source="kotak_order_trade_observation",
            order_binding=sell_terms, broker_status="COMPLETE", state="filled",
            filled_quantity=20, filled_notional="2010.00",
            fills=[dict(exchange_trade_id="F2", exchange_order_id="E2", quantity=20,
                        price="100.50",timestamp="2026-12-08T04:59:00+00:00")])))
        order = self.books["orders"]["data"][0]
        trade = self.books["trades"]["data"][0]
        self.books["orders"] = self.report(order, dict(order, nOrdNo="O2", trnsTp="S",
            qty=20, fldQty=20, ordSt="COMPLETE", GuiOrdId=sell_terms["reference"]))
        self.books["trades"] = self.report(trade, dict(trade, nOrdNo="O2", flId="F2",
            exOrdId="E2", trnsTp="S", avgPrc="100.50", GuiOrdId=sell_terms["reference"]))
        flat = self.changed("positions", flBuyQty="20", flSellQty="20")
        self.assertEqual(self.reconcile(positions=flat), ({}, Decimal("10.00")))
        blank = dict(stat="Not_Ok", stCode=5203)
        self.assertEqual(self.reconcile(positions=blank), ({}, Decimal("10.00")))

    def test_same_session_shifted_fill_instant_does_not_reconcile(self):
        with self.assertRaisesRegex(NeoError,"kotak_trade_book_mismatch"):
            self.reconcile(trades=self.changed("trades",flTm="10:29:01"))
        fill=self.observations[0]["observation"]["fills"][0]
        # Equivalent aware timestamps compare by instant, not string encoding.
        fill["timestamp"]="2026-12-08T10:29:00+05:30"
        self.assertEqual(self.reconcile(),({("NSE","GB-CANONICAL-CE"):20},Decimal("-2000.00")))
        for stamp in (None,"2026-12-08T10:29:00","2026-12-07T04:59:00+00:00","not-a-clock"):
            fill["timestamp"]=stamp
            with self.subTest(stamp=stamp),self.assertRaisesRegex(NeoError,"invalid_kotak_ledger_fill_time"):
                self.reconcile()
        del fill["timestamp"]
        with self.assertRaisesRegex(NeoError,"invalid_kotak_ledger_fill_time"):
            self.reconcile()
