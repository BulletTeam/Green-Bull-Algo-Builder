"""Read-only legacy and PostgreSQL inventory. No credential export or mutation.

Exact SQLite counts are bounded by a per-file time budget. PostgreSQL inventory
uses fixed table names, restricted service logins and explicit source coverage.
Never treat estimated counts, missing rows or unavailable coverage as zero.
"""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone

MARKET = ('gb.db', 'gb_opt.db', 'gb_equity.db', 'gb_dhan.db',
          'gb_shareholding.db', 'gb_normalized.db', 'gb_gaps.db',
          'gb_exchange.db', 'gb_actions.db')

PG_TABLES = (
    'instruments', 'daily_observations', 'index_minute_bars', 'financial_facts',
    'import_batches', 'instrument_reference_revisions', 'contract_revisions',
    'derivative_observations', 'session_calendar_revisions', 'market_event_revisions',
    'coverage_receipts', 'ingestion_jobs', 'ingestion_attempts',
)


def inventory(path, *, budget_seconds=5):
    path = Path(path)
    if not isinstance(budget_seconds,(int,float)) or isinstance(budget_seconds,bool) or not 0 < budget_seconds <= 30:
        raise ValueError("Invalid inventory budget")
    if path.is_symlink():
        return {'status': 'unsafe_path'}
    if not path.exists():
        return {'status': 'missing'}
    if not path.is_file():
        return {'status': 'unsafe_path'}
    deadline = time.monotonic() + budget_seconds
    timed_out = False
    def interrupt():
        nonlocal timed_out
        timed_out = time.monotonic() >= deadline
        return int(timed_out)
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=min(2,budget_seconds))) as db:
            db.set_progress_handler(interrupt, 1000)
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            if db.execute('PRAGMA quick_check(1)').fetchone() != ('ok',):
                return {'status': 'integrity_failed'}
            tables = db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name LIMIT 513").fetchall()
            if len(tables)>512:
                return {'status':'table_limit'}
            counts = {}
            for (name,) in tables:
                escaped = '"' + name.replace('"', '""') + '"'
                counts[name] = db.execute('SELECT count(*) FROM ' + escaped).fetchone()[0]
            return {'status':'ok','tables':counts}
    except (sqlite3.Error,OSError):
        return {'status':'timeout' if timed_out else 'unavailable'}


def file_sizes(path):
    """Physical cache bytes (including WAL/SHM), not logical history coverage."""
    path=Path(path)
    sizes={}
    for label,p in [('database',path),('wal',Path(str(path)+'-wal')),('shm',Path(str(path)+'-shm'))]:
        try:
            if p.is_symlink() or (p.exists() and not p.is_file()):
                sizes[label]=None
            else:
                sizes[label]=p.stat().st_size if p.exists() else 0
        except OSError:
            sizes[label]=None
    return dict(sizes, total_bytes=sum(sizes.values()) if all(v is not None for v in sizes.values()) else None)


def build_report(market_dir,app_db,auth_db):
    market_dir=Path(market_dir)
    paths={name:market_dir/name for name in MARKET}
    return {
        'market':{name:inventory(path) for name,path in paths.items()},
        'core':{'app':inventory(app_db),'identity':inventory(auth_db)},
        'storage':{'market':{name:file_sizes(path) for name,path in paths.items()},
                   'core':{'app':file_sizes(app_db),'identity':file_sizes(auth_db)}},
        'note':'Counts are per-file snapshots, not a verified migration or cross-file consistent backup.',
    }


def postgres_inventory(reader, *, limit=100):
    """Restricted market reader; statistics are estimates, coverage is a receipt.

    One read-only transaction. No cross-user account, private payload, schema
    enumeration outside the fixed public market allowlist or arbitrary SQL.
    """
    if getattr(reader,'service',None)!='reader':
        raise ValueError("Restricted market reader required")
    if type(limit) is not int or not 1<=limit<=500:
        raise ValueError("Invalid coverage limit")
    from sqlalchemy import text
    try:
        with reader.transaction() as c:
            if c.execute(text("SELECT current_database()")).scalar_one()!='gb_market':
                return {'status':'wrong_database'}
            # reltuples is explicitly an estimate; -1 means unanalyzed/unknown.
            rows=c.execute(text("""SELECT relname,reltuples,pg_total_relation_size(p.oid) AS bytes
                FROM pg_catalog.pg_class p JOIN pg_catalog.pg_namespace n ON n.oid=p.relnamespace
                WHERE n.nspname='gb_market' AND p.relkind='r' AND relname=ANY(:names)
                ORDER BY relname"""),{'names':list(PG_TABLES)}).mappings().all()
            tables={r['relname']:dict(estimated_rows=None if r['reltuples']<0 else round(r['reltuples']),
                   bytes=r['bytes']) for r in rows}
            missing=sorted(set(PG_TABLES)-set(tables))
            if missing:
                return {'status':'schema_incomplete','tables':tables,'missing_tables':missing}
            # Read recent immutable receipts, bounded by
            # an explicit row limit. No calendar completeness inference.
            receipts=c.execute(text("""SELECT dataset,provider,scope_key,from_day,through_day,
                       observed_count,expected_count,missing_count,observed_at,digest
                FROM gb_market.coverage_receipts
                ORDER BY observed_at DESC,digest LIMIT :lim"""),{'lim':limit+1}).mappings().all()
            coverage=[]
            for row in receipts[:limit]:
                item=dict(row)
                for k in ('from_day','through_day','observed_at'):
                    item[k]=item[k].isoformat()
                coverage.append(item)
            watermark=c.execute(text("SELECT max(trade_day) FROM gb_market.daily_observations")).scalar_one()
            return {'status':'ok','tables':tables,'total_relation_bytes':sum(r['bytes'] for r in tables.values()),
                    'daily_watermark':watermark.isoformat() if watermark else None,
                    'coverage':coverage,'coverage_truncated':len(receipts)>limit,
                    'observed_at':datetime.now(timezone.utc).isoformat(),
                    'counts_are_estimates':True,'complete_history_verified':False}
    except Exception as exc:
        # Do not return SQL error text, connection URLs or credentials.
        return {'status':'unavailable','reason':type(exc).__name__}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--market-dir',required=True,type=Path)
    p.add_argument('--app-db',required=True,type=Path)
    p.add_argument('--auth-db',required=True,type=Path)
    p.add_argument('--runtime-dir',type=Path,help='Optional provisioned local vault for restricted PostgreSQL reader')
    p.add_argument('--pg-port',type=int,default=5433)
    a=p.parse_args(argv)
    if not 1<=a.pg_port<=65535:
        p.error('Invalid PostgreSQL port')
    report=build_report(a.market_dir,a.app_db,a.auth_db)
    if a.runtime_dir is not None:
        pool=None
        try:
            from pg_provision import credentials
            from credential_vault import LocalVault
            from pg_runtime import RuntimePool
            pw=credentials(LocalVault(a.runtime_dir),a.pg_port)
            pool=RuntimePool('reader',pw['reader'],port=a.pg_port,pool_size=1)
            report['postgres']=postgres_inventory(pool)
        except Exception as exc:
            report['postgres']={'status':'unavailable','reason':type(exc).__name__}
        finally:
            if pool is not None:pool.dispose()
    print(json.dumps(report,indent=2,sort_keys=True))
    errors=any(x['status'] not in ('ok','missing') for group in ('market','core') for x in report[group].values())
    return int(errors or ('postgres' in report and report['postgres']['status']!='ok'))


if __name__=='__main__':
    raise SystemExit(main())
