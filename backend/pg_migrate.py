"""Versioned PostgreSQL development schema. No SQLite copying or live orders."""
import argparse
import getpass
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parent / 'pg_migrations'
DATABASES = {'core': 'gb_core', 'market': 'gb_market'}
HEADS = {'core': 'core_082', 'market': 'market_011'}


def config_for(name, connection=None, output=None):
    if name not in DATABASES:
        raise ValueError('Unknown migration target')
    cfg = Config(output_buffer=output)
    cfg.set_main_option('script_location', str(ROOT / name))
    if connection is not None:
        cfg.attributes['connection'] = connection
    return cfg


def _registered_config(name,connection=None):
    cfg=config_for(name,connection)
    expected=HEADS[name]
    if tuple(ScriptDirectory.from_config(cfg).get_heads())!=(expected,):
        raise RuntimeError('Migration directory head differs from registered target')
    return cfg,expected


def migrate(connection, name):
    if name not in DATABASES:raise ValueError('Unknown migration target')
    if not connection.in_transaction():raise RuntimeError('Migration requires an active transaction')
    cfg,expected=_registered_config(name,connection)
    if connection.exec_driver_sql('SELECT current_database()').scalar_one() != DATABASES[name]:
        raise RuntimeError('Wrong target database')
    connection.exec_driver_sql("SET LOCAL statement_timeout='30s'")
    connection.exec_driver_sql("SET LOCAL lock_timeout='5s'")
    connection.exec_driver_sql('SET LOCAL search_path=public')
    # Serialize migration runners on the target database, in the same transaction.
    connection.exec_driver_sql('SELECT pg_advisory_xact_lock(573418681)')
    command.upgrade(cfg, expected)
    revision = MigrationContext.configure(connection).get_current_revision()
    if revision != expected:
        raise RuntimeError('Unexpected schema revision')
    return revision


def run(mode):
    if mode not in ('sql','check','apply'):raise ValueError('Unknown migration mode')
    # Resolve every registered script target before opening either database.
    checked={name:_registered_config(name) for name in DATABASES}
    if mode == 'sql':
        for name,(cfg,expected) in checked.items():
            print('-- Target: ' + DATABASES[name])
            command.upgrade(cfg, expected, sql=True)
        return
    from sqlalchemy import URL, create_engine
    from sqlalchemy.pool import NullPool
    password = getpass.getpass('PostgreSQL password: ')
    for name, db in DATABASES.items():
        engine = create_engine(URL.create('postgresql+psycopg', username='gb_admin', password=password,
                                          host='127.0.0.1', port=5433, database=db),
                               poolclass=NullPool, hide_parameters=True, connect_args={'connect_timeout': 5})
        try:
            with engine.connect() as conn:
                tx = conn.begin()
                try:
                    revision = migrate(conn, name)
                    if mode == 'apply':
                        tx.commit()
                        print(db, revision, 'COMMITTED')
                    else:
                        tx.rollback()
                        print(db, revision, 'CHECK PASS; ROLLED BACK')
                finally:
                    if tx.is_active:
                        tx.rollback()
        finally:
            engine.dispose()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', choices=['sql', 'check', 'apply'])
    p.add_argument('--confirm-dev', action='store_true')
    a = p.parse_args()
    if a.mode == 'apply' and not a.confirm_dev:
        p.error('apply requires --confirm-dev; development databases only')
    try:
        run(a.mode)
    except Exception as exc:
        # No connection string or exception text in the terminal output.
        print('MIGRATION FAILED:', type(exc).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
