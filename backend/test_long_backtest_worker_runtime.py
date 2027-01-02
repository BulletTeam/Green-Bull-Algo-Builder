"""Historical runtime configuration and readiness guards, no real services."""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import os
import unittest

from credential_vault import read_private, unseal
from gb_backend.strategy import long_backtest_worker as worker
from gb_backend.strategy import long_backtest_worker_runtime as runtime
from gb_backend.strategy import long_backtest_dispatcher as dispatcher
from test_long_backtest_worker import _policy


def _unavailable(*args,**kwargs):
    raise AssertionError("disabled historical worker touched a dependency")


class RuntimeTests(unittest.TestCase):
    def test_disabled_before_vault_capacity_or_claim(self):
        pool=SimpleNamespace(service="workspace",workspace=_unavailable,check_ready=_unavailable)
        identity=SimpleNamespace(service="identity",transaction=_unavailable,check_ready=_unavailable)
        d=dispatcher.Dispatcher(identity,pool,_policy(),"a"*64,None,None,
            local_path="/unused",core_path="/unused",slot_path="/unused")
        with patch.dict(os.environ,{},clear=True), \
                patch.object(runtime,"read_private",side_effect=_unavailable), \
                patch.object(worker.capacity,"probe_linux",side_effect=_unavailable):
            with self.assertRaisesRegex(ValueError,"disabled"):
                runtime.preflight("a"*64)
            with self.assertRaisesRegex(ValueError,"disabled"):
                worker.supervise_one(pool,uuid4(),_policy(),"a"*64,None,None,
                    local_path="/unused",core_path="/unused",slot_path="/unused")
            with self.assertRaisesRegex(ValueError,"disabled"):
                d.tick()
            self.assertEqual(d.readiness(uuid4(),{}),(None,"worker_unavailable"))

    def test_dedicated_aad_target_mode_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"historical"
            runtime.provision_envelope(path,5433,"w"*48,"r"*48)
            enc=read_private(path/"historical.aes")
            key=read_private(path/"historical.key")
            expected=dict(version=1,port=5433,passwords=dict(workspace="w"*48,reader="r"*48))
            self.assertEqual(unseal(key,runtime.SCOPE,enc),expected)
            with self.assertRaises(ValueError):
                unseal(key,"postgres-runtime",enc)
            with self.assertRaises(FileExistsError):
                runtime.provision_envelope(path,5433,"x"*48,"y"*48)
            self.assertEqual(read_private(path/"historical.aes"),enc)
            env={runtime.ENABLED:"1",runtime.DIRECTORY:str(path),runtime.PORT:"5433"}
            fake_engine=SimpleNamespace(__file__=__file__)
            with patch.dict(os.environ,env,clear=True),patch.object(runtime,"_engine",return_value=fake_engine):
                descriptor,pw,engine=runtime._material()
                self.assertEqual(set(pw),{"workspace","reader"})
                self.assertEqual(descriptor.engine_sha256,worker.source_pipeline._engine_sha(fake_engine))
                self.assertTrue(runtime.still_enabled(descriptor))
                with self.assertRaisesRegex(ValueError,"changed"):
                    runtime._material(replace(descriptor,envelope_sha256="f"*64))
                with patch.dict(os.environ,{"UNRELATED_SECRET":"dummy-secret"}):
                    self.assertFalse(runtime.still_enabled(descriptor))
                    with self.assertRaisesRegex(ValueError,"dedicated"):
                        runtime._material()
                with patch.dict(os.environ,{runtime.PORT:"5434"}):
                    self.assertFalse(runtime.still_enabled(descriptor))
                    with self.assertRaisesRegex(ValueError,"target"):
                        runtime._material()
                (path/"historical.key").chmod(0o644)
                self.assertFalse(runtime.still_enabled(descriptor))
                with self.assertRaises(PermissionError):runtime._material()
                (path/"historical.key").chmod(0o600)
                mtime=(path/"historical.key").stat().st_mtime_ns+1_000_000_000
                os.utime(path/"historical.key",ns=(mtime,mtime))
                self.assertFalse(runtime.still_enabled(descriptor))
            with self.assertRaises(ValueError):
                runtime._validate_payload(dict(expected,passwords=dict(expected["passwords"],account="a"*48)),5433)
            with self.assertRaises(ValueError):
                runtime._validate_payload(dict(expected,passwords=dict(workspace="w"*48,reader="w"*48)),5433)

    def test_parent_target_matches_child_loopback_port_and_role(self):
        descriptor=runtime.Bootstrap("/fixture",5433,"a"*64,"b"*64,(1,2,3,4))
        url=SimpleNamespace(host="127.0.0.1",port=5433,database="gb_core",username="gb_workspace_login")
        pool=SimpleNamespace(service="workspace",_engine=SimpleNamespace(url=url))
        runtime.verify_supervisor_pool(pool,descriptor,"workspace")
        for name,bad in (("host","192.0.2.1"),("port",5434),("database","gb_market"),("username","gb_account_login")):
            original=getattr(url,name)
            setattr(url,name,bad)
            try:
                with self.assertRaises(ValueError):
                    runtime.verify_supervisor_pool(pool,descriptor,"workspace")
            finally:setattr(url,name,original)


    def test_wrong_policy_transaction_rolls_back_before_spawn(self):
        steps=[]
        @contextmanager
        def tx(owner):
            steps.append("begin")
            try:yield object()
            except BaseException:
                steps.append("rollback")
                raise
            else:steps.append("commit")
        @contextmanager
        def slot(*args):
            yield 42
        p=_policy()
        pool=SimpleNamespace(service="workspace",workspace=tx)
        q=dict(job=dict(run_id=str(uuid4()),policy=replace(p,input=replace(p.input,max_series=1)).receipt()),
            lease_epoch=1,lease_id=uuid4())
        with patch.object(runtime,"enabled",return_value=True), \
                patch.object(runtime,"preflight",return_value=object()), \
                patch.object(runtime,"still_enabled",return_value=True), \
                patch.object(runtime,"verify_supervisor_pool"), \
                patch.object(worker,"exclusive_slot",slot), \
                patch.object(worker.capacity,"probe_linux",return_value=None), \
                patch.object(worker.capacity,"admit",return_value=None), \
                patch.object(worker.jobs,"claim_next",return_value=q), \
                patch.object(worker.jobs,"fail",side_effect=_unavailable), \
                patch.object(worker.multiprocessing,"get_context",side_effect=_unavailable):
            with self.assertRaisesRegex(ValueError,"policy mismatch"):
                worker.supervise_one(pool,uuid4(),p,"a"*64,None,None,
                    local_path="/unused",core_path="/unused",slot_path="/unused")
        self.assertEqual(steps,["begin","rollback"])

    def test_readiness_requires_full_policy_fresh_heartbeat_and_binding(self):
        # Pure heartbeat test; synthetic objects never certify real capacity.
        p=_policy()
        p=replace(p,input=replace(p.input,calendar_days=732))
        pool=SimpleNamespace(service="workspace")
        identity=SimpleNamespace(service="identity")
        d=dispatcher.Dispatcher(identity,pool,p,"a"*64,None,None,
            local_path="/unused",core_path="/unused",slot_path="/unused")
        sample=object()
        owner=uuid4()
        saved=dict(instrument="N50",snapshot_hash="c"*64)
        d._heartbeat=(100,sample)
        with patch.object(runtime,"enabled",return_value=True), \
                patch.object(runtime,"still_enabled",return_value=True) as bound, \
                patch.object(dispatcher,"monotonic",return_value=110):
            self.assertEqual(d.readiness(owner,saved),(p,None))
            self.assertEqual(d.readiness(owner,saved,dict(instrument="N50",first="2024-01-01",last="2025-12-31")),(p,None))
            self.assertEqual(d.readiness(owner,saved,dict(instrument="N50",first="2024-01-01",last="2026-01-03")),
                             (None,"full_window_policy_unavailable"))
            bound.return_value=False
            self.assertEqual(d.readiness(owner,saved),(None,"worker_unavailable"))
        with patch.object(runtime,"enabled",return_value=True), \
                patch.object(runtime,"still_enabled",side_effect=_unavailable), \
                patch.object(dispatcher,"monotonic",return_value=115):
            self.assertEqual(d.readiness(owner,saved),(None,"worker_unavailable"))


    def test_exact_822_readiness_requires_822_admitted_policy_window(self):
        # Pure protocol/heartbeat checks; no synthetic test object certifies
        # production capacity, which still requires an actual measured digest.
        saved=dict(instrument="N50",snapshot_hash="c"*64)
        owner=uuid4()
        exact=dict(instrument="N50",first="2024-10-01",last="2026-12-31")
        for days in (732,822):
            p=_policy()
            p=replace(p,input=replace(p.input,calendar_days=days))
            d=dispatcher.Dispatcher(SimpleNamespace(service="identity"),
                SimpleNamespace(service="workspace"),p,"a"*64,None,None,
                local_path="/unused",core_path="/unused",slot_path="/unused")
            d._heartbeat=(100,object())
            with patch.object(runtime,"enabled",return_value=True), \
                    patch.object(runtime,"still_enabled",return_value=True), \
                    patch.object(dispatcher,"monotonic",return_value=110):
                expected=(p,None) if days==822 else (None,"full_window_policy_unavailable")
                self.assertEqual(d.readiness(owner,saved,exact),expected)
                self.assertEqual(d.readiness(owner,saved,dict(exact,first="2024-09-30")),
                                 (None,"full_window_policy_unavailable"))


if __name__=="__main__":
    unittest.main()
