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
        self.assertEqual(r["order_total_comparisons"],1)
        self.assertEqual(r["order_total_comparisons_abstained"],0)
        self.assertEqual(r["cash_comparison_scope"],"qualified_cash_day_positions_only")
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
        self.assertEqual(r["issue_counts"]["order_trade_identity_mismatch"],1)
        for k in ("order_trade_quantity_difference","cash_position_trade_difference","cash_trade_position_missing"):
            self.assertNotIn(k,r["issue_counts"])
        self.assertEqual(r["cash_comparison_scope"],"unavailable_disputed_lineage")
        self.assertEqual(r["cash_positions_checked"],0)
        self.assertEqual(r["order_total_comparisons"],0)
        self.assertEqual(r["order_total_comparisons_abstained"],1)
        self.assertNotIn("OTHER-EQ",str(r))
        # Do still compare exact same-scope order/fill quantities.
        f=fixture();f["reports"]["trades"]["data"][0]["filled_quantity"]=1
        same=inspect(f)
        self.assertEqual(same["issue_counts"]["order_trade_quantity_difference"],1)
        self.assertEqual(same["issue_counts"]["cash_position_trade_difference"],1)
        self.assertEqual(same["order_total_comparisons"],1)
        self.assertEqual(same["cash_positions_checked"],1)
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

    def test_missing_order_scope_never_combines_unverified_fill_identity(self):
        for field in ("segment","product","side"):
            f=fixture();del f["reports"]["orders"]["data"][0][field]
            result=inspect(f)
            self.assertEqual(result["state"],"review_required")
            self.assertEqual(result["issue_counts"]["order_scope_missing"],1)
            self.assertNotIn("order_trade_quantity_difference",result["issue_counts"])
            self.assertFalse(result["execution_eligible"] or result["full_reconciliation"])

    def test_non_cash_scope_never_claims_no_detected_difference_for_matched_books(self):
        f=fixture()
        for name in ("orders","trades"):
            f["reports"][name]["data"][0].update(segment="nse_fo",product="NRML")
        f["reports"]["positions"]["data"]=[]
        result=inspect(f)
        self.assertEqual(result["state"],"review_required")
        self.assertEqual(result["issue_counts"]["noncash_order_not_reconciled"],1)
        self.assertEqual(result["issue_counts"]["noncash_fill_not_reconciled"],1)
        self.assertEqual(result["cash_positions_checked"],0)
        self.assertFalse(result["execution_eligible"] or result["live_orders_enabled"] or result["full_reconciliation"])

    def test_invalid_scope_and_position_duplicates_do_not_yield_arbitrary_comparison(self):
        for field,value in (("segment",["nse_cm"]),("fill_id",["fill1"]),("product","  "),("side","X")):
            f=fixture();f["reports"]["trades"]["data"][0][field]=value
            result=inspect(f)
            self.assertEqual(result["state"],"review_required")
            self.assertEqual(result["cash_positions_checked"],0)
            self.assertNotIn("order_trade_quantity_difference",result["issue_counts"])
        f=fixture();f["reports"]["positions"]["data"]*=2
        result=inspect(f)
        self.assertEqual(result["state"],"review_required")
        self.assertEqual(result["cash_positions_checked"],0)
        self.assertEqual(result["issue_counts"]["duplicate_position_scope"],1)
        for field,value in (("complete",None),("complete",0),("truncated","false")):
            f=fixture();f["reports"]["trades"][field]=value
            self.assertEqual(inspect(f)["state"],"incomplete")

    def test_malformed_trade_identity_fences_only_attributable_orders_or_all(self):
        for damaged in ("symbol","order_id"):
            f=fixture()
            order=deepcopy(f["reports"]["orders"]["data"][0])
            order.update(order_id="two",symbol="OTHER-EQ",quantity=4,filled_quantity=4)
            f["reports"]["orders"]["data"].append(order)
            # No fill for two; valid comparison should flag it unless the
            # malformed fill cannot be attributed to a specific order.
            f["reports"]["trades"]["data"][0][damaged]=None
            result=inspect(f)
            self.assertEqual(result["issue_counts"]["invalid_trade_identity"],1)
            self.assertEqual(result["order_total_comparisons"],1 if damaged=="symbol" else 0)
            self.assertEqual(result["order_total_comparisons_abstained"],1 if damaged=="symbol" else 2)
            self.assertEqual(result["issue_counts"].get("order_trade_quantity_difference",0),1 if damaged=="symbol" else 0)
            self.assertEqual(result["cash_comparison_scope"],"unavailable_disputed_lineage")
            self.assertEqual(result["cash_positions_checked"],0)
            self.assertFalse(result["execution_eligible"] or result["full_reconciliation"])
            self.assertNotIn("OTHER-EQ",str(result))

    def test_malformed_duplicate_order_does_not_qualify_otherwise_valid_identity(self):
        f=fixture()
        duplicate=deepcopy(f["reports"]["orders"]["data"][0])
        duplicate["status"]=None
        f["reports"]["orders"]["data"].append(duplicate)
        result=inspect(f)
        self.assertEqual(result["issue_counts"]["invalid_order_identity"],1)
        self.assertEqual(result["order_total_comparisons"],0)
        self.assertEqual(result["order_total_comparisons_abstained"],1)
        self.assertEqual(result["cash_comparison_scope"],"unavailable_disputed_lineage")

    def test_cash_order_linked_to_derivative_fill_never_compares_cash_scope(self):
        f=fixture()
        f["reports"]["trades"]["data"][0].update(segment="nse_fo",product="NRML")
        result=inspect(f)
        self.assertEqual(result["issue_counts"]["order_trade_identity_mismatch"],1)
        self.assertEqual(result["cash_comparison_scope"],"unavailable_disputed_lineage")
        self.assertNotIn("cash_position_trade_difference",result["issue_counts"])
        self.assertEqual(result["cash_positions_checked"],0)
