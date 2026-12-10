"""Owner-authorized control of the existing central ingestion scheduler.

Host opt-in is independent of authentication and trading permissions. The
browser supplies an action only, never paths, commands, tokens or job options.
The scheduler's existing lock is inherited across process launch, not guessed
from a PID. Observed lock ownership does not prove archive coverage.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading

from .guardian import ingestion_guard

ROOT = Path(__file__).resolve().parents[2]
LOCK = ".central_sync.lock"
CONTROL = ".central_sync.control.lock"
PAUSE = ".central_sync.pause"
ACTIONS = ("start", "pause", "resume")


def _home(path):
    p = Path(path).expanduser()
    info = p.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError("unsafe scheduler directory")
    return p.resolve(strict=True)


def _validate(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022 or info.st_nlink != 1):
        raise ValueError("unsafe scheduler control file")


def _open(path, *, create=False):
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK |
                 (os.O_CREAT if create else 0), 0o600)
    try:
        _validate(os.fstat(fd))
        if not os.path.samestat(os.fstat(fd), path.lstat()):
            raise ValueError("scheduler control file changed")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _present(path):
    try:
        _validate(path.lstat())
        return True
    except FileNotFoundError:
        return False


def _try_lock(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def _running(path):
    try:
        fd = _open(path)
    except FileNotFoundError:
        return False
    try:
        return not _try_lock(fd)
    finally:
        os.close(fd)


@contextmanager
def scheduler_lease(home, inherited=None):
    """Used by both the CLI and the authenticated fixed-command launcher."""
    home = _home(home)
    if inherited is None:
        fd = _open(home / LOCK, create=True)
    else:
        if type(inherited) is not int or inherited < 3:
            raise ValueError("invalid scheduler lock descriptor")
        fd = inherited
    try:
        _validate(os.fstat(fd))
        if not os.path.samestat(os.fstat(fd), (home / LOCK).lstat()):
            raise ValueError("scheduler lock identity changed")
        yield fd if _try_lock(fd) else None
    finally:
        os.close(fd)


def _settings(env):
    enabled = env.get("GB_ADMIN_SYNC_CONTROL") == "on"
    raw = env.get("GB_HOME")
    return enabled, _home(raw) if raw else None


def status(env=None):
    env = os.environ if env is None else env
    enabled = env.get("GB_ADMIN_SYNC_CONTROL") == "on"
    try:
        enabled, home = _settings(env)
        if home is None:
            raise ValueError("scheduler directory not configured")
        return dict(state="observed", enabled=enabled, running=_running(home / LOCK),
                    pause_requested=_present(home / PAUSE), live_orders_enabled=False)
    except (OSError, ValueError):
        return dict(state="unavailable", enabled=False, running=None,
                    pause_requested=None, live_orders_enabled=False)


def _storage(home, env):
    volumes = ()
    if (home / ".pg_archive_sync.enabled").exists():
        volumes = (Path(env.get("GB_PG_DATA", str(Path.home() / "greenbull-pg/data"))),)
    return ingestion_guard(home, 5_000_000_000, volumes=volumes, paused=lambda: False)


def control(action, env=None):
    if not isinstance(action, str) or action not in ACTIONS:
        raise ValueError("invalid scheduler action")
    env = os.environ if env is None else env
    enabled, home = _settings(env)
    if not enabled or home is None:
        return dict(state="host_control_disabled", live_orders_enabled=False)
    fd = _open(home / CONTROL, create=True)
    try:
        if not _try_lock(fd):
            return dict(state="busy", live_orders_enabled=False)
        flag = home / PAUSE
        paused = _present(flag)
        running = _running(home / LOCK)
        def receipt(state):
            return dict(state=state, live_orders_enabled=False)
        if action == "pause":
            mark = _open(flag, create=True)
            os.close(mark)
            return receipt("pause_requested")
        if _storage(home, env):
            return receipt("low_storage")
        if action == "resume":
            if paused:
                # The archive-specific opt-in and pause marker are untouched.
                flag.unlink()
            return receipt("resume_requested" if running else "resumed_no_worker")
        if paused:
            return receipt("pause_requested")
        if running:
            return receipt("already_running")
        if _running(home / ".market_sync.lock"):
            return receipt("legacy_updater_running")
        script = ROOT / "central_sync.py"
        if not script.is_file():
            return receipt("unavailable")
        # Keep the exact lock open through exec. Concurrent CLI or HTTP start
        # cannot acquire another lease while the spawned process owns it.
        with scheduler_lease(home) as lease:
            if lease is None:
                return receipt("already_running")
            try:
                child = subprocess.Popen(
                    [sys.executable, str(script), "loop", "--inherited-lock-fd", str(lease)],
                    cwd=str(ROOT), env=dict(env, GB_HOME=str(home)), pass_fds=(lease,),
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                return receipt("start_failed")
            threading.Thread(target=child.wait, daemon=True).start()
        return receipt("start_requested")
    finally:
        os.close(fd)
