"""Kotak reconciliation regressions; every broker response is a fixture."""
import datetime as dt
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from gb_backend.execution.order_intents import reconcile_order_observation

from kotak_readonly import NeoError
from gb_backend.brokers.common.native_execution import NativeExecution, native_contract


REQUEST = "gb_backend.brokers.common.native_execution.request"
NO_TRADES = {"stat": "Not_Ok", "stCode": 5203, "errMsg": "No Data"}


class KotakNativeReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 4, 5, tzinfo=dt.timezone.utc)
        self.terms = dict(
            reference="GB0123456789ABCDEF12", symbol="NIFTYTESTCE",
            exchange="NSE", segment="FNO", product="MIS", side="buy",
            quantity=50, limit_price="100.05", session_day="2026-12-04",
        )
        canonical = dict(
            exchange="NSE", segment="FNO", underlying_symbol="NIFTY",
            expiry="2026-12-08", strike="25000", option_type="CE",
            lot_size=50, tick_size="0.05",
        )
        self.contract = native_contract("kotak", canonical, dict(
            canonical, provider="kotak", instrument_key="321",
            trading_symbol="NIFTYTESTCE", freeze_quantity=1000,
        ))
        self.order = dict(
            GuiOrdId=self.terms["reference"], exSeg="nse_fo", prod="MIS",
            prcTp="L", vldt="DAY", trnsTp="B", tok="321", trdSym="NIFTYTESTCE",
            nOrdNo="OID", ordSt="open", qty=50, fldQty=0, prc="100.05",
            ordDtTm="04-Dec-2026 10:29:00",
        )
        self.permit = Mock(return_value=True)
        self.adapter = NativeExecution(
            "kotak", Mock(), "TEST", kotak_base="https://neo.example.kotaksecurities.com",
            kotak_headers={"Auth": "fixture", "Sid": "fixture"},
            kotak_account_proof=lambda *_: True, clock=lambda: self.now,
            authorize=self.permit,
        )

    @staticmethod
    def orderbook(*orders):
        return {"stat": "Ok", "data": list(orders)}

    def test_lost_ack_recovers_open_order_without_resending(self):
        book = self.orderbook(self.order)
        with patch(REQUEST, side_effect=[NeoError("response_timeout"), book, NO_TRADES, book]) as req:
            with self.assertRaisesRegex(NeoError, "^response_timeout$"):
                self.adapter.submit(self.terms, self.contract)
            evidence = self.adapter.recover(self.terms, self.contract)
        self.assertEqual([call.args[1] for call in req.call_args_list], ["POST", "GET", "GET", "GET"])
        self.permit.assert_called_once()
        self.assertEqual(
            (evidence["order_id"], evidence["state"], evidence["filled_quantity"], evidence["fills"]),
            ("OID", "accepted", 0, []),
        )
        self.assertFalse(evidence["execution_eligible"])

    def test_native_partial_trade_status_and_ledger_use_same_confirmed_fills(self):
        account = uuid4()
        book = self.orderbook(dict(self.order, ordSt="part traded", fldQty=25))
        trade = dict(nOrdNo="OID", exSeg="nse_fo", prod="MIS", prcTp="L", trnsTp="B",
                     trdSym="NIFTYTESTCE", GuiOrdId=self.terms["reference"], rptTp="fill",
                     flId="FILL1", exOrdId="EX1", fldQty=25, avgPrc="100.00",
                     flDt="04-Dec-2026", flTm="10:29:30")
        with patch(REQUEST, side_effect=[book, self.orderbook(trade), book]) as req:
            evidence = self.adapter.recover(self.terms, self.contract)
        self.assertEqual([call.args[1] for call in req.call_args_list], ["GET"] * 3)
        self.assertEqual((evidence["broker_status"], evidence["state"], evidence["filled_quantity"]),
                         ("PART_TRADED", "partially_filled", 25))
        evidence["account_id"] = str(account)
        self.assertEqual(reconcile_order_observation(evidence["order_binding"], account,
                         evidence, provider="kotak"), evidence)

        # A PART_TRADED label without partial-fill evidence is not enough.
        empty = self.orderbook(dict(self.order, ordSt="part traded", fldQty=0))
        with patch(REQUEST, side_effect=[empty, NO_TRADES, empty]):
            zero = self.adapter.recover(self.terms, self.contract)
        with self.assertRaises(ValueError):
            reconcile_order_observation(zero["order_binding"], account,
                                        dict(zero, account_id=str(account)), provider="kotak")
        self.permit.assert_not_called()

    def test_rejection_and_cancelled_require_stable_orderbook_evidence(self):
        for broker_status, expected in (("rejected", "rejected"), ("cancelled", "cancelled"),
                                        ("cancel pending", "unknown")):
            with self.subTest(status=broker_status):
                book = self.orderbook(dict(self.order, ordSt=broker_status))
                with patch(REQUEST, side_effect=[book, NO_TRADES, book]):
                    evidence = self.adapter.recover(self.terms, self.contract)
                self.assertEqual((evidence["state"], evidence["filled_quantity"]), (expected, 0))
        self.permit.assert_not_called()

    def test_empty_tradebook_does_not_erase_an_orderbook_fill(self):
        book = self.orderbook(dict(self.order, fldQty=25))
        with patch(REQUEST, side_effect=[book, NO_TRADES, book]):
            with self.assertRaisesRegex(NeoError, "^native_fill_quantity_mismatch$"):
                self.adapter.recover(self.terms, self.contract)

    def test_different_or_ambiguous_orderbook_after_empty_trades_is_not_evidence(self):
        book = self.orderbook(self.order)
        changed = self.orderbook(dict(self.order, ordSt="complete", fldQty=50))
        with patch(REQUEST, side_effect=[book, NO_TRADES, changed]):
            with self.assertRaisesRegex(NeoError, "^native_order_changed$"):
                self.adapter.recover(self.terms, self.contract)
        duplicate = self.orderbook(self.order, dict(self.order, nOrdNo="OTHER"))
        with patch(REQUEST, return_value=duplicate) as req:
            with self.assertRaisesRegex(NeoError, "^native_order_reference_unresolved$"):
                self.adapter.recover(self.terms, self.contract)
        self.assertEqual([call.args[1] for call in req.call_args_list], ["GET"])

    def test_conflicting_no_data_and_other_broker_errors_still_fail_closed(self):
        book = self.orderbook(self.order)
        for bad in (dict(NO_TRADES, data=[{"nOrdNo": "OID"}]), dict(NO_TRADES, error="unavailable"),
                    {"stat": "Not_Ok", "stCode": 1003}):
            with self.subTest(bad=bad), patch(REQUEST, side_effect=[book, bad]) as req:
                with self.assertRaisesRegex(NeoError, "^broker_response_unavailable$"):
                    self.adapter.recover(self.terms, self.contract)
                self.assertEqual([call.args[1] for call in req.call_args_list], ["GET", "GET"])
