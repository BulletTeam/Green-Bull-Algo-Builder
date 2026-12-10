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
        partial=marked_basket_result(self.state,self.bars,self.marks)
        self.assertEqual(partial["state"],"missing_contract_close")
        self.assertEqual([leg["symbol"] for leg in partial["legs"]],["CE"])
        self.assertNotIn("gross",partial)
        self.state["pending_bindings"]=["pending"]
        self.assertEqual(marked_basket_result(self.state,self.bars,self.marks)["state"],"pending_reconciliation")

    def test_spot_before_fill_and_flat_position(self):
        self.bars[0]["start_ms"]-=60000
        self.assertEqual(marked_basket_result(self.state,self.bars,self.marks)["state"],"spot_precedes_fill")
        for leg in self.state["legs"]:
            leg["remaining_quantity"]=0
        self.assertEqual(marked_basket_result(self.state,[],{})["gross"],"12.5")

    def test_history_matches_each_contract_to_spot_minute(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from uuid import uuid4
        from gb_backend.workspace.charts import ChartsMixin
        from groww_paper_candles import IST

        run=uuid4()
        owner=uuid4()
        data=uuid4()
        self.state["run_id"]=str(run)
        spot=dict(exchange="NSE",groww_symbol="NSE-NIFTY")
        snapshot=dict(execution_evidence=self.state,route_binding={},chart_spot=spot,
                      markers=[],markers_truncated=False)
        now=datetime(2026,12,3,10,4,tzinfo=IST)
        key=SimpleNamespace(account=data)
        scope=(key,"revision",("NSE","CASH","1"),SimpleNamespace(access="session"),"ucc",now)
        host=SimpleNamespace(workspace=lambda token:nullcontext((None,owner)),
                             _run_observation_scope=lambda *args,**kwargs:scope)
        minute=self.bars[0]["start_ms"]//60000+330
        queried=[]
        def fetch(session,token,ucc,*,exchange,segment,groww_symbol,now):
            self.assertEqual((token,ucc,exchange),("session","ucc","NSE"))
            queried.append((segment,groww_symbol))
            price={"NSE-NIFTY":24000,"NSE-CE":105,"NSE-PE":58}[groww_symbol]
            t=minute-1 if groww_symbol=="NSE-PE" else minute
            return dict(rows=[(t,price,price,price,price,2)],missing_minutes=2,expected_minutes=3)

        with patch("pg_paper_checkpoints.read_chart",return_value=snapshot), \
             patch("gb_backend.workspace.shared.fetch_paper_candles",side_effect=fetch), \
             patch("gb_backend.execution.pg_order_lifecycle.read_live_builder_signals",return_value=(None,{})), \
             patch("gb_backend.execution.confirmed_run_review.q") as lookup:
            lookup.return_value.scalar.return_value=None
            history=ChartsMixin.read_live_run_history(host,"session",{"run_id":str(run)})
        self.assertEqual(queried,[("CASH","NSE-NIFTY"),("FNO","NSE-CE"),("FNO","NSE-PE")])
        lookup.assert_called_once()
        self.assertEqual(history["exit_review"]["state"],"saved_revision_unavailable")
        self.assertFalse(history["exit_review"]["live_orders_enabled"])
        result=history["basket_valuation"]
        self.assertEqual(result["state"],"missing_contract_close")
        self.assertEqual(result["legs"][0]["close"],"105")
        self.assertNotIn("gross",result)

    def test_paper_and_live_markers_never_share_execution_identity(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from uuid import uuid4
        from gb_backend.workspace.trading import TradingMixin
        owner,run,primary,backup,execution=[uuid4() for _ in range(5)]
        host=SimpleNamespace(workspace=lambda token:nullcontext((None,owner)))
        marker=dict(kind='partial',time_ms=self.bars[0]['start_ms'],premium='105',quantity=2)
        route=dict(source_role='backup',data_account_id=str(primary),
                   backup_account_id=str(backup),execution_account_id=str(execution))
        for mode in ('paper','live'):
            with self.subTest(mode=mode):
                evidence=dict(run_id=str(run),execution_mode=mode,route_binding=route,
                              markers=[dict(marker,source='paper_model_ledger' if mode=='paper'
                                            else 'groww_order_trade_observation')],
                              execution_evidence={'account_id':str(execution)})
                with patch('pg_paper_checkpoints.read_chart',return_value=evidence):
                    result=TradingMixin.bound_paper_chart(host,'token',{'run_id':str(run)})
                self.assertEqual(result['data_account_id'],str(backup))
                self.assertEqual(result['execution_account_id'],str(execution))
                self.assertEqual(result['markers'],evidence['markers'])
                self.assertEqual(result['markers_simulated'],mode=='paper')
                self.assertFalse(result['live_orders_enabled'])

class SharedRunMonitorTests(unittest.TestCase):
    def test_missing_and_pending_evidence_is_not_complete_pnl(self):
        from gb_backend.workspace.run_diagnostics import shared_run_monitor
        base=dict(legs=[],pending_bindings=[],dispatch_states={},recorded_attempts=0,
                  state="awaiting_reconciliation",realized_gross="0",fees_included=False)
        out=shared_run_monitor(base,False)
        self.assertIsNone(out["pnl"]["realized_gross"])
        self.assertIsNone(out["positions"]["open_legs"])
        self.assertFalse(out["execution_eligible"])
        pending=dict(base,legs=[{"remaining_quantity":5}],pending_bindings=["secret-binding"],
                     dispatch_states={"secret-attempt":"unknown"},recorded_attempts=1,
                     state="partial",realized_gross="12.5",
                     cancel_states={"secret-attempt":{"state":"unknown","purpose":"cancel"}})
        out=shared_run_monitor(pending,True)
        self.assertEqual(out["orders"]["dispatch_counts"],{"unknown":1})
        self.assertEqual(out["orders"]["cancel_counts"],{"unknown":1})
        self.assertEqual(out["pnl"]["state"],"partial")
        self.assertEqual(out["pnl"]["realized_gross"],"12.5")
        self.assertIsNone(out["pnl"]["net"])
        self.assertEqual(out["reconciliation"]["state"],"pending")
        self.assertTrue(out["emergency"]["stop_requested"])
        self.assertIsNone(out["emergency"]["worker_acknowledged"])
        self.assertNotIn("secret-",str(out))

    def test_unrecognized_order_labels_and_invalid_gross_are_never_shared(self):
        from gb_backend.workspace.run_diagnostics import shared_run_monitor
        evidence=dict(legs=[{"remaining_quantity":2}],pending_bindings=[],
            dispatch_states={"private-order":"private broker failure"},
            cancel_states={"private-cancel":{"state":"private cancel runtime"}},recorded_attempts=1,
            state="complete",realized_gross="private number",fees_included=False)
        out=shared_run_monitor(evidence,False)
        self.assertEqual(out["orders"]["dispatch_counts"],{"unavailable":1})
        self.assertEqual(out["orders"]["cancel_counts"],{"unavailable":1})
        self.assertEqual(out["pnl"]["state"],"unavailable")
        self.assertIsNone(out["pnl"]["realized_gross"])
        self.assertNotIn("private",str(out))
