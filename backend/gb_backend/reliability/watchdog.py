"""Opt-in isolated Guardian watchdog. Never manages trading processes."""
import argparse
import json
import signal
import subprocess
import sys
import time
from threading import Event
from pathlib import Path
from .heartbeat import inspect_heartbeat,private_dir

class _StopBeforeLaunch(Exception):
    """Abort a guarded restart before subprocess and audit commit."""


def supervise(command,*,restart_budget=3,stop=None,wait_seconds=15,directory=None,interval=30,restart=None):
    if type(restart_budget) is not int or not 0<=restart_budget<=5:raise ValueError("invalid budget")
    if type(interval) is not int or not 15<=interval<=300:raise ValueError("invalid interval")
    if type(wait_seconds) is not int or not 0<=wait_seconds<=120:raise ValueError("invalid backoff")
    stop=stop or Event()
    def begin_restart():
        # A permission read/lock can wait while SIGINT/SIGTERM sets stop.
        # Raise rather than return None so the durable permission transaction
        # rolls back its restart_started receipt when no child was launched.
        if stop.is_set():raise _StopBeforeLaunch()
        return subprocess.Popen(command)
    for attempt in range(restart_budget+1):
        if stop.is_set():return 0
        try:
            if attempt and restart is not None:
                child=restart(begin_restart)
                if child is None:
                    if stop.is_set():return 0
                    print(json.dumps(dict(event="guardian_restart_blocked",reason="policy_disabled_or_unavailable")),flush=True)
                    return 1
            else:
                child=subprocess.Popen(command)
        except _StopBeforeLaunch:
            return 0
        except OSError:
            print(json.dumps(dict(event="guardian_launch_failed",attempt=attempt)),flush=True)
            code=1
        else:
            started=time.monotonic()
            next_check=started
            last=None;bad=0;unresponsive=False
            try:
                while not stop.is_set() and child.poll() is None:
                    now=time.monotonic()
                    if directory is not None and now>=next_check:
                        next_check=now+15
                        status=inspect_heartbeat(directory,expected_pid=child.pid,require_lock=True)
                        state=status["state"]
                        if state!=last:
                            print(json.dumps(dict(event="guardian_heartbeat",state=state)),flush=True)
                            last=state
                        # A journal outage is not a dead supervisor. Require two
                        # unhealthy observations after a bounded startup grace.
                        if now-started>=max(120,2*interval+60) and state in ("stale","stopped","unavailable"):
                            bad+=1
                        else:bad=0
                        if bad>=2 and child.poll() is None:
                            unresponsive=True
                            print(json.dumps(dict(event="guardian_unresponsive",state=state)),flush=True)
                            break
                    stop.wait(1)
                if stop.is_set():return 0
                code=1 if unresponsive else child.returncode
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        child.kill();child.wait()
                else:child.wait()
        # Clean or intentional exits are never restarted.
        if code==0:return 0
        if attempt==restart_budget:
            print(json.dumps(dict(event="guardian_restart_budget_exhausted",budget=restart_budget)),flush=True)
            return 1
        print(json.dumps(dict(event="guardian_restart",attempt=attempt+1,budget=restart_budget)),flush=True)
        if stop.wait(min(120,wait_seconds*2**attempt)):return 0
    return 1

def main(argv=None):
    from pg_provision import DEFAULT_DIR,credentials
    from pg_runtime import RuntimePool
    from credential_vault import LocalVault
    from .playbooks import with_durable_permission
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["check","supervise"])
    p.add_argument("--runtime-dir",type=Path,default=DEFAULT_DIR)
    p.add_argument("--pg-port",type=int,default=5433)
    p.add_argument("--desk-port",type=int,default=8443)
    p.add_argument("--interval",type=int,default=30)
    p.add_argument("--restart-budget",type=int,choices=range(6),default=3)
    a=p.parse_args(argv)
    if not 15<=a.interval<=300 or not 1<=a.pg_port<=65535 or not 1<=a.desk_port<=65535:p.error("invalid bounds")
    if a.mode=="check":
        status=inspect_heartbeat(a.runtime_dir,require_lock=True)
        print(json.dumps(status),flush=True)
        return 0 if status["state"]=="observed" else 2
    directory=private_dir(a.runtime_dir)
    import fcntl,os
    # One watchdog per private runtime; no arbitrary command from the CLI.
    fd=os.open(directory/"guardian-watchdog.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    pool=None
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 2
        stop=Event()
        for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:stop.set())
        def permitted(begin):
            nonlocal pool
            if pool is None:
                try:
                    pw=credentials(LocalVault(directory),a.pg_port)
                    pool=RuntimePool("identity",pw["identity"],port=a.pg_port,pool_size=1)
                except Exception:
                    return None
            return with_durable_permission(pool,"restart_worker",begin,record_restart=True)
        return supervise([sys.executable,"-m","gb_backend.reliability.guardian",
            "--runtime-dir",str(directory),"--pg-port",str(a.pg_port),"--desk-port",str(a.desk_port),
            "--interval",str(a.interval)],restart_budget=a.restart_budget,stop=stop,directory=directory,interval=a.interval,restart=permitted)
    finally:
        try:
            if pool is not None:pool.dispose()
        finally:os.close(fd)

if __name__=="__main__":raise SystemExit(main())
