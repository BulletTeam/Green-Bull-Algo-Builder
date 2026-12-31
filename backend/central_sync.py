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
# Allow worker SIGINT/SIGKILL cleanup and the atomic state write.
CYCLE_CLEANUP_SECONDS = 15


def plan(home, env, day):
    # name, argv, repeat seconds, maximum run seconds, prerequisite
    jobs = [('universe', ['equity_ingest.py', 'universe'], 86400, 180, None)]
    if env.get('DHAN_ACCESS_TOKEN'):
        start = day - dt.timedelta(days=365 * 5 - 2)
        jobs += [('manifest', ['dhan_manifest.py', '--start', start.isoformat()], 86400, 300, 'universe'),
                 ('dhan', ['dhan_ingest.py', 'sync', '--limit', '20'], 3600, 1800, 'manifest')]
    if (home / 'upstox_token.txt').is_file():
        # downloader.py, futures.py and options.py resume from their per-contract
        # completion marks, so with the PostgreSQL archive enabled they re-run every
        # 15 minutes: a multi-year backfill finishes in hours instead of one
        # 30-minute slice per day. Finished work is skipped and costs no requests.
        fast = 900 if (home/'.pg_archive_sync.enabled').is_file() else 86400
        jobs += [('upstox_spot', ['downloader.py'], fast, 1800, None),
                 ('upstox_futures', ['futures.py'], fast, 1800, None),
                 ('upstox_options', ['options.py'], fast, 1800, 'upstox_spot')]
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
                live_recovery=live_recovery_status(home,stamp),
                live_capture=live_capture_status(home,stamp),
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
            remaining = deadline - time.monotonic()
            if remaining <= 0:return 'timeout'
            time.sleep(min(poll, remaining))
    finally:
        if p.poll() is None:
            try: os.killpg(p.pid, signal.SIGINT)
            except ProcessLookupError: pass
            try: p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try: os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                p.wait()


def cycle(jobs, state, path, runner, clock=time.time, paused=lambda: False, *,
          deadline=None, monotonic=time.monotonic):
    for job in jobs:
        if paused(): break
        name, args, _, timeout, dependency = job
        if not eligible(job, state, clock()): continue
        if deadline is not None:
            remaining = deadline - monotonic() - CYCLE_CLEANUP_SECONDS
            if remaining <= 0:
                print('cycle_budget_exhausted; remaining jobs left due', flush=True)
                break
            timeout = min(timeout, remaining)
        try: result = runner(args, timeout)
        except OSError: result = 'failed'
        if result not in ('exited_zero','failed','low_storage','timeout','paused'):result='failed'
        candidate={**state,name:{'at':int(clock()),'status':result}}
        save(path,candidate)
        state.update(candidate)
        print(name, result, flush=True)
        if result in ('low_storage','paused'): break



def live_recovery_enabled(home):
    """Owner opt-in to store licensed shared market data; never enables orders."""
    from gb_backend.security.credential_vault import read_private
    try:
        raw=read_private(Path(home)/'.live_market_capture.enabled')
        if len(raw)>1024:return False
        cfg=json.loads(raw)
        if cfg!={'version':1,'provider':'upstox','shared_market_data_authorized':True}:
            return False
        st=(Path(home)/'upstox_token.txt').lstat()
        return stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode&0o077 and st.st_nlink==1 and 0<st.st_size<=8192
    except (OSError,ValueError,TypeError):return False


def _live_pool():
    from pg_provision import DEFAULT_DIR,credentials
    from credential_vault import LocalVault
    from pg_runtime import RuntimePool
    port=int(os.environ.get('GB_PG_PORT','5433'))
    directory=Path(os.environ.get('GB_RUNTIME_DIR',str(DEFAULT_DIR)))
    return RuntimePool('ingest',credentials(LocalVault(directory),port)['ingest'],port=port,pool_size=1)


def _guardian_identity_pool():
    from pg_provision import DEFAULT_DIR,credentials
    from credential_vault import LocalVault
    from pg_runtime import RuntimePool
    port=int(os.environ.get('GB_PG_PORT','5433'))
    directory=Path(os.environ.get('GB_RUNTIME_DIR',str(DEFAULT_DIR)))
    return RuntimePool('identity',credentials(LocalVault(directory),port)['identity'],port=port,pool_size=1)


def guardian_gap_repair_once(home,reserve,*,identity_factory=_guardian_identity_pool,pool_factory=_live_pool,repair=None):
    """Explicit one-shot server operator command, no schedule or pause change.

    Existing licensed shared capture opt-in and ingestion storage gate are
    required in addition to the owner-enforced Guardian policy. Main owns the
    normal central scheduler lock, preventing two acquisition processes.
    """
    from gb_backend.reliability.playbooks import missing_data_permission
    home=Path(home)
    def guard():
        if not live_recovery_enabled(home):return 'paused'
        pg=Path(os.environ.get('GB_PG_DATA',str(Path.home()/'greenbull-pg/data')))
        return ingestion_guard(home,reserve,volumes=(pg,))
    blocked=guard()
    if blocked:return dict(state=blocked,requested=0,recovered=0,pending=0)
    identity=pool=None
    try:
        identity=identity_factory()
        with missing_data_permission(identity) as allowed:
            if not allowed:return dict(state='paused',requested=0,recovered=0,pending=0)
        pool=pool_factory()
        if repair is None:
            from downloader import guardian_recover_current_minutes
            repair=guardian_recover_current_minutes
        return repair(pool,identity,guard=guard)
    finally:
        if pool is not None:pool.dispose()
        if identity is not None:identity.dispose()


def live_recovery_status(home, stamp):
    from gb_backend.security.credential_vault import read_private
    enabled=live_recovery_enabled(home)
    empty=dict(configured=enabled,state='not_configured' if not enabled else 'not_run',at=None,
               requested=None,recovered=None,pending=None)
    if not enabled:return empty
    try:
        raw=read_private(Path(home)/'live_recovery_state.json')
        if len(raw)>4096:raise ValueError('oversized live recovery state')
        old=json.loads(raw)
        if set(old)!={'at','state','requested','recovered','pending'}:raise ValueError('invalid recovery state')
        if type(old['at']) is not int or not 0<=old['at']<=stamp:raise ValueError('invalid recovery stamp')
        if old['state'] not in ('idle','recovered','partial','failed','unavailable','rate_limited','paused','low_storage'):
            raise ValueError('invalid recovery state')
        counts=[old[k] for k in ('requested','recovered','pending')]
        if any(type(v) is not int or not 0<=v<=1440 for v in counts) or counts[0]!=counts[1]+counts[2]:
            raise ValueError('invalid recovery counts')
        return dict(configured=True,**{**old,'state':'stale' if stamp-old['at']>120 else old['state']})
    except (OSError,ValueError,TypeError):return empty


def live_capture_status(home,stamp):
    from gb_backend.security.credential_vault import read_private
    enabled=live_recovery_enabled(home)
    empty=dict(configured=enabled,state='not_run' if enabled else 'not_configured',
               at=None,observed=None,stored=None)
    if not enabled:return empty
    try:
        raw=read_private(Path(home)/'live_capture_state.json')
        if len(raw)>4096:raise ValueError('oversized capture state')
        old=json.loads(raw)
        if set(old)!={'at','state','observed','stored'}:raise ValueError('invalid capture state')
        if type(old['at']) is not int or not 0<=old['at']<=stamp:raise ValueError('invalid capture time')
        if old['state'] not in ('idle','unmapped','captured','empty','failed','unavailable','rate_limited','paused','low_storage'):
            raise ValueError('invalid capture outcome')
        if not all(type(old[k]) is int for k in ('observed','stored')) or not 0<=old['stored']<=old['observed']<=1440:
            raise ValueError('invalid capture counts')
        return dict(configured=True,**{**old,'state':'stale' if stamp-old['at']>120 else old['state']})
    except (OSError,ValueError,TypeError):return empty


def live_recovery_worker(home,reserve,stop,*,pool_factory=_live_pool,repair=None,capture=None,wait=None,clock=time.time):
    """A bounded priority lane owned by central_sync, independent of bulk jobs.

    Re-read the private opt-in and storage guard before each request. No real
    broker calls are made in fixture tests; lease expiry handles process loss.
    """
    home=Path(home)
    if repair is None:
        from downloader import recover_current_minutes
        repair=recover_current_minutes
        if capture is None:
            from gap_recovery import capture_current_once
            from upstox import fetch_intraday_1m
            def capture(pool,*,cursor,guard):
                return capture_current_once(pool,'upstox',fetch_intraday_1m,cursor=cursor,guard=guard)
    wait=wait or stop.wait
    pool=None;cursor=None;capture_turn=True
    def guard():
        if (stop.is_set() or (home/'.central_sync.pause').exists()
                or not live_recovery_enabled(home)):return 'paused'
        pg=Path(os.environ.get('GB_PG_DATA',str(Path.home()/'greenbull-pg/data')))
        return ingestion_guard(home,reserve,volumes=(pg,))
    try:
        while not stop.is_set():
            if not live_recovery_enabled(home):break
            blocked=guard()
            if capture is not None and capture_turn:
                capture_turn=False
                result=dict(state=blocked or 'failed',observed=0,stored=0)
                if not blocked:
                    try:
                        if pool is None:pool=pool_factory()
                        cursor,result=capture(pool,cursor=cursor,guard=guard)
                    except Exception:
                        if pool is not None:pool.dispose();pool=None
                save(home/'live_capture_state.json',dict(at=int(clock()),**result))
                delay=60 if result['state'] in ('rate_limited','unavailable','low_storage') else 15 if result['state']=='failed' else 3
                if wait(delay):break
                continue
            capture_turn=True
            result=dict(state=blocked or 'failed',requested=0,recovered=0,pending=0)
            if not blocked:
                try:
                    if pool is None:pool=pool_factory()
                    result=repair(pool,guard=guard)
                except Exception:
                    if pool is not None:pool.dispose();pool=None
                    # Leased rows are left for expiry; no false recovered receipt.
                    result=dict(state='failed',requested=0,recovered=0,pending=0)
            save(home/'live_recovery_state.json',dict(at=int(clock()),**result))
            state=result['state']
            # Global provider cooldown on rate limit, not just one gap.
            delay=60 if state in ('rate_limited','low_storage') else 15 if state=='failed' else 3
            if wait(delay):break
    finally:
        if pool is not None:pool.dispose()


def supervise_live_recovery(home,reserve,stop):
    """Observe owner opt-in changes independently of slow historical jobs."""
    while not stop.is_set():
        if live_recovery_enabled(home):
            try:
                live_recovery_worker(home,reserve,stop)
            except Exception:
                # No credentials or provider responses in supervisor logs.
                print('live recovery worker failed; retrying',file=sys.stderr,flush=True)
                if stop.wait(15):break
                continue
        if stop.wait(3):break


def main():
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=['sync', 'status', 'loop', 'guardian-gap-repair'])
    p.add_argument('--min-free-gb', type=float, default=5)
    p.add_argument('--max-runtime-seconds', type=int,
                   help='Bound a single sync pass, including child cleanup (sync only)')
    a = p.parse_args()
    if not 1 <= a.min_free_gb <= 100: p.error('invalid reserve')
    if a.max_runtime_seconds is not None:
        if a.command != 'sync': p.error('--max-runtime-seconds requires sync')
        if not CYCLE_CLEANUP_SECONDS + 1 <= a.max_runtime_seconds <= 86400:
            p.error('invalid sync runtime budget')
        deadline = time.monotonic() + a.max_runtime_seconds
    else:
        deadline = None
    HOME.mkdir(parents=True, exist_ok=True)
    path = HOME / 'central_sync_state.json'
    if a.command == 'status':
        print(path.read_text() if path.exists() else '{}')
        return
    with open(HOME / '.central_sync.lock', 'a') as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if a.command=='guardian-gap-repair':
                print(json.dumps(dict(state='busy',requested=0,recovered=0,pending=0)),flush=True)
                return 3
            print('Central sync already running')
            return
        if a.command=='guardian-gap-repair':
            try:result=guardian_gap_repair_once(HOME,int(a.min_free_gb*1e9))
            except Exception:result=dict(state='failed',requested=0,recovered=0,pending=0)
            print(json.dumps(result,sort_keys=True),flush=True)
            return 0 if result["state"] in ("idle","recovered","partial") else 3 if result["state"] in ("paused","low_storage") else 1
        state = json.loads(path.read_text()) if path.exists() else {}
        from threading import Event,Thread
        stop=Event();worker=None
        try:
            if a.command=='loop':
                worker=Thread(target=supervise_live_recovery,args=(HOME,int(a.min_free_gb*1e9),stop),
                              name='gb-live-repair',daemon=True)
                worker.start()
            while True:
                env = environment(HOME, os.environ)
                day = dt.datetime.now(IST).date()
                cycle(plan(HOME, env, day), state, path,
                      lambda args, timeout: guarded(args, HOME, env, int(a.min_free_gb*1e9), timeout),
                      paused=lambda: (HOME / '.central_sync.pause').exists(), deadline=deadline)
                if a.command == 'sync': break
                time.sleep(900)
        finally:
            stop.set()
            if worker is not None:worker.join(timeout=30)

if __name__ == '__main__': raise SystemExit(main())
