"""Coordinated legacy archive migration from verified private snapshots."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from legacy_import import read_snapshot, plan, canonical, resolve_owner, write_snapshot
from legacy_history import read_history, plan_history, write_history
from sqlalchemy.exc import IntegrityError
from sqlite_snapshot import private_folder, verify


def prepare(app_backup, paper_backup, legacy_user, source_id, target):
    app_backup = private_folder(app_backup)
    paper_backup = private_folder(paper_backup)
    if app_backup == paper_backup:
        raise ValueError("Separate app and paper snapshots required")
    before = {"app": verify(app_backup), "paper": verify(paper_backup)}
    app = app_backup / "snapshot.db"
    paper = paper_backup / "snapshot.db"
    mapping = read_snapshot(app, legacy_user, source_id, target)
    history = read_history(app, legacy_user, source_id, target, "app_history")
    ledger = read_history(paper, legacy_user, source_id, target, "paper_history")
    if before != {"app": verify(app_backup), "paper": verify(paper_backup)}:
        raise ValueError("Snapshot changed during preflight")
    reports={"portfolio_watchlist":plan(mapping),"app_history":plan_history(history),
             "paper_history":plan_history(ledger)}
    payload={"source_id":mapping["source_id"],"target_username":mapping["target_username"],
             "snapshot_manifests":before,"plans":reports}
    report=dict(payload,sha256=hashlib.sha256(canonical(payload)).hexdigest(),
                mode="archive_plan_only",postgres_target_checked=False,applied=False,live_orders_enabled=False)
    return report,(mapping,history,ledger)


def preflight(app_backup,paper_backup,legacy_user,source_id,target):
    return prepare(app_backup,paper_backup,legacy_user,source_id,target)[0]


def apply(auth,app_backup,paper_backup,legacy_user,source_id,target,expected,*,confirm_dev=False):
    """All three immutable archives commit together or not at all.

    No historical order is dispatched or reactivated and no broker credentials
    are copied. The reviewed digest binds exact snapshot hashes and owner mapping.
    """
    if confirm_dev is not True or not isinstance(expected,str):
        raise ValueError("Explicit development confirmation and reviewed plan digest required")
    report,(mapping,history,ledger)=prepare(app_backup,paper_backup,legacy_user,source_id,target)
    if expected!=report["sha256"]:
        raise ValueError("Coordinated plan digest mismatch")
    with auth.identity.transaction() as identity:
        owner=resolve_owner(identity,mapping["target_username"])
        try:
            with auth.workspaces.workspace(owner) as c:
                reports=report["plans"]
                results={
                    "portfolio_watchlist":write_snapshot(c,owner,mapping,reports["portfolio_watchlist"]["sha256"]),
                    "app_history":write_history(c,owner,history,reports["app_history"]["sha256"]),
                    "paper_history":write_history(c,owner,ledger,reports["paper_history"]["sha256"]),
                }
                # Keep the owner mapping and all archive hashes immutable; reject
                # a changed source before the PostgreSQL transaction commits.
                if report["snapshot_manifests"]!={"app":verify(app_backup),"paper":verify(paper_backup)}:
                    raise ValueError("Snapshot changed during coordinated apply")
        except IntegrityError:
            raise ValueError("Coordinated archive conflict; transaction rolled back") from None
    return dict(report,mode="archive_apply",postgres_target_checked=True,applied=True,results=results)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--confirm-dev",action="store_true")
    parser.add_argument("--expected-sha256")
    parser.add_argument("--directory",type=Path)
    parser.add_argument("--port",type=int,default=5433)
    parser.add_argument("--app-backup", required=True, type=Path)
    parser.add_argument("--paper-backup", required=True, type=Path)
    parser.add_argument("--legacy-user", required=True)
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--target-username", required=True)
    args = parser.parse_args(argv)
    if args.apply and not (args.confirm_dev and args.expected_sha256):
        parser.error("--apply requires --confirm-dev and --expected-sha256")
    auth=None
    try:
        inputs=(args.app_backup,args.paper_backup,args.legacy_user,args.source_id,args.target_username)
        if args.apply:
            from pg_identity import from_vault
            from pg_provision import DEFAULT_DIR
            auth=from_vault(args.directory or DEFAULT_DIR,args.port)
            result=apply(auth,*inputs,args.expected_sha256,confirm_dev=True)
        else:
            result=preflight(*inputs)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        print("PREFLIGHT FAILED:", type(exc).__name__, file=sys.stderr)
        return 1
    finally:
        if auth:auth.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
