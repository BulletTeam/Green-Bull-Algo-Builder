"""Opt-in central typed source preserves actual retained history and engine proof."""
from copy import deepcopy
from unittest.mock import patch
import unittest

from gb_backend.database import builder_history as h
from gb_backend.strategy.backtest_partition_input import read_partitioned_saved_history
import test_backtest_partition_input as prior

gb=prior.gb
FIRST,LAST,TODAY,BODY=prior.FIRST,prior.LAST,prior.TODAY,prior.BODY


def strategy():
    return dict(strategy_id="fixture-strategy",snapshot_hash="a"*64,instrument="N50",
        settings=dict(general=dict(chart="spot",tf=1,win_from="09:15",win_to="09:23",
                sqoff="09:24",capital=1000,lots=2,size_mode="compound",max_lots=10,
                slip=0,brokerage=0,charges_pct=0,
                **{"from":BODY["first"],"to":BODY["last"]}),
            ind={},cases=[dict(on=True,name="Basket",trigger="time",
                entry_time="09:20",time_stop=2,basket={},legs=[
                dict(action="BUY",opt=side,strike=dict(mode="offset",off=0),
                     sl=dict(mode="none"),tp=dict(mode="none")) for side in ("CE","PE")])]))


class TypedCentralPathTests(unittest.TestCase):
    def setUp(self):
        self.fixture=prior.PartitionReadTests()
        self.fixture.setUp()

    def read(self,*,typed_source=False,days=1,options=None,spot=None):
        f=self.fixture
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=f.calendar), \
                patch.object(h,"_spot_rows",side_effect=spot or f.spot_read), \
                patch.object(h,"_option_rows",side_effect=options or f.option_read):
            f.pool.transaction.reset_mock()
            f.connection.reset_mock()
            result=read_partitioned_saved_history(f.pool,BODY,today=TODAY,
                                  partition_days=days,typed_source=typed_source)
            f.pool.transaction.assert_called_once_with()
            f.connection.exec_driver_sql.assert_called_once_with(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            return result

    def run_saved(self,**kwargs):
        f=self.fixture
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=f.calendar), \
                patch.object(h,"_spot_rows",side_effect=f.spot_read), \
                patch.object(h,"_option_rows",side_effect=f.option_read):
            return h.run_saved_backtest(f.pool,strategy(),BODY,today=TODAY,capture_report=True,**kwargs)

    def test_internal_typed_read_exact_receipt_model_and_owned_data(self):
        prior_options=deepcopy(self.fixture.options)
        raw,receipt=self.read()
        self.assertNotIn("_typed_series",raw)
        from gb_backend.database.reference_plans import canonical
        for days in (1,2,3):
            with self.subTest(days=days):
                typed,evidence=self.read(typed_source=True,days=days)
                self.assertEqual(receipt,evidence)
                self.assertEqual(canonical(receipt),canonical(evidence))
                self.assertNotIn("options",typed)
                self.assertEqual(typed["spot"],raw["spot"])
                self.assertEqual(typed["contracts"],raw["contracts"])
                sink=typed["_typed_series"]
                by_id={r["series_id"]:gb.day_int(r["expiry"]) for r in raw["contracts"]}
                self.assertEqual({(by_id[d.series_id],day) for d in sink.descriptors()
                                  for day in d.trade_days},
                                 {(by_id[r["series_id"]],r["trade_day"]) for r in raw["options"]})
                with patch.object(gb,"BASE_TF",1):
                    old=h.builder_input(raw,gb)
                    model=h.builder_input(typed,gb,compressed_prices=True,typed_series=sink)
                self.assertEqual(gb.replay_dataset_digest(old),gb.replay_dataset_digest(model))
                self.assertEqual(old.exp_range,model.exp_range)
                self.assertEqual(old.exp_lot,model.exp_lot)
                self.assertEqual(old.opt_contract_lot,model.opt_contract_lot)
                self.assertEqual(sink.storage_info()["state"],"consumed")
                self.assertEqual(sink.storage_info()["remaining_typed_payload_bytes"],0)
        self.assertEqual(self.fixture.options,prior_options)

    def test_actual_saved_strategy_opt_in_report_and_chart_parity(self):
        eager=self.run_saved()
        compact=self.run_saved(compressed_prices=True,typed_source=True)
        typed_eager=self.run_saved(typed_source=True)
        self.assertEqual(eager,compact)
        self.assertEqual(eager,typed_eager)
        self.assertTrue(eager["backtest_performed"])
        trades=eager["result"]["trades"]
        self.assertEqual(len(trades),3)
        self.assertTrue(all(not t["open"] and len(t["legs"])==2 for t in trades))
        self.assertTrue(eager["_completed_charts"])
        self.assertTrue(all(c.get("spot") and c.get("prem") for c in eager["_completed_charts"].values()))
        self.assertFalse(eager["execution_eligible"] or eager["live_orders_enabled"])
    
    def test_missing_and_later_invalid_or_cap_receipt_precedence(self):
        f=self.fixture
        middle=FIRST+(LAST-FIRST)//2
        def missing(c,scope,first,last,*,reviewed_days,excluded,expiry_scope=None):
            contracts,rows=f.option_read(c,scope,first,last,reviewed_days=reviewed_days,
                                          excluded=excluded,expiry_scope=expiry_scope)
            return contracts,[r for r in rows if r["trade_day"]==FIRST]
        no_data,old=self.read(options=missing)
        data,new=self.read(options=missing,typed_source=True)
        self.assertIsNone(no_data)
        self.assertIsNone(data)
        self.assertEqual(old,new)
        self.assertEqual([g["date"] for g in new["gaps"]],
                         [middle.isoformat(),LAST.isoformat()])
        def later_invalid(c,scope,first,last,*,reviewed_days,excluded,expiry_scope=None):
            contracts,rows=f.option_read(c,scope,first,last,reviewed_days=reviewed_days,
                                          excluded=excluded,expiry_scope=expiry_scope)
            if first==middle:return contracts,[]
            if first==LAST:return contracts,rows+[rows[-1]]
            return contracts,rows
        self.assertEqual(self.read(options=later_invalid),
                         self.read(options=later_invalid,typed_source=True))
        # First complete day fits cap, later gap and final raw partition
        # exceed it. Existing cap precedence must still win.
        with patch.object(h,"MAX_OPTION_ROWS",760):
            self.assertEqual(self.read(options=later_invalid),
                             self.read(options=later_invalid,typed_source=True))
    
    def test_closed_window_and_complete_fallback_source_exact(self):
        mid=FIRST+(LAST-FIRST)//2
        for segment in ("NSE_EQ","NSE_FNO"):
            self.fixture.calendar[(segment,mid.isoformat())]=prior.session_row(
                segment,mid.isoformat(),"closed",prior.URL,[])
        def fallback(c,scope,first,last,*,reviewed_days,excluded):
            if scope["spot_source"]==prior.UPSTOX_SOURCE:return []
            return self.fixture.spot_read(c,scope,first,last,reviewed_days=reviewed_days,excluded=excluded)
        raw,old=self.read(spot=fallback)
        typed,new=self.read(typed_source=True,spot=fallback)
        self.assertIsNotNone(raw)
        self.assertEqual(old,new)
        self.assertEqual(new["scope"]["spot_source"],prior.SOURCE)
        self.assertNotIn(mid.isoformat(),new["reviewed_open_dates"])
        with patch.object(gb,"BASE_TF",1):
            expected=h.builder_input(raw,gb)
            actual=h.builder_input(typed,gb,compressed_prices=True,typed_series=typed["_typed_series"])
        self.assertEqual(gb.replay_dataset_digest(expected),gb.replay_dataset_digest(actual))

    def test_missing_lot_and_selected_expiry_still_fail_closed(self):
        original=self.fixture.contracts[0]
        unknown=prior.upstox_option_identity(original["source_key"],"N50",
                   original["expiry"],original["strike"],"CE",1,None,"FIXTURE CE")
        self.assertEqual(unknown["series_id"],original["series_id"])
        self.fixture.contracts[0]=unknown
        for kwargs in ({},{"typed_source":True},{"typed_source":True,"compressed_prices":True}):
            with self.subTest(kwargs=kwargs),self.assertRaisesRegex(
                    ValueError,"exact consistent archived contract lots required"):
                self.run_saved(**kwargs)
        self.fixture.contracts[0]=original
        # Required DTE narrower than the archived expiry. Both paths
        # must retain the existing day-specific strategy expiry gaps.
        constrained=strategy()
        constrained["settings"]["general"].update(min_dte=0,max_dte=1)
        with patch(__name__+".strategy",return_value=constrained):
            eager=self.run_saved()
            typed=self.run_saved(typed_source=True,compressed_prices=True)
        self.assertEqual(eager,typed)
        self.assertFalse(typed["backtest_performed"])
        self.assertTrue(typed["dataset"]["gaps"])
        self.assertTrue(all(g["reason"]=="missing_strategy_expiry_archive"
                            for g in typed["dataset"]["gaps"]))

    def test_typed_scope_does_not_broaden_private_manual_or_default(self):
        f=self.fixture
        with self.assertRaises(ValueError):
            h.run_saved_backtest(f.pool,strategy(),BODY,today=TODAY,
                                 typed_source=True,private_archive=lambda *a:None)
        with self.assertRaises(ValueError):
            h.run_saved_backtest(f.pool,strategy(),dict(BODY,option_archive="upstox_option"),
                                 today=TODAY,typed_source=True)
        with self.assertRaises(ValueError):
            h.run_saved_backtest(f.pool,strategy(),BODY,today=TODAY,typed_source=1)
        with patch("gb_backend.strategy.backtest_typed_series.TypedOptionSeriesSink",
                   side_effect=AssertionError("default route must not construct typed source")):
            self.assertTrue(self.run_saved()["backtest_performed"])


if __name__=="__main__":
    unittest.main()
