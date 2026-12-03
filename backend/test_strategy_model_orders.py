"""Model normalization: stable event IDs, exact contract, no MTM-as-fill."""
from datetime import date
from uuid import uuid4
import unittest
from gb_backend.execution.strategy_model_orders import model_orders

class ModelOrders(unittest.TestCase):
    def setUp(self):
        self.start=(date(2026,12,3)-date(1970,1,1)).days*1440+556
        self.run=uuid4()
        self.contracts=[dict(expiry="2026-12-10",option_type="CE",strike="24000",
                             lot_size=65,tick_size="0.05",groww_symbol="NSE-FIXTURE-CE",exchange_token="100")]
        self.t={"date":"2026-12-03","case_index":0,"side":"BUY CE 24000","expiry":"2026-12-10",
                "option_type":"CE","option_strike":24000,"entry_minute":self.start,"in":"09:16",
                "qty":130,"lot_size":65,"entry":100.5,"open":True,"rem":1,
                "exit_details":[dict(kind="exit",minute=self.start+1,quantity=65,price=104.5),
                                dict(kind="mark",minute=self.start+1,quantity=65,price=103)]}
        self.s=dict(now=self.start+2,execution_started_minute=self.start,closed=[],today=[self.t])

    def plan(self):return model_orders(self.run,self.s,self.contracts,"NSE")

    def test_entry_partial_and_mark(self):
        first=self.plan()
        self.assertEqual([r["event"]["phase"] for r in first.values()],["entry","partial"])
        self.assertEqual([r["side"] for r in first.values()],["buy","sell"])
        self.t["exit_details"][-1]["price"]=108
        self.assertEqual(first,self.plan())
        self.t["exit_details"][-1].update(kind="exit",price=108)
        self.t["open"]=False
        final=self.plan()
        self.assertEqual(len(final),3)
        self.assertTrue(first.keys()<=final.keys())

    def test_reject_retroactive_or_wrong_contract(self):
        self.s["execution_started_minute"]+=1
        with self.assertRaises(ValueError):self.plan()
        self.s["execution_started_minute"]-=1
        self.contracts[0]["option_type"]="PE"
        with self.assertRaises(ValueError):self.plan()

    def test_mark_quantity_and_current_minute_rejected(self):
        self.t["exit_details"][-1]["quantity"]=130
        with self.assertRaises(ValueError):self.plan()
        self.t["exit_details"][-1]["quantity"]=65
        self.t["exit_details"][0]["minute"]=self.s["now"]
        with self.assertRaises(ValueError):self.plan()
