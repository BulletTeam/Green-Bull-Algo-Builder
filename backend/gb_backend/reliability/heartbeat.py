"""Private local heartbeat, independent of PostgreSQL availability."""
import json
import math
import os
import stat
import tempfile
import time
from pathlib import Path

NAME="guardian-heartbeat.json"

def private_dir(path):
    path=Path(path).expanduser()
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError("private runtime directory required")
    return path

def write_heartbeat(directory,*,interval,phase,pid=None):
    if phase not in ("sampling","journal_ok","journal_unavailable","stopped"):
        raise ValueError("invalid heartbeat phase")
    if type(interval) is not int or not 15<=interval<=300:raise ValueError("invalid interval")
    pid=os.getpid() if pid is None else pid
    if type(pid) is not int or pid<=0:raise ValueError("invalid heartbeat pid")
    directory=private_dir(directory)
    fd,tmp=tempfile.mkstemp(prefix=".guardian-",dir=directory)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(dict(version=1,pid=pid,
                stamp=time.time(),monotonic=time.monotonic(),interval=interval,phase=phase),f,allow_nan=False)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,directory/NAME)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def _private_regular(fd,max_size=None):
    info=os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077
            or (max_size is not None and info.st_size>max_size)):
        raise ValueError("invalid private observer file")


def _unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("duplicate heartbeat field")
        result[key]=value
    return result


def inspect_heartbeat(directory,*,expected_pid=None,now=None,monotonic_now=None,require_lock=False):
    try:
        directory=private_dir(directory)
        if require_lock:
            import fcntl
            lock=os.open(directory/"guardian-observer.lock",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            try:
                _private_regular(lock,1024)
                try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:pass
                else:return dict(state="stopped",reason="observer_lock_not_held")
            finally:os.close(lock)
        fd=os.open(directory/NAME,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"r") as f:
            _private_regular(f.fileno(),1024)
            r=json.load(f,object_pairs_hook=_unique_object)
        if not isinstance(r,dict) or set(r)!={"version","pid","interval","phase","stamp","monotonic"}:
            raise ValueError("invalid heartbeat shape")
        if type(r["version"]) is not int or any(type(r[k]) not in (int,float) or not math.isfinite(r[k]) or r[k]<0 for k in ("stamp","monotonic")):
            raise ValueError("invalid heartbeat clock")
        if r["version"]!=1 or type(r["pid"]) is not int or r["pid"]<=0 or type(r["interval"]) is not int or not 15<=r["interval"]<=300:
            raise ValueError("invalid heartbeat")
        if r["phase"] not in ("sampling","journal_ok","journal_unavailable","stopped"):
            raise ValueError("invalid heartbeat phase")
        if expected_pid is not None and r["pid"]!=expected_pid:
            return dict(state="unavailable",reason="different_process")
        age=(time.time() if now is None else now)-r["stamp"]
        mono_age=(time.monotonic() if monotonic_now is None else monotonic_now)-r["monotonic"]
        if not all(math.isfinite(v) for v in (age,mono_age)) or min(age,mono_age)<-5 or abs(age-mono_age)>60:
            return dict(state="unavailable",reason="clock_discontinuity")
        # DB retry backoff is capped at 300s; keep journal failure distinct.
        stale=mono_age>max(360,3*r["interval"]+60)
        return dict(state="stopped" if r["phase"]=="stopped" else "stale" if stale else
                    "degraded" if r["phase"]=="journal_unavailable" else "observed",
                    age_seconds=max(0,round(mono_age)),phase=r["phase"],pid=r["pid"])
    except (OSError,ValueError,TypeError,KeyError,OverflowError):
        return dict(state="unavailable",reason="heartbeat_missing_or_invalid")
