"""Historical supervisor bootstrap guards; synthetic local secrets only."""
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from credential_vault import create_private
from gb_backend.strategy import long_backtest_supervisor_bootstrap as bootstrap
from gb_backend.strategy import long_backtest_worker_capacity as capacity
from gb_backend.strategy import long_backtest_worker_runtime as runtime
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy


class SupervisorBootstrapTest(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.identity=self.root/"identity"
        self.local=self.root/"local"
        self.core=self.root/"core"
        self.socket_dir=self.root/"socket"
        for path in (self.identity,self.local,self.core,self.socket_dir):
            path.mkdir(mode=0o700)
        self.config=self.root/"review.json"
        self.secret="fixture-identity-password-"+"x"*30
        self.policy=LongSavedBacktestPolicy(
            LongInputPolicy(732,28,1000,10,1000000,1000000,400),
            1000000,100000,500,1000000,500,1,1000000,100)
        self.profile=capacity.ColdProfile(
            "a"*64,sha256(capacity._canonical(self.policy.receipt())).hexdigest(),
            1,False,False,False,"synthetic",732,1000,10,400,1000,1000,
            10,1000,1000,1000,1000,0,1000,1000,1000)
        self.limits=capacity.CapacityLimits(
            self.profile.digest(),10000,10000,10000,10000,10000,
            10000,10000,10000,1000,100)
        self.value=dict(version=1,port=5433,engine_sha256=self.profile.engine_sha256,
                        policy=self.policy.receipt(),profile=asdict(self.profile),
                        limits=asdict(self.limits),identity_vault=str(self.identity),
                        local_path=str(self.local),core_data_dir=str(self.core),
                        socket_path=str(self.socket_dir/"ready.sock"),lease_seconds=60)

    def publish(self,value):
        raw=json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        create_private(self.config,raw)
        return sha256(raw).hexdigest()

    def test_review_config_pinned_and_mutation_denied(self):
        witness=self.publish(self.value)
        reviewed=bootstrap.read_reviewed_config(self.config,witness)
        self.assertEqual(reviewed.policy,self.policy)
        self.assertEqual(reviewed.profile,self.profile)
        self.assertEqual(reviewed.socket_path,self.socket_dir/"ready.sock")
        self.assertFalse(reviewed.profile.completed)
        with self.assertRaises(ValueError):
            bootstrap.read_reviewed_config(self.config,"0"*64)
        # Parsing alone is NOT proof of capacity; the actual admission refuses
        # this explicitly uncompleted fixture profile.
        with self.assertRaises(ValueError):
            capacity.admit(reviewed.profile,reviewed.limits,
                capacity.CapacitySample(100000,100000,100000,True,2000,0),
                reviewed.policy,reviewed.engine_sha256)

    def test_review_config_unknown_or_wide_fixture_denied(self):
        for value in (dict(self.value,extra=True),
                      dict(self.value,lease_seconds=301),
                      dict(self.value,policy=dict(self.policy.receipt(),wide_chart_fixture_profile="fixture")),
                      dict(self.value,limits=dict(asdict(self.limits),approved_profile_sha256="0"*64))):
            with self.assertRaises(ValueError):
                bootstrap._config_fields(value)

    def test_duplicate_config_and_symlink_denied(self):
        raw=b'{"version":1,"version":1}'
        create_private(self.config,raw)
        with self.assertRaises(ValueError):
            bootstrap.read_reviewed_config(self.config,sha256(raw).hexdigest())
        replacement=self.root/"link.json"
        replacement.symlink_to(self.config)
        with self.assertRaises(OSError):
            bootstrap.read_reviewed_config(replacement,sha256(raw).hexdigest())

    def test_scoped_identity_envelope_never_overwrites(self):
        bootstrap.provision_identity_envelope(self.identity,5433,self.secret)
        self.assertEqual(bootstrap._load_identity(self.identity,5433),self.secret)
        path=self.identity/bootstrap.IDENTITY_ENVELOPE
        original=path.read_bytes()
        with self.assertRaises(FileExistsError):
            bootstrap.provision_identity_envelope(self.identity,5433,"different-"+"s"*40)
        self.assertEqual(path.read_bytes(),original)
        with self.assertRaises(ValueError):
            bootstrap._load_identity(self.identity,15433)
        self.assertNotIn(self.secret.encode(),original)

    def test_existing_runtime_vault_is_not_repurposed(self):
        create_private(self.identity/"runtime.aes",b"not read by historical bootstrap")
        with self.assertRaises(ValueError):
            bootstrap.provision_identity_envelope(self.identity,5433,self.secret)
        self.assertFalse((self.identity/bootstrap.IDENTITY_ENVELOPE).exists())

    def test_disabled_worker_does_not_read_config_or_credentials(self):
        with patch.object(runtime,"enabled",return_value=False), \
                patch.object(bootstrap,"read_reviewed_config") as config:
            with self.assertRaises(ValueError):
                with bootstrap.prepare_supervisor(self.config,"0"*64):
                    self.fail("disabled supervisor prepared")
        config.assert_not_called()

    def test_core_pid_file_is_not_just_an_arbitrary_disk_path(self):
        # Current Python process is not the local PostgreSQL postmaster.
        pid=self.core/"postmaster.pid"
        create_private(pid,f"{os.getpid()}\n{self.core}\n1\n5433\n".encode())
        with self.assertRaises(ValueError):
            bootstrap._postmaster_identity(self.core,5433)

    def test_storage_target_rechecks_database_and_external_tablespaces(self):
        identity=MagicMock()
        identity.service="identity"
        connection=identity.transaction.return_value.__enter__.return_value
        def result(statement):
            out=MagicMock()
            if "current_database" in statement:out.one.return_value=("gb_core",5433,10001)
            if "pg_tablespace" in statement:out.scalar_one.return_value=0
            return out
        connection.exec_driver_sql.side_effect=result
        with patch.object(bootstrap,"_postmaster_identity",return_value=(123,10000)):
            bootstrap._verify_storage(identity,self.core,5433)
        connection.exec_driver_sql.assert_any_call("SET TRANSACTION READ ONLY")
        def changed(statement):
            out=result(statement)
            if "pg_tablespace" in statement:out.scalar_one.return_value=1
            return out
        connection.exec_driver_sql.side_effect=changed
        with patch.object(bootstrap,"_postmaster_identity",return_value=(123,10000)):
            with self.assertRaises(ValueError):
                bootstrap._verify_storage(identity,self.core,5433)

    def test_preflight_cli_never_starts_listener(self):
        @contextmanager
        def prepared(*_):
            yield MagicMock(),MagicMock()
        with patch.object(bootstrap,"prepare_supervisor",prepared), \
                patch.object(bootstrap,"run_supervisor") as run, \
                patch("sys.stdout",new_callable=io.StringIO) as out:
            self.assertEqual(bootstrap.main(["--config",str(self.config),"--config-sha256","0"*64,
                                            "--preflight"]),0)
            self.assertIn("no worker or listener started",out.getvalue())
        run.assert_not_called()
