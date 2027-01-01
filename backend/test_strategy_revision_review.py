"""Owner-scoped immutable revision inspection through the canonical engine."""
import unittest
from unittest.mock import patch
from uuid import uuid4
from desk_auth import Denied
from gb_backend.strategy import revision_review as review
from gb_backend.strategy.setup_scan import case_metadata, engine_module, normalized


class RevisionReviewTests(unittest.TestCase):
    def setUp(self):
        self.owner=uuid4()
        self.sid=str(uuid4())
        self.digest="a"*64
        self.saved=dict(strategy_id=self.sid,snapshot_hash=self.digest,instrument="N50",
                        settings={"general":{"tf":1,"lots":3,"capital":50000},"ind":{},
                        "cases":[{"entry":[{"l":"close","r":"number","num":100,"group_open":1},
                                            {"l":"open","r":"number","num":100,"join":"OR","group_close":1}],
                                  "exit":[],"entry_start":"09:30","entry_end":"10:00",
                                  "time_stop":20,"basket":{"mtm_sl":500,"reentry":1}}]})
        self.conn=object()

    def test_normalized_configuration_is_read_only_and_exact(self):
        with patch.object(review,"export_owned",return_value=self.saved) as exported:
            result=review.review(self.conn,self.owner,self.sid,self.digest)
        exported.assert_called_once_with(self.conn,self.owner,self.sid)
        self.assertEqual(result["snapshot_hash"],self.digest)
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["backtest_performed"])
        self.assertEqual(result["sizing"]["lots"],3)
        self.assertEqual(result["sizing"]["capital"],50000)
        self.assertIn("brokerage",result["modeled_cost_inputs"])
        case=result["cases"][0]
        self.assertEqual((case["entry_start"],case["entry_end"],case["time_stop"]),("09:30","10:00",20))
        self.assertEqual(case["entry_conditions"],2)
        self.assertEqual(case["entry_rule_review"]["max_group_depth"],1)
        self.assertEqual(case["entry_rule_review"]["rows"][1]["group_close"],1)
        # The independent review carries the exact public scan rule projection,
        # not just the count or binary floating-point display rows.
        _,definitions=case_metadata(normalized(engine_module(),self.saved["settings"]),{"close","open"})
        self.assertEqual(case["entry_research_conditions"],definitions[0]["entry_conditions"])
        self.assertEqual(case["entry_research_conditions"][0]["group_open"],1)
        self.assertIsInstance(case["entry_research_conditions"][0]["num"],str)
        self.assertEqual(case["exit_rule_review"]["enabled"],0)
        self.assertEqual(case["basket_risk"]["mtm_sl"],500)
        self.assertEqual(case["reentry"],1)
        self.assertIn("strike",case["legs"][0])
        self.assertIn("partial_target_rules",case["legs"][0])
        self.assertEqual(self.saved["settings"]["cases"][0]["entry"][0]["num"],100)
        self.assertNotIn("op",self.saved["settings"]["cases"][0]["entry"][0])

    def test_wrong_revision_does_not_normalize(self):
        with patch.object(review,"export_owned",return_value=self.saved):
            with self.assertRaises(Denied):
                review.review(self.conn,self.owner,self.sid,"b"*64)
        with patch.object(review,"export_owned") as exported:
            with self.assertRaises(Denied):
                review.review(self.conn,self.owner,self.sid,"invalid")
            exported.assert_not_called()

    def test_invalid_group_and_nonfinite_input_fail_closed(self):
        self.saved["settings"]["cases"][0]["entry"][1]["group_close"]=0
        with patch.object(review,"export_owned",return_value=self.saved):
            with self.assertRaises(Denied):
                review.review(self.conn,self.owner,self.sid,self.digest)
        self.saved["settings"]["cases"][0]["entry"][1]["group_close"]=1
        self.saved["settings"]["general"]["capital"]=float("inf")
        with patch.object(review,"export_owned",return_value=self.saved):
            with self.assertRaises(Denied):
                review.review(self.conn,self.owner,self.sid,self.digest)

if __name__=="__main__":
    unittest.main()
