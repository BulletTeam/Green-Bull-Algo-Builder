"""Paper alert literal evidence and strict scope shape (no transport)."""
import unittest
from copy import deepcopy
from uuid import UUID
from gb_backend.database.paper_alert_evidence import eligible,evaluate_evidence,unavailable
from gb_backend.database.saved_scan_alerts import eligible as saved_eligible

def fixture():
    pins=dict(run_id=str(UUID(int=1)),strategy_id=str(UUID(int=2)),saved_strategy_revision="a"*64,
              engine_settings_sha256="b"*64,dataset_sha256="c"*64)
    criteria=dict(pins,timeframe="paper_run",operator="gte",threshold="20.00")
    ev=dict(pins=pins,version=3,model_day="2024-02-01",observed_minute="2024-02-01T09:30:00+05:30",
            model_minute=28445250,checkpoint_status="done",updated_at="2024-02-01T04:01:00+00:00",
            checkpoint_receipt_sha256="d"*64,ledger_sha256="e"*64,committed_orders=2,total_pnl="20.00",
            closed_trade_pnl="-40.00",open_trade_mtm="60.00")
    return criteria,ev

class PaperAlertEvidenceTests(unittest.TestCase):
    def test_exact_threshold_and_scope(self):
        criteria,ev=fixture()
        self.assertTrue(eligible(criteria));self.assertTrue(saved_eligible(criteria))
        result=evaluate_evidence(criteria,ev)
        self.assertEqual((result["state"],result["version"],result["model_day"]),("match",3,"2024-02-01"))
        self.assertEqual(result["items"][0]["model_total_pnl"],"20.00")
        self.assertTrue(result["synthetic_only"]);self.assertFalse(result["execution_eligible"])
        self.assertEqual(evaluate_evidence(dict(criteria,threshold="20.01"),ev)["state"],"no_match")
        self.assertEqual(evaluate_evidence(dict(criteria,operator="lte",threshold="20.00"),ev)["state"],"match")
        self.assertEqual(evaluate_evidence(dict(criteria,operator="lte",threshold="19.99"),ev)["state"],"no_match")
        for key in ev["pins"]:
            changed=deepcopy(ev);changed["pins"][key]="foreign"
            self.assertEqual(evaluate_evidence(criteria,changed)["state"],"unavailable")
        for key,value in (("operator","cross_above"),("threshold","NaN"),("threshold","1.001"),("threshold",True),
                          ("run_id","bad"),("dataset_sha256","bad")):
            self.assertFalse(eligible(dict(criteria,**{key:value})))
        self.assertIsNone(unavailable(criteria)["model_day"])
