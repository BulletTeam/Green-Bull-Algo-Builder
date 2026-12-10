"""PostgreSQL backup boundary and restore safety regressions (offline)."""
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import os
import subprocess

from gb_backend.database import pg_backup as b
from pg_migrate import HEADS


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.root.chmod(0o700)
        self.dest=self.root/"backup"

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self):
        self.dest.mkdir(mode=0o700)
        m=dict(version=1,created_at=dt.datetime.now(dt.timezone.utc).isoformat(),
               quiesced_attested=True,databases={})
        for target,rev in HEADS.items():
            f=self.dest/(target+".dump")
            f.write_bytes(b"PGDMP"+target.encode())
            f.chmod(0o600)
            m["databases"][target]=dict(revision=rev,schema_sha256="a"*64,**b.archive_info(f))
        self.write_manifest(m)
        return m

    def write_manifest(self,m):
        p=self.dest/b.MANIFEST
        p.write_text(json.dumps(m))
        p.chmod(0o600)

    def test_private_hash_and_archive_checks(self):
        m=self.fixture()
        with patch.object(b,"run_tool") as run:
            self.assertEqual(b.verify(self.dest),m)
            self.assertEqual(run.call_count,2)
            self.assertTrue(all(c.args[:2]==("pg_restore",["--list"]) for c in run.call_args_list))
            (self.dest/"core.dump").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError,"checksum mismatch"):b.verify(self.dest)

    def test_reject_unsafe_file_and_unknown_revision(self):
        m=self.fixture()
        f=self.dest/"core.dump"
        f.chmod(0o644)
        with self.assertRaises(PermissionError):b.verify(self.dest)
        f.chmod(0o600)
        m["databases"]["core"]["revision"]="core_999"
        self.write_manifest(m)
        with self.assertRaisesRegex(ValueError,"Unknown backup schema revision"):b.verify(self.dest)
        m["databases"]["core"]["revision"]="core_001"
        self.write_manifest(m)
        with patch.object(b,"run_tool"):
            self.assertEqual(b.verify(self.dest),m)
        original=self.root/"external"
        f.rename(original)
        f.symlink_to(original)
        with self.assertRaises(PermissionError):b.verify(self.dest)

    def test_confirmations_before_any_mutation(self):
        with patch.object(b.psycopg,"connect") as conn:
            with self.assertRaises(ValueError):b.create(self.dest,"test")
            with self.assertRaises(ValueError):b.rehearse(self.dest,"test")
            with self.assertRaises(ValueError):b.create(self.dest,"test",port=True,confirm_quiesced=True)
            conn.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_partial_backup_never_publishes_manifest(self):
        with patch.object(b.psycopg,"connect") as connect, patch.object(b,"inspect_schema",return_value="a"*64), patch.object(b,"schema_section_hashes",return_value={k:"b"*64 for k in ("schemas","relations","columns","constraints","indexes","policies","triggers","functions")}), patch.object(b,"run_tool",side_effect=RuntimeError):
            c=connect.return_value.__enter__.return_value
            c.execute.return_value.fetchone.return_value=("test-snapshot",)
            with self.assertRaises(RuntimeError):
                b.create(self.dest,"fixture",confirm_quiesced=True)
            self.assertFalse((self.dest/b.MANIFEST).exists())
            self.assertTrue((self.dest/"core.dump").exists())
            with self.assertRaises(FileExistsError):
                b.create(self.dest,"fixture",confirm_quiesced=True)

    def test_successful_backup_publishes_both_archives(self):
        def run(tool,args,password=None,**kw):
            if tool=="pg_dump":
                kw["stdout"].write(b"PGDMPfixture")
                self.assertIn("--snapshot=test-snapshot",args)
        with patch.object(b.psycopg,"connect") as connect, patch.object(b,"inspect_schema",return_value="a"*64), patch.object(b,"schema_section_hashes",return_value={k:"b"*64 for k in ("schemas","relations","columns","constraints","indexes","policies","triggers","functions")}), patch.object(b,"run_tool",side_effect=run):
            c=connect.return_value.__enter__.return_value
            c.execute.return_value.fetchone.return_value=("test-snapshot",)
            m=b.create(self.dest,"fixture",confirm_quiesced=True)
            self.assertEqual(b.verify(self.dest),m)
            self.assertEqual(set(m["databases"]),set(HEADS))
            self.assertEqual((self.dest/b.MANIFEST).stat().st_mode&0o777,0o600)

    def test_client_subprocess_no_password_in_argv_or_inherited_libpq(self):
        with patch.dict(os.environ,{"PGHOST":"untrusted","PGSERVICE":"untrusted","PGPASSWORD":"old","PGOPTIONS":"bad"}), patch.object(b.shutil,"which",return_value="/fixture/pg_dump"), patch.object(b.subprocess,"run") as run:
            b.run_tool("pg_dump",b.connection_flags(5433,"gb_core"),"private")
            args=run.call_args.args[0]
            kwargs=run.call_args.kwargs
            self.assertNotIn("private",args)
            self.assertIn("--host=127.0.0.1",args)
            self.assertIn("--no-password",args)
            self.assertEqual({k:v for k,v in kwargs["env"].items() if k.startswith("PG")},{"PGPASSWORD":"private"})
            self.assertTrue(kwargs["check"])
            self.assertEqual(kwargs["stderr"],subprocess.DEVNULL)

    def test_rehearsal_refuses_mismatched_structure(self):
        self.fixture()
        from contextlib import nullcontext
        with patch.object(b,"run_tool") as run, patch.object(b,"scratch_database",return_value=nullcontext("gb_rehearsal_test")), patch.object(b.psycopg,"connect"), patch.object(b,"inspect_schema",return_value="b"*64):
            with self.assertRaisesRegex(ValueError,"fingerprint mismatch"):
                b.rehearse(self.dest,"fixture",confirm_scratch=True)
            restore=[c for c in run.call_args_list if "--single-transaction" in c.args[1]]
            self.assertEqual(len(restore),1)
            self.assertIn("--dbname=gb_rehearsal_test",restore[0].args[1])
            self.assertNotIn("--clean",restore[0].args[1])
            self.assertNotIn("--create",restore[0].args[1])

    def test_section_hashes_fail_closed(self):
        m=self.fixture()
        m["databases"]["core"]["schema_sections"]={"columns":"a"*64}
        self.write_manifest(m)
        with self.assertRaisesRegex(ValueError,"section hashes"):b.verify(self.dest)

    def test_logical_column_order_query_preserves_constraints(self):
        connection=MagicMock()
        connection.execute.return_value.fetchall.return_value=[]
        sections=b.schema_sections(connection,"core")
        self.assertEqual(set(sections),{"schemas","relations","columns","constraints","indexes","policies","triggers","functions"})
        query=connection.execute.call_args_list[3].args[0]
        self.assertIn("row_number() OVER (PARTITION BY c.oid ORDER BY a.attnum)",query)
        self.assertIn("NOT a.attisdropped",query)
        self.assertIn("a.attgenerated",query)
        self.assertIn("pg_get_constraintdef",connection.execute.call_args_list[4].args[0])

    def test_scratch_cleanup_only_after_successful_reservation(self):
        with patch.object(b.psycopg,"connect") as connect:
            admin=connect.return_value.__enter__.return_value
            admin.execute.return_value.fetchone.return_value=("gb_admin",True)
            with self.assertRaisesRegex(RuntimeError,"fixture"):
                with b.scratch_database("fixture",5433) as name:
                    self.assertTrue(name.startswith("gb_rehearsal_"))
                    raise RuntimeError("fixture")
            statements=[str(c.args[0]) for c in admin.execute.call_args_list]
            self.assertIn("CREATE DATABASE",statements[1])
            self.assertIn("REVOKE ALL ON DATABASE",statements[2])
            self.assertIn("DROP DATABASE",statements[-1])
            self.assertTrue(all("gb_core" not in s and "gb_market" not in s for s in statements))
            admin.execute.reset_mock()
            admin.execute.side_effect=[admin.execute.return_value,RuntimeError("collision")]
            with self.assertRaises(RuntimeError):
                with b.scratch_database("fixture",5433):pass
            self.assertEqual(admin.execute.call_count,2)


    def test_exact_restore_descriptor_rechecked_and_manifest_duplicates_denied(self):
        m=self.fixture()
        path=self.dest/"core.dump"
        with self.assertRaisesRegex(ValueError,"checksum mismatch"):
            with b.verified_archive(path,m["databases"]["core"]) as stream:
                self.assertEqual(stream.read(),b"PGDMPcore")
                path.write_bytes(b"PGDMPbad!")
        original=self.dest/b.MANIFEST
        data=original.read_text()
        original.write_text(data.replace('"version": 1','"version": 1, "version": 1',1))
        with self.assertRaisesRegex(ValueError,"Duplicate backup manifest field"):
            b.read_manifest(self.dest)

    def test_rehearsal_checks_archive_again_before_restore(self):
        from contextlib import nullcontext
        manifest=self.fixture()
        with patch.object(b,"verify",return_value=manifest), \
             patch.object(b,"scratch_database",return_value=nullcontext("gb_rehearsal_test")), \
             patch.object(b,"run_tool") as run:
            (self.dest/"core.dump").write_bytes(b"changed after verify")
            with self.assertRaisesRegex(ValueError,"checksum mismatch"):
                b.rehearse(self.dest,"fixture",confirm_scratch=True)
            run.assert_not_called()


if __name__=="__main__":
    unittest.main()
