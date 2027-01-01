"""Exact ordered trade pages, model report witness and staging failure tests."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import unittest
import zlib

from gb_backend.strategy.backtest_trade_pages import (
    MAX_REPORT_BYTES, MAX_PAGE_BYTES, MAX_COMPRESSED_PAGE_BYTES,
    read_staged_trade, stage_trade_result, verify_staged_trade_result,
)
from gb_backend.strategy.pg_backtest_reports import canonical
from test_backtest_model_archive import fixture_settings, model_fixture
import algo_builder as gb


def report_of(trades):
    return dict(backtest_performed=True,execution_eligible=False,live_orders_enabled=False,
                strategy_id="model-fixture",snapshot_hash="a"*64,
                result=dict(trades=trades,stats={"all":{"net":123.25}},
                            meta={"locale":"বাংলা","nested":{"trades":[None,-0.0]}}),
                unknown_field={"preserve":[None,"বাংলা",9007199254740993,False,-0.0]})


def hash_value(value):
    return sha256(canonical(value).encode()).hexdigest()


class PrivateSink:
    def __init__(self):
        self.pages={}
        self.staged=None
        self.discards=0
        self.reads=[]

    def stage(self,desc,payload):
        assert self.staged is None
        self.pages[desc.ordinal]=payload

    def discard(self):
        self.discards+=1
        self.pages.clear()
        self.staged=None

    def fetch(self,ordinal):
        self.reads.append(ordinal)
        return self.pages[ordinal]


def build(report,sink,**kw):
    bounds=dict(max_trades=3000,max_page_bytes=MAX_PAGE_BYTES)
    bounds.update(kw)
    sink.staged=stage_trade_result(report,sink.stage,sink.discard,**bounds)
    return sink.staged


class TradeResultPagesTests(unittest.TestCase):
    def test_exact_full_report_bytes_for_different_page_layouts(self):
        trades=[dict(id="same",ordinal=i,date=f"2026-12-{(17-i)%17+1:02}",net=-0.0 if i==3 else i-5.5,
                     legs=[{"entry":"09:20","note":"বাংলা","unknown":None,"volume":9007199254740993}])
                for i in range(22)]
        report=report_of(trades)
        original=canonical(report).encode()
        sizes=[]
        for page_bytes in (600,1300,8192):
            sink=PrivateSink()
            staged=build(report,sink,max_page_bytes=page_bytes)
            m=staged.manifest
            summary=json.loads(staged.summary_json)
            self.assertNotIn("trades",summary["result"])
            self.assertEqual(summary["result"]["meta"],report["result"]["meta"])
            self.assertEqual(m.report_sha256,sha256(original).hexdigest())
            self.assertEqual(m.report_bytes,len(original))
            self.assertEqual(m.trade_list_sha256,hash_value(trades))
            self.assertEqual(m.trade_count,len(trades))
            reconstructed=[]
            for p in m.pages:
                self.assertEqual(p.first_trade,len(reconstructed))
                raw=zlib.decompress(sink.pages[p.ordinal])
                self.assertLessEqual(len(raw),page_bytes)
                self.assertEqual(sha256(raw).hexdigest(),p.raw_sha256)
                reconstructed.extend(json.loads(raw))
            summary["result"]["trades"]=reconstructed
            self.assertEqual(canonical(summary).encode(),original)
            self.assertEqual(verify_staged_trade_result(staged,sink.fetch),m.report_sha256)
            sink.reads.clear()
            self.assertEqual(read_staged_trade(staged,m.report_sha256,10,sink.fetch),trades[10])
            self.assertEqual(len(sink.reads),1)
            self.assertIsNone(read_staged_trade(staged,m.report_sha256,22,sink.fetch))
            with self.assertRaises(ValueError):
                read_staged_trade(staged,"0"*64,10,sink.fetch)
            self.assertEqual(len(sink.reads),1)
            sizes.append(len(m.pages))
        self.assertGreater(sizes[0],sizes[-1])

    def test_page_and_full_report_witness_tamper_fail_closed(self):
        sink=PrivateSink()
        staged=build(report_of([{"note":"a"*20},{"note":"b"*20}]),sink,max_page_bytes=50)
        m=staged.manifest
        p=m.pages[0]
        old=sink.pages[p.ordinal]
        sink.pages[p.ordinal]=old[:-1]+bytes([old[-1]^1])
        with self.assertRaisesRegex(ValueError,"compressed evidence"):
            verify_staged_trade_result(staged,sink.fetch)
        # A self-consistent forged page is still rejected against the
        # independently sealed report/trade-list full canonical witness.
        forged_raw=canonical([{"note":"z"*20}]).encode()
        forged=zlib.compress(forged_raw)
        forged_p=replace(p,raw_sha256=sha256(forged_raw).hexdigest(),
                         compressed_bytes=len(forged),compressed_sha256=sha256(forged).hexdigest())
        sink.pages[p.ordinal]=forged
        altered=replace(staged,manifest=replace(m,pages=(forged_p,*m.pages[1:])))
        with self.assertRaisesRegex(ValueError,"witness mismatch"):
            verify_staged_trade_result(altered,sink.fetch)
        with self.assertRaisesRegex(ValueError,"summary evidence"):
            verify_staged_trade_result(replace(staged,summary_json=staged.summary_json+b" "),sink.fetch)
        malformed=replace(p,first_trade=1)
        with self.assertRaisesRegex(ValueError,"page ordinal"):
            verify_staged_trade_result(replace(staged,manifest=replace(m,pages=(malformed,*m.pages[1:]))),sink.fetch)
        oversized=replace(p,compressed_bytes=MAX_COMPRESSED_PAGE_BYTES+1)
        with self.assertRaisesRegex(ValueError,"page ordinal"):
            verify_staged_trade_result(replace(staged,manifest=replace(m,pages=(oversized,*m.pages[1:]))),sink.fetch)

    def test_partial_sink_or_report_mutation_never_returns_manifest(self):
        for mode in ("sink","mutate","nan","cleanup"):
            with self.subTest(mode=mode):
                report=report_of([dict(note="x"*40,ordinal=i) for i in range(4)])
                sink=PrivateSink()
                base_stage=sink.stage
                def stage(desc,payload):
                    base_stage(desc,payload)
                    if desc.ordinal==1:
                        if mode in ("sink","cleanup"):raise RuntimeError("stage failed")
                        if mode=="mutate":report["result"]["meta"]["changed"]=True
                        if mode=="nan":report["result"]["meta"]["changed"]=float("nan")
                sink.stage=stage
                if mode=="cleanup":
                    def failed_discard():
                        raise RuntimeError("discard failed")
                    sink.discard=failed_discard
                with self.assertRaises((RuntimeError,ValueError)) as failed:
                    build(report,sink,max_page_bytes=100)
                self.assertIsNone(sink.staged)
                if mode=="cleanup":
                    self.assertTrue(any("no complete result" in note for note in failed.exception.__notes__))
                    self.assertTrue(sink.pages)
                else:
                    self.assertEqual(sink.discards,1)
                    self.assertEqual(sink.pages,{})
                with self.assertRaises(ValueError):
                    read_staged_trade(sink.staged,"0"*64,0,sink.fetch)
                self.assertEqual(sink.reads,[])

    def test_bounds_empty_report_and_nonfinite_denial(self):
        sink=PrivateSink()
        staged=build(report_of([]),sink,max_trades=0)
        self.assertEqual(staged.manifest.trade_list_sha256,hash_value([]))
        self.assertEqual(staged.manifest.trade_list_bytes,2)
        self.assertEqual(staged.manifest.pages,())
        self.assertEqual(verify_staged_trade_result(staged,sink.fetch),staged.manifest.report_sha256)
        self.assertIsNone(read_staged_trade(staged,staged.manifest.report_sha256,0,sink.fetch))
        for kwargs in (dict(max_trades=-1),dict(max_page_bytes=MAX_PAGE_BYTES+1),
                       dict(max_report_bytes=MAX_REPORT_BYTES+1),dict(max_summary_bytes=1)):
            with self.assertRaises(ValueError):
                build(report_of([]),PrivateSink(),**kwargs)
        with self.assertRaisesRegex(ValueError,"summary exceeds"):
            build(report_of([{}]),PrivateSink(),max_summary_bytes=20)
        with self.assertRaisesRegex(ValueError,"individual trade"):
            build(report_of([{"note":"x"*200}]),PrivateSink(),max_page_bytes=50)
        with self.assertRaises(ValueError):
            build(report_of([{"net":float("nan")}]),PrivateSink())
        with self.assertRaises(ValueError):
            build(dict(report_of([]),live_orders_enabled=True),PrivateSink())

    def test_many_trades_over_existing_response_gate_serializer_only(self):
        # Serializer stress, not a trading model or route admission claim.
        # Vary records by ordinal; preserve duplicate IDs and exact nested
        # leg identity, UTF-8 notes, amounts and independent order.
        trades=[dict(id="repeat",date=f"2025-01-{i%28+1:02}",ordinal=i,
                     legs=[dict(right="CE",strike=24000+i%13*50,note="বাংলা-"+str(i)+"-"+"x"*1120),
                           dict(right="PE",strike=24000-i%17*50,note="y"*1120)],
                     net=i/100,volume=None) for i in range(2100)]
        report=report_of(trades)
        self.assertGreater(len(json.dumps(report["result"],ensure_ascii=False,allow_nan=False).encode()),4_000_000)
        self.assertLess(len(canonical(report).encode()),MAX_REPORT_BYTES)
        sink=PrivateSink()
        staged=build(report,sink,max_page_bytes=512*1024)
        self.assertLess(staged.manifest.summary_bytes,4000)
        self.assertGreater(len(staged.manifest.pages),5)
        self.assertEqual(verify_staged_trade_result(staged,sink.fetch),hash_value(report))
        self.assertEqual(staged.manifest.trade_count,2100)
        sink.reads.clear()
        for ordinal in (0,1000,2099):
            self.assertEqual(read_staged_trade(staged,staged.manifest.report_sha256,ordinal,sink.fetch),trades[ordinal])
        self.assertEqual(len(sink.reads),3)


class ActualModelTradeResultPagesTests(unittest.TestCase):
    def test_actual_two_case_shared_model_report_and_global_order(self):
        previous=gb.BASE_TF
        old_src,old_adv=dict(gb.SRC_CACHE),dict(gb.ADV_CACHE)
        gb.BASE_TF=1
        try:
            D,days,scope=model_fixture(True)
            settings=fixture_settings(scope)
            settings["general"].update(win_from="10:00",win_to="11:10",max_trades=2)
            case=deepcopy(settings["cases"][0])
            case.update(name="Second independent fixture basket",entry_time="11:00")
            settings["cases"].append(case)
            result=gb.clean(gb.backtest(D,settings))
            self.assertEqual(len(result["trades"]),2*len(days))
            self.assertTrue(all(len(t["legs"])==4 for t in result["trades"]))
            self.assertNotEqual(result["stats"]["all"]["net"],0)
            self.assertTrue(all(v==0 for v in result["meta"]["skipped"].values()))
            result["report"]=gb.backtest_job_report(D,settings,{"inst":"N50"},result)
            report=dict(report_of(result["trades"]),result=result)
            sink=PrivateSink()
            staged=build(report,sink,max_page_bytes=16*1024)
            m=staged.manifest
            self.assertGreater(len(m.pages),1)
            self.assertEqual(verify_staged_trade_result(staged,sink.fetch),hash_value(report))
            actual=json.loads(staged.summary_json)
            actual["result"]["trades"]=[trade for page in m.pages
                                       for trade in json.loads(zlib.decompress(sink.pages[page.ordinal]))]
            self.assertEqual(canonical(actual),canonical(report))
            self.assertEqual(read_staged_trade(staged,m.report_sha256,len(days),sink.fetch),result["trades"][len(days)])
        finally:
            gb.BASE_TF=previous
            gb.SRC_CACHE.clear();gb.SRC_CACHE.update(old_src)
            gb.ADV_CACHE.clear();gb.ADV_CACHE.update(old_adv)


if __name__=="__main__":
    unittest.main()
