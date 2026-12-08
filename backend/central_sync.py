"""Bounded Termux orchestration; a successful exit does not certify coverage."""
import argparse
import datetime as dt
import fcntl
import json
import os
import shutil
import signal
import subprocess
import stat
import sys
import tempfile
import time
from pathlib import Path
from gb_backend.reliability.guardian import ingestion_guard

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))


def plan(home, env, day):
    # name, argv, repeat seconds, maximum run seconds, prerequisite
    jobs = [('universe', ['equity_ingest.py', 'universe'], 86400, 180, None)]
    if env.get('DHAN_ACCESS_TOKEN'):
        start = day - dt.timedelta(days=365 * 5 - 2)
        jobs += [('manifest', ['dhan_manifest.py', '--start', start.isoformat()], 86400, 300, 'universe'),
                 ('dhan', ['dhan_ingest.py', 'sync', '--limit', '20'], 3600, 1800, 'manifest')]
    if (home / 'upstox_token.txt').is_file():
        jobs += [('upstox_spot', ['downloader.py'], 900 if (home/'.pg_archive_sync.enabled').is_file() else 86400, 1800, None),
                 ('upstox_futures', ['futures.py'], 86400, 1800, None),
                 ('upstox_options', ['options.py'], 86400, 1800, 'upstox_spot')]
    jobs += [('equity_prices', ['equity_batch.py', 'prices', '--limit', '100'], 900, 1800, 'universe'),
             ('equity_fundamentals', ['equity_batch.py', 'fundamentals', '--limit', '100'], 900, 1800, 'universe'),
             ('shareholding', ['shareholding_ingest.py', 'sync', '--limit', '30'], 3600, 1800, 'universe'),
             ('normalize', ['normalize_data.py', 'sync'], 3600, 1800, None)]
    if (home / 'exchange_sync.enabled').is_file():
        jobs += [('exchange_reports', ['exchange_sync.py', 'sync', '--from', (day-dt.timedelta(days=30)).isoformat(), '--to', day.isoformat(), '--limit', '20'], 3600, 900, None)]
    if (home / 'gb_gaps.db').is_file():
        jobs += [('audit', ['gap_recovery.py', 'audit', '--from', (day-dt.timedelta(days=30)).isoformat(), '--to', day.isoformat()], 86400, 1800, None),
                 ('queue', ['gap_recovery.py', 'queue'], 3600, 300, 'audit')]
    # Explicit opt-in only. Reuse the bounded scheduler rather than adding a
    # competing supervisor or downloading a second copy of the archive.
    if (home / '.pg_archive_sync.enabled').is_file():
        jobs.append(('pg_archive', ['central_archive_sync.py','sync'], 900, 1800, None))
    return jobs


def source_health(home=None,*,now=None,env=None):
    """Read the existing scheduler journal without fetching data or credentials."""
    home=Path(home or HOME)
    now=now or dt.datetime.now(IST)
    stamp=int(now.timestamp())
    env=os.environ if env is None else env
    # Do not open the Dhan token. Presence only determines the schedule.
    token=home/'dhan_access_token.txt'
    dhan=bool(env.get('DHAN_ACCESS_TOKEN'))
    if not dhan:
        try:
            info=token.lstat()
            dhan=stat.S_ISREG(info.st_mode) and not info.st_mode&0o077
        except OSError:pass
    jobs=plan(home,{'DHAN_ACCESS_TOKEN':'configured'} if dhan else {},now.astimezone(IST).date())
    allowed={'universe','manifest','dhan','upstox_spot','upstox_futures','upstox_options',
             'equity_prices','equity_fundamentals','shareholding','normalize','exchange_reports','audit','queue','pg_archive'}
    journal=home/'central_sync_state.json'
    state={};journal_state='unavailable'
    try:
        fd=os.open(journal,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o022 or st.st_size>65536:
                raise ValueError('unsafe scheduler state')
            with os.fdopen(fd,'rb') as stream:
                fd=-1;raw=stream.read(65537)
            if len(raw)>65536:raise ValueError('oversized scheduler state')
            parsed=json.loads(raw)
            if not isinstance(parsed,dict):raise ValueError('invalid scheduler state')
            for name,item in parsed.items():
                if name not in allowed:continue
                if not isinstance(item,dict) or set(item)!={'at','status'} or type(item['at']) is not int or not 0<=item['at']<=stamp:
                    raise ValueError('invalid scheduler entry')
                if item['status'] not in ('exited_zero','failed','low_storage','timeout','paused'):
                    raise ValueError('invalid scheduler outcome')
                state[name]=item
            journal_state='stored'
        finally:
            if fd>=0:os.close(fd)
    except (OSError,ValueError,TypeError):state={}
    configured={j[0]:j for j in jobs}
    rows=[]
    for name in sorted(allowed):
        j=configured.get(name);old=state.get(name)
        outcome=old['status'] if old else None
        age=stamp-old['at'] if old else None
        if j is None:condition='not_configured'
        elif journal_state!='stored':condition='journal_unavailable'
        elif old is None:condition='not_run'
        elif outcome=='paused' and (home/'.central_sync.pause').exists():condition='paused'
        elif eligible(j,state,stamp):condition='due_or_retry'
        elif j[4] and state.get(j[4],{}).get('status')!='exited_zero':condition='dependency_unavailable'
        else:condition='recent_attempt'
        rows.append(dict(job=name,configured=j is not None,outcome=outcome,state=condition,
                         last_attempt_at=dt.datetime.fromtimestamp(old['at'],IST).isoformat() if old else None,age_seconds=age))
    def space(path):
        try:return shutil.disk_usage(path).free
        except OSError:return None
    pg=Path(env.get('GB_PG_DATA',str(Path.home()/'greenbull-pg/data')))
    return dict(journal_state=journal_state,jobs=rows,paused=(home/'.central_sync.pause').exists(),
                archive_paused=(home/'.pg_archive_sync.pause').exists(),
                source_free_bytes=space(home),postgres_free_bytes=space(pg),
                coverage_verified=False,live=False,
                note='Latest local scheduler attempts only. Successful process exit is not provider coverage or live health certification.')


def eligible(job, state, stamp):
    name, _, interval, _, dependency = job
    if dependency and state.get(dependency, {}).get('status') != 'exited_zero':
        return False
    old = state.get(name, {})
    wait = 0 if old.get('status') == 'paused' else interval if old.get('status') == 'exited_zero' else 900
    return stamp - old.get('at', 0) >= wait


def save(path, state):
    path=Path(path)
    data=json.dumps(state,indent=2,allow_nan=False).encode()
    if len(data)>65536:raise ValueError("oversized scheduler state")
    try:
        old=path.lstat()
    except FileNotFoundError:pass
    else:
        if not stat.S_ISREG(old.st_mode) or old.st_uid!=os.getuid() or old.st_mode&0o022 or old.st_nlink!=1:
            raise PermissionError("unsafe scheduler state")
    fd,tmp=tempfile.mkstemp(prefix=".central-sync-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
        dfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def environment(home, environ):
    env = dict(environ, GB_HOME=str(home))
    token = home / 'dhan_access_token.txt'
    if not env.get('DHAN_ACCESS_TOKEN'):
        try:
            fd=os.open(token,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,'rb') as stream:
                info=os.fstat(stream.fileno())
                if stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and not info.st_mode&0o077 and info.st_nlink==1 and 0<info.st_size<=8192:
                    value=stream.read(8193)
                    if len(value)<=8192:
                        access=value.decode('utf-8').strip()
                        if access and not any(ch.isspace() for ch in access):env['DHAN_ACCESS_TOKEN']=access
        except (OSError,UnicodeError):pass
    return env


def guarded(args, home, env, reserve, timeout, poll=2):
    """Guard before and during a worker; pause does not mark success or lose its cursor."""
    home=Path(home)
    pg_enabled=(home/'.pg_archive_sync.enabled').exists()
    volumes=(Path(env.get('GB_PG_DATA',str(Path.home()/'greenbull-pg/data'))),) if pg_enabled else ()
    def check():
        return ingestion_guard(home,max(1_000_000_000,reserve),volumes=volumes,
                               paused=lambda:(home/'.central_sync.pause').exists() or (pg_enabled and (home/'.pg_archive_sync.pause').exists()))
    reason=check()
    if reason:return reason
    p = subprocess.Popen([sys.executable, *args], cwd=ROOT, env=env, start_new_session=True)
    deadline = time.monotonic() + timeout
    try:
        while True:
            reason=check()
            if reason:return reason
            rc = p.poll()
            if rc is not None:return 'exited_zero' if rc == 0 else 'failed'
            if time.monotonic() >= deadline:return 'timeout'
            time.sleep(poll)
    finally:
        if p.poll() is None:
            try: os.killpg(p.pid, signal.SIGINT)
            except ProcessLookupError: pass
            try: p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try: os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                p.wait()


def cycle(jobs, state, path, runner, clock=time.time, paused=lambda: False):
    for job in jobs:
        if paused(): break
        name, args, _, timeout, dependency = job
        if not eligible(job, state, clock()): continue
        try: result = runner(args, timeout)
        except OSError: result = 'failed'
        if result not in ('exited_zero','failed','low_storage','timeout','paused'):result='failed'
        candidate={**state,name:{'at':int(clock()),'status':result}}
        save(path,candidate)
        state.update(candidate)
        print(name, result, flush=True)
        if result in ('low_storage','paused'): break


def main():
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=['sync', 'status', 'loop'])
    p.add_argument('--min-free-gb', type=float, default=5)
    a = p.parse_args()
    if not 1 <= a.min_free_gb <= 100: p.error('invalid reserve')
    HOME.mkdir(parents=True, exist_ok=True)
    path = HOME / 'central_sync_state.json'
    if a.command == 'status':
        print(path.read_text() if path.exists() else '{}')
        return
    with open(HOME / '.central_sync.lock', 'a') as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Central sync already running')
            return
        state = json.loads(path.read_text()) if path.exists() else {}
        while True:
            env = environment(HOME, os.environ)
            day = dt.datetime.now(IST).date()
            cycle(plan(HOME, env, day), state, path,
                  lambda args, timeout: guarded(args, HOME, env, int(a.min_free_gb*1e9), timeout),
                  paused=lambda: (HOME / '.central_sync.pause').exists())
            if a.command == 'sync': break
            time.sleep(900)

if __name__ == '__main__': main()
