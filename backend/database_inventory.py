"""Read-only migration inventory; never copies credentials or changes a source DB."""
import argparse
import json
import sqlite3
from time import monotonic
from contextlib import closing
from pathlib import Path

MARKET = ('gb.db', 'gb_opt.db', 'gb_equity.db', 'gb_dhan.db',
          'gb_shareholding.db', 'gb_normalized.db', 'gb_gaps.db',
          'gb_exchange.db', 'gb_actions.db')


def inventory(path, *, clock=monotonic):
    path = Path(path)
    if path.is_symlink():
        return {'status': 'unsafe_path'}
    if not path.exists():
        return {'status': 'missing'}
    if not path.is_file():
        return {'status': 'unsafe_path'}
    deadline = clock() + 5
    exhausted = False

    def progress():
        nonlocal exhausted
        exhausted = clock() >= deadline
        return int(exhausted)

    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            if progress():
                return {'status': 'timed_out'}
            db.set_progress_handler(progress, 1000)
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('BEGIN')
            result = db.execute('PRAGMA quick_check(1)').fetchone()
            if result != ('ok',):
                return {'status': 'integrity_failed'}
            tables = db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            counts = {}
            for (name,) in tables:
                escaped = '"' + name.replace('"', '""') + '"'
                counts[name] = db.execute('SELECT count(*) FROM ' + escaped).fetchone()[0]
            if progress():
                return {'status': 'timed_out'}
            return {'status': 'ok', 'tables': counts}
    except (sqlite3.Error, OSError):
        return {'status': 'timed_out' if exhausted else 'unavailable'}


def postgres_health(directory=None, *, port=5433):
    """Use the existing bounded role and schema checks; never create or migrate."""
    report = dict(status='not_checked', databases={}, services={}, migration_verified=False,
                  coverage_verified=False, scope='runtime_role_and_schema_head_only')
    if directory is None:
        return report
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('invalid PostgreSQL port')
    try:
        from credential_vault import LocalVault
        from pg_provision import credentials
        from pg_runtime import RuntimePool, SERVICES
        passwords = credentials(LocalVault(Path(directory)), port)
    except Exception:
        # Never log exception text from the vault or database drivers.
        return dict(report, status='credentials_unavailable')

    for service in SERVICES:
        pool = None
        state = 'unavailable'
        try:
            pool = RuntimePool(service, passwords[service], port=port, pool_size=1)
            if pool.check_ready() is True:
                state = 'ready'
        except Exception:
            pass
        finally:
            if pool is not None:
                try:
                    pool.dispose()
                except Exception:
                    # Conservatively fail if the health probe cannot clean up.
                    state = 'unavailable'
        report['services'][service] = state

    for key, db in (('core', 'gb_core'), ('market', 'gb_market')):
        members = [report['services'][service] for service, (target, _, _) in SERVICES.items() if target == db]
        report['databases'][key] = 'ready' if members and all(s == 'ready' for s in members) else 'unavailable'
    if set(report['databases'].values()) == {'ready'}:
        report.update(status='ready', migration_verified=True)
    else:
        report['status'] = 'degraded' if 'ready' in report['services'].values() else 'unavailable'
    return report


def build_report(market_dir, app_db, auth_db, *, pg_directory=None, pg_port=5433):
    market_dir = Path(market_dir)
    return {'market': {name: inventory(market_dir / name) for name in MARKET},
            'core': {'app': inventory(app_db), 'identity': inventory(auth_db)},
            'postgresql': postgres_health(pg_directory, port=pg_port),
            'note': 'SQLite counts are per-file legacy snapshots, not a verified migration or backup. PostgreSQL is authoritative.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--market-dir', required=True, type=Path)
    p.add_argument('--app-db', required=True, type=Path)
    p.add_argument('--auth-db', required=True, type=Path)
    p.add_argument('--pg-directory', type=Path, help='Opt in to read-only PostgreSQL runtime health checks')
    p.add_argument('--pg-port', type=int, default=5433)
    a = p.parse_args()
    if not 1 <= a.pg_port <= 65535:
        p.error('invalid PostgreSQL port')
    report = build_report(a.market_dir, a.app_db, a.auth_db, pg_directory=a.pg_directory, pg_port=a.pg_port)
    print(json.dumps(report, indent=2, sort_keys=True))
    legacy_bad = any(x['status'] not in ('ok', 'missing') for group in ('market', 'core') for x in report[group].values())
    canonical_bad = report['postgresql']['status'] not in ('not_checked', 'ready')
    return int(legacy_bad or canonical_bad)


if __name__ == '__main__':
    raise SystemExit(main())
