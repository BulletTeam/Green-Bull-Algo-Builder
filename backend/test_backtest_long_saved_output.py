"""Synthetic output-budget proof using the actual one-pass shared engine.

This 31-calendar-day model intentionally repeats valid basket cases to exceed
the legacy response byte gate. It proves output behavior, not two-year
exchange coverage, chart-archive capacity, or production latency.
"""
from copy import deepcopy
from dataclasses import replace
from datetime import date
from unittest import TestCase
from unittest.mock import patch

import algo_builder as gb
from gb_backend.database import builder_history as history
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
from gb_backend.strategy import backtest_trade_pages as pages
from test_backtest_model_archive import model_fixture, fixture_settings
from test_backtest_model_snapshot import fixtures


class LongSavedOutputTest(TestCase):
    def test_actual_whole_model_legacy_rejects_large_result_long_bounded_trade_view(self):
        previous=gb.BASE_TF
        old_src,old_adv=dict(gb.SRC_CACHE),dict(gb.ADV_CACHE)
        gb.BASE_TF=1
        try:
            model,days,body=model_fixture(False,length=31)
            settings=fixture_settings(body)
            case=settings["cases"][0]
            settings["cases"]=[dict(deepcopy(case),name="Synthetic basket %02d"%i) for i in range(48)]
            settings["general"]["max_trades"]=48
            receipt,binding=fixtures(model,days,body)
            input_policy=LongInputPolicy(calendar_days=31,partition_days=7,max_raw_option_rows=250000,
                max_series=1000,max_source_payload_bytes=128*1024*1024,
                max_typed_payload_bytes=128*1024*1024,max_series_rows=250000)
            policy=LongSavedBacktestPolicy(input=input_policy,max_report_bytes=16*1024*1024,
                max_summary_bytes=4_000_000,max_trades=2048,max_archive_bytes=128*1024*1024,
                max_charts=8192,max_legs_per_trade=8,max_model_payload_bytes=128*1024*1024,max_model_frames=8192)
            receipt=dict(receipt,long_input_policy=policy.receipt()["input"])
            saved=dict(strategy_id=binding["strategy_id"],snapshot_hash=binding["snapshot_hash"],
                       instrument="N50",settings=settings)
            scope=dict(body,instrument="N50")
            expiry_dates={(key[0],gb.day_str(int(day))) for key in model.opt
                          for day in gb.np.unique(model.opt[key][0]//1440)}
            def load():return model,receipt,expiry_dates
            kwargs=dict(today=date(2026,12,6),load_verified_snapshot=load)
            actual=gb.backtest
            evidence=[]
            def evaluate(*args,**options):
                result=actual(*args,**options)
                evidence.append(pages._witness(gb.clean(result),pages.MAX_REPORT_BYTES))
                return result
            retained={}
            def bounded(completed,render_trade):
                # Actual result is too large for the legacy response; bound
                # and verify trade pages without materializing a second full
                # report or claiming a synthetic chart archive was persisted.
                sink={}
                staged=pages.stage_trade_result(completed,lambda d,p:sink.__setitem__(d.ordinal,p),
                    sink.clear,max_trades=policy.max_trades,max_report_bytes=policy.max_report_bytes,
                    max_summary_bytes=policy.max_summary_bytes)
                self.assertGreater(staged.manifest.report_bytes,4_000_000)
                self.assertLessEqual(staged.manifest.report_bytes,policy.max_report_bytes)
                self.assertGreater(staged.manifest.trade_count,0)
                self.assertGreaterEqual(len(staged.manifest.pages),2)
                pages.verify_staged_trade_result(staged,sink.__getitem__)
                summary=pages._decode_summary(staged)
                self.assertNotIn("trades",summary["result"])
                self.assertEqual(pages.read_staged_trade(staged,staged.manifest.report_sha256,0,sink.__getitem__),
                                 completed["result"]["trades"][0])
                self.assertEqual(pages.read_staged_trade(staged,staged.manifest.report_sha256,
                    staged.manifest.trade_count-1,sink.__getitem__),completed["result"]["trades"][-1])
                with self.assertRaises(ValueError):
                    replace(policy,max_report_bytes=4_000_000).validate_report(completed)
                retained.update(report_bytes=staged.manifest.report_bytes,
                    trade_count=staged.manifest.trade_count,trade_page_count=len(staged.manifest.pages),
                    summary=summary)
                return retained
            with patch.object(gb,"backtest",side_effect=evaluate):
                with self.assertRaisesRegex(ValueError,"response budget"):
                    history.run_saved_backtest(None,saved,scope,**kwargs)
                result=history.run_saved_backtest(None,saved,scope,**kwargs,capture_report=True,
                    retain_completed=bounded,long_policy=policy)
            self.assertIs(result,retained)
            self.assertEqual(len(evidence),2)
            self.assertEqual(evidence[0],evidence[1])  # same real one-pass evaluator, no day splitting
            self.assertGreater(evidence[0][1],4_000_000)
        finally:
            gb.BASE_TF=previous
            gb.SRC_CACHE.clear();gb.SRC_CACHE.update(old_src)
            gb.ADV_CACHE.clear();gb.ADV_CACHE.update(old_adv)
