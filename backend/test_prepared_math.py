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

    def test_idle_recovery_preserves_cache_on_denial_or_failed_commit(self):
        c=PreparedMath()
        c.get("m",[1],lambda:1)
        before=c.stats()
        def deny(*_):raise PermissionError()
        def fail(outcome,apply):
            self.assertEqual(outcome,"recovered")
            apply()
            raise RuntimeError("commit failed")
        for callback in (deny,fail):
            with self.assertRaises((PermissionError,RuntimeError)):
                c.invalidate_idle(callback)
            self.assertEqual(c.stats(),before)
        self.assertEqual(c.invalidate_idle(lambda outcome,apply:apply()),"recovered")
        self.assertEqual(c.stats()["entries"],0)
        self.assertEqual(c.get("m",[1],lambda:2),2)

    def test_busy_recovery_does_not_cancel_or_invalidate(self):
        c=PreparedMath();c.get("cached",[],lambda:1)
        entered=Event();release=Event()
        def compute():
            entered.set();release.wait(5);return 2
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(c.get,"busy",[],compute)
            self.assertTrue(entered.wait(1))
            try:
                self.assertEqual(c.invalidate_idle(lambda outcome,apply:apply()),"busy")
                self.assertEqual(c.stats()["entries"],1)
            finally:release.set()
            self.assertEqual(pending.result(timeout=5),2)
        self.assertEqual(c.stats()["entries"],2)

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

    def test_saturated_budget_never_executes_untracked_work(self):
        from gb_backend.ai.prepared_math import PreparedBusy, background_preparation
        cache=PreparedMath(max_bytes=64,max_inflight=1,max_pending=1,wait_seconds=.15)
        entered=Event();release=Event()
        def slow():
            entered.set()
            if not release.wait(5):raise RuntimeError("fixture timeout")
            return 1
        with ThreadPoolExecutor(max_workers=2) as ex:
            leader=ex.submit(cache.get,"a",[],slow)
            try:
                self.assertTrue(entered.wait(2))
                follower=ex.submit(cache.get,"a",[],lambda:self.fail("duplicate compute"))
                from time import monotonic,sleep
                deadline=monotonic()+1
                while cache.stats()["pending"]!=1 and monotonic()<deadline:sleep(.001)
                self.assertEqual(cache.stats()["pending"],1)
                # Oversize input must not bypass admission.
                with self.assertRaises(PreparedBusy):cache.get("b",["x"*128],lambda:self.fail("unbounded computation"))
                with background_preparation(),self.assertRaises(PreparedBusy):
                    cache.get("c",[],lambda:self.fail("background bypass"))
                with self.assertRaises(PreparedBusy):follower.result(timeout=2)
                self.assertEqual(cache.stats()["running"],1)
            finally:release.set()
            self.assertEqual(leader.result(timeout=2),1)
        self.assertEqual(cache.stats()["running"],0)
        self.assertEqual(cache.stats()["pending"],0)
        self.assertEqual(cache.get("b",["x"*128],lambda:2),2)

    def test_background_reserves_foreground_capacity(self):
        from gb_backend.ai.prepared_math import PreparedBusy,background_preparation
        cache=PreparedMath(max_inflight=2)
        entered=Event();release=Event()
        def work():
            with background_preparation():
                return cache.get("warm",[],lambda:(entered.set(),release.wait(5),1)[-1])
        with ThreadPoolExecutor(max_workers=2) as ex:
            leader=ex.submit(work)
            try:
                self.assertTrue(entered.wait(2))
                with background_preparation(),self.assertRaises(PreparedBusy):
                    cache.get("other",[],lambda:self.fail("consumed foreground reserve"))
                self.assertEqual(cache.get("foreground",[],lambda:7),7)
                self.assertEqual(cache.stats()["peak_running"],2)
            finally:release.set()
            self.assertEqual(leader.result(timeout=2),1)

    def test_warm_decode_releases_shared_lock_and_bounds_busy_readers(self):
        from unittest.mock import patch
        from gb_backend.ai import prepared_math as module
        from gb_backend.ai.prepared_math import PreparedBusy, background_preparation, PUBLIC_METHODS

        c = PreparedMath(max_inflight=2, max_pending=2)
        first, second, third = PUBLIC_METHODS[:3]
        a, b = {"domain": ["one"]}, {"domain": ["two"]}
        self.assertEqual(c.get(first, [1], lambda: a), a)
        self.assertEqual(c.get(second, [2], lambda: b), b)
        raw_a, raw_b = c.encode(a), c.encode(b)
        entered_a, entered_b, release = Event(), Event(), Event()
        original_loads = module.json.loads

        def controlled_loads(raw, *args, **kwargs):
            if raw == raw_a or raw == raw_b:
                (entered_a if raw == raw_a else entered_b).set()
                if not release.wait(5):
                    raise RuntimeError("warm decoder fixture timed out")
            return original_loads(raw, *args, **kwargs)

        with patch.object(module.json, "loads", side_effect=controlled_loads):
            with ThreadPoolExecutor(max_workers=3) as pool:
                reader_a = pool.submit(c.get, first, [1], lambda: self.fail("recomputed warm A"))
                try:
                    self.assertTrue(entered_a.wait(2))
                    # Another chart/scanner domain must not wait for the first
                    # result's JSON decode under the shared scheduler mutex.
                    reader_b = pool.submit(c.get, second, [2], lambda: self.fail("recomputed warm B"))
                    self.assertTrue(entered_b.wait(2), "warm decoder held scheduler mutex")
                    cold = pool.submit(c.get, third, [3], lambda: {"cold": True})
                    self.assertEqual(cold.result(timeout=2), {"cold": True})
                    with self.assertRaises(PreparedBusy):
                        c.get(first, [1], lambda: self.fail("reader budget bypass"))
                    with background_preparation(), self.assertRaises(PreparedBusy):
                        c.get(second, [2], lambda: self.fail("background reader budget bypass"))
                    stats = c.stats()
                    self.assertEqual((stats["warm_readers"], stats["peak_warm_readers"]), (2, 2))
                    self.assertEqual((stats["rejected"], stats["deferred"]), (1, 1))
                    # New Main's durable store switch is also a startup-only
                    # mutation; never reconfigure it during a warm read.
                    with self.assertRaises(PreparedBusy):
                        c.set_public_store(None)
                    self.assertEqual(c.invalidate_idle(lambda outcome, apply: apply()), "busy")
                    self.assertEqual(c.stats()["entries"], 3)
                finally:
                    release.set()
                first_copy = reader_a.result(timeout=2)
                self.assertEqual(reader_b.result(timeout=2), b)
                first_copy["domain"].append("local edit")
        stats = c.stats()
        self.assertEqual((stats["warm_readers"], stats["running"], stats["inflight"]), (0, 0, 0))
        self.assertEqual((stats["hit"], stats["miss"]), (2, 3))
        for domain in (first, second):
            self.assertEqual(stats["domains"][domain]["warm_hits"], 1)
        self.assertEqual(c.get(first, [1], lambda: self.fail("cache lost")), a)
        with patch.object(module.json, "loads", side_effect=ValueError("decode failure")):
            with self.assertRaisesRegex(ValueError, "decode failure"):
                c.get(first, [1], lambda: self.fail("cache lost"))
        self.assertEqual(c.stats()["warm_readers"], 0, "failed decode leaked warm slot")
        self.assertEqual(c.invalidate_idle(lambda outcome, apply: apply()), "recovered")

    def test_source_fingerprint_has_foreground_reserve_and_busy_recovery_fence(self):
        from unittest.mock import patch
        from gb_backend.ai.prepared_math import PreparedBusy, background_preparation, PUBLIC_METHODS
        c=PreparedMath(max_inflight=2)
        first,second,third=PUBLIC_METHODS[:3]
        entered_a,entered_b,release=Event(),Event(),Event()
        original=c.key
        seen=[]
        def blocked(method,source):
            seen.append((method,source))
            if source in ([1],[2]):
                (entered_a if source==[1] else entered_b).set()
                if not release.wait(5):raise RuntimeError("fingerprint fixture timeout")
            return original(method,source)
        def background():
            with background_preparation():
                return c.get(first,[1],lambda:1)
        with patch.object(c,"key",side_effect=blocked),ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(background)
            try:
                self.assertTrue(entered_a.wait(2))
                with background_preparation(),self.assertRaises(PreparedBusy):
                    c.get(third,[3],lambda:self.fail("background exceeded fingerprint reserve"))
                b=pool.submit(c.get,second,[2],lambda:2)
                self.assertTrue(entered_b.wait(2),"foreground could not enter reserved fingerprint slot")
                with self.assertRaises(PreparedBusy):
                    c.get(third,[4],lambda:self.fail("foreground exceeded fingerprint limit"))
                self.assertEqual(seen,[(first,[1]),(second,[2])])
                stats=c.stats()
                self.assertEqual((stats["fingerprinting"],stats["peak_fingerprinting"]),(2,2))
                self.assertEqual((stats["running"],stats["warm_readers"]),(0,0))
                self.assertEqual((stats["domains"][third]["deferred"],stats["domains"][third]["rejected"]),(1,1))
                self.assertEqual(c.invalidate_idle(lambda outcome,apply:apply()),"busy")
                with self.assertRaises(PreparedBusy):c.set_public_store(None)
            finally:release.set()
            self.assertEqual(a.result(timeout=3),1)
            self.assertEqual(b.result(timeout=3),2)
        self.assertEqual(c.stats()["fingerprinting"],0)
        with patch.object(c,"key",side_effect=ValueError("bad source")):
            with self.assertRaisesRegex(ValueError,"bad source"):c.get(third,[5],lambda:3)
        self.assertEqual(c.stats()["fingerprinting"],0)
        self.assertEqual(c.get(third,[5],lambda:3),3)
        self.assertEqual(c.invalidate_idle(lambda outcome,apply:apply()),"recovered")

    def test_nested_fingerprint_never_waits_on_another_source(self):
        from unittest.mock import patch
        from gb_backend.ai.prepared_math import PreparedBusy
        c=PreparedMath(max_inflight=1)
        outer_ready,hash_ready,release_outer,release_hash=Event(),Event(),Event(),Event()
        original=c.key
        def blocked(method,source):
            if method=="other":
                hash_ready.set()
                if not release_hash.wait(5):raise RuntimeError("fixture timeout")
            return original(method,source)
        def outer():
            outer_ready.set()
            if not release_outer.wait(5):raise RuntimeError("fixture timeout")
            with self.assertRaises(PreparedBusy):
                c.get("nested",[],lambda:self.fail("nested fingerprint bypass"))
            return 1
        with patch.object(c,"key",side_effect=blocked),ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(c.get,"outer",[],outer)
            try:
                self.assertTrue(outer_ready.wait(2))
                b=pool.submit(c.get,"other",[],lambda:2)
                self.assertTrue(hash_ready.wait(2))
                release_outer.set()
                self.assertEqual(a.result(timeout=2),1)
            finally:
                release_outer.set();release_hash.set()
            self.assertEqual(b.result(timeout=3),2)
        self.assertEqual((c.stats()["fingerprinting"],c.stats()["running"],c.stats()["inflight"]),(0,0,0))

    def test_canonical_stream_digest_matches_encoded_source(self):
        from hashlib import sha256
        source=[{"b":"হ্যালো","a":[1,2,3]}]
        encoded=PreparedMath.encode(["v1",source])
        self.assertEqual(PreparedMath.key("v1",source),(sha256(encoded).digest(),len(encoded)))
