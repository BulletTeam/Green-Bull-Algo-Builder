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


    def test_shared_position_accounting_buy_sell_partial_and_overexit(self):
        from decimal import Decimal
        from order_intents import apply_position_fill,position_totals
        for entry_side,exit_side,exit_price in [("buy","sell",110),("sell","buy",90)]:
            p=apply_position_fill(None,phase="entry",side=entry_side,quantity=2,notional=Decimal(198))
            p=apply_position_fill(p,phase="entry",side=entry_side,quantity=2,notional=Decimal(202))
            closed=apply_position_fill(p,phase="exit",side=exit_side,quantity=1,notional=Decimal(exit_price))
            totals=position_totals(closed)
            self.assertEqual(totals,dict(entry_quantity=4,remaining_quantity=3,closed_quantity=1,
                 average_entry_price=Decimal(100),remaining_cost=Decimal(300),realized_gross=Decimal(10)))
            self.assertEqual(p["remaining_quantity"],4)
            with self.assertRaisesRegex(ValueError,"over-exit"):
                apply_position_fill(closed,phase="exit",side=exit_side,quantity=4,notional=Decimal(400))
            with self.assertRaisesRegex(ValueError,"entry after"):
                apply_position_fill(closed,phase="entry",side=entry_side,quantity=1,notional=Decimal(100))
            flat=apply_position_fill(closed,phase="exit",side=exit_side,quantity=3,notional=Decimal(exit_price*3))
            self.assertEqual(position_totals(flat)["realized_gross"],Decimal(40))
            self.assertEqual(position_totals(flat)["remaining_quantity"],0)
        with self.assertRaisesRegex(ValueError,"exit without"):
            apply_position_fill(None,phase="exit",side="sell",quantity=1,notional=Decimal(100))


    def test_unknown_partial_cancel_reconcile_parity_and_terminal_fence(self):
        from decimal import Decimal
        from types import SimpleNamespace
        from order_intents import reduce_execution_transition,apply_order_transition
        intent=SimpleNamespace(quantity=5,side="sell",limit_price="100")
        base=dict(intent=intent,filled_quantity=0,filled_notional=Decimal(0),version=0)
        for apply,prefix in ((reduce_execution_transition,""),(apply_order_transition,"simulated_")):
            rec=dict(base,state=prefix+"accepted")
            for kind,quantity,price,state in (
                ("fill",2,"101","partially_filled"),("unknown",0,None,"unknown"),
                ("reconcile_fill",1,"102","unknown"),("confirm_cancelled",0,None,"cancelled")):
                rec=apply(rec,SimpleNamespace(kind=kind,quantity=quantity,price=price))
                self.assertEqual(rec["state"],prefix+state)
            self.assertEqual((rec["filled_quantity"],rec["filled_notional"],rec["version"]),
                             (3,Decimal("304"),4))
            for kind in ("fill","reconcile_fill","confirm_open","unknown","cancel"):
                with self.subTest(kind=kind,prefix=prefix),self.assertRaises(ValueError):
                    apply(rec,SimpleNamespace(kind=kind,quantity=1,price="102"))
            self.assertEqual(rec["filled_quantity"],3)

    def test_pending_and_wrong_side_exit_are_never_eligible(self):
        from order_intents import validate_confirmed_exit
        for side,quantity,pending in (("buy",1,False),("sell",6,False),("sell",1,True),
                                      ("sell",0,False),("sell",True,False)):
            with self.subTest(side=side,quantity=quantity,pending=pending),self.assertRaises(ValueError):
                validate_confirmed_exit("buy",5,side,quantity,pending=pending)
