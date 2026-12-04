import unittest
from decimal import Decimal
from execution_safety import assess,describe,policy_blockers

class Tests(unittest.TestCase):
    def test_default_fails_closed(self):
        r=assess(describe(None),1,Decimal("1"))
        self.assertEqual(r["policy_blockers"],["risk_limits_unconfigured"])
        self.assertFalse(r["execution_eligible"])
    def test_exact_boundary(self):
        p={"max_quantity":2,"max_gross":"10.125","emergency_latched":False}
        self.assertTrue(assess(p,2,Decimal("10.125"))["configured_limits_pass"])
        self.assertFalse(assess(p,2,Decimal("10.125"))["execution_eligible"])
        self.assertEqual(assess(p,3,Decimal("10.126"))["policy_blockers"],
                         ["quantity_limit_exceeded","gross_limit_exceeded"])
    def test_latch_overrides_limits(self):
        p={"max_quantity":2,"max_gross":"10","emergency_latched":True}
        self.assertEqual(assess(p,1,Decimal("1"))["policy_blockers"],["emergency_latched"])

    def test_common_policy_accepts_decimal_worker_limit(self):
        p={"max_quantity":2,"max_gross":Decimal("10.125"),"emergency_latched":False}
        self.assertEqual(policy_blockers(p,2,Decimal("10.125")),[])
        self.assertEqual(policy_blockers(p,3,Decimal("10.126")),
                         ["quantity_limit_exceeded","gross_limit_exceeded"])


class AccountRiskTests(unittest.TestCase):
    def test_exact_account_reconciliation_and_projected_limits(self):
        from execution_safety import account_risk_basis,evaluate_account_risk
        t=dict(order_id="O1",symbol="TESTCE",product="MIS",segment="FNO",exchange="NSE",
            side="buy",quantity=50)
        o=dict(order_binding=t,state="filled",filled_quantity=50,filled_notional="5000",
            broker_status="EXECUTED",fills=[dict(exchange_trade_id="T1",quantity=50,price="100")])
        orders=[dict(order_id="O1",symbol="TESTCE",segment="FNO",status="EXECUTED",quantity="50",filled_quantity="50")]
        positions=[dict(exchange="NSE",trading_symbol="TESTCE",product="MIS",quantity=50,
            net_carry_forward_quantity=0,carry_forward_credit_quantity=0,carry_forward_debit_quantity=0)]
        basis=account_risk_basis([dict(terms=t,observation=o)],orders,positions)
        marks={("NSE","TESTCE"):dict(bid="90",ask="91")}
        policy=dict(max_account_gross="6000",max_daily_loss="1000",daily_cost_reserve="100",max_spread_bps="200")
        candidate=dict(contract=dict(exchange="NSE",trading_symbol="TESTCE"),side="buy",quantity=50)
        result=evaluate_account_risk(policy,basis,marks,candidate,dict(bid="90",ask="91",limit_price="91"))
        self.assertEqual(result["blockers"],["account_gross_limit_exceeded"])
        self.assertEqual(result["daily_gross_pnl"],"-500")
        self.assertEqual(result["projected_gross"],"9100")
        close=evaluate_account_risk(dict(policy,max_daily_loss="200"),basis,marks,dict(candidate,side="sell"),
            dict(bid="90",ask="91",limit_price="90"))
        self.assertTrue(close["risk_reducing"])
        self.assertEqual(close["blockers"],[])
        loss=evaluate_account_risk(dict(policy,max_account_gross="20000",max_daily_loss="200"),basis,marks,candidate,
            dict(bid="90",ask="91",limit_price="91"))
        self.assertEqual(loss["blockers"],["daily_loss_limit_reached"])
        for book,pos in (([],positions),(orders,[dict(positions[0],quantity=51)]),
                         (orders,[dict(positions[0],net_carry_forward_quantity=1)])):
            with self.assertRaises(ValueError):account_risk_basis([dict(terms=t,observation=o)],book,pos)
        with self.assertRaises(ValueError):evaluate_account_risk(policy,basis,{},candidate,dict(bid="90",ask="91",limit_price="91"))
