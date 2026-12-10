import json
from io import StringIO
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from contextlib import closing, redirect_stdout
from pathlib import Path

from database_inventory import build_report, inventory, main


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.path = self.home / 'gb.db'

    def tearDown(self):
        self.tmp.cleanup()

    def create(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE bars (price INTEGER)')
            db.executemany('INSERT INTO bars VALUES (?)', [(100,), (200,)])
            db.execute('CREATE TABLE "quoted""name" (token TEXT)')
            db.execute('INSERT INTO "quoted""name" VALUES (?)', ('private-token-value',))

    def test_counts_and_no_secret(self):
        self.create()
        before = self.path.read_bytes()
        result = inventory(self.path)
        self.assertEqual(result, {'status': 'ok', 'tables': {'bars': 2, 'quoted"name': 1}})
        self.assertNotIn('private-token-value', json.dumps(result))
        self.assertEqual(before, self.path.read_bytes())

    def test_missing_not_created(self):
        self.assertEqual(inventory(self.path), {'status': 'missing'})
        self.assertFalse(self.path.exists())

    def test_corrupt_file(self):
        self.path.write_bytes(b'not sqlite')
        self.assertEqual(inventory(self.path)['status'], 'unavailable')

    def test_symlink_rejected(self):
        self.create()
        link = self.home / 'link.db'
        link.symlink_to(self.path)
        self.assertEqual(inventory(link)['status'], 'unsafe_path')

    def test_directory_rejected(self):
        self.assertEqual(inventory(self.home)['status'], 'unsafe_path')

    def test_market_and_core_separated(self):
        self.create()
        result = build_report(self.home, self.home/'app.db', self.home/'auth.db')
        self.assertEqual(result['market']['gb.db']['tables']['bars'], 2)
        self.assertEqual(result['core']['identity']['status'], 'missing')
        self.assertEqual(len(result['market']), 9)

    def test_dangling_symlink_is_reported_as_unsafe(self):
        link = self.home / 'dangling.db'
        link.symlink_to(self.home / 'no-db.db')
        self.assertEqual(inventory(link), {'status': 'unsafe_path'})

    def test_inventory_query_budget_is_not_partial_success(self):
        self.create()
        ticks = iter((0.0, 6.0))
        self.assertEqual(inventory(self.path, clock=lambda: next(ticks)), {'status': 'timed_out'})

    def test_default_report_never_calls_legacy_counts_canonical_health(self):
        report = build_report(self.home, self.home/'app.db', self.home/'auth.db')
        self.assertEqual(report['postgresql']['status'], 'not_checked')
        self.assertFalse(report['postgresql']['migration_verified'])

    def test_postgresql_roles_checked_separately_without_leaking_secrets(self):
        services = ('identity', 'workspace', 'account', 'ingest', 'reader')
        pools = {name: Mock(name=name) for name in services}
        for pool in pools.values():
            pool.check_ready.return_value = True
        pools['reader'].check_ready.side_effect = RuntimeError('private-password')
        def runtime(service, supplied, *, port, pool_size):
            self.assertEqual(supplied, 'private-password')
            self.assertEqual((port, pool_size), (5434, 1))
            return pools[service]
        with patch('credential_vault.LocalVault'), \
             patch('pg_provision.credentials', return_value=dict.fromkeys(services, 'private-password')), \
             patch('pg_runtime.RuntimePool', side_effect=runtime):
            report = build_report(self.home, self.home/'app.db', self.home/'auth.db',
                                  pg_directory=self.home, pg_port=5434)['postgresql']
        self.assertEqual(report['status'], 'degraded')
        self.assertEqual(report['databases'], {'core': 'ready', 'market': 'unavailable'})
        self.assertEqual(report['services']['reader'], 'unavailable')
        self.assertFalse(report['migration_verified'])
        self.assertNotIn('private-password', json.dumps(report))
        for pool in pools.values(): pool.dispose.assert_called_once_with()

    def test_postgresql_migration_head_status_requires_all_role_guards(self):
        services = ('identity', 'workspace', 'account', 'ingest', 'reader')
        with patch('credential_vault.LocalVault'), \
             patch('pg_provision.credentials', return_value=dict.fromkeys(services, 'fixture')), \
             patch('pg_runtime.RuntimePool') as factory:
            factory.return_value.check_ready.return_value = True
            report = build_report(self.home, self.home/'app.db', self.home/'auth.db',
                                  pg_directory=self.home)['postgresql']
        self.assertEqual(report['status'], 'ready')
        self.assertTrue(report['migration_verified'])
        self.assertFalse(report['coverage_verified'])
        self.assertEqual(factory.call_count, len(services))

    def test_missing_postgresql_vault_fails_closed_without_password_read(self):
        with patch('pg_runtime.RuntimePool') as factory:
            report = build_report(self.home, self.home/'app.db', self.home/'auth.db',
                                  pg_directory=self.home)['postgresql']
        factory.assert_not_called()
        self.assertEqual(report['status'], 'credentials_unavailable')
        self.assertFalse(report['migration_verified'])

    def test_cli_fails_closed_if_ready_role_cannot_clean_up(self):
        from pg_runtime import SERVICES
        self.create()
        pools={name:Mock(name=name) for name in SERVICES}
        for pool in pools.values():pool.check_ready.return_value=True
        pools['ingest'].dispose.side_effect=RuntimeError('fixture-private-detail')
        argv=['database_inventory.py','--market-dir',str(self.home),'--app-db',str(self.home/'app.db'),
              '--auth-db',str(self.home/'auth.db'),'--pg-directory',str(self.home)]
        out=StringIO()
        with patch('sys.argv',argv), patch('credential_vault.LocalVault'), \
                patch('pg_provision.credentials',return_value=dict.fromkeys(SERVICES,'fixture')), \
                patch('pg_runtime.RuntimePool',side_effect=lambda role,*args,**kw:pools[role]), \
                redirect_stdout(out):
            self.assertEqual(main(),1)
        report=json.loads(out.getvalue())
        self.assertEqual(report['market']['gb.db']['status'],'ok')
        self.assertEqual(report['postgresql']['services']['ingest'],'unavailable')
        self.assertEqual(report['postgresql']['services']['reader'],'ready')
        self.assertEqual(report['postgresql']['status'],'degraded')
        self.assertFalse(report['postgresql']['migration_verified'])
        self.assertFalse(report['postgresql']['coverage_verified'])
        self.assertNotIn('fixture-private-detail',out.getvalue())
        for pool in pools.values():pool.dispose.assert_called_once_with()

    def test_wal_visible(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE bars (price INTEGER)')
            db.execute('INSERT INTO bars VALUES (100)')
            db.commit()
            self.assertEqual(inventory(self.path)['tables']['bars'], 1)



class ProvisionEvidenceTests(unittest.TestCase):
    def _provision_rejected(self, *, split=None, standby=None, wrong_group=False, error):
        from contextlib import nullcontext
        from gb_backend.database import pg_provision as provision
        heads=provision.DATABASES
        calls=[]
        def connect(*, dbname, **kwargs):
            conn=Mock()
            def execute(statement,*args):
                calls.append((dbname,str(statement)))
                output=Mock()
                if "pg_control_system" in str(statement):
                    output.fetchone.return_value=("gb_admin",dbname,42 if dbname==split else 41,
                                                   dbname==standby,"on" if dbname==standby else "off")
                elif statement=="SELECT current_user,current_database()":
                    output.fetchone.return_value=("gb_admin",dbname)
                elif "alembic_version" in str(statement):
                    output.fetchall.return_value=[(heads[dbname],)]
                elif "SELECT rolsuper" in str(statement):
                    output.fetchone.return_value=(True,)
                elif "SELECT rolname" in str(statement):
                    output.fetchall.return_value=[]
                elif "SELECT rolcanlogin" in str(statement):
                    output.fetchone.return_value=(wrong_group,False,False,False,False,False)
                return output
            conn.execute.side_effect=execute
            return nullcontext(conn)
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(provision.psycopg,"connect",side_effect=connect), \
                patch.object(provision,"LocalVault",side_effect=RuntimeError("fixture stopped before touching vault")) as vault:
            with self.assertRaisesRegex(RuntimeError,error):
                provision.provision(Path(tmp),"disposable-fixture")
            vault.assert_not_called()
        self.assertFalse(any(s.startswith("CREATE ROLE") for _,s in calls))

    def test_wrong_cluster_primary_is_not_provisioned(self):
        for name in ("gb_market","postgres"):
            with self.subTest(database=name):
                self._provision_rejected(split=name,error="PostgreSQL cluster mismatch")

    def test_read_only_target_is_not_provisioned(self):
        self._provision_rejected(standby="gb_market",error="Writable PostgreSQL primary required")

    def test_group_contract_is_checked_before_creating_vault(self):
        self._provision_rejected(wrong_group=True,error="Unexpected group role")

    def test_vault_passwords_must_be_distinct_per_service(self):
        from gb_backend.database import pg_provision as provision
        vault=Mock()
        invalid=dict.fromkeys(provision.SERVICES,"a"*48)
        vault.load.return_value=dict(version=1,port=5433,passwords=invalid)
        with self.assertRaisesRegex(ValueError,"distinct service credentials"):
            provision.credentials(vault,5433)

if __name__ == '__main__':
    unittest.main()
