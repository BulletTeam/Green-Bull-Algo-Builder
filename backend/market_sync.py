"""Termux supervisor. Command exit is NOT proof of complete market coverage."""
import argparse
import datetime as dt
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
MIN_FREE = 5_000_000_000


def tasks(home, env, today):
    result = [('equity', ['equity_ingest.py', 'daily'])]
    if (home / 'dhan_manifest.json').is_file() and env.get('DHAN_ACCESS_TOKEN'):
        result.insert(0, ('dhan', ['dhan_ingest.py', 'sync', '--limit', '50']))
    if (home / 'upstox_token.txt').is_file():
        result[0:0] = [('upstox_spot', ['downloader.py']),
                       ('upstox_futures', ['futures.py']),
                       ('upstox_options', ['options.py'])]
    return result


def load_state(path):
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def save_state(path, state):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=2))
    os.replace(tmp, path)


def due(name, state, today, force=False):
    if force or name == 'dhan':
        return True
    item = state.get(name, {})
    return item.get('date') != today or item.get('status') != 'command_exited_zero'


def free_enough(home, minimum=MIN_FREE):
    return shutil.disk_usage(home).free >= minimum


def paused(home):
    return ((home / '.central_sync.pause').exists() or
            ((home / '.pg_archive_sync.enabled').exists() and
             (home / '.pg_archive_sync.pause').exists()))


def run_guarded(args, home, env, minimum=MIN_FREE, poll=2):
    if paused(home):
        return 'paused'
    if not free_enough(home, minimum):
        return 'paused_low_storage'
    p = subprocess.Popen([sys.executable, *args], cwd=ROOT, env=env,
                         start_new_session=True)
    try:
        while True:
            rc = p.poll()
            if paused(home):
                return 'paused'
            if rc is not None:
                return 'command_exited_zero' if rc == 0 else 'command_failed'
            if not free_enough(home, minimum):
                return 'paused_low_storage'
            time.sleep(poll)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGINT)
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--min-free-gb', type=float, default=5)
    a = parser.parse_args()
    if not 1 <= a.min_free_gb <= 1000:
        parser.error('min-free-gb must be between 1 and 1000')
    minimum = int(a.min_free_gb * 1e9)
    HOME.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GB_HOME=str(HOME))
    token_file = HOME / 'dhan_access_token.txt'
    if not env.get('DHAN_ACCESS_TOKEN') and token_file.is_file():
        if token_file.stat().st_mode & 0o077:
            print('Dhan token file must be private: chmod 600')
        else:
            env['DHAN_ACCESS_TOKEN'] = token_file.read_text().strip()
    clock = dt.datetime.now(IST)
    if clock.hour < 18 and not a.force:
        # Catch up the previous day when the phone was offline in the evening.
        today = (clock.date() - dt.timedelta(days=1)).isoformat()
    else:
        today = clock.date().isoformat()
    # The central supervisor holds this lock for its entire lifetime.
    # Retain the legacy lock as well for compatibility with older manual runs.
    with open(HOME / '.central_sync.lock', 'a') as central_lock, open(HOME / '.market_sync.lock', 'a') as lock:
        try:
            fcntl.flock(central_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Sync already running')
            return
        if paused(HOME):
            print('Sync paused')
            return
        path = HOME / 'market_sync_state.json'
        state = load_state(path)
        scheduled = tasks(HOME, env, today)
        if not any(name == 'dhan' for name, _ in scheduled):
            print('Dhan skipped: private token or manifest missing')
        if not any(name == 'upstox_spot' for name, _ in scheduled):
            print('Upstox skipped: token file missing')
        for name, args in scheduled:
            if not due(name, state, today, a.force):
                continue
            result = run_guarded(args, HOME, env, minimum)
            state[name] = {'date': today, 'status': result,
                           'at': dt.datetime.now(IST).isoformat()}
            save_state(path, state)
            print(name, result, flush=True)
            if result in ('paused_low_storage', 'paused'):
                break


if __name__ == '__main__':
    main()
