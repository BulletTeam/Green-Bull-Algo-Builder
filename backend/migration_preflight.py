"""Read-only coordinated archive migration preflight from verified snapshots."""
import argparse
import json
from pathlib import Path
import sys

from legacy_import import read_snapshot, plan
from legacy_history import read_history, plan_history
from sqlite_snapshot import private_folder, verify


def preflight(app_backup, paper_backup, legacy_user, source_id, target):
    app_backup = private_folder(app_backup)
    paper_backup = private_folder(paper_backup)
    if app_backup == paper_backup:
        raise ValueError("Separate app and paper snapshots required")
    before = {"app": verify(app_backup), "paper": verify(paper_backup)}
    app = app_backup / "snapshot.db"
    paper = paper_backup / "snapshot.db"
    mapping = plan(read_snapshot(app, legacy_user, source_id, target))
    history = plan_history(read_history(app, legacy_user, source_id, target, "app_history"))
    ledger = plan_history(read_history(paper, legacy_user, source_id, target, "paper_history"))
    if before != {"app": verify(app_backup), "paper": verify(paper_backup)}:
        raise ValueError("Snapshot changed during preflight")
    return {
        "mode": "archive_plan_only",
        "source_id": mapping["source_id"],
        "target_username": mapping["target_username"],
        "snapshot_manifests": before,
        "plans": {"portfolio_watchlist": mapping, "app_history": history, "paper_history": ledger},
        "postgres_target_checked": False,
        "applied": False,
        "live_orders_enabled": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-backup", required=True, type=Path)
    parser.add_argument("--paper-backup", required=True, type=Path)
    parser.add_argument("--legacy-user", required=True)
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--target-username", required=True)
    args = parser.parse_args(argv)
    try:
        result = preflight(args.app_backup, args.paper_backup, args.legacy_user,
                           args.source_id, args.target_username)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        print("PREFLIGHT FAILED:", type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
