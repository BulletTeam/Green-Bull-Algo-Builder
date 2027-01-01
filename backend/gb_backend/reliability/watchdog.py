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


def supervise(command,*,restart_budget=3,stop=None,wait_seconds=15,directory=None,interval=30,restart=None,interrupt=None):
    if type(restart_budget) is not int or not 0<=restart_budget<=5:raise ValueError("invalid budget")
    if type(interval) is not int or not 15<=interval<=300:raise ValueError("invalid interval")
    if type(wait_seconds) is not int or not 0<=wait_seconds<=120:raise ValueError("invalid backoff")
    stop=stop or Event()
    def heartbeat_state(child):
        try:
            status=inspect_heartbeat(directory,expected_pid=child.pid,require_lock=True)
            state=status.get("state") if isinstance(status,dict) else None
            if state not in ("observed","degraded","stale","stopped","unavailable"):
                return "unavailable"
            # Missing/corrupt/different-PID evidence, including a stopped
            # lock without an exact receipt, is diagnostic only.
            if state!="unavailable" and (type(status.get("pid")) is not int or status["pid"]!=child.pid):
                return "unavailable"
            return state
        except Exception:
            return "unavailable"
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
            last=None;bad=0;interruption_attempted=False
            interruption_entered=False;interruption_started=False
            interruption_deadline=None;interruption_timeout_reported=False
            unqualified_reported=False
            try:
                while not stop.is_set() and child.poll() is None:
                    now=time.monotonic()
                    if directory is not None and now>=next_check:
                        next_check=now+15
                        state=heartbeat_state(child)
                        if state!=last:
                            print(json.dumps(dict(event="guardian_heartbeat",state=state)),flush=True)
                            last=state
                        # A journal outage or unavailable receipt is not a
                        # dead supervisor. Only two exact unhealthy receipts
                        # after startup grace can enter the interruption gate.
                        grace_elapsed=now-started>=max(120,2*interval+60)
                        if grace_elapsed and state in ("stale","stopped"):
                            bad+=1
                        else:bad=0
                        if grace_elapsed and state=="unavailable":
                            if not unqualified_reported:
                                print(json.dumps(dict(event="guardian_interrupt_blocked",reason="heartbeat_unverified")),flush=True)
                                unqualified_reported=True
                        else:unqualified_reported=False
                        if state=="observed" and not interruption_entered:
                            interruption_attempted=False
                        if bad>=2 and child.poll() is None and not interruption_attempted:
                            interruption_attempted=True
                            print(json.dumps(dict(event="guardian_unresponsive",state=state)),flush=True)
                            # A live process must not be interrupted merely
                            # because an observer is stale or unavailable.
                            # No spare restart budget means no interruption.
                            if attempt>=restart_budget or interrupt is None or restart is None:
                                reason="restart_budget_exhausted" if attempt>=restart_budget else "permission_unavailable"
                                print(json.dumps(dict(event="guardian_interrupt_blocked",reason=reason)),flush=True)
                            else:
                                def begin_interruption():
                                    nonlocal interruption_entered,interruption_started
                                    # Policy acquisition can block. Validate stop,
                                    # exact monitored child and heartbeat again
                                    # while the durable owner permission is held.
                                    if stop.is_set() or child.poll() is not None:return False
                                    if heartbeat_state(child) not in ("stale","stopped"):return False
                                    if stop.is_set() or child.poll() is not None:return False
                                    # Entering TERM is the irreversible boundary. An exception
                                    # cannot tell us whether the signal was delivered. Keep the
                                    # fence for this exact child even if its heartbeat recovers.
                                    if interruption_entered:return False
                                    interruption_entered=True
                                    child.terminate()
                                    interruption_started=True
                                    return True
                                try:
                                    interrupt(begin_interruption)
                                except Exception:
                                    pass
                                if interruption_started:
                                    interruption_deadline=time.monotonic()+10
                                    print(json.dumps(dict(event="guardian_interrupt_started")),flush=True)
                                elif interruption_entered:
                                    # Never represent an attempted but unconfirmed TERM as a
                                    # denied policy check, nor retry/force-kill it automatically.
                                    print(json.dumps(dict(event="guardian_interrupt_unresolved",
                                        reason="termination_outcome_unknown")),flush=True)
                                else:
                                    print(json.dumps(dict(event="guardian_interrupt_blocked",
                                        reason="policy_or_current_health_unavailable")),flush=True)
                    if (interruption_started and not interruption_timeout_reported
                            and now>=interruption_deadline and child.poll() is None):
                        interruption_timeout_reported=True
                        # Never force-kill or repeat an uncertain automatic
                        # interruption. Continue observing the same child.
                        print(json.dumps(dict(event="guardian_interrupt_unresolved")),flush=True)
                    stop.wait(1)
                if stop.is_set():return 0
                code=1 if interruption_started else child.returncode
            finally:
                if child.poll() is None and stop.is_set():
                    # An intentional watchdog shutdown still owns cleanup.
                    child.terminate()
                    try:child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        child.kill();child.wait()
                elif child.poll() is not None:child.wait()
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
        def permitted_action(begin,*,record_restart):
            nonlocal pool
            if pool is None:
                try:
                    pw=credentials(LocalVault(directory),a.pg_port)
                    pool=RuntimePool("identity",pw["identity"],port=a.pg_port,pool_size=1)
                except Exception:
                    return None
            return with_durable_permission(pool,"restart_worker",begin,record_restart=record_restart)
        def permitted(begin):
            return permitted_action(begin,record_restart=True)
        def permitted_interruption(begin):
            return permitted_action(begin,record_restart=False)
        return supervise([sys.executable,"-m","gb_backend.reliability.guardian",
            "--runtime-dir",str(directory),"--pg-port",str(a.pg_port),"--desk-port",str(a.desk_port),
            "--interval",str(a.interval)],restart_budget=a.restart_budget,stop=stop,directory=directory,interval=a.interval,restart=permitted,interrupt=permitted_interruption)
    finally:
        try:
            if pool is not None:pool.dispose()
        finally:os.close(fd)

if __name__=="__main__":raise SystemExit(main())
