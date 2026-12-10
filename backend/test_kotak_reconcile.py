import unittest
from copy import deepcopy
from kotak_reconcile import inspect
from kotak_readonly import normalize

def fixture():
    def book(data):return {"ok":True,"data":data}
    order={"order_id":"one","symbol":"TEST-EQ","segment":"nse_cm","product":"CNC","side":"B","quantity":3,"filled_quantity":3,"status":"complete"}
    fill={"order_id":"one","symbol":"TEST-EQ","segment":"nse_cm","product":"CNC","side":"B","fill_id":"fill1","quantity":0,"filled_quantity":3}
    pos={"symbol":"TEST-EQ","segment":"nse_cm","product":"CNC","quantity":10,"day_buy_quantity":3,"day_sell_quantity":0}
    return {"reports":{"holdings":book([]),"limits":book({"Net":"100"}),"orders":book([order]),"trades":book([fill]),"positions":book([pos])}}

class Tests(unittest.TestCase):
    def test_consistent_cash_never_enables_live(self):
        r=inspect(fixture())
        self.assertEqual(r["state"],"no_detected_difference")
        self.assertEqual(r["cash_positions_checked"],1)
        self.assertFalse(r["execution_eligible"])
        self.assertFalse(r["full_reconciliation"])
    def test_partial_and_non_atomic(self):
        f=fixture();f["reports"]["trades"]={"ok":False}
        r=inspect(f)
        self.assertEqual(r["state"],"incomplete")
        self.assertEqual(r["missing_reports"],["trades"])
        self.assertNotIn("order_trade_quantity_difference",r["issue_counts"])
    def test_duplicate_fill_and_open_order(self):
        f=fixture();f["reports"]["trades"]["data"]*=2
        f["reports"]["orders"]["data"][0]["status"]="open"
        r=inspect(f)
        self.assertEqual(r["issue_counts"]["duplicate_fill_identity"],1)
        self.assertEqual(r["unresolved_orders"],1)
        self.assertEqual(r["cash_positions_checked"],0)
        self.assertEqual(r["state"],"review_required")
    def test_quantity_and_identity_differences(self):
        f=fixture();t=f["reports"]["trades"]["data"][0]
        t["symbol"]="OTHER-EQ";t["filled_quantity"]=1
        r=inspect(f)
        for k in ("order_trade_identity_mismatch","order_trade_quantity_difference","cash_position_trade_difference","cash_trade_position_missing"):
            self.assertIn(k,r["issue_counts"])
        self.assertNotIn("OTHER-EQ",str(r))
    def test_unknown_and_derivatives_not_reconciled(self):
        f=fixture();del f["reports"]["orders"]["data"][0]["filled_quantity"]
        f["reports"]["positions"]["data"][0]["segment"]="nse_fo"
        r=inspect(f)
        self.assertIn("noncash_position_not_reconciled",r["issue_counts"])
        self.assertIn("order_fill_quantity_missing",r["issue_counts"])
    def test_parser_optional_metadata(self):
        r=normalize({"stat":"Ok","stCode":200,"data":[{"nOrdNo":"one","trdSym":"TEST-EQ","qty":0,"fldQty":3,"flId":"fill1","exSeg":"nse_cm","prod":"CNC","trnsTp":"B"}]},"trades")[0]
        self.assertEqual(r["fill_id"],"fill1")
        self.assertEqual(r["filled_quantity"],3)
        self.assertEqual(r["side"],"B")


    def test_partial_books_never_reconcile_as_empty(self):
        for changes in ({"complete":False},{"truncated":True},{"data":None}):
            f=fixture();f["reports"]["trades"].update(changes)
            result=inspect(f)
            self.assertEqual(result["state"],"incomplete")
            self.assertIn("trades",result["missing_reports"])
            self.assertNotIn("order_trade_quantity_difference",result["issue_counts"])

    def test_duplicate_order_and_malformed_fill_are_not_reconciled(self):
        f=fixture();f["reports"]["orders"]["data"]*=2
        f["reports"]["trades"]["data"][0]["filled_quantity"]=True
        result=inspect(f)
        self.assertEqual(result["state"],"review_required")
        self.assertEqual(result["issue_counts"]["duplicate_order_identity"],1)
        self.assertEqual(result["issue_counts"]["invalid_fill_quantity"],1)
        self.assertFalse(result["execution_eligible"])


    def test_invalid_order_identity_and_truncated_position_book(self):
        f=fixture()
        f["reports"]["orders"]["data"][0]["quantity"]=True
        f["reports"]["positions"]["truncated"]=True
        result=inspect(f)
        self.assertEqual(result["state"],"incomplete")
        self.assertEqual(result["missing_reports"],["positions"])
        self.assertEqual(result["issue_counts"]["invalid_order_identity"],1)
        self.assertEqual(result["issue_counts"]["unmatched_trade_order"],1)
        self.assertEqual(result["orders_checked"],0)
        self.assertEqual(result["cash_positions_checked"],0)
        self.assertFalse(result["full_reconciliation"])
        self.assertFalse(result["live_orders_enabled"])
        self.assertNotIn("TEST-EQ",str(result))

    def test_duplicate_order_does_not_use_arbitrary_fill_total(self):
        f=fixture()
        duplicate=deepcopy(f["reports"]["orders"]["data"][0])
        duplicate["filled_quantity"]=1
        f["reports"]["orders"]["data"].append(duplicate)
        result=inspect(f)
        self.assertEqual(result["state"],"review_required")
        self.assertEqual(result["issue_counts"]["duplicate_order_identity"],1)
        self.assertNotIn("order_trade_quantity_difference",result["issue_counts"])
        self.assertIn("local_order_ledger_not_reconciled",result["blockers"])
        self.assertFalse(result["execution_eligible"])
