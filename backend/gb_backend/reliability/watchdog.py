"""Opt-in isolated Guardian watchdog. Never manages trading processes."""
import argparse
import json
import signal
import subprocess
import sys
from threading import Event
from pathlib import Path
from .heartbeat import inspect_heartbeat,private_dir

def supervise(command,*,restart_budget=3,stop=None,wait_seconds=15,directory=None):
    if type(restart_budget) is not int or not 0<=restart_budget<=5:raise ValueError("invalid budget")
    if type(wait_seconds) is not int or not 1<=wait_seconds<=120:raise ValueError("invalid restart delay")
    stop=stop or Event()
    for attempt in range(restart_budget+1):
        if stop.is_set():return 0
        child=subprocess.Popen(command)
        try:
            last=None;polls=0;stale_checks=0;heartbeat_failed=False
            while not stop.is_set() and child.poll() is None:
                if directory is not None and polls%15==0:
                    status=inspect_heartbeat(directory,expected_pid=child.pid)
                    state=status["state"]
                    # Restart only the managed Guardian child on repeated,
                    # PID-matched stale evidence. Missing heartbeat, degraded
                    # DB, clock discontinuity and intentional stop are not
                    # sufficient evidence to terminate a running process.
                    stale_checks=stale_checks+1 if state=="stale" and status.get("pid")==child.pid else 0
                    if stale_checks>=2:
                        heartbeat_failed=True
                        print(json.dumps(dict(event="guardian_stale_restart",state=state)),flush=True)
                        break
                    if state!=last:
                        print(json.dumps(dict(event="guardian_heartbeat",state=state)),flush=True)
                        last=state
                polls+=1
                stop.wait(1)
            if stop.is_set():return 0
            code=1 if heartbeat_failed else child.returncode
        finally:
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill();child.wait()
            else:child.wait()
        # Clean or intentional exits are never restarted.
        if code==0:return 0
        if attempt==restart_budget:return 1
        print(json.dumps(dict(event="guardian_restart",attempt=attempt+1,budget=restart_budget)),flush=True)
        if stop.wait(min(120,wait_seconds*2**attempt)):return 0
    return 1

def main(argv=None):
    from pg_provision import DEFAULT_DIR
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
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return 2
        stop=Event()
        for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:stop.set())
        return supervise([sys.executable,"-m","gb_backend.reliability.guardian",
            "--runtime-dir",str(directory),"--pg-port",str(a.pg_port),"--desk-port",str(a.desk_port),
            "--interval",str(a.interval)],restart_budget=a.restart_budget,stop=stop,directory=directory)
    finally:os.close(fd)

if __name__=="__main__":raise SystemExit(main())
