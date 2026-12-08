import unittest
from decimal import Decimal
from execution_safety import assess,describe,policy_blockers,valid_contract_size,valid_contract_price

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


class ContractGridTests(unittest.TestCase):
    def test_size_is_an_exact_lot_multiple_below_independent_freeze(self):
        for quantity,lot,freeze,expected in (
            (75,25,None,True),(75,25,75,True),(76,25,100,False),
            (100,50,75,False),(0,25,100,False),(25,25,True,False),
            (True,1,None,False),(25,True,None,False),(25,25,"25",False),
        ):
            with self.subTest(quantity=quantity,lot=lot,freeze=freeze):
                self.assertIs(valid_contract_size(quantity,lot,freeze_quantity=freeze),expected)

    def test_limit_price_must_be_on_exact_grid_without_rounding(self):
        for price,tick,expected in (
            ("100.050000",".05",True),("100.04",".05",False),
            ("0",".05",False),("NaN",".05",False),("100","sNaN",False),("100","0",False),
            ("100",".03",False),("0.000000000001","0.000000000001",True),
            ("1e99999",".05",False),
        ):
            with self.subTest(price=price,tick=tick):
                self.assertIs(valid_contract_price(Decimal(price),Decimal(tick)),expected)
        self.assertFalse(valid_contract_price(0.05,Decimal(".05")))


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

    def test_invalid_policy_and_order_inputs_fail_closed(self):
        from execution_safety import policy_blockers
        p={"max_quantity":50,"max_gross":"10000","emergency_latched":False}
        for q,g in ((True,1),(0,1),(-1,1),(1.5,1),(1,"NaN"),(1,-1),(1,"Infinity")):
            with self.subTest(q=q,g=g):
                self.assertIn("invalid_order_risk_input",policy_blockers(p,q,g))
        for bad in (dict(p,max_quantity=-1),dict(p,max_gross="NaN"),
                    dict(p,max_quantity=True),dict(p,emergency_latched="false")):
            self.assertIn("risk_policy_invalid",policy_blockers(bad,1,1))
        self.assertEqual(policy_blockers(p,1,Decimal("0")),[])

    def test_reduce_reverse_and_new_short_liquidation_projection(self):
        from execution_safety import evaluate_account_risk
        policy=dict(max_account_gross="100000",max_daily_loss="10000",
                    daily_cost_reserve="100",max_spread_bps="1000")
        key=("NSE","TESTCE")
        quote=dict(bid="90",ask="92",limit_price="90")
        order=dict(contract=dict(exchange="NSE",trading_symbol="TESTCE"),side="sell",quantity=20)
        basis=({key:50},Decimal("-5000"))
        marks={key:dict(bid="90",ask="92")}
        partial=evaluate_account_risk(policy,basis,marks,order,quote)
        self.assertTrue(partial["risk_reducing"])
        self.assertEqual(partial["new_exposure_quantity"],0)
        self.assertEqual(partial["projected_gross_pnl"],"-500")
        self.assertEqual(partial["projected_gross"],"2760")
        reverse=evaluate_account_risk(policy,basis,marks,dict(order,quantity=70),quote)
        self.assertFalse(reverse["risk_reducing"])
        self.assertEqual(reverse["new_exposure_quantity"],20)
        self.assertEqual(reverse["projected_gross_pnl"],"-540")
        fresh=evaluate_account_risk(policy,({},Decimal("0")),{},order,quote)
        self.assertEqual(fresh["new_exposure_quantity"],20)
        self.assertEqual(fresh["projected_gross_pnl"],"-40")
        for n in (0,1.5,True):
            with self.assertRaises(ValueError):
                evaluate_account_risk(policy,({key:n},Decimal("0")),marks,order,quote)

    def test_terminal_state_and_fill_identity_are_consistent(self):
        from execution_safety import account_risk_basis
        t=dict(order_id="O1",symbol="TESTCE",product="MIS",segment="FNO",exchange="NSE",
               side="buy",quantity=50)
        o=dict(order_binding=t,state="filled",filled_quantity=50,filled_notional="5000",
               broker_status="EXECUTED",fills=[dict(exchange_trade_id="T1",quantity=50,price="100")])
        orders=[dict(order_id="O1",symbol="TESTCE",segment="FNO",status="EXECUTED",quantity=50,filled_quantity=50)]
        pos=[dict(exchange="NSE",trading_symbol="TESTCE",product="MIS",quantity=50,
            net_carry_forward_quantity=0,carry_forward_credit_quantity=0,carry_forward_debit_quantity=0)]
        for bad in (dict(o,state="rejected"),dict(o,filled_quantity=49),
                    dict(o,fills=[dict(o["fills"][0],exchange_trade_id="")]),
                    dict(o,fills=[dict(o["fills"][0],exchange_trade_id=None)])):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                account_risk_basis([dict(terms=t,observation=bad)],orders,pos)

    def test_existing_conservative_loss_gate_preserved_on_reversal(self):
        from execution_safety import evaluate_account_risk
        key=("NSE","TESTCE")
        policy=dict(max_account_gross="100000",max_daily_loss="650",daily_cost_reserve="100",max_spread_bps="1000")
        result=evaluate_account_risk(policy,({key:50},Decimal("-5000")),{key:dict(bid="90",ask="92")},
            dict(contract=dict(exchange="NSE",trading_symbol="TESTCE"),side="sell",quantity=70),
            dict(bid="90",ask="92",limit_price="90"))
        self.assertIn("daily_loss_limit_reached",result["blockers"])
