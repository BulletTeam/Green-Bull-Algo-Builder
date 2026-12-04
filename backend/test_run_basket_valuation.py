import unittest
from datetime import datetime, timezone
from gb_backend.execution.pg_order_lifecycle import marked_basket_result


class BasketValuationTests(unittest.TestCase):
    def setUp(self):
        stamp=datetime(2026,12,3,4,30,tzinfo=timezone.utc)
        self.bars=[dict(start_ms=int(stamp.timestamp()*1000),close=24000)]
        def leg(key,side,qty,price):
            return dict(leg_id=key,entry_side=side,remaining_quantity=qty,
                        average_entry_price=str(price),remaining_cost=str(qty*price),
                        contract_identity=dict(exchange="NSE",groww_symbol="NSE-"+key,trading_symbol=key,
                        expiry="2026-12-10",lot_size=10,strike="24000",option_type=key))
        self.state=dict(source="live_run_broker_evidence",execution_mode="live",run_id="run",account_id="acct",
                        session_day="2026-12-03",realized_gross="12.5",pending_bindings=[],
                        markers=[dict(timestamp=stamp.isoformat())],
                        legs=[leg("CE","buy",2,99),leg("PE","sell",3,60)])
        self.marks={("NSE","NSE-CE"):105,("NSE","NSE-PE"):58}

    def test_basket_includes_realized_and_signed_residual_quantities(self):
        v=marked_basket_result(self.state,self.bars,self.marks)
        self.assertEqual((v["gross"],v["unrealized"],v["realized"]),("30.5","18","12.5"))
        self.assertEqual([(x["quantity"],x["unrealized"]) for x in v["legs"]],[(2,"12"),(3,"6")])

    def test_missing_leg_or_pending_binding_suppresses_aggregate(self):
        self.marks.pop(("NSE","NSE-PE"))
        self.assertEqual(marked_basket_result(self.state,self.bars,self.marks)["state"],"missing_contract_close")
        self.state["pending_bindings"]=["pending"]
        self.assertEqual(marked_basket_result(self.state,self.bars,self.marks)["state"],"pending_reconciliation")

    def test_spot_before_fill_and_flat_position(self):
        self.bars[0]["start_ms"]-=60000
        self.assertEqual(marked_basket_result(self.state,self.bars,self.marks)["state"],"spot_precedes_fill")
        for leg in self.state["legs"]:
            leg["remaining_quantity"]=0
        self.assertEqual(marked_basket_result(self.state,[],{})["gross"],"12.5")
