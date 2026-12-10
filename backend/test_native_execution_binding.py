"""Native adapter binding and recovery are verified with fake transports only."""
import unittest
from unittest.mock import patch
from test_native_execution import NativeExecutionTests as Fixtures, MOD
from kotak_readonly import NeoError


class NativeGuardTests(unittest.TestCase):
    def setUp(self):
        self.f=Fixtures()
        self.f.setUp()

    def kotak_order(self, **updates):
        row=dict(GuiOrdId=self.f.original["reference"],exSeg="nse_fo",prod="MIS",prcTp="L",
                 vldt="DAY",trnsTp="B",tok="321",trdSym="NIFTYTESTCE",nOrdNo="OID",ordSt="open",
                 qty="50",fldQty="0",prc="100.05",ordDtTm="04-Dec-2026 10:29:00")
        row.update(updates)
        return dict(stat="Ok",data=[row])

    def test_contract_symbol_mismatch_rejected_before_transport(self):
        for provider in ("dhan","upstox","kotak"):
            with self.subTest(provider=provider),patch(MOD) as transport:
                with self.assertRaisesRegex(NeoError,"native_order_symbol_mismatch"):
                    self.f.adapter(provider,lambda *a:True).submit(
                        dict(self.f.original,symbol="OTHERCE"),self.f.contract(provider))
                transport.assert_not_called()

    def test_kotak_documented_empty_book_needs_stable_zero_filled_order(self):
        c=self.f.contract("kotak")
        no_trades=dict(stat="Not_Ok",stCode=5203)
        order=self.kotak_order()
        with patch(MOD,side_effect=[order,no_trades,order]) as transport:
            result=self.f.adapter("kotak").recover(self.f.original,c)
            self.assertEqual((result["state"],result["filled_quantity"]),("accepted",0))
            self.assertFalse(result["execution_eligible"] or result["live_orders_enabled"])
            self.assertTrue(all(x.args[1]=="GET" for x in transport.call_args_list))
        filled=self.kotak_order(fldQty="50",ordSt="complete")
        with patch(MOD,side_effect=[filled,no_trades,filled]):
            with self.assertRaisesRegex(NeoError,"native_fill_quantity_mismatch"):
                self.f.adapter("kotak").recover(self.f.original,c)
        with patch(MOD,side_effect=[order,dict(no_trades,error="other failure")]):
            with self.assertRaises(NeoError):
                self.f.adapter("kotak").recover(self.f.original,c)

    def test_future_order_timestamp_cannot_create_an_observation(self):
        order=self.kotak_order(ordDtTm="04-Dec-2026 10:31:00")
        c=self.f.contract("kotak")
        with patch(MOD,side_effect=[order,dict(stat="Ok",data=[]),order]):
            with self.assertRaisesRegex(NeoError,"native_order_from_future"):
                self.f.adapter("kotak").recover(self.f.original,c)
