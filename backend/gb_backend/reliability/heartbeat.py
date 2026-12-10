"""Private local heartbeat, independent of PostgreSQL availability.

An observed heartbeat is evidence of recent activity, not uptime or readiness
of unrelated services. The Guardian journal remains the domain health source.
"""
import json
import math
import os
import stat
import tempfile
import time
from pathlib import Path

NAME = "guardian-heartbeat.json"
PHASES = ("sampling", "journal_ok", "journal_unavailable", "stopped")
FIELDS = {"version", "pid", "stamp", "monotonic", "interval", "phase"}
MAX_BYTES = 1024


def private_dir(path):
    path = Path(path).expanduser()
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("private runtime directory required")
    return path


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate heartbeat field")
        result[key] = value
    return result


def _validate(record):
    if (not isinstance(record, dict) or set(record) != FIELDS or
            type(record["version"]) is not int or record["version"] != 1 or
            type(record["pid"]) is not int or record["pid"] <= 0 or
            type(record["interval"]) is not int or not 15 <= record["interval"] <= 300 or
            record["phase"] not in PHASES):
        raise ValueError("invalid heartbeat")
    for key in ("stamp", "monotonic"):
        value = record[key]
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError("invalid heartbeat timestamp")


def _private_file(fd, *, max_bytes):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
            info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > max_bytes):
        raise ValueError("invalid private heartbeat file")


def write_heartbeat(directory, *, interval, phase, pid=None):
    record = dict(version=1, pid=os.getpid() if pid is None else pid,
                  stamp=time.time(), monotonic=time.monotonic(), interval=interval, phase=phase)
    _validate(record)
    directory = private_dir(directory)
    fd, tmp = tempfile.mkstemp(prefix=".guardian-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, directory / NAME)
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def inspect_heartbeat(directory, *, expected_pid=None, now=None, monotonic_now=None, require_lock=False):
    try:
        directory = private_dir(directory)
        if require_lock:
            import fcntl
            lock = os.open(directory / "guardian-observer.lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                _private_file(lock, max_bytes=MAX_BYTES)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass
                else:
                    return dict(state="stopped", reason="observer_lock_not_held")
            finally:
                os.close(lock)
        fd = os.open(directory / NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            _private_file(f.fileno(), max_bytes=MAX_BYTES)
            raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("oversized heartbeat")
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        _validate(record)
        if expected_pid is not None and record["pid"] != expected_pid:
            return dict(state="unavailable", reason="different_process")
        age = (time.time() if now is None else now) - record["stamp"]
        mono_age = (time.monotonic() if monotonic_now is None else monotonic_now) - record["monotonic"]
        if not all(math.isfinite(v) for v in (age, mono_age)) or min(age, mono_age) < -5 or abs(age - mono_age) > 60:
            return dict(state="unavailable", reason="clock_discontinuity")
        phase = record["phase"]
        # Only journal failure uses the 300s retry backoff. Sampling and a
        # successful journal cycle use their registered interval.
        stale_after = max(360, 3 * record["interval"] + 60) if phase == "journal_unavailable" else 3 * record["interval"] + 60
        state = ("stopped" if phase == "stopped" else "stale" if mono_age > stale_after else
                 "degraded" if phase == "journal_unavailable" else "observed")
        return dict(state=state, age_seconds=max(0, round(mono_age)), phase=phase, pid=record["pid"])
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return dict(state="unavailable", reason="heartbeat_missing_or_invalid")
