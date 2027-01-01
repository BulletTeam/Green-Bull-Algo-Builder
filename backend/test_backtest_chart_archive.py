"""Existing compressed reports: one exact chart read under bounded inflate."""
from types import SimpleNamespace
from unittest.mock import Mock, patch
import json
import tracemalloc
import unittest
import zlib

from gb_backend.strategy.backtest_chart_archive import read_archived_chart


def archive(data):
    return zlib.compress(json.dumps(data,sort_keys=True,ensure_ascii=False,
                   separators=(",",":"),allow_nan=False).encode("utf-8"))


class ChartArchiveTests(unittest.TestCase):
    def test_exact_unicode_nested_and_legacy_values_at_every_small_chunk_boundary(self):
        charts={"0:0":{"spot":[{"t":"09:15","o":1.2345}],"label":"নমস্কার"},
                "0:1":{"text":'escaped quote " and slash \\ and structure }{[,]',"nested":[1,2.5,None,True,{"x":[]} ]},
                "1:0":{"state":"unavailable","reason":"recorded chart identity unavailable"},
                "2:0":None,
                "3:2":1.2345e-17,
                "4:0":"legacy string value"}
        blob=archive(charts)
        for chunk in (1,2,3,5,17,1024):
            for key in (*charts,"999:0"):
                with self.subTest(chunk=chunk,key=key):
                    self.assertEqual(read_archived_chart(blob,key,max_bytes=100000,chunk_bytes=chunk),
                                     charts.get(key))
        self.assertIsNone(read_archived_chart(archive({}),"0:0",max_bytes=1000,chunk_bytes=1))
        # Legacy noncanonical key ordering and duplicate keys maintain normal
        # json.loads map lookup semantics rather than fabricating a receipt.
        prior=zlib.compress(b' {"2:0": 12, "0:0": {"x":1}, "0:0":{"x":2} } ')
        self.assertEqual(read_archived_chart(prior,"0:0",max_bytes=1000,chunk_bytes=1),{"x":2})

    def test_validate_tail_even_after_selected_chart_found_and_bound_inflate(self):
        valid=archive({"0:0":{"spot":[]}})
        bad=(valid[:-1],valid+b"x",valid+valid,
             zlib.compress(b'{"0:0":{"ok":true},"1:0":{bad json}}'),
             zlib.compress(b'{"0:0":{"ok":true},}'),
             zlib.compress(b'{"0:0":{"ok":true}} trailing'),
             zlib.compress(b'{"0:0":{"ok":NaN}}'),
             zlib.compress(b'{"0:0":"\xff"}'),
             zlib.compress(b'[{"0:0":{"ok":true}}]'))
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError):
                read_archived_chart(data,"0:0",max_bytes=1000,chunk_bytes=7)
        huge=archive({"0:0":{"ok":True},"1:0":{"text":"x"*100000}})
        with self.assertRaisesRegex(ValueError,"exceeds read limit"):
            read_archived_chart(huge,"0:0",max_bytes=1000,chunk_bytes=256)
        assert len(zlib.decompress(valid))>0
        self.assertEqual(read_archived_chart(valid,"0:0",max_bytes=len(zlib.decompress(valid)),chunk_bytes=3),{"spot":[]})

    def test_peak_parser_memory_does_not_retain_unrelated_chart_values(self):
        # Synthetic, in-memory archive; no DB or provider. Existing format
        # remains unchanged. Compare actual Python allocations, not VPS RSS.
        blob=archive({f"{i}:0":{"spot":[i]*12000,"premium":"x"*30000} for i in range(40)})
        def measured(fn):
            tracemalloc.start()
            try:
                result=fn()
                _,peak=tracemalloc.get_traced_memory()
                return result,peak
            finally:
                tracemalloc.stop()
        def previous():
            return json.loads(zlib.decompress(blob)).get("17:0")
        expected,old_peak=measured(previous)
        result,new_peak=measured(lambda:read_archived_chart(blob,"17:0",max_bytes=64*1024*1024))
        self.assertEqual(result,expected)
        self.assertLess(new_peak,old_peak//2,(new_peak,old_peak))
        print("CHART SELECTED READ ALLOCATION PASS",dict(old_peak=old_peak,new_peak=new_peak))

    def test_read_report_keeps_exact_owner_run_chart_query_and_not_found(self):
        # Existing integration test exercises actual disposable PostgreSQL
        # charts; this isolated wrapper asserts unchanged security scope.
        from uuid import uuid4
        from desk_auth import Denied
        from gb_backend.strategy import pg_backtest_reports as reports
        run,owner=uuid4(),uuid4()
        c=Mock()
        response=SimpleNamespace(mappings=lambda:SimpleNamespace(
            first=lambda:{"charts":archive({"0:1":{"spot":[]}}),
                          "storage_format":"legacy_v1"}))
        with patch.object(reports,"_q",return_value=response) as q:
            self.assertEqual(reports.read_chart(c,owner,str(run),0,1),{"spot":[]})
            sql=q.call_args.args[1]
            self.assertIn("SELECT charts,storage_format",sql)
            self.assertIn("owner_id=:u AND run_id=:r",sql)
            self.assertEqual(q.call_args.kwargs,dict(u=owner,r=run))
            with self.assertRaises(Denied):
                reports.read_chart(c,owner,str(run),0,2)
        absent=SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:None))
        with patch.object(reports,"_q",return_value=absent), \
                patch.object(reports,"read_archived_chart") as parse:
            with self.assertRaises(Denied):
                reports.read_chart(c,owner,str(run),0,1)
            parse.assert_not_called()


if __name__=="__main__":
    unittest.main()
