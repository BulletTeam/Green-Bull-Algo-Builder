import unittest
from datetime import datetime,timezone
from order_intents import same_intent,public_intent

class Tests(unittest.TestCase):
    def test_canonical_retry_and_changed_payload(self):
        row=dict(account_id="a",symbol="TEST",exchange="NSE",side="buy",quantity=2,limit_price="1.250000")
        self.assertTrue(same_intent(row,{**row,"limit_price":"1.25"}))
        self.assertFalse(same_intent(row,{**row,"quantity":3}))
        self.assertFalse(same_intent(row,{**row,"account_id":"b"}))
    def test_record_is_not_executable(self):
        row=dict(request_id="r",account_id="a",symbol="TEST",exchange="NSE",side="buy",quantity=2,
                 limit_price="1.25",safety_at_record={"execution_eligible":False},created_at=datetime.now(timezone.utc))
        result=public_intent(row)
        self.assertEqual(result["gross_value"],"2.50")
        self.assertEqual(result["state"],"recorded_not_sent")
        self.assertFalse(result["execution_eligible"])
