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


class StressExecutionSafetyTests(unittest.TestCase):
    def test_observer_diagnostic_alerts_never_masquerade_as_gate_evidence(self):
        from collections import namedtuple
        from contextlib import nullcontext
        from datetime import datetime
        from threading import Lock
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from uuid import uuid4
        from zoneinfo import ZoneInfo
        from gb_backend.reliability.stress import StressObserver
        owner,account=uuid4(),uuid4()
        key=namedtuple("Key","owner account provider")(owner,account,"groww")
        instrument=("NSE","CASH","1")
        revision="fixture-revision"
        lease=(revision,instrument,60,"bounded_diagnostic")
        stamp=int(datetime(2026,12,4,9,16,tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()*1000)
        def bar(t,opening,high,low,close):
            return dict(start_ms=t,source="groww_sdk_snapshot",segment="nse_cm",token="1",
                        open=str(opening),high=str(high),low=str(low),close=str(close))
        chart=dict(state="receiving",interval_seconds=60,mode="bounded_diagnostic",instrument=list(instrument),
                   chart=dict(current=bar(stamp,100,104,97,100),closed=[],
                              execution_eligible=False,generation=1))
        connection=Mock()
        sessions=SimpleNamespace(lock=Lock(),sessions={key:lease},revoked=set(),closed=False,snapshot=Mock(return_value=chart))
        auth=SimpleNamespace(chart_sessions=sessions,
            paper_worker_workspace=Mock(return_value=nullcontext(connection)),
            _chart_account=Mock(return_value={"groww_session":b"fixture","envelope":b"fixture"}),
            groww_sessions=SimpleNamespace(revision=Mock(return_value=revision)))
        observer=StressObserver(auth)
        with patch("gb_backend.reliability.stress.time_ns",return_value=(stamp+1000)*1000000):
            observer.cycle()
            first=[call.args[1] for call in connection.execute.call_args_list]
            self.assertEqual(len(first),2)
            self.assertTrue(first[0]["e"].startswith("stress_diagnostic:primary:"))
            self.assertTrue(first[1]["e"].startswith("stress_diagnostic:observed_excursion:"))
            self.assertFalse(any(row["e"].startswith("stress:") for row in first))
            self.assertEqual([x["u"] for x in first],[owner,owner])
            self.assertEqual([x["s"] for x in first],["critical","critical"])
            self.assertTrue(all("alert only" in x["m"] for x in first))
            self.assertTrue(all("ON CONFLICT DO NOTHING" in str(call.args[0])
                                for call in connection.execute.call_args_list))
            connection.reset_mock()
            observer.cycle()
            self.assertEqual([call.args[1]["e"] for call in connection.execute.call_args_list],
                             [item["e"] for item in first])
            sessions.snapshot.assert_called_with(key,revision,expected=lease)
            connection.reset_mock()
            chart["chart"]["closed"]=[bar(stamp-60000,100,100,100,100)]
            chart["chart"]["current"]=bar(stamp,97,97,97,97)
            observer.cycle()
            self.assertEqual(connection.execute.call_count,1)
            gap=connection.execute.call_args.args[1]
            self.assertTrue(gap["e"].startswith("stress_diagnostic:observed_opening_gap:"))
            self.assertNotIn("fixture-revision",gap["m"])
            connection.reset_mock()
            chart["chart"]["current"]["token"]="another"
            observer.cycle()
            connection.execute.assert_not_called()

            # Source, mode and exact lease must remain authorized even for
            # a synthetically critical move. Do not rely on dedup here.
            chart["chart"]["current"]=bar(stamp,100,104,97,100)
            chart["chart"]["closed"]=[]
            chart["chart"]["current"]["source"]="wrong_provider"
            observer.cycle();connection.execute.assert_not_called()
            chart["chart"]["current"]["source"]="groww_sdk_snapshot"
            chart["mode"]="strategy_run_observation"
            observer.cycle();connection.execute.assert_not_called()
            chart["mode"]="bounded_diagnostic"
            sessions.revoked.add(key)
            observer.cycle();connection.execute.assert_not_called()
            sessions.revoked.clear()
            sessions.snapshot.side_effect=lambda *a,**kw:(sessions.revoked.add(key),chart)[1]
            observer.cycle();connection.execute.assert_not_called()
            sessions.revoked.clear();sessions.snapshot.side_effect=None
            sessions.snapshot.side_effect=lambda *a,**kw:(sessions.sessions.__setitem__(key,tuple(list(lease))),chart)[1]
            observer.cycle();connection.execute.assert_not_called()
            sessions.sessions[key]=lease;sessions.snapshot.side_effect=None
            with patch("gb_backend.reliability.stress.time_ns",side_effect=[(stamp+1000)*1000000,(stamp+62000)*1000000]):
                observer.cycle();connection.execute.assert_not_called()
            observer.cycle();self.assertEqual(connection.execute.call_count,2)

    def test_explicit_policy_and_missing_stress_evidence(self):
        from gb_backend.workspace.execution import stress_gate
        for state in ("warning","critical",None):
            out=stress_gate(None,state)
            self.assertEqual(out["mode"],"alert_only")
            self.assertEqual(out["blockers"],[])
        for mode in ("alert_only","block_new_orders"):
            policy=dict(mode=mode,authorized=False)
            self.assertEqual(stress_gate(policy,"critical")["blockers"],[])
        authorized={"mode":"block_new_orders","authorized":True}
        self.assertEqual(stress_gate(authorized,"critical")["blockers"],["stress_protection_block"])
        self.assertEqual(stress_gate(authorized,"warning")["blockers"],[])
        self.assertEqual(stress_gate(authorized,None)["state"],"unavailable")

    def test_manual_review_never_reads_owner_notification_as_account_evidence(self):
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from uuid import uuid4
        from gb_backend.workspace.execution import ExecutionMixin
        owner,account=uuid4(),uuid4()
        connection=Mock()
        host=SimpleNamespace(_stress_decision=lambda c,o,a: ExecutionMixin._stress_decision(None,c,o,a))
        with patch("gb_backend.workspace.execution.q") as query:
            provider,limits,policy=Mock(),Mock(),Mock()
            provider.scalar.return_value="groww"
            limits.mappings.return_value.first.return_value={"max_quantity":10,"max_gross":1000,"emergency_latched":False}
            policy.mappings.return_value.first.return_value={"mode":"block_new_orders","authorized":True}
            query.side_effect=[provider,limits,policy]
            report=ExecutionMixin._preview_order(host,connection,owner,dict(
                account_id=str(account),symbol="TEST",exchange="NSE",side="buy",quantity=1,limit_price="10"))
        self.assertEqual(len(query.call_args_list),3)
        self.assertEqual(query.call_args.kwargs,dict(o=owner,a=account))
        self.assertNotIn("notifications",str(query.mock_calls))
        self.assertEqual(report["stress"]["state"],"unavailable")
        self.assertIn("stress_evidence_unavailable",report["safety"]["policy_blockers"])
        self.assertFalse(report["safety"]["configured_limits_pass"])
        self.assertFalse(report["live_orders_enabled"])

    def test_pinned_run_stress_rejects_stale_cross_account_and_diagnostic_evidence(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from uuid import uuid4
        from gb_backend.reliability.stress import run_stress_evidence,stress_gate
        account,other=str(uuid4()),str(uuid4())
        pinned=("NSE","CASH","42")
        stamp=int(datetime(2026,12,4,9,16,tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()*1000)
        route=dict(source_role="primary",data_account_id=account,execution_account_id=account,
            providers=dict(data_account_id="groww",execution_account_id="groww"))
        chart=dict(state="receiving",interval_seconds=60,instrument=list(pinned),
            mode="strategy_run_observation",execution_eligible=False,
            chart=dict(generation=1,closed=[],execution_eligible=False,
                current=dict(start_ms=stamp,source="groww_sdk",segment="nse_cm",token="42",
                             open="100",high="101",low="95",close="95")))
        args=dict(route=route,data_account=account,instrument=pinned,now_ms=stamp+1000)
        gate={"mode":"block_new_orders","authorized":True}
        review=run_stress_evidence(chart,**args)
        self.assertEqual(review["state"],"critical")
        self.assertEqual(stress_gate(gate,review["state"])["blockers"],["stress_protection_block"])
        cases=[(chart,dict(args,now_ms=stamp+63000),"stale_or_future_bucket"),
               (dict(chart,mode="bounded_diagnostic"),args,"missing_pinned_run_observation"),
               (dict(chart,state="inactive"),args,"inactive_or_non_minute_feed"),
               (chart,dict(args,route=dict(route,execution_account_id=other)),"unverified_execution_route"),
               (chart,dict(args,data_account=other),"unverified_execution_route"),
               (chart,dict(args,instrument=("NSE","CASH","41")),"observation_instrument_mismatch")]
        for observation,params,reason in cases:
            with self.subTest(reason=reason):
                result=run_stress_evidence(observation,**params)
                self.assertEqual(result["reason"],reason)
                self.assertEqual(stress_gate(gate,result["state"])["blockers"],["stress_evidence_unavailable"])
                self.assertEqual(stress_gate(None,result["state"])["blockers"],[])

    def test_unknown_or_duplicate_fill_cannot_become_account_risk_basis(self):
        from execution_safety import account_risk_basis
        terms=dict(order_id="O1",symbol="TESTCE",product="MIS",segment="FNO",exchange="NSE",
                   side="sell",quantity=2)
        order=dict(order_id="O1",symbol="TESTCE",segment="FNO",status="EXECUTED",
                   quantity=2,filled_quantity=2)
        position=dict(exchange="NSE",trading_symbol="TESTCE",product="MIS",quantity=-2,
                      net_carry_forward_quantity=0,carry_forward_credit_quantity=0,
                      carry_forward_debit_quantity=0)
        fill=dict(exchange_trade_id="T1",quantity=1,price="100")
        observation=dict(order_binding=terms,state="filled",filled_quantity=2,
                         filled_notional="200",broker_status="EXECUTED",fills=[fill,dict(fill)])
        for observed in (None,dict(observation,state="accepted"),observation):
            with self.subTest(observed=observed),self.assertRaises(ValueError):
                account_risk_basis([dict(terms=terms,observation=observed)],[order],[position])
        observation["fills"]=[fill,dict(fill,exchange_trade_id="T2")]
        net,cash=account_risk_basis([dict(terms=terms,observation=observation)],[order],[position])
        self.assertEqual(net,{("NSE","TESTCE"):-2})
        self.assertEqual(cash,Decimal("200"))
        from execution_safety import evaluate_account_risk
        policy=dict(max_account_gross="1000",max_daily_loss="100",daily_cost_reserve="10",
                    max_spread_bps="100")
        candidate=dict(contract=dict(exchange="NSE",trading_symbol="TESTCE"),side="buy",quantity=2)
        marks={("NSE","TESTCE"):dict(bid="109",ask="110")}
        close=evaluate_account_risk(policy,(net,cash),marks,candidate,
                                    dict(bid="108",ask="110",limit_price="110"))
        self.assertTrue(close["risk_reducing"])
        self.assertEqual(close["blockers"],["spread_limit_exceeded"])
        with self.assertRaises(ValueError):
            evaluate_account_risk(policy,(net,cash),marks,candidate,
                                  dict(bid="108",ask="110",limit_price="109"))
