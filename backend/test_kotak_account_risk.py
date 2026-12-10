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
            fills=[dict(exchange_trade_id="F1",exchange_order_id="E1",quantity=20,price="100.00")]))]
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
