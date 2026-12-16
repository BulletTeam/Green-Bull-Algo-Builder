"""Long direct Backtests use one engine pass and fail closed on missed pages."""
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as engine
from gb_backend.database import builder_history as h, direct_long_replay as long
from gb_backend.database.derivative_plans import wall_timestamp
from gb_backend.database.pg_index_minutes import EPOCH, UPSTOX_SOURCE


class LongDirectReplayTests(unittest.TestCase):
    def setUp(self):
        self.first=date(2026,8,3); self.last=date(2026,9,25)
        self.days={self.first+timedelta(days=i) for i in range((self.last-self.first).days+1)
                   if (self.first+timedelta(days=i)).weekday()<5}
        self.today=date(2026,12,6)
        self.expiry=date(2026,10,1).isoformat()
        self.scope=dict(instrument="BN",first=self.first.isoformat(),last=self.last.isoformat())
        self.saved=dict(strategy_id="s",snapshot_hash="a"*64,instrument="BN",settings={
            "general":{"tf":1,"win_from":"09:15","win_to":"09:20","sqoff":"09:25","max_trades":1,
                       "capital":10_000,"size_mode":"compound","brokerage":0,"slip":0,"charges_pct":0},
            "ind":{},"cases":[dict(trigger="time",entry_time="09:16",entry=[],exit=[])]})
        self.conn=MagicMock()
        self.pool=MagicMock(service="reader")
        @contextmanager
        def transaction():
            yield self.conn
        self.pool.transaction.side_effect=transaction

    def page(self,pool,scope,first,last,today,*,snapshot_conn,pinned_spot_source):
        self.assertIs(snapshot_conn,self.conn)
        self.assertEqual(pinned_spot_source,UPSTOX_SOURCE)
        self.assertLessEqual((last-first).days+1,long.PAGE_DAYS)
        days=sorted(d for d in self.days if first<=d<=last)
        sid="b"*64
        contract=dict(series_id=sid,expiry=self.expiry,option_type="CE",strike="24000",lot_size=65)
        spot=[];options=[]
        for d in days:
            opening=(d-EPOCH).days*1440+555
            ts,_=wall_timestamp(opening)
            for i in range(375):
                spot.append(dict(minute=opening+i,open="24000",high="24001",low="23999",close="24000",volume=100))
                price="100" if i<5 else "120"
                options.append(dict(series_id=sid,trade_day=d.isoformat(),ts=ts+i*60,open=price,high=price,
                    low=price,close=price,volume=1000,oi=1000,volume_zero_ambiguous=False,oi_zero_ambiguous=False))
        data=dict(scope=scope,spot=spot,contracts=[contract],options=options)
        receipt=dict(scope={**scope,"spot_source":UPSTOX_SOURCE},calendar_verified=True,dataset_sha256="c"*64)
        return data,receipt

    def run_window(self, pages):
        with patch.object(long,"_calendar",return_value=(self.days,{},[])), \
             patch.object(long,"_one_complete_spot_source",return_value=(UPSTOX_SOURCE,[])), \
             patch.object(h,"_automatic_history",side_effect=pages) as reader, \
             patch.object(engine,"backtest",wraps=engine.backtest) as replay:
            result=h.run_builder_normal_backtest(self.pool,self.saved,self.scope["first"],self.scope["last"],today=self.today)
        return result,reader,replay

    def test_54_calendar_days_share_one_prediction_and_compounding_state(self):
        result,reader,replay=self.run_window(self.page)
        self.assertTrue(result["backtest_performed"],result["dataset"])
        self.assertEqual(result["dataset"]["replay_mode"],"one_continuous_run")
        self.assertEqual(result["dataset"]["spot_session_policy"],"independently_reviewed_regular_session_only")
        self.assertEqual(result["dataset"]["reviewed_open_dates"],sorted(d.isoformat() for d in self.days))
        self.assertGreater(reader.call_count,1)
        self.assertEqual(result["dataset"]["archive_pages"],reader.call_count)
        self.assertEqual(self.pool.transaction.call_count,1)
        replay.assert_called_once()
        trades=result["result"]["trades"]
        self.assertEqual(len(trades),len(self.days))
        self.assertEqual(trades[0]["date"],self.first.isoformat())
        self.assertEqual(trades[-1]["date"],self.last.isoformat())
        self.assertGreater(trades[-1]["lots"],trades[0]["lots"])
        self.assertFalse(result["live_orders_enabled"])

    def test_source_selection_counts_only_reviewed_session_minutes(self):
        day = self.first
        num = (day - EPOCH).days
        q = MagicMock()
        rows = q.return_value.mappings.return_value
        rows.all.return_value = [dict(source=UPSTOX_SOURCE, day=num, n=375)]
        with patch.object(h, "q", q):
            self.assertEqual(long._one_complete_spot_source(self.conn, "BN", day, day, {day}),
                             (UPSTOX_SOURCE, []))
            self.assertIn("AND minute % 1440 BETWEEN 555 AND 929", q.call_args.args[1])
            self.assertEqual(q.call_args.kwargs["days"], [num])
            rows.all.return_value = [dict(source=UPSTOX_SOURCE, day=num, n=374)]
            source, gaps = long._one_complete_spot_source(self.conn, "BN", day, day, {day})
        self.assertEqual(source, UPSTOX_SOURCE)
        self.assertEqual(gaps, [dict(date=day.isoformat(), reason="missing_archived_spot_minutes",
                                     missing_minutes=1)])

    def test_reviewed_spot_projection_is_explicit_and_never_for_raw_reads(self):
        day = self.first
        opening = (day - EPOCH).days * 1440 + 555
        scope = dict(self.scope, spot_source=UPSTOX_SOURCE)
        q = MagicMock()
        rows = q.return_value.mappings.return_value
        rows.all.return_value = [dict(minute=opening + i) for i in range(375)]
        with patch.object(h, "q", q):
            with self.assertRaisesRegex(ValueError, "reviewed dates required"):
                h._spot_rows(self.conn, scope, day, day, regular_session_only=True)
            self.assertEqual(len(h._spot_rows(self.conn, scope, day, day, reviewed_days={day},
                                              regular_session_only=True)), 375)
            self.assertIn("AND minute % 1440 BETWEEN 555 AND 929", q.call_args.args[1])
            rows.all.return_value.append(dict(minute=opening + 375))
            with self.assertRaisesRegex(ValueError, "unsupported non-nominal session"):
                h._spot_rows(self.conn, scope, day, day)

    def test_sparse_unused_strike_does_not_block_one_continuous_run(self):
        def thin(*args,**kwargs):
            data, receipt = self.page(*args,**kwargs)
            full = data["contracts"][0]
            sid = "e"*64
            data["contracts"].append(dict(full, series_id=sid, strike="24100"))
            data["options"].extend(dict(row, series_id=sid) for row in data["options"][::375])
            return data, receipt

        baseline,_,_=self.run_window(self.page)
        result,_,engine_call=self.run_window(thin)
        self.assertTrue(result["backtest_performed"],result["dataset"])
        self.assertEqual(result["result"]["trades"],baseline["result"]["trades"])
        self.assertGreater(result["dataset"]["sparse_option_contract_days"],0)
        self.assertFalse(result["coverage_verified"])
        engine_call.assert_called_once()

    def test_a_missing_minute_in_selected_trade_path_never_becomes_a_result(self):
        def no_price(*args,**kwargs):
            data,receipt=self.page(*args,**kwargs)
            if args[2]==self.first:
                # First day, after entry and before its real square-off.
                data["options"].pop(4)
            return data,receipt
        result,_,engine_call=self.run_window(no_price)
        engine_call.assert_called_once()
        self.assertFalse(result["backtest_performed"])
        self.assertIsNone(result["result"])
        self.assertEqual(result["dataset"]["gaps"],
                         [dict(date=self.first.isoformat(),reason="missing_selected_trade_price_path")])

    def test_presence_does_not_ignore_a_required_missing_side(self):
        data,_=self.page(self.pool,self.scope,self.first,self.first,self.today,
            snapshot_conn=self.conn,pinned_spot_source=UPSTOX_SOURCE)
        data["options"]=data["options"][:45]
        gaps,sparse=long._option_presence(data,{"CE","PE"})
        self.assertEqual(sparse,1)
        self.assertEqual(gaps,[dict(date=self.first.isoformat(),reason="missing_complete_archived_option_side")])

    def test_missing_middle_option_page_never_runs_a_prefix(self):
        def pages(*args,**kwargs):
            if args[2]>=self.first+timedelta(days=24):
                return None,dict(state="history_unavailable",
                                 gaps=[dict(date=args[2].isoformat(),reason="missing_exact_archived_options")])
            return self.page(*args,**kwargs)
        result,reader,replay=self.run_window(pages)
        self.assertGreater(reader.call_count,1)
        replay.assert_not_called()
        self.assertFalse(result["backtest_performed"])
        self.assertIsNone(result["result"])
        self.assertEqual(result["dataset"]["gap_counts"],{"missing_exact_archived_options":1})
        self.assertEqual(result["dataset"]["scope"]["first"],self.first.isoformat())

    def test_missing_calendar_dates_are_reported_before_reading_candles(self):
        gaps=[dict(date=(self.first+timedelta(days=i)).isoformat(),reason="reviewed_calendar_unavailable") for i in range(15)]
        with patch.object(long,"_calendar",return_value=(set(),{},gaps)), \
             patch.object(long,"_one_complete_spot_source") as source, \
             patch.object(h,"_automatic_history") as page:
            result=h.run_builder_normal_backtest(self.pool,self.saved,self.scope["first"],self.scope["last"],today=self.today)
        source.assert_not_called();page.assert_not_called()
        self.assertFalse(result["backtest_performed"])
        self.assertEqual(result["dataset"]["gap_counts"],{"reviewed_calendar_unavailable":15})
        self.assertEqual(len(result["dataset"]["gaps"]),12)
