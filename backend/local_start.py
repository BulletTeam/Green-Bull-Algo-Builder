"""Launch one local Green Bull service in the foreground on its own port."""
import argparse
from pathlib import Path
import subprocess
import sys
import signal
import time

ROOT = Path(__file__).resolve().parents[1]


def supervise(commands, *, restart_attempts=0, restart_delay=2, observer_spec=None):
    """Own only launched children; bounded opt-in pair restart after a failure.

    The local market, Builder and optional authenticated desk share this
    supervisor. It does not bypass strategy recovery or live-order gates.
    """
    if type(restart_attempts) is not int or not 0 <= restart_attempts <= 5:
        raise ValueError("restart attempts must be 0–5")
    if type(restart_delay) is not int or not 1 <= restart_delay <= 30:
        raise ValueError("restart delay must be 1–30 seconds")
    if not commands:raise ValueError("at least one service required")
    stopping = False
    observer = None

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    def cleanup(children, timeout=5):
        for child in children:
            if child.poll() is None:
                try:
                    child.terminate()
                except ProcessLookupError:
                    pass
        reaped=True
        for child in children:
            try:
                child.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    child.kill()
                except ProcessLookupError:
                    pass
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    reaped=False
                    print("Local supervisor cannot confirm child shutdown; manual review required",
                          file=sys.stderr,flush=True)
        return reaped

    previous = signal.signal(signal.SIGTERM, request_stop)
    try:
        # The existing watchdog owns only Guardian. Its failure is reported
        # separately and must not trigger a restart of trading services.
        if observer_spec is not None:
            try:
                observer=subprocess.Popen(observer_spec[0],cwd=observer_spec[1])
            except OSError:
                print("Guardian watchdog unavailable; monitoring not active",file=sys.stderr,flush=True)
        for attempt in range(restart_attempts + 1):
            children = []
            code = None
            try:
                for spec in commands:
                    if stopping:
                        return 130
                    command, cwd = spec[:2]
                    options = {"env": spec[2]} if len(spec) == 3 else {}
                    children.append(subprocess.Popen(command, cwd=cwd, **options))
                while not stopping and code is None:
                    if observer is not None and observer.poll() is not None:
                        observer.wait()
                        observer=None
                        print("Guardian watchdog exited; monitoring unavailable",file=sys.stderr,flush=True)
                    for child in children:
                        code = child.poll()
                        if code is not None:
                            break
                    if code is None:
                        time.sleep(0.2)
            finally:
                # Never launch another pair until all owned children are reaped.
                reaped=cleanup(children)
            if not reaped:
                return 1
            if stopping:
                return 130
            # Clean exit may be intentional: do not restart. Do not restart
            # launch-time exceptions either; they need operator correction.
            if code == 0 or attempt == restart_attempts:
                return code if code is not None and code > 0 else 1
            print("Local service exited; bounded restart %d/%d" %
                  (attempt + 1, restart_attempts), file=sys.stderr, flush=True)
            # Check cancellation during backoff. No restart after Ctrl-C/SIGTERM.
            for _ in range(restart_delay * 5):
                if stopping:
                    return 130
                time.sleep(0.2)
        return 130
    except KeyboardInterrupt:
        return 130
    finally:
        try:
            if observer is not None:cleanup([observer],timeout=15)
        finally:
            signal.signal(signal.SIGTERM, previous)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("market", "builder", "both", "app"))
    parser.add_argument("--db", default=None, help="Builder market data directory")
    parser.add_argument("--inst", choices=("BN", "N50", "FIN", "SEN"), default="N50")
    parser.add_argument("--from", dest="start", default=None)
    parser.add_argument("--to", dest="end", default=None)
    parser.add_argument("--full-builder", action="store_true", help="Load option history instead of market-only mode")
    parser.add_argument("--restart-attempts", type=int, choices=range(6), default=0,
                        help="Opt-in bounded recovery after unexpected nonzero exit (both/app only)")
    parser.add_argument("--cert", type=Path, help="Existing HTTPS certificate (app only)")
    parser.add_argument("--key", type=Path, help="Existing private TLS key (app only)")
    parser.add_argument("--runtime-dir", type=Path, help="Provisioned desk runtime (app only)")
    parser.add_argument("--pg-port", type=int, help="Existing PostgreSQL port (app only)")
    parser.add_argument("--guardian", action="store_true",
                        help="Run the existing isolated Guardian watchdog (app only)")
    parser.add_argument("--guardian-interval",type=int,default=None)
    parser.add_argument("--guardian-restart-budget",type=int,choices=range(6),default=None)
    args = parser.parse_args(argv)
    if args.guardian and args.service!="app":parser.error("--guardian requires app")
    if not args.guardian and any(x is not None for x in (args.guardian_interval,args.guardian_restart_budget)):
        parser.error("Guardian options require --guardian")
    if args.guardian_interval is not None and not 15<=args.guardian_interval<=300:
        parser.error("Guardian interval must be 15–300 seconds")
    if args.restart_attempts and args.service not in ("both", "app"):
        parser.error("--restart-attempts requires both or app")
    desk_spec = None
    if args.service == "app":
        if args.cert is None or args.key is None:
            parser.error("app requires --cert and --key")
        from private_desk_start import launch_spec
        desk_args = ["--cert", str(args.cert), "--key", str(args.key), "--port", "8443"]
        if args.runtime_dir is not None:
            desk_args.extend(("--runtime-dir", str(args.runtime_dir)))
        if args.pg_port is not None:
            desk_args.extend(("--pg-port", str(args.pg_port)))
        desk_spec = launch_spec(desk_args)
    elif any(v is not None for v in (args.cert, args.key, args.runtime_dir, args.pg_port)):
        parser.error("HTTPS desk options require app")
    market = [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"]
    if args.service == "market":
        if args.db or args.start or args.end or args.full_builder or args.inst != "N50":
            parser.error("Builder options require the builder service")
        command = market
        cwd = ROOT / "backend"
    else:
        data = Path(args.db or "~/greenbull-data").expanduser().resolve()
        command = [sys.executable, "algo_builder.py", "--host", "127.0.0.1", "--port", "8001", "--db", str(data), "--inst", args.inst]
        if not args.full_builder:
            command.append("--market-only")
        if args.start:
            command.extend(("--from", args.start))
        if args.end:
            command.extend(("--to", args.end))
        cwd = ROOT / "builder"
    if args.service in ("both", "app"):
        commands = [(market, ROOT / "backend"), (command, cwd)]
        if desk_spec is not None:
            commands.append(desk_spec)
        options={}
        if args.restart_attempts:options["restart_attempts"]=args.restart_attempts
        if args.guardian:
            env=desk_spec[2]
            observer=[sys.executable,"-m","gb_backend.reliability.watchdog","supervise",
                      "--runtime-dir",env["GB_RUNTIME_DIR"],"--pg-port",env["GB_PG_PORT"],
                      "--desk-port","8443","--interval",str(args.guardian_interval or 30),
                      "--restart-budget",str(3 if args.guardian_restart_budget is None else args.guardian_restart_budget)]
            options["observer_spec"]=(observer,ROOT/"backend")
        return supervise(commands,**options)
    return subprocess.call(command, cwd=cwd)


if __name__ == "__main__":
    raise SystemExit(main())
