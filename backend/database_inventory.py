"""Read-only migration inventory; never copies credentials or changes a source DB."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

MARKET = ('gb.db', 'gb_opt.db', 'gb_equity.db', 'gb_dhan.db',
          'gb_shareholding.db', 'gb_normalized.db', 'gb_gaps.db',
          'gb_exchange.db', 'gb_actions.db')


def inventory(path):
    path = Path(path)
    if not path.exists():
        return {'status': 'missing'}
    if path.is_symlink() or not path.is_file():
        return {'status': 'unsafe_path'}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            result = db.execute('PRAGMA quick_check(1)').fetchone()
            if result != ('ok',):
                return {'status': 'integrity_failed'}
            tables = db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            counts = {}
            for (name,) in tables:
                escaped = '"' + name.replace('"', '""') + '"'
                counts[name] = db.execute('SELECT count(*) FROM ' + escaped).fetchone()[0]
            return {'status': 'ok', 'tables': counts}
    except (sqlite3.Error, OSError):
        return {'status': 'unavailable'}


def build_report(market_dir, app_db, auth_db):
    market_dir = Path(market_dir)
    return {'market': {name: inventory(market_dir / name) for name in MARKET},
            'core': {'app': inventory(app_db), 'identity': inventory(auth_db)},
            'note': 'Counts are per-file snapshots, not a verified migration or cross-file consistent backup.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--market-dir', required=True, type=Path)
    p.add_argument('--app-db', required=True, type=Path)
    p.add_argument('--auth-db', required=True, type=Path)
    a = p.parse_args()
    report = build_report(a.market_dir, a.app_db, a.auth_db)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(any(x['status'] not in ('ok', 'missing') for group in ('market', 'core') for x in report[group].values()))


if __name__ == '__main__':
    raise SystemExit(main())
