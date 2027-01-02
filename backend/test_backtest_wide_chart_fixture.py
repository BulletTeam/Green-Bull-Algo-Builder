"""Explicit wide synthetic chart budget; ordinary CI never renders 282MB."""
from dataclasses import replace
from hashlib import sha256
import json
import unittest
import zlib

from gb_backend.strategy import backtest_chart_pages as charts
from gb_backend.strategy import long_backtest_worker_capacity as capacity
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from gb_backend.strategy.backtest_long_saved_policy import (
    LongSavedBacktestPolicy,MAX_INTERNAL_CHART_ARCHIVE_BYTES,
    WIDE_CHART_FIXTURE_PROFILE,WIDE_CHART_FIXTURE_MEASURED_RAW,
    WIDE_CHART_FIXTURE_RAW_LIMIT,WIDE_CHART_FIXTURE_PACKED_LIMIT,
    WIDE_CHART_FIXTURE_PAGE_LIMIT,
)


def policy():
    return LongSavedBacktestPolicy(
        LongInputPolicy(732,7,6000000,1600,512*1024*1024,128*1024*1024,732*375),
        16*1024*1024,4000000,523,MAX_INTERNAL_CHART_ARCHIVE_BYTES,2092,4,1024*1024,16)


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),
                      allow_nan=False).encode()


class WideChartFixtureTests(unittest.TestCase):
    def test_exact_explicit_profile_and_legacy_receipt(self):
        ordinary=policy()
        receipt=ordinary.receipt()
        self.assertNotIn("wide_chart_fixture_profile",receipt)
        self.assertEqual(ordinary.chart_stage_limits(),{})
        self.assertEqual(LongSavedBacktestPolicy(
            input=LongInputPolicy(**receipt["input"]),
            **{k:v for k,v in receipt.items() if k!="input"}).receipt(),receipt)
        self.assertGreater(WIDE_CHART_FIXTURE_MEASURED_RAW,MAX_INTERNAL_CHART_ARCHIVE_BYTES)
        self.assertGreaterEqual(WIDE_CHART_FIXTURE_RAW_LIMIT,WIDE_CHART_FIXTURE_MEASURED_RAW)
        self.assertLess(WIDE_CHART_FIXTURE_RAW_LIMIT-WIDE_CHART_FIXTURE_MEASURED_RAW,1024*1024)
        with self.assertRaises(ValueError):
            replace(ordinary,max_archive_bytes=WIDE_CHART_FIXTURE_RAW_LIMIT)
        wide=replace(ordinary,max_archive_bytes=WIDE_CHART_FIXTURE_RAW_LIMIT,
                     wide_chart_fixture_profile=WIDE_CHART_FIXTURE_PROFILE)
        self.assertEqual(wide.chart_stage_limits(),dict(
            max_packed_bytes=WIDE_CHART_FIXTURE_PACKED_LIMIT,max_pages=WIDE_CHART_FIXTURE_PAGE_LIMIT))
        wr=wide.receipt()
        self.assertEqual(wr["wide_chart_fixture_profile"],WIDE_CHART_FIXTURE_PROFILE)
        self.assertEqual(LongSavedBacktestPolicy(
            input=LongInputPolicy(**wr["input"]),
            **{k:v for k,v in wr.items() if k!="input"}),wide)
        for change in (dict(wide_chart_fixture_profile="user-defined"),
                       dict(wide_chart_fixture_profile=True),
                       dict(max_archive_bytes=WIDE_CHART_FIXTURE_RAW_LIMIT+1),
                       dict(max_trades=524),dict(max_charts=2093),dict(max_legs_per_trade=5),
                       dict(input=replace(wide.input,calendar_days=35,
                                          max_series_rows=35*375))):
            with self.subTest(change=change),self.assertRaises(ValueError):
                replace(wide,**change)

    def test_wide_fixture_cannot_admit_actual_worker_even_matching_hash(self):
        wide=replace(policy(),max_archive_bytes=WIDE_CHART_FIXTURE_RAW_LIMIT,
                     wide_chart_fixture_profile=WIDE_CHART_FIXTURE_PROFILE)
        # Invented numbers only exercise pure guard rejection; no resource or
        # actual PG benchmark is claimed by this test.
        q=capacity.ColdProfile(engine_sha256="a"*64,
            policy_sha256=sha256(capacity._canonical(wide.receipt())).hexdigest(),
            profile_version=1,actual_disposable_pg=True,completed=True,
            single_engine_evaluation=True,fixture_kind="synthetic",
            calendar_days=732,option_rows=6_000_000,series=1600,
            max_series_rows=732*375,source_payload_bytes=1000,typed_payload_bytes=1000,
            model_frames=2,model_payload_bytes=1000,
            report_archive_bytes=WIDE_CHART_FIXTURE_MEASURED_RAW,
            report_packed_bytes=72_488_209,peak_rss_bytes=100*1024*1024,
            local_disk_growth_bytes=10*1024*1024,core_disk_growth_bytes=100*1024*1024,
            wall_millis=10000,cpu_millis=5000)
        mb=1024*1024
        limits=capacity.CapacityLimits(q.digest(),128*mb,16*mb,128*mb,15000,8000,
                                       64*mb,32*mb,64*mb,750,250)
        sample=capacity.CapacitySample(512*mb,1024*mb,1024*mb,False,2000,100)
        with self.assertRaisesRegex(ValueError,"disposable wide chart fixture"):
            capacity.admit(q,limits,sample,wide,"a"*64)

    def test_independent_raw_packed_page_limits_preserve_exact_all_charts(self):
        trades=[dict(number=i) for i in range(7)]
        report=dict(backtest_performed=True,execution_eligible=False,live_orders_enabled=False,
                    result=dict(trades=trades))
        def render(t):
            return {"0:0":dict(number=t["number"],text="বাংলা"*8)}
        expected={f"{i}:0":render(t)["0:0"] for i,t in enumerate(trades)}
        staged={}
        seen=[]
        discards=[]
        def put(desc,payload):
            staged[desc.ordinal]=payload
            seen.append(desc.ordinal)
        def discard():
            staged.clear()
            discards.append(True)
        original=charts.stage_chart_pages(report,render,put,discard,max_archive_bytes=10000,
                  max_charts=7,max_legs_per_trade=1,max_page_bytes=160)
        self.assertGreater(len(original.pages),1)
        self.assertEqual(original.chart_map_bytes,len(canonical(expected)))
        self.assertEqual(original.chart_map_sha256,sha256(canonical(expected)).hexdigest())
        self.assertEqual(original.report_sha256,sha256(canonical(report)).hexdigest())
        exact=dict(max_archive_bytes=original.chart_map_bytes,
            max_packed_bytes=sum(p.compressed_bytes for p in original.pages),max_pages=len(original.pages))
        staged.clear()
        seen.clear()
        same=charts.stage_chart_pages(report,render,put,discard,
              max_charts=7,max_legs_per_trade=1,max_page_bytes=160,**exact)
        charts.validate_chart_archive_budget(same,**exact)
        self.assertEqual(same,original)
        self.assertEqual([key for p in same.pages for key in p.keys],sorted(expected))
        self.assertEqual({k:v for p in same.pages for k,v in json.loads(
            zlib.decompress(staged[p.ordinal])).items()},expected)
        self.assertEqual(discards,[])
        for key,needle in (("max_archive_bytes","aggregate"),("max_packed_bytes","packed"),
                           ("max_pages","page count")):
            bad=dict(exact)
            bad[key]-=1
            staged.clear()
            seen.clear()
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError,needle):
                    charts.stage_chart_pages(report,render,put,discard,max_charts=7,
                        max_legs_per_trade=1,max_page_bytes=160,**bad)
                self.assertTrue(seen)  # failed after private partial staging
                self.assertEqual(staged,{})
                with self.assertRaises(ValueError):
                    charts.validate_chart_archive_budget(same,**bad)
        self.assertEqual(len(discards),3)


if __name__=="__main__":
    unittest.main()
