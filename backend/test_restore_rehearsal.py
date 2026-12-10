"""Offline restore and TLS boundary acceptance; no production DB or real key."""
from contextlib import nullcontext,redirect_stderr
from pathlib import Path
import io
import os
import tempfile
import unittest
from unittest.mock import patch
from gb_backend.database import pg_backup as backup
from pg_migrate import HEADS
import private_desk_start


class RestoreBoundaryTests(unittest.TestCase):
    def test_scratch_restore_both_databases_no_production_target(self):
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root)
            for target in HEADS:
                path=directory/(target+".dump")
                path.write_bytes(b"PGDMPfixture")
                path.chmod(0o600)
            manifest={"databases":{target:dict(revision=revision,schema_sha256="a"*64,
                **backup.archive_info(directory/(target+".dump"))) for target,revision in HEADS.items()}}
            scratch=[nullcontext("gb_rehearsal_"+str(i)) for i in range(len(HEADS))]
            with patch.object(backup,"verify",return_value=manifest), \
                 patch.object(backup,"scratch_database",side_effect=scratch), \
                 patch.object(backup,"run_tool") as run,patch.object(backup.psycopg,"connect"), \
                 patch.object(backup,"inspect_schema",return_value="a"*64):
                result=backup.rehearse(directory,"fixture-secret",confirm_scratch=True)
            self.assertEqual(run.call_count,2)
            for i,call in enumerate(run.call_args_list):
                self.assertIn("--dbname=gb_rehearsal_"+str(i),call.args[1])
                self.assertIn("--single-transaction",call.args[1])
                self.assertNotIn("--clean",call.args[1])
                self.assertNotIn("--create",call.args[1])
                self.assertNotIn("fixture-secret",call.args[1])
            self.assertFalse(result["restored_to_production"])
            self.assertEqual(result["restore_rehearsal"],"passed")

    def test_tls_key_scope_and_redacted_failure(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);cert=root/"cert.pem";key=root/"key.pem"
            cert.write_text("fixture-cert");key.write_text("fixture-private-key")
            key.chmod(0o600)
            args=["--cert",str(cert),"--key",str(key),"--runtime-dir",str(root)]
            with patch("private_desk_start.subprocess.call",return_value=0) as call:
                self.assertEqual(private_desk_start.main(args),0)
                argv=call.call_args.args[0]
                self.assertIn("127.0.0.1",argv)
                self.assertIn("--no-proxy-headers",argv)
                self.assertNotIn("fixture-private-key",argv)
            key.chmod(0o644)
            stderr=io.StringIO()
            with patch("private_desk_start.subprocess.call") as call,redirect_stderr(stderr):
                with self.assertRaises(SystemExit):private_desk_start.main(args)
                call.assert_not_called()
            self.assertNotIn("fixture-private-key",stderr.getvalue())
