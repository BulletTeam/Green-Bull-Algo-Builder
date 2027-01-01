"""Internal paged retention reaches the real saved Backtest without public changes."""
from contextlib import contextmanager, nullcontext
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
import sys

from desk_auth import Denied
from gb_backend.database import builder_history, private_upstox_backtest
from gb_backend.database.derivative_plans import wall_timestamp
from gb_backend.strategy import pg_backtest_reports as reports, revision_review
from gb_backend.workspace.trading import TradingMixin

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as engine

LIMITS=dict(max_archive_bytes=128*1024*1024,max_charts=2500,max_legs_per_trade=8,max_trades=2500)


class PagedSavedBacktestRouteTest(TestCase):
    def test_real_model_callback_pins_exact_receipt_and_does_not_escape(self):
        owner=uuid4(); sid=str(uuid4()); day="2025-10-01"; minute=engine.day_int(day)*1440+555
        ts,_=wall_timestamp(minute)
        spot=[dict(minute=minute+i,open="24000",high="24002",low="23998",close="24001",volume=100)
              for i in range(375)]
        contracts=[dict(series_id="a"*64,expiry="2025-10-02",option_type="CE",strike="24000",lot_size=65)]
        options=[dict(series_id="a"*64,ts=ts+i*60,trade_day=day,open=str(px),high=str(px+1),
                      low=str(px-1),close=str(px),volume=1000,oi=1000,
                      volume_zero_ambiguous=False,oi_zero_ambiguous=False)
                 for i in range(375) for px in [100 if i<20 else 102]]
        scope=dict(instrument="N50",first=day,last=day,spot_source=builder_history.SOURCE,option_archive="upstox_option")
        data,receipt=builder_history._dataset_receipt(scope,spot,contracts,options,reviewed_open_dates=[day])
        saved=dict(strategy_id=sid,snapshot_hash="a"*64,instrument="N50",settings=dict(
            general=dict(tf=1,win_from="09:20",sqoff="09:35",max_trades=1,slip=0.0,brokerage=0,
                         charges_pct=0,**{"from":day,"to":day}),ind={},cases=[dict(on=True,
            trigger="time",entry_time="09:20",entry=[],exit=[],action="BUY",opt="CE",
            sl={"mode":"none","val":0},tp={"mode":"none","val":0})]))
        state=dict(depth=0,route=(uuid4(),7)); conn=object()
        class Host(TradingMixin):
            market_reader=SimpleNamespace(service="reader",transaction=lambda:nullcontext(
                SimpleNamespace(exec_driver_sql=lambda sql:None)))
            @contextmanager
            def workspace(self,token):
                if token!="owner":raise Denied("authentication_required")
                state["depth"]+=1
                try:yield conn,owner
                finally:state["depth"]-=1
        host=Host(); captured={}
        def retain(transaction,o,r,d,s,v,render_trade,*,binding,recheck_binding,**limits):
            self.assertEqual(state["depth"],0)
            self.assertEqual((o,s,limits),(owner,saved,LIMITS))
            self.assertEqual(binding["dataset_sha256"],receipt["dataset_sha256"])
            self.assertEqual(binding["coverage_token"],coverage["coverage_token"])
            self.assertEqual(binding["scope"],scope)
            self.assertEqual(v["result"]["stats"]["all"]["net"],130)
            with transaction() as c:
                self.assertEqual(recheck_binding(c),binding)
            self.assertEqual(state["depth"],0)
            self.assertFalse(engine.RUN_LOCK.acquire(blocking=False))
            captured["chart"]=render_trade(v["result"]["trades"][0])["0:0"]
            self.assertTrue(captured["chart"]["prem"])
            captured["renderer"]=render_trade
            return dict(v,run_id=str(r))
        def eligibility(*args,**kwargs):
            self.assertTrue(kwargs["eligibility_counts"])
            return contracts,{(date.fromisoformat(day),contracts[0]["series_id"]):375}
        with patch.object(revision_review,"owned_revision",return_value=saved), \
             patch.object(private_upstox_backtest,"route",side_effect=lambda *a:state["route"]) as route, \
             patch("gb_backend.database.market_inspector.calendar_rows",return_value={}), \
             patch("gb_backend.market_data.chart_sessions.reviewed_calendar_day",return_value=dict(status="open",spans=[[555,930]])), \
             patch.object(builder_history,"_option_rows",side_effect=eligibility), \
             patch.object(builder_history,"_spot_rows",return_value=spot), \
             patch.object(builder_history,"_automatic_history",return_value=(data,receipt)) as read, \
             patch.object(engine,"backtest",wraps=engine.backtest) as evaluate, \
             patch.object(engine,"completed_backtest_charts",wraps=engine.completed_backtest_charts) as chart, \
             patch.object(reports,"previous",return_value=None) as previous, \
             patch.object(reports,"retain",side_effect=lambda c,o,r,d,s,v,ch:dict(v,run_id=str(r))) as legacy, \
             patch("gb_backend.strategy.pg_backtest_paged.retain_paged",side_effect=retain) as paged:
            body=dict(strategy_id=sid,snapshot_hash=saved["snapshot_hash"],archive_source="existing_archive",archive_end=day)
            coverage=host.backtest_saved_strategy("owner",body,coverage_only=True)
            self.assertEqual(coverage["state"],"verified")
            self.assertNotIn("_full_window_candidate",coverage)
            request=dict(body,days=1,coverage_token=coverage["coverage_token"],run_id=str(uuid4()))
            result=host.backtest_saved_strategy("owner",request,paged_limits=LIMITS)
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(2,2,1))
            self.assertEqual(result["dataset"]["dataset_sha256"],coverage["dataset_sha256"])
            self.assertNotIn("_completed_charts",result)
            paged.assert_called_once();legacy.assert_not_called();route.assert_not_called()
            with self.assertRaisesRegex(ValueError,"renderer expired"):
                captured["renderer"](result["result"]["trades"][0])
            previous.return_value=result
            self.assertEqual(host.backtest_saved_strategy("owner",request,paged_limits=LIMITS),result)
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(2,2,1))
            previous.return_value=None
            with self.assertRaisesRegex(Denied,"archive_coverage_changed"):
                host.backtest_saved_strategy("owner",dict(request,run_id=str(uuid4()),coverage_token="0"*64),paged_limits=LIMITS)
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(3,3,1))
            paged.assert_called_once()
            # Public/default mode invokes only monolithic legacy retention.
            legacy_result=host.backtest_saved_strategy("owner",dict(request,run_id=str(uuid4())))
            self.assertEqual(legacy_result["result"],result["result"])
            self.assertEqual(legacy.call_args.args[-1]["0:0"],captured["chart"])
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(4,4,2))
            legacy.assert_called_once();paged.assert_called_once()
            with self.assertRaisesRegex(ValueError,"invalid saved backtest scope"):
                host.backtest_saved_strategy("owner",dict(request,paged_limits=LIMITS))
