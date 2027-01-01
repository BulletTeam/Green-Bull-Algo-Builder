"""Staged chart-page prerequisite: actual model and failure/identity parity."""
from dataclasses import replace
from hashlib import sha256
from unittest import TestCase, main
import json
import zlib

from gb_backend.strategy.backtest_chart_pages import (
    MAX_PAGE_BYTES, MAX_COMPRESSED_PAGE_BYTES, ChartPageManifest, read_staged_chart, stage_chart_pages,
)
from gb_backend.strategy.pg_backtest_reports import canonical
from test_backtest_model_archive import fixture_settings, model_fixture
import algo_builder as gb


def witness(value):
    return sha256(canonical(value).encode()).hexdigest()


def report_of(trades):
    return dict(backtest_performed=True, execution_eligible=False,
                live_orders_enabled=False, result=dict(trades=trades))


class PrivateSink:
    """Only a test staging sink; there is no production writer integration."""
    def __init__(self):
        self.pages = {}
        self.discards = 0
        self.manifest = None
        self.reads = []

    def stage(self, descriptor, payload):
        self.pages[descriptor.ordinal] = payload
        # Nothing is authoritative while only partial pages exist.
        assert self.manifest is None

    def discard(self):
        self.discards += 1
        self.pages.clear()
        self.manifest = None

    def fetch(self, ordinal):
        self.reads.append(ordinal)
        return self.pages[ordinal]


def build(report, render, sink, **kw):
    budgets = dict(max_archive_bytes=16*1024*1024, max_charts=500,
                   max_legs_per_trade=20, max_page_bytes=MAX_PAGE_BYTES)
    budgets.update(kw)
    # Only after a complete return could an external authorized store commit.
    sink.manifest = stage_chart_pages(report, render, sink.stage, sink.discard, **budgets)
    return sink.manifest


class ChartPageIdentityTests(TestCase):
    def test_lexicographic_trade_leg_identity_and_single_page_read(self):
        trades = [dict(number=i) for i in range(12)]
        trades[1] = dict(number=1, basket=True, legs=[dict(number=j) for j in range(12)])
        report = report_of(trades)
        def render(trade):
            count = len(trade["legs"]) if trade.get("basket") else 1
            return {f"0:{j}":dict(value=trade["number"],leg=j,text="বাংলা",state="unavailable")
                    for j in range(count)}
        expected = {f"{i}:{key.split(':')[1]}":v for i,trade in enumerate(trades)
                    for key,v in render(trade).items()}
        manifests = []
        for budget in (130,250,4096):
            sink = PrivateSink()
            m = build(report, render, sink, max_page_bytes=budget)
            self.assertIsInstance(m,ChartPageManifest)
            self.assertEqual(m.report_sha256,witness(report))
            self.assertEqual(m.chart_map_sha256,witness(expected))
            self.assertEqual(m.chart_map_bytes,len(canonical(expected).encode()))
            self.assertEqual(m.chart_count,len(expected))
            self.assertEqual([key for p in m.pages for key in p.keys],sorted(expected))
            actual = {}
            for p in m.pages:
                self.assertLessEqual(p.raw_bytes,budget)
                raw=zlib.decompress(sink.pages[p.ordinal])
                self.assertEqual(sha256(raw).hexdigest(),p.raw_sha256)
                actual.update(json.loads(raw))
            self.assertEqual(actual,expected)
            self.assertEqual(read_staged_chart(m,m.report_sha256,1,10,sink.fetch),expected["1:10"])
            self.assertEqual(len(sink.reads),1)
            self.assertIsNone(read_staged_chart(m,m.report_sha256,1,19,sink.fetch))
            self.assertEqual(len(sink.reads),1)
            with self.assertRaises(ValueError):
                read_staged_chart(m,"0"*64,1,10,sink.fetch)
            self.assertEqual(len(sink.reads),1)
            page=next(p for p in m.pages if "1:10" in p.keys)
            data=sink.pages[page.ordinal]
            sink.pages[page.ordinal]=data[:-1]+bytes([data[-1]^1])
            with self.assertRaisesRegex(ValueError,"compressed evidence"):
                read_staged_chart(m,m.report_sha256,1,10,sink.fetch)
            with self.assertRaisesRegex(ValueError,"manifest totals"):
                read_staged_chart(replace(m,chart_count=0),m.report_sha256,1,10,sink.fetch)
            # Even a matching compressed checksum cannot expand beyond
            # the attested raw frame or sneak in trailing members.
            forged=zlib.compress(b"x"*(page.raw_bytes+1))
            forged_page=replace(page,compressed_bytes=len(forged),compressed_sha256=sha256(forged).hexdigest())
            forged_manifest=replace(m,pages=tuple(forged_page if p.ordinal==page.ordinal else p for p in m.pages))
            sink.pages[page.ordinal]=forged
            with self.assertRaisesRegex(ValueError,"raw evidence"):
                read_staged_chart(forged_manifest,m.report_sha256,1,10,sink.fetch)
            oversized=replace(page,compressed_bytes=MAX_COMPRESSED_PAGE_BYTES+1)
            oversized_manifest=replace(m,pages=tuple(oversized if p.ordinal==page.ordinal else p for p in m.pages))
            with self.assertRaisesRegex(ValueError,"page descriptor"):
                read_staged_chart(oversized_manifest,m.report_sha256,1,10,sink.fetch)
            manifests.append(m)
        self.assertEqual(len({m.chart_map_sha256 for m in manifests}),1)
        self.assertGreater(len(manifests[0].pages),len(manifests[-1].pages))

    def test_no_complete_manifest_on_renderer_sink_or_report_failure(self):
        def report():
            return report_of([dict(number=i) for i in range(4)])
        def rendered(trade):
            return {"0:0":dict(text="x"*40,number=trade["number"])}
        for failure in ("render","keys","sink","changed","aggregate"):
            with self.subTest(failure=failure):
                body=report()
                sink=PrivateSink()
                original_stage=sink.stage
                def render(trade):
                    if trade["number"]==3:
                        if failure=="render":raise RuntimeError("render failed")
                        if failure=="keys":return {"9:0":{}}
                        if failure=="changed":body["result"]["unexpected"]=True
                    return rendered(trade)
                def stage(desc,payload):
                    original_stage(desc,payload)
                    if failure=="sink" and desc.ordinal==1:
                        raise RuntimeError("partially staged sink failure")
                sink.stage=stage
                kwargs={"max_archive_bytes":150} if failure=="aggregate" else {}
                with self.assertRaises((RuntimeError,ValueError)):
                    build(body,render,sink,max_page_bytes=100,**kwargs)
                self.assertEqual(sink.discards,1)
                self.assertEqual(sink.pages,{})
                self.assertIsNone(sink.manifest)
                with self.assertRaises(ValueError):
                    read_staged_chart(sink.manifest,witness(body),0,0,sink.fetch)
                self.assertEqual(sink.reads,[])

    def test_failed_discard_cannot_return_a_completed_manifest(self):
        body=report_of([{},{}])
        sink=PrivateSink()
        original_stage=sink.stage
        def failing_stage(desc,payload):
            original_stage(desc,payload)
            raise RuntimeError("stage failed")
        def failing_discard():
            raise RuntimeError("discard failed")
        sink.stage=failing_stage
        sink.discard=failing_discard
        with self.assertRaisesRegex(RuntimeError,"stage failed") as failed:
            build(body,lambda _: {"0:0":{"x":"x"*40}},sink,max_page_bytes=80)
        self.assertTrue(any("no complete manifest" in note for note in failed.exception.__notes__))
        self.assertTrue(sink.pages)  # residue stays private; no final result.
        self.assertIsNone(sink.manifest)
        with self.assertRaises(ValueError):
            read_staged_chart(sink.manifest,witness(body),0,0,sink.fetch)

    def test_explicit_budgets_and_empty_model(self):
        body=report_of([])
        sink=PrivateSink()
        m=build(body,lambda trade:self.fail("no trades"),sink,max_charts=0)
        self.assertEqual(m.chart_map_sha256,witness({}))
        self.assertEqual(m.chart_map_bytes,2)
        self.assertEqual(m.chart_count,0)
        self.assertEqual(m.pages,())
        self.assertIsNone(read_staged_chart(m,m.report_sha256,0,0,sink.fetch))
        for bad in (dict(max_page_bytes=MAX_PAGE_BYTES+1),dict(max_archive_bytes=1),
                    dict(max_charts=-1),dict(max_legs_per_trade=False)):
            with self.assertRaises(ValueError):
                build(body,lambda _: {},PrivateSink(),**bad)
        with self.assertRaises(ValueError):
            build(dict(body,live_orders_enabled=True),lambda _: {},PrivateSink())
        with self.assertRaisesRegex(ValueError,"leg staging budget"):
            build(report_of([dict(basket=True,legs=[{},{}])]),lambda _: {},PrivateSink(),max_legs_per_trade=1)
        with self.assertRaisesRegex(ValueError,"individual chart"):
            build(report_of([{}]),lambda _: {"0:0":{"x":"long"*100}},PrivateSink(),max_page_bytes=50)


class ActualModelChartPagesTest(TestCase):
    def test_exact_existing_completed_chart_map_and_model_report(self):
        previous=gb.BASE_TF
        old_src,old_adv=dict(gb.SRC_CACHE),dict(gb.ADV_CACHE)
        gb.BASE_TF=1
        try:
            D,days,scope=model_fixture(True)
            settings=fixture_settings(scope)
            result=gb.clean(gb.backtest(D,settings))
            self.assertEqual(len(result["trades"]),len(days))
            self.assertNotEqual(result["stats"]["all"]["net"],0)
            self.assertTrue(all(len(t["legs"])==4 for t in result["trades"]))
            self.assertTrue(all(x==0 for x in result["meta"]["skipped"].values()))
            result["report"]=gb.backtest_job_report(D,settings,{"inst":"N50"},result)
            report=report_of(result["trades"])
            report["result"]=result
            original=gb.completed_backtest_charts(D,settings,result)
            sink=PrivateSink()
            m=build(report,lambda trade:gb.completed_backtest_charts(D,settings,dict(trades=[trade])),
                    sink,max_page_bytes=1024*1024)
            self.assertEqual(m.report_sha256,witness(report))
            self.assertEqual(m.chart_map_sha256,witness(original))
            self.assertEqual(m.chart_map_bytes,len(canonical(original).encode()))
            self.assertEqual(m.chart_count,len(days)*4)
            self.assertGreater(len(m.pages),1)
            actual={}
            for page in m.pages:
                actual.update(json.loads(zlib.decompress(sink.pages[page.ordinal])))
            self.assertEqual(actual,original)
            self.assertTrue(all(c.get("spot") and c.get("prem") for c in actual.values()))
            self.assertEqual(read_staged_chart(m,m.report_sha256,len(days)-1,3,sink.fetch),
                             original[f"{len(days)-1}:3"])
        finally:
            gb.BASE_TF=previous
            gb.SRC_CACHE.clear();gb.SRC_CACHE.update(old_src)
            gb.ADV_CACHE.clear();gb.ADV_CACHE.update(old_adv)


if __name__=="__main__":
    main()
