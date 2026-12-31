"""Process scheduler telemetry regressions; no source acquisition or durable cache."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from unittest import TestCase
from gb_backend.ai.prepared_math import (PreparedMath, PreparedBusy, PUBLIC_METHODS,
                                         LATENCY_SAMPLES, background_preparation, _distribution)


class PreparedLatencyTests(TestCase):
    def test_nearest_rank_and_no_samples(self):
        self.assertEqual(_distribution([]), dict(samples=0,p50_ms=None,p95_ms=None,p99_ms=None))
        self.assertEqual(_distribution(range(1,101)),dict(samples=100,p50_ms=50,p95_ms=95,p99_ms=99))

    def test_fixed_domains_bounded_history_private_labels_and_exact_results(self):
        cache=PreparedMath(max_entries=4)
        method=PUBLIC_METHODS[0]
        first=cache.get(method,["fixture source"],lambda:{"answer":7})
        for _ in range(LATENCY_SAMPLES+17):
            self.assertEqual(cache.get(method,["fixture source"],lambda:self.fail("recompute")),first)
        cache.get("PRIVATE_LABEL",{"account":"PRIVATE_SOURCE"},lambda:{"value":"PRIVATE_VALUE"})
        stats=cache.stats()
        self.assertEqual(set(stats["domains"]),set(PUBLIC_METHODS))
        d=stats["domains"][method]
        self.assertEqual((d["requests"],d["warm_hits"],d["cold_leaders"]),
                         (LATENCY_SAMPLES+18,LATENCY_SAMPLES+17,1))
        self.assertEqual((d["warm"]["samples"],d["cold"]["samples"],d["admission"]["samples"]),
                         (LATENCY_SAMPLES,1,LATENCY_SAMPLES))
        self.assertEqual(d["joined_latency"]["samples"],0)
        self.assertIsNone(d["joined_latency"]["p99_ms"])
        for name in ("cold","warm","admission"):
            p=d[name]
            self.assertTrue(0<=p["p50_ms"]<=p["p95_ms"]<=p["p99_ms"])
        for value in ("PRIVATE_LABEL","PRIVATE_SOURCE","PRIVATE_VALUE","fixture source"):
            self.assertNotIn(value,str(stats))
        d["requests"]=0
        self.assertEqual(cache.stats()["domains"][method]["requests"],LATENCY_SAMPLES+18)

    def test_actual_join_rejection_deferral_and_callback_failure(self):
        cache=PreparedMath(max_inflight=1,max_pending=1,wait_seconds=3)
        method,other="chart-sma-v1","scan-configurable-indicator-v1"
        entered,release=Event(),Event()
        def compute():
            entered.set()
            if not release.wait(5):raise RuntimeError("fixture timeout")
            return 41
        with ThreadPoolExecutor(max_workers=2) as ex:
            leader=ex.submit(cache.get,method,[1],compute)
            try:
                self.assertTrue(entered.wait(2))
                follower=ex.submit(cache.get,method,[1],lambda:self.fail("duplicate compute"))
                deadline=monotonic()+1
                while cache.stats()["pending"]!=1 and monotonic()<deadline:sleep(.001)
                self.assertEqual(cache.stats()["pending"],1)
                with self.assertRaises(PreparedBusy):cache.get(other,[2],lambda:self.fail("rejected work ran"))
                with background_preparation(),self.assertRaises(PreparedBusy):
                    cache.get(other,[3],lambda:self.fail("deferred work ran"))
            finally:release.set()
            self.assertEqual(leader.result(3),41)
            self.assertEqual(follower.result(3),41)
        def callback_failure():
            raise ValueError("fixture failure")
        with self.assertRaises(ValueError):cache.get(other,[4],callback_failure)
        # A callback's own PreparedBusy does not mean this scheduler refused admission.
        def callback_busy():
            raise PreparedBusy("callback failed downstream")
        with self.assertRaises(PreparedBusy):cache.get(other,[5],callback_busy)
        d=cache.stats()["domains"]
        self.assertEqual((d[method]["cold_leaders"],d[method]["joined"],d[method]["cold"]["samples"],
                          d[method]["joined_latency"]["samples"]),(1,1,1,1))
        self.assertEqual((d[other]["requests"],d[other]["rejected"],d[other]["deferred"],
                          d[other]["errors"],d[other]["cold_leaders"]),(4,1,1,2,2))
        self.assertEqual(d[other]["admission"]["samples"],4)
        self.assertEqual(d[other]["cold"]["samples"],0)
        self.assertEqual(cache.stats()["running"],0)

    def test_guardian_display_fixed_labels_and_unknowns(self):
        from gb_backend.web.desk.prepared_latency_view import JS
        import subprocess,shutil
        if not shutil.which("node"):self.skipTest("Node required")
        script=r"""
const assert=require('node:assert/strict');
const node=(tag,text='')=>({tag,text,children:[],append(...items){this.children.push(...items);}});
const missing={samples:0,p50_ms:null,p95_ms:null,p99_ms:null};
const out=preparedMathDiagnostics({hit:1,durable_enabled:true,durable_hits:1,durable_writes:2,domains:{
 'daily-metrics-v1':{requests:2,warm_hits:1,cold_leaders:1,joined:0,rejected:0,deferred:0,errors:0,durable_hits:1,durable_writes:2,
 cold:{samples:1,p50_ms:2,p95_ms:2,p99_ms:2},warm:missing,joined_latency:missing,admission:missing},
 'PRIVATE_LABEL':{requests:1,secret:'PRIVATE_VALUE'}}},node);
const text=JSON.stringify(out);
assert.ok(text.includes('Daily summary/risk'));
assert.ok(text.includes('Cold n=1 p50 2 ms'));
assert.ok(text.includes('Warm n=0 p50 — ms'));
assert.ok(text.includes('No durable history'));
assert.ok(text.includes('durable_enabled true')&&text.includes('durable hits 1')&&text.includes('durable writes 2'));
assert.ok(!text.includes('PRIVATE_LABEL')&&!text.includes('PRIVATE_VALUE'));
"""
        run=subprocess.run(["node","-"],input=JS+"\n"+script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
