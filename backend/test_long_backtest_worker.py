"""Synthetic unit guards only; not a completed cold PostgreSQL benchmark."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import os
import unittest

from desk_auth import Denied
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
from gb_backend.strategy import long_backtest_worker_capacity as capacity
from gb_backend.strategy import long_backtest_worker as worker
from gb_backend.strategy import backtest_source_snapshot as pipeline
from gb_backend.database import backtest_source_generation as generation


def _policy():
    return LongSavedBacktestPolicy(
        LongInputPolicy(4,2,100,2,1024*1024,512*1024,75),
        1024*1024,512*1024,4,1024*1024,8,2,1024*1024,16)


def _admission_fixture():
    # Made-up small numbers exercise comparison logic ONLY. Never an actual
    # measured resource profile or authorization for a worker/production.
    p=_policy()
    mb=1024*1024
    q=capacity.ColdProfile(engine_sha256="a"*64,
        policy_sha256=sha256(capacity._canonical(p.receipt())).hexdigest(),
        profile_version=1,actual_disposable_pg=True,completed=True,single_engine_evaluation=True,
        fixture_kind="synthetic",calendar_days=4,option_rows=100,series=2,max_series_rows=75,
        source_payload_bytes=1000,typed_payload_bytes=1000,model_frames=2,
        model_payload_bytes=1000,report_archive_bytes=1000,report_packed_bytes=500,
        peak_rss_bytes=100*mb,local_disk_growth_bytes=10*mb,core_disk_growth_bytes=20*mb,
        wall_millis=10000,cpu_millis=5000)
    limits=capacity.CapacityLimits(q.digest(),128*mb,16*mb,32*mb,15000,8000,
        64*mb,32*mb,64*mb,750,250)
    sample=capacity.CapacitySample(512*mb,1024*mb,1024*mb,False,2000,100)
    return p,q,limits,sample


class CapacityTests(unittest.TestCase):
    def test_fail_closed_exact_profile_and_observed_limits(self):
        p,q,l,s=_admission_fixture()
        self.assertEqual(capacity.admit(q,l,s,p,"a"*64),q.digest())
        for changed in (
            None,replace(q,completed=False),replace(q,actual_disposable_pg=False),
            replace(q,single_engine_evaluation=False),replace(q,option_rows=99),
            replace(q,max_series_rows=74),replace(q,report_archive_bytes=p.max_archive_bytes+1),
            replace(q,engine_sha256="b"*64),
        ):
            # Even if a changed fixture hash is supplied, semantic
            # completion, measurement envelope and engine checks still fail.
            lim=l if changed is None else replace(l,approved_profile_sha256=changed.digest())
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                capacity.admit(changed,lim,s,p,"a"*64)
        with self.assertRaises(ValueError):
            capacity.admit(q,replace(l,approved_profile_sha256="f"*64),s,p,"a"*64)
        for changed in (replace(s,available_ram_bytes=1),replace(s,core_free_bytes=1),
                        replace(s,cpu_capacity_milli=500),replace(s,load_milli=1900),
                        replace(s,same_filesystem=True,local_free_bytes=100*1024*1024,
                                core_free_bytes=100*1024*1024)):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                capacity.admit(q,l,changed,p,"a"*64)
        with self.assertRaises(ValueError):
            capacity.admit(q,replace(l,rss_bytes=1),s,p,"a"*64)

    def test_running_remaining_ram_not_double_charged_and_actual_ceiling(self):
        _,_,l,s=_admission_fixture()
        # Precisely sufficient remaining RAM after child consumes 100MiB.
        rss=100*1024*1024
        now=replace(s,available_ram_bytes=l.reserve_ram_bytes+(l.rss_bytes-rss))
        capacity.check_running_capacity(s,now,l,rss,5000,10000)
        with self.assertRaises(ValueError):
            capacity.check_running_capacity(s,now,l,l.rss_bytes+1,5000,10000)
        with self.assertRaises(ValueError):
            capacity.check_running_capacity(s,now,l,rss,l.cpu_millis+1,10000)

    def test_real_host_slot_exclusion_without_worker_start(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/"long_backtest.slot"
            with worker.exclusive_slot(temp,path) as first:
                self.assertIsNotNone(first)
                with worker.exclusive_slot(temp,path) as second:
                    self.assertIsNone(second)
                with self.assertRaises(ValueError):
                    worker.WorkerContext(os.getpid(),os.getpid(),first).verify_isolated()
            with worker.exclusive_slot(temp,path) as later:
                self.assertIsNotNone(later)
            self.assertTrue(path.exists())  # lock metadata is not deleted


class CoverageContractTests(unittest.TestCase):
    def prepared(self):
        owner=uuid4()
        sid=str(uuid4())
        scope=dict(instrument="N50",first="2025-01-04",last="2025-01-07")
        policy=_policy()
        saved=dict(strategy_id=sid,snapshot_hash="d"*64,instrument="N50",
            settings=dict(general={},cases=[{"opt":"CE"}]))
        gen=dict(authority=generation.VERSION,**scope,generation_sha256="e"*64,calendar_sha256="f"*64)
        receipt=dict(scope=dict(scope,spot_source="legacy_gb_spot",option_archive="upstox_option"),
            calendar_verified=True,gaps=[],calendar_evidence={
                day:["1"*64,"2"*64] for day in ("2025-01-04","2025-01-05","2025-01-06","2025-01-07")},
            reviewed_open_dates=["2025-01-06","2025-01-07"],option_rows=50,option_contracts=2,
            source_generation=gen,dataset_sha256="3"*64,long_input_policy=policy.receipt()["input"])
        binding=dict(owner_id=str(owner),strategy_id=sid,snapshot_hash="d"*64,engine_sha256="a"*64,**scope)
        manifest=SimpleNamespace(payload_bytes=1000,spot_frames=(1,),series=(),seal_sha256="4"*64,
            receipt_sha256="5"*64,binding_sha256="6"*64,model_sha256="7"*64)
        return owner,saved,scope,policy,pipeline.PreparedSourceSnapshot(receipt,binding,
            SimpleNamespace(manifest=manifest))

    def test_closed_edges_exact_explicit_window_pure_token(self):
        owner,saved,scope,policy,prepared=self.prepared()
        # Metadata test only: actual codec/model/source proof belongs to
        # existing disposable PG fixtures, not this synthetic stub.
        with patch.object(pipeline.codec,"encode_model_snapshot",return_value=b"metadata-only"),              patch.object(pipeline.builder_history,"run_saved_backtest",side_effect=AssertionError("metadata evaluated engine")):
            c,actual,reviewed,_,_=pipeline.snapshot_coverage_contract(owner,saved,prepared,
                archive_end=scope["last"],long_policy=policy,explicit_scope=scope)
            self.assertEqual(actual,scope)
            self.assertEqual(c["checked_first"],"2025-01-04")
            self.assertEqual(reviewed,["2025-01-06","2025-01-07"])
            self.assertEqual(c["max_days"],2)
            self.assertEqual(c["coverage_token"],pipeline.builder_history.digest({k:v for k,v in c.items() if k!="coverage_token"}))
            b=worker._source_binding(c,prepared)
            self.assertEqual(b["dataset_sha256"],"3"*64)
            self.assertEqual(b["snapshot"]["seal_sha256"],"4"*64)
            self.assertEqual(b["snapshot"]["receipt_sha256"],"5"*64)
            # Old derived-cutoff warm path still rejects closed edges.
            with self.assertRaises(Denied):
                pipeline.snapshot_coverage_contract(owner,saved,prepared,
                    archive_end=scope["last"],long_policy=policy)
            bad=replace(prepared,receipt={**prepared.receipt,"calendar_evidence":{
                k:v for k,v in prepared.receipt["calendar_evidence"].items() if k!="2025-01-04"}})
            with self.assertRaises(Denied):
                pipeline.snapshot_coverage_contract(owner,saved,bad,archive_end=scope["last"],
                    long_policy=policy,explicit_scope=scope)
            with self.assertRaises(Denied):
                pipeline.snapshot_coverage_contract(owner,saved,prepared,archive_end=scope["last"],
                    long_policy=policy,explicit_scope={**scope,"first":"2025-01-05"})


if __name__=="__main__":
    unittest.main()
