# Data Center: bounded read-only database statistics and local sync controls.
import fcntl as _dc_fcntl
from contextlib import closing as _dc_closing
import ipaddress as _dc_ip
import json as _dc_json
import os as _dc_os
import shutil as _dc_shutil
import sqlite3 as _dc_sql
import subprocess as _dc_sub
import sys as _dc_sys
import threading as _dc_thread
import time as _dc_time
from pathlib import Path as _DCPath
from urllib.parse import urlsplit as _dc_urlsplit

_DC_LOCK = _dc_thread.Lock()
_DC_CHILD = None
_DC_QUERIES = {
    'gb_equity.db': {'active_stocks': 'SELECT count(*) FROM universe WHERE active=1',
        'equity_candles': 'SELECT count(*) FROM daily_bars',
        'stocks_with_prices': "SELECT count(*) FROM universe u WHERE active=1 AND EXISTS (SELECT 1 FROM daily_bars b WHERE b.isin=u.isin AND source='yahoo')",
        'financial_snapshots': 'SELECT count(*) FROM snapshots'},
    'gb_dhan.db': {'dhan_series': 'SELECT count(*) FROM series', 'dhan_candles': 'SELECT count(*) FROM bars'},
    'gb_shareholding.db': {'shareholding_filings': 'SELECT count(*) FROM shp_filings',
        'stored_xbrl': "SELECT count(*) FROM shp_filings WHERE status='stored'"},
    'gb_normalized.db': {'normalized_facts': 'SELECT count(*) FROM facts'},
    'gb_gaps.db': {'calendar_days': 'SELECT count(DISTINCT day) FROM sessions',
        'gap_candidates': "SELECT count(*) FROM gaps WHERE status='candidate'"},
    'gb.db': {'upstox_spot_candles': 'SELECT count(*) FROM bars', 'upstox_futures_candles': 'SELECT count(*) FROM fvol'},
    'gb_exchange.db': {'exchange_eod_rows': 'SELECT count(*) FROM eod', 'delivery_rows': 'SELECT count(*) FROM delivery'},
    'gb_actions.db': {'corporate_action_events': 'SELECT count(*) FROM action_events'},
    'gb_opt.db': {'upstox_contracts': 'SELECT count(*) FROM contracts', 'upstox_option_candles': 'SELECT count(*) FROM obars'},
}
_DC_GROUPS = {'gb_exchange.db': ('exchange_jobs', 'SELECT status,count(*) FROM report_jobs GROUP BY status'),
              'gb_dhan.db': ('dhan_jobs', 'SELECT status,count(*) FROM jobs GROUP BY status'),
              'gb_equity.db': ('equity_tasks', 'SELECT status,count(*) FROM sync_state GROUP BY status'),
              'gb_shareholding.db': ('filing_jobs', 'SELECT status,count(*) FROM shp_filings GROUP BY status')}


def dc_legacy_denial():
    """A loopback peer is not an authenticated private-desk owner.

    The standalone Builder has no trusted identity principal; central
    coverage belongs to the HTTPS Desk Admin. Local scheduler functions
    remain internal operator utilities, never legacy browser authority.
    """
    return {'error': 'admin_authentication_required',
            'detail': 'Open the authenticated Desk Admin Control Centre.',
            'state': 'unauthorized'}


def dc_home():
    source = DATA.get('src') or {}
    return _DCPath(source.get('db_dir') or _dc_os.environ.get('GB_HOME') or _DCPath.home()/'greenbull-data').expanduser().resolve()


def dc_locked(path):
    if not path.exists():
        return False
    try:
        with path.open('rb') as f:
            try:
                _dc_fcntl.flock(f, _dc_fcntl.LOCK_EX | _dc_fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False
    except OSError:
        return None


def dc_summary(home):
    home = _DCPath(home).resolve()
    out = {'metrics': {}, 'groups': {}, 'files': [], 'stages': {}, 'errors': [],
           'running': dc_locked(home/'.central_sync.lock'), 'pause_requested': (home/'.central_sync.pause').exists(),
           'tokens': {'dhan': bool(_dc_os.environ.get('DHAN_ACCESS_TOKEN')) or (home/'dhan_access_token.txt').is_file(),
                      'upstox': (home/'upstox_token.txt').is_file()}, 'free_bytes': None}
    try:
        out['free_bytes'] = _dc_shutil.disk_usage(home).free
    except OSError:
        pass
    for name, queries in _DC_QUERIES.items():
        path = home/name
        out['metrics'].update({key: None for key in queries})
        group = _DC_GROUPS.get(name)
        if group:
            out['groups'][group[0]] = None
        if not path.is_file():
            continue
        size = 0
        for suffix in ('', '-wal', '-shm'):
            try:
                size += _DCPath(str(path)+suffix).stat().st_size
            except OSError:
                pass
        out['files'].append({'name': name, 'bytes': size})
        try:
            with _dc_closing(_dc_sql.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.1)) as c:
                for key, query in queries.items():
                    try:
                        deadline = _dc_time.monotonic()+.15
                        c.set_progress_handler(lambda: int(_dc_time.monotonic()>deadline), 1000)
                        out['metrics'][key] = c.execute(query).fetchone()[0]
                    except _dc_sql.Error:
                        out['errors'].append(key)
                if group:
                    try:
                        deadline = _dc_time.monotonic()+.15
                        c.set_progress_handler(lambda: int(_dc_time.monotonic()>deadline), 1000)
                        out['groups'][group[0]] = dict(c.execute(group[1]))
                    except _dc_sql.Error:
                        out['errors'].append(group[0])
        except _dc_sql.Error:
            out['errors'].append(name)
    try:
        state = _dc_json.loads((home/'central_sync_state.json').read_text())
        if isinstance(state, dict):
            for k, v in state.items():
                if isinstance(v, dict) and isinstance(v.get('at'), int) and v.get('status') in ('exited_zero','failed','timeout','low_storage'):
                    out['stages'][k] = {'at': v['at'], 'status': v['status']}
    except (OSError, ValueError):
        pass
    return out


def dc_local_request(peer, host, origin=None, mutation=False):
    try:
        if not _dc_ip.ip_address(peer).is_loopback:
            return False
        u = _dc_urlsplit('http://'+host)
        if u.hostname not in ('127.0.0.1','localhost','::1') or u.username or u.password or u.path or u.query or u.fragment:
            return False
        if u.port is not None and not 1 <= u.port <= 65535:
            return False
        return not mutation or origin == 'http://'+host
    except (ValueError, TypeError):
        return False


def dc_control(home, backend, action):
    global _DC_CHILD
    home = _DCPath(home).resolve()
    script = _DCPath(backend).resolve()/'central_sync.py'
    if action not in ('start','pause','resume'):
        raise ValueError('unknown action')
    if not script.is_file():
        raise ValueError('central_sync.py not found; configure backend path')
    with _DC_LOCK:
        home.mkdir(parents=True, exist_ok=True)
        flag = home/'.central_sync.pause'
        if action == 'pause':
            flag.touch(exist_ok=True)
            return {'ok': True, 'state': 'pause_requested'}
        if _dc_shutil.disk_usage(home).free < 5_000_000_000:
            raise ValueError('less than 5 GB free')
        if dc_locked(home/'.market_sync.lock') is not False or globals().get('UPD', {}).get('running'):
            raise ValueError('legacy updater running or lock unavailable')
        locked = dc_locked(home/'.central_sync.lock')
        if locked is None:
            raise ValueError('central lock unavailable')
        flag.unlink(missing_ok=True)
        if locked or (_DC_CHILD is not None and _DC_CHILD.poll() is None):
            return {'ok': True, 'state': 'resume_requested'}
        env = dict(_dc_os.environ, GB_HOME=str(home))
        _DC_CHILD = _dc_sub.Popen([_dc_sys.executable, str(script), 'loop'], cwd=str(script.parent), env=env,
                                  stdout=_dc_sub.DEVNULL, stderr=_dc_sub.STDOUT, start_new_session=True)
        return {'ok': True, 'state': 'start_requested'}
