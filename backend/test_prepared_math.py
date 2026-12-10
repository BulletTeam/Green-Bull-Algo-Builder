from concurrent.futures import ThreadPoolExecutor
from threading import Event, Thread
from unittest import TestCase
from gb_backend.ai.prepared_math import PreparedMath

class PreparedMathTests(TestCase):
    def test_source_revision_method_and_copy_isolation(self):
        c=PreparedMath(max_bytes=1024,max_entries=2)
        rows=[{"close":"100","fetched_at":"A"}]
        one=c.get("v1",rows,lambda:{"value":[1]})
        one["value"].append(2)
        self.assertEqual(c.get("v1",rows,lambda:self.fail("recomputed")),{"value":[1]})
        rows[0]["fetched_at"]="B"
        self.assertEqual(c.get("v1",rows,lambda:{"value":[3]}),{"value":[3]})
        self.assertEqual(c.get("v2",rows,lambda:{"value":[4]}),{"value":[4]})
        self.assertEqual(c.stats()["evicted"],1)
        self.assertLessEqual(c.stats()["bytes"],1024)

    def test_singleflight_failure_and_retry(self):
        c=PreparedMath()
        started=Event();release=Event()
        def compute():
            started.set()
            if not release.wait(5):raise RuntimeError("test timeout")
            return {"ok":True}
        with ThreadPoolExecutor(max_workers=2) as executor:
            leader=executor.submit(c.get,"m",[1],compute)
            self.assertTrue(started.wait(3))
            follower=executor.submit(c.get,"m",[1],lambda:self.fail("duplicate compute"))
            release.set()
            self.assertEqual(leader.result(timeout=5),follower.result(timeout=5))
        self.assertEqual(c.stats()["miss"],1)
        self.assertEqual(c.stats()["hit"]+c.stats()["joined"],1)
        def fail():raise ValueError("failure")
        with self.assertRaises(ValueError):c.get("fail",[],fail)
        self.assertEqual(c.get("fail",[],lambda:{"ok":False}),{"ok":False})
        self.assertEqual(c.stats()["inflight"],0)
    def test_cache_budget_requires_positive_integers(self):
        for name in ("max_bytes","max_entries","max_inflight"):
            for value in (True,1.5,0,-1,float("inf")):
                with self.subTest(name=name,value=value),self.assertRaises(ValueError):
                    PreparedMath(**{name:value})

    def test_recursive_calculation_fails_without_blocking_and_can_retry(self):
        for budget in (64,1024):
            cache=PreparedMath(max_bytes=budget)
            for source in ([],["x"*128]):
                errors=[];done=Event()
                def run():
                    try:cache.get("cycle",source,lambda:cache.get("cycle",source,lambda:1))
                    except Exception as exc:errors.append(exc)
                    finally:done.set()
                worker=Thread(target=run,daemon=True);worker.start()
                self.assertTrue(done.wait(1),"recursive calculation deadlocked")
                self.assertEqual(len(errors),1)
                self.assertIsInstance(errors[0],ValueError)
                self.assertEqual(cache.get("cycle",source,lambda:2),2)
                self.assertEqual(cache.stats()["inflight"],0)

    def test_nested_uncontended_calculation_and_contended_flight(self):
        cache=PreparedMath()
        self.assertEqual(cache.get("outer",[],lambda:cache.get("inner",[],lambda:3)),3)
        entered=Event();release=Event();done=Event();errors=[]
        def inner():
            entered.set()
            if not release.wait(3):raise RuntimeError("test timeout")
            return 4
        leader=Thread(target=lambda:cache.get("busy",[],inner),daemon=True);leader.start()
        self.assertTrue(entered.wait(1))
        def nested():
            try:cache.get("nested",[],lambda:cache.get("busy",[],lambda:9))
            except Exception as exc:errors.append(exc)
            finally:done.set()
        worker=Thread(target=nested,daemon=True);worker.start()
        try:
            self.assertTrue(done.wait(1),"nested calculation joined a contended flight")
            self.assertEqual(len(errors),1)
            self.assertIsInstance(errors[0],ValueError)
        finally:
            release.set();leader.join(3);worker.join(3)
        self.assertEqual(cache.get("nested",[],lambda:cache.get("busy",[],lambda:9)),4)
        self.assertEqual(cache.stats()["inflight"],0)

    def test_oversize_not_cached(self):
        c=PreparedMath(max_bytes=64)
        c.get("m",[],lambda:{"data":"a"*128})
        self.assertEqual(c.stats()["entries"],0)
        self.assertEqual(c.stats()["bytes"],0)

    def test_oversize_source_preserves_copy_and_validation_contract(self):
        cache=PreparedMath(max_bytes=64)
        source=["x"*128]
        original={"values":(1,2)}
        value=cache.get("m",source,lambda:original)
        self.assertEqual(value,{"values":[1,2]})
        value["values"].append(3)
        self.assertEqual(original,{"values":(1,2)})
        for invalid in (float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                cache.get("invalid",source,lambda:invalid)
        self.assertEqual(cache.stats()["entries"],0)
        self.assertEqual(cache.stats()["inflight"],0)
        self.assertEqual(cache.stats()["bypassed"],3)

    def test_lru_warm_switch_reuses_exact_version_and_evicts_least_recent(self):
        cache=PreparedMath(max_bytes=1024,max_entries=2,max_inflight=1)
        calls=[]
        def request(symbol,when="2026-01-01"):
            source=dict(symbol=symbol,observed_at=when,scope="public-history")
            return cache.get("chart-v2",source,lambda:(calls.append((symbol,when)) or {"bars":[symbol]}))
        request("FIRST");request("SECOND")
        warmed=request("FIRST");warmed["bars"].clear()
        request("THIRD")
        self.assertEqual(request("FIRST")["bars"],["FIRST"])
        self.assertEqual(calls,[("FIRST","2026-01-01"),("SECOND","2026-01-01"),("THIRD","2026-01-01")])
        request("FIRST","2026-01-02")
        self.assertEqual(calls[-1],("FIRST","2026-01-02"))
        stats=cache.stats()
        self.assertEqual(stats["entries"],2)
        self.assertEqual(stats["evicted"],2)
        self.assertLessEqual(stats["bytes"],1024)
        self.assertEqual(stats["inflight"],0)
