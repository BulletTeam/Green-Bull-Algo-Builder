"""Model normalization: stable event IDs, exact contract, no MTM-as-fill."""
from datetime import date
from uuid import uuid4
import unittest
from unittest.mock import MagicMock, patch
from decimal import Decimal
from gb_backend.execution.strategy_model_orders import model_orders, commit_model_orders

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

    def test_remaining_position_uses_reconciled_fill_not_mark(self):
        c=MagicMock()
        c.execute.return_value.mappings.return_value.all.return_value=[]
        def filled(_c,_owner,event):
            return {"state":"simulated_filled","filled_quantity":event.quantity,
                    "filled_notional":str(Decimal(event.price)*event.quantity)}
        module="gb_backend.execution.strategy_model_orders"
        with patch(module+".begin_paper_intent",return_value={"state":"simulated_accepted"}), \
             patch(module+".record_paper_event",side_effect=filled):
            summary=commit_model_orders(c,uuid4(),self.run,uuid4(),
                {"execution_started_minute":self.start},self.s,self.contracts,"NSE")
        self.assertEqual(summary["open_legs"],[dict(act="BUY",opt="CE",strike=24000.,
            expiry="2026-12-10",qty=65,lot_size=65,premium=100.5)])

        markers=summary["committed_markers"]
        self.assertEqual([m["kind"] for m in markers],["entry","partial"])
        self.assertEqual([m["quantity"] for m in markers],[130,65])
        self.assertEqual([m["premium"] for m in markers],[100.5,104.5])
        self.assertEqual({m["id"] for m in markers},{str(k) for k in self.plan()})
        # The owner-scoped chart consumes committed evidence, not the mutable
        # model trade list. Invalid evidence must not fall back to model markers.
        from gb_backend.strategy.pg_paper_checkpoints import checkpoint_chart
        snapshot=dict(self.s,id=str(self.run),execution_mode="paper",execution_evidence=summary)
        row=dict(snapshot=snapshot,execution_mode="paper",instrument="N50",
                 route_binding={},status="running",version=1)
        snapshot["today"]=[]
        chart=checkpoint_chart(row,self.run)
        self.assertEqual(chart["marker_source"],"paper_model_ledger")
        self.assertEqual([m["quantity"] for m in chart["markers"]],[130,65])
        snapshot["today"]=[self.t]
        markers[1]["id"]=markers[0]["id"]
        chart=checkpoint_chart(row,self.run)
        self.assertEqual(chart["marker_source"],"unavailable")
        self.assertEqual(chart["markers"],[])
        del summary["committed_markers"]
        chart=checkpoint_chart(row,self.run)
        self.assertEqual(chart["marker_source"],"legacy_model_snapshot")
        self.assertEqual(len(chart["markers"]),2)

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


    def test_basket_two_sides_and_independent_exits(self):
        self.contracts.append(dict(self.contracts[0],option_type="PE",groww_symbol="NSE-FIXTURE-PE",exchange_token="101"))
        legs=[dict(act="SELL",opt=typ,strike=24000,expiry="2026-12-10",qty=65,lots=1,lot_size=65,
                   in_="09:16",entry_minute=self.start,exit_minute=self.start+1,entry=100,
                   exit=90,exit_is_mark=(typ=="PE"),why="Square-off" if typ=="PE" else "Leg TP")
              for typ in ("CE","PE")]
        for lg in legs:lg["in"]=lg.pop("in_")
        basket=dict(basket=True,date="2026-12-03",case_index=0,entry_minute=self.start,
                    open=True,legs=legs)
        self.s["today"]=[basket]
        first=self.plan()
        self.assertEqual(len(first),3)
        self.assertEqual({r["contract"]["option_type"] for r in first.values()},{"CE","PE"})
        self.assertEqual(sum(r["side"]=="sell" for r in first.values()),2)
        legs[1].update(exit_is_mark=False,exit=85)
        basket["open"]=False
        final=self.plan()
        self.assertEqual(len(final),4)
        self.assertTrue(first.keys()<=final.keys())
        self.assertEqual({r["event"]["basket_leg_index"] for r in final.values()},{0,1})
        self.assertEqual(sum(r["side"]=="buy" for r in final.values()),2)

    def test_basket_partial_exit_uses_same_order_evidence(self):
        self.contracts.append(dict(self.contracts[0],option_type="PE",groww_symbol="NSE-FIXTURE-PE",exchange_token="101"))
        legs=[]
        for typ in ("CE","PE"):
            legs.append(dict(act="BUY",opt=typ,strike=24000,expiry="2026-12-10",
                qty=130,lots=2,lot_size=65,entry_minute=self.start,entry=100,
                exit_minute=self.start+1,exit=105,exit_is_mark=True,why="OPEN",
                rem=1 if typ=="CE" else 2,
                exit_details=([dict(kind="exit",minute=self.start+1,quantity=65,price=104)]
                              if typ=="CE" else [])+
                             [dict(kind="mark",minute=self.start+1,quantity=65 if typ=="CE" else 130,price=105)],
                **{"in":"09:16"}))
        self.s["today"]=[dict(basket=True,date="2026-12-03",case_index=0,
                             entry_minute=self.start,open=True,legs=legs)]
        first=self.plan()
        self.assertEqual([d["event"]["phase"] for d in first.values()],["entry","partial","entry"])
        legs[0]["exit_details"][-1]["price"]=110
        self.assertEqual(first,self.plan())
        legs[0]["rem"]=2
        with self.assertRaisesRegex(ValueError,"remaining quantity mismatch"):self.plan()
        legs[0]["rem"]=1
        legs[0]["exit_details"][-1].update(kind="exit",price=110)
        legs[0].update(rem=0,exit_is_mark=False)
        final=self.plan()
        self.assertTrue(first.keys()<=final.keys())
        self.assertEqual(len(final),4)
