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

    def test_mode_neutral_execution_reducer_matches_paper(self):
        from types import SimpleNamespace
        from decimal import Decimal
        from order_intents import reduce_execution_transition,apply_order_transition
        intent=SimpleNamespace(quantity=3,side="buy",limit_price="100")
        common=dict(intent=intent,filled_quantity=0,filled_notional=Decimal(0),version=0)
        paper=dict(common,state="simulated_accepted",execution_mode="paper")
        neutral=dict(common,state="accepted")
        for kind,qty,price in [("fill",1,"99"),("unknown",0,None),
                               ("reconcile_fill",1,"100"),("confirm_open",0,None),
                               ("fill",1,"98")]:
            event=SimpleNamespace(kind=kind,quantity=qty,price=price)
            paper=apply_order_transition(paper,event)
            neutral=reduce_execution_transition(neutral,event)
            self.assertEqual(paper["state"],"simulated_"+neutral["state"])
            for k in ("version","filled_quantity","filled_notional"):
                self.assertEqual(paper[k],neutral[k])
        self.assertEqual(neutral["filled_notional"],Decimal("297"))
        self.assertEqual(neutral["state"],"filled")
        with self.assertRaisesRegex(ValueError,"paper execution mode"):
            apply_order_transition(dict(common,state="simulated_accepted",execution_mode="live"),
                                   SimpleNamespace(kind="fill",quantity=1,price="100"))
        self.assertNotIn("execution_eligible",neutral)

    def test_neutral_reducer_rejects_bad_fill(self):
        from types import SimpleNamespace
        from decimal import Decimal
        from order_intents import reduce_execution_transition
        r=dict(intent=SimpleNamespace(quantity=2,side="sell",limit_price="100"),
               state="accepted",filled_quantity=0,filled_notional=Decimal(0),version=0)
        for n,p in [(0,"100"),(3,"100"),(1,"99"),(1,"NaN")]:
            with self.assertRaises(ValueError):
                reduce_execution_transition(r,SimpleNamespace(kind="fill",quantity=n,price=p))
        self.assertEqual(r["filled_quantity"],0)
