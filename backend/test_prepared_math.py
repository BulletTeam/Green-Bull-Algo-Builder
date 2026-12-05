from concurrent.futures import ThreadPoolExecutor
from threading import Event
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
    def test_oversize_not_cached(self):
        c=PreparedMath(max_bytes=64)
        c.get("m",[],lambda:{"data":"a"*128})
        self.assertEqual(c.stats()["entries"],0)
        self.assertEqual(c.stats()["bytes"],0)
