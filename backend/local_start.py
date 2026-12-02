"""Launch one local Green Bull service in the foreground on its own port."""
import argparse
from pathlib import Path
import subprocess
import sys
import signal
import time

ROOT = Path(__file__).resolve().parents[1]


def supervise(commands):
    """Own only the children we start; stop the pair if either exits."""
    children = []
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    previous = signal.signal(signal.SIGTERM, request_stop)
    try:
        for command, cwd in commands:
            if stopping:
                return 130
            children.append(subprocess.Popen(command, cwd=cwd))
        while not stopping:
            for child in children:
                code = child.poll()
                if code is not None:
                    # Unexpected clean exit also leaves the pair unavailable.
                    return code if code > 0 else 1
            time.sleep(0.2)
        return 130
    except KeyboardInterrupt:
        return 130
    finally:
        try:
            for child in children:
                if child.poll() is None:
                    try:
                        child.terminate()
                    except ProcessLookupError:
                        pass
            for child in children:
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        finally:
            signal.signal(signal.SIGTERM, previous)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("market", "builder", "both"))
    parser.add_argument("--db", default=None, help="Builder market data directory")
    parser.add_argument("--inst", choices=("BN", "N50", "FIN", "SEN"), default="N50")
    parser.add_argument("--from", dest="start", default=None)
    parser.add_argument("--to", dest="end", default=None)
    parser.add_argument("--full-builder", action="store_true", help="Load option history instead of market-only mode")
    args = parser.parse_args(argv)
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
    if args.service == "both":
        return supervise([(market, ROOT / "backend"), (command, cwd)])
    return subprocess.call(command, cwd=cwd)


if __name__ == "__main__":
    raise SystemExit(main())
