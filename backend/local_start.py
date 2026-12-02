"""Launch one local Green Bull service in the foreground on its own port."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("market", "builder"))
    parser.add_argument("--db", default=None, help="Builder market data directory")
    parser.add_argument("--inst", choices=("BN", "N50", "FIN", "SEN"), default="N50")
    parser.add_argument("--from", dest="start", default=None)
    parser.add_argument("--to", dest="end", default=None)
    parser.add_argument("--full-builder", action="store_true", help="Load option history instead of market-only mode")
    args = parser.parse_args(argv)
    if args.service == "market":
        if args.db or args.start or args.end or args.full_builder or args.inst != "N50":
            parser.error("Builder options require the builder service")
        command = [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"]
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
    return subprocess.call(command, cwd=cwd)


if __name__ == "__main__":
    raise SystemExit(main())
