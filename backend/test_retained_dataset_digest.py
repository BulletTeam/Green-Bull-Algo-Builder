"""Exact byte/hash parity and memory bound for retained dataset receipts."""
from contextlib import nullcontext
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock,patch
import random
import time
import tracemalloc
import unittest

from gb_backend.database.reference_plans import canonical,digest
from gb_backend.database.retained_dataset_digest import canonical_dataset_chunks,streamed_dataset_digest


class RetainedDatasetDigestTests(unittest.TestCase):
    def assert_parity(self,value):
        expected=canonical(value).encode("utf-8")
        for rows,size in ((1,7),(2,31),(17,64),(256,65536)):
            with self.subTest(batch_rows=rows,chunk_bytes=size):
                chunks=list(canonical_dataset_chunks(value,batch_rows=rows,chunk_bytes=size))
                self.assertTrue(all(0<len(c)<=size for c in chunks))
                self.assertEqual(b"".join(chunks),expected)
        self.assertEqual(streamed_dataset_digest(value),digest(value))

    def test_exact_canonical_dataset_bytes_including_nested_coverage_and_secondary_rows(self):
        value={"scope":{"instrument":"N50","first":"2026-12-07","last":"2026-12-09"},
               "spot":[{"minute":1,"close":"100.00000001","volume":0}],
               "options":[{"strike":"100.25000000","oi":None,"volume":2**53+1,"source":"নমস্কার"},
                          {"price":-0.0,"test":[1.2345e-17,1.2345e50,True,False,None,{"x":[]}]}],
               "contracts":[{"metadata":{"trading_symbol":'escaped " quote \\ and brackets }[,]',"unicode":"🐂"}}],
               "coverage":{"calendar_evidence":{"2026-12-09":["a"*64,"b"*64]},
                           "reviewed_open_dates":["2026-12-07","2026-12-08"],"gaps":[]},
               "secondary":{"scope":{"instrument":"BN"},"rows":[{"minute":1,"close":"300.00"}]},
               "empty":{},"dictionary_with_integer_keys":{2:"second",1:"first"}}
        self.assert_parity(value)
        self.assert_parity({"options":[{"i":i,"n":i%5,"name":"দাম"} for i in range(513)]})
        for scalar in (None,0,False,"বাংলা",-0.0,{},[],(1,2.0,None)):
            self.assert_parity(scalar)

    def test_deterministic_nested_canonical_parity(self):
        rng=random.Random(1701)
        def value(depth=0):
            pick=rng.randrange(6 if depth<3 else 4)
            if pick==0:return "".join(rng.choices('ab [] {} \\ " না',k=rng.randrange(15)))
            if pick==1:return rng.randint(-10**12,10**12)
            if pick==2:return rng.uniform(-1e50,1e50)
            if pick==3:return rng.choice([None,True,False])
            if pick==4:return [value(depth+1) for _ in range(rng.randrange(5))]
            return {f"{i}:ন":value(depth+1) for i in range(rng.randrange(5))}
        for i in range(40):
            data={"spot":[value() for _ in range(rng.randrange(6))],"scope":value(),"options":[value()]}
            self.assert_parity(data)

    def test_invalid_canonical_input_and_digest_bounds_fail_closed(self):
        loop_dict={};loop_dict["cycle"]=loop_dict
        loop_list=[];loop_list.append(loop_list)
        for bad,error in (({"spot":[{"v":float("nan")}]},ValueError),
                          ({"spot":[{"v":float("inf")}]},ValueError),
                          ({"secondary":{"v":Decimal("1.00")}},TypeError),
                          (loop_dict,ValueError),(loop_list,ValueError)):
            with self.subTest(error=error):
                with self.assertRaises(error):digest(bad)
                with self.assertRaises(error):streamed_dataset_digest(bad)
        for rows,chunk in ((0,100),(257,100),(1,0),(1,65537),(True,100),(1,False)):
            with self.assertRaises(ValueError):
                list(canonical_dataset_chunks({},batch_rows=rows,chunk_bytes=chunk))

    def test_digest_peak_allocation_avoids_full_serialized_dataset_copy(self):
        # Materialized synthetic rows pre-exist in both measurements. This is
        # Python digest-allocation peak, not total engine or VPS RAM/latency.
        data={"scope":{"instrument":"N50"},"coverage":{"gaps":[]},
              "options":[{"series_id":"a"*64,"ts":1700000000+i*60,"trade_day":"2026-12-07",
                          "open":"100.12500000","high":"102.00000000","low":"99.75000000",
                          "close":"101.50000000","volume":9007199254740993,"oi":None,
                          "volume_zero_ambiguous":False,"oi_zero_ambiguous":True,
                          "revision_epoch":0,"batch_digest":"b"*64} for i in range(16000)]}
        def measured(fn):
            tracemalloc.start()
            try:
                started=time.perf_counter()
                result=fn(data)
                elapsed=time.perf_counter()-started
                _,peak=tracemalloc.get_traced_memory()
                return result,peak,elapsed
            finally:
                tracemalloc.stop()
        expected,old_peak,old_seconds=measured(digest)
        actual,new_peak,new_seconds=measured(streamed_dataset_digest)
        self.assertEqual(actual,expected)
        self.assertLess(new_peak,old_peak//3,(new_peak,old_peak))
        print("STREAMED DATASET DIGEST ALLOCATION PASS",dict(old_peak=old_peak,new_peak=new_peak,
              old_measured_seconds=round(old_seconds,4),new_measured_seconds=round(new_seconds,4)))

    def test_actual_receipt_function_and_setup_rehashes_match_existing_canonical_digest(self):
        from gb_backend.database import builder_history as h
        from gb_backend.database.pg_index_minutes import EPOCH,SOURCE
        from gb_backend.database.reference_plans import session_row
        day=date(2026,12,7)
        today=date(2026,12,8)
        minute=(day-EPOCH).days*1440+555
        spot=[dict(minute=minute,open=Decimal("100.125"),high=Decimal("102"),low=Decimal("99"),
                   close=Decimal("101.50"),volume=None)]
        contract=dict(series_id="a"*64,expiry="2026-12-16",option_type="CE",strike="100",lot_size=5)
        option=[dict(series_id=contract["series_id"],ts=1,trade_day=day,open=Decimal("20"),high=Decimal("21"),
                     low=Decimal("19"),close=Decimal("20.00"),volume=2**53+1,oi=0,
                     volume_zero_ambiguous=False,oi_zero_ambiguous=True)]
        scope=dict(instrument="N50",first=day.isoformat(),last=day.isoformat(),
                   spot_source=SOURCE,option_archive="upstox_option")
        coverage=dict(calendar_verified=True,reviewed_open_dates=[day.isoformat()],gaps=[])
        data,receipt=h._dataset_receipt(scope,spot,[contract],option,**coverage)
        self.assertEqual(receipt["dataset_sha256"],digest(dict(data,coverage=coverage)))
        self.assertEqual(receipt["option_volume_precision_limited"],1)
        self.assertEqual(receipt["option_oi_unknown"],1)
        self.assertFalse(receipt["execution_eligible"] or receipt["coverage_verified"])
        plain,plain_receipt=h._dataset_receipt(scope,spot,[contract],option)
        self.assertEqual(plain_receipt["dataset_sha256"],digest(plain))
        connection=Mock()
        pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(connection))
        no_options=dict(scope,option_archive=None)
        with patch.object(h,"_spot_rows",side_effect=[spot,spot]) as records, \
                patch.object(h,"_option_rows") as options:
            data,receipt=h.read_setup_dataset(pool,no_options,[],today=today,secondary_index="BN")
        self.assertEqual(receipt["dataset_sha256"],digest(data))
        self.assertEqual(receipt["secondary_rows"],1)
        options.assert_not_called()
        url="https://www.nseindia.com/market-data/holiday-calendar"
        calendar={("NSE_FNO",day.isoformat()):session_row("NSE_FNO",day.isoformat(),
                                                         "open",url,[("09:15","15:30",url)])}
        with patch.object(h,"_spot_rows",return_value=spot), \
                patch.object(h,"_option_rows",return_value=([contract],option)), \
                patch("gb_backend.database.market_inspector.calendar_rows",return_value=calendar):
            data,receipt=h.read_setup_dataset(pool,scope,[("2026-12-16","CE",Decimal("100"))],
                                               today=today,premium_context=True)
        self.assertIn("option_calendar",data)
        self.assertEqual(receipt["dataset_sha256"],digest(data))


if __name__=="__main__":
    unittest.main()
