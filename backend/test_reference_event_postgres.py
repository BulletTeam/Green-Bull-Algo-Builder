"""Opt-in integration test for a fresh disposable PostgreSQL 18 CI service.

The ordinary offline unittest job skips this test. Run explicitly with
GB_EVENT_PG_TEST=yes, GB_PG_DISPOSABLE=yes and GITHUB_ACTIONS=true on a fresh
cluster; never point this test at an existing runtime database.
"""
import os
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(
    os.environ.get('GB_EVENT_PG_TEST')=='yes'
    and os.environ.get('GB_PG_DISPOSABLE')=='yes'
    and os.environ.get('GITHUB_ACTIONS')=='true',
    'requires explicitly enabled fresh disposable PostgreSQL CI service')
class ReferenceEventPostgresTests(unittest.TestCase):
    def test_source_to_postgres_owner_reader(self):
        import psycopg
        from psycopg import sql
        from sqlalchemy import URL,create_engine
        from alembic import command
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from credential_vault import LocalVault
        from pg_migrate import migrate,config_for
        from pg_provision import provision,credentials
        from pg_runtime import RuntimePool,SERVICES
        from pg_identity import PgIdentity
        from pg_reference_ci import exercise_equity_events
        from gb_backend.database.reference_event_schema import upgrade_event_schema

        password=os.environ['GB_PG_FIXTURE_PASSWORD']
        port=int(os.environ.get('GB_PG_PORT','5433'))
        args=dict(host='127.0.0.1',port=port,user='gb_admin',password=password)
        with psycopg.connect(dbname='postgres',autocommit=True,**args) as c:
            version=int(c.execute("SHOW server_version_num").fetchone()[0])
            self.assertTrue(180000<=version<190000,'PostgreSQL 18 required')
            existing=c.execute("SELECT datname FROM pg_database WHERE datname IN ('gb_core','gb_market')").fetchall()
            self.assertFalse(existing,'Refusing to touch an existing Green Bull database')
            for db in ('gb_core','gb_market'):
                c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(db)))
        for target,db in (('core','gb_core'),('market','gb_market')):
            engine=create_engine(URL.create('postgresql+psycopg',username='gb_admin',
                password=password,host='127.0.0.1',port=port,database=db),hide_parameters=True)
            try:
                if target=='core':
                    with engine.begin() as c:command.upgrade(config_for(target,c),'core_001')
                with engine.begin() as c:
                    migrate(c,target)
                    if target=='market':
                        # Exercise exactly the forthcoming migration DDL, without
                        # stamping or weakening the currently registered revision.
                        upgrade_event_schema(Operations(MigrationContext.configure(c)))
            finally:engine.dispose()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/'runtime'
            provision(directory,password,port)
            passwords=credentials(LocalVault(directory),port)
            pools={}
            try:
                for service in SERVICES:
                    pools[service]=RuntimePool(service,passwords[service],port=port,pool_size=1)
                auth=PgIdentity(pools['identity'],pools['workspace'],market_reader=pools['reader'])
                fixture_password='ci-fixture-password-123'
                auth.bootstrap_owner('owner',fixture_password)
                owner=auth.login('owner',fixture_password,'events-ci-owner')
                invite=auth.invite(owner,'eventtrader')
                auth.signup('eventtrader',fixture_password,invite)
                trader=auth.login('eventtrader',fixture_password,'events-ci-trader')
                exercise_equity_events(pools,root,auth,owner,trader)
            finally:
                for pool in pools.values():pool._engine.dispose()


if __name__ == '__main__':
    unittest.main()
