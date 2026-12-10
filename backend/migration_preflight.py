"""Coordinated legacy archive migration from verified private snapshots."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from legacy_import import read_snapshot, plan, canonical, resolve_owner, write_snapshot
from legacy_history import read_history, plan_history, write_history
from sqlalchemy.exc import IntegrityError
from sqlite_snapshot import private_folder, verify


def verify_sources(sources):
    return {key:verify(directory) for key,directory in sources.items()}


def prepare(app_backup, paper_backup, legacy_user, source_id, target, *, alerts_backup=None):
    sources={"app":private_folder(app_backup),"paper":private_folder(paper_backup)}
    if alerts_backup is not None:sources["alerts"]=private_folder(alerts_backup)
    if len(set(sources.values()))!=len(sources):
        raise ValueError("Separate source snapshots required")
    before=verify_sources(sources)
    if len({manifest["sha256"] for manifest in before.values()})!=len(sources):
        raise ValueError("Separate source snapshots required: identical backup content")
    app=sources["app"]/"snapshot.db";paper=sources["paper"]/"snapshot.db"
    mapping=read_snapshot(app,legacy_user,source_id,target)
    scopes=[("app_history",app),("paper_history",paper),("app_auxiliary",app),("paper_auxiliary",paper)]
    if "alerts" in sources:scopes.append(("alerts_history",sources["alerts"]/"snapshot.db"))
    archives={category:read_history(path,legacy_user,source_id,target,category) for category,path in scopes}
    if before!=verify_sources(sources):raise ValueError("Snapshot changed during preflight")
    reports={"portfolio_watchlist":plan(mapping),**{category:plan_history(item) for category,item in archives.items()}}
    payload={"source_id":mapping["source_id"],"target_username":mapping["target_username"],
             "snapshot_manifests":before,"plans":reports,
             "alerts_source":"supplied" if "alerts" in sources else "not_supplied"}
    report=dict(payload,sha256=hashlib.sha256(canonical(payload)).hexdigest(),
                mode="archive_plan_only",postgres_target_checked=False,applied=False,live_orders_enabled=False)
    return report,(mapping,archives,sources)


def preflight(app_backup,paper_backup,legacy_user,source_id,target,*,alerts_backup=None):
    return prepare(app_backup,paper_backup,legacy_user,source_id,target,alerts_backup=alerts_backup)[0]


def apply(auth,app_backup,paper_backup,legacy_user,source_id,target,expected,*,confirm_dev=False,alerts_backup=None):
    """Commit every selected immutable archive together, or none.

    Archived strategies, paper state, risk settings and alert rules are
    evidence only. Nothing is reactivated; passwords, broker credentials and
    order request replay caches are never imported.
    """
    packet=_confirmed_packet(app_backup,paper_backup,legacy_user,source_id,target,expected,
                             confirm_dev=confirm_dev,alerts_backup=alerts_backup)
    return _apply_prepared(auth,packet)


def _confirmed_packet(app_backup,paper_backup,legacy_user,source_id,target,expected,*,confirm_dev=False,alerts_backup=None):
    if confirm_dev is not True or not isinstance(expected,str) or not re.fullmatch("[0-9a-f]{64}",expected):
        raise ValueError("Explicit development confirmation and reviewed plan digest required")
    packet=prepare(app_backup,paper_backup,legacy_user,source_id,target,alerts_backup=alerts_backup)
    if expected!=packet[0]["sha256"]:raise ValueError("Coordinated plan digest mismatch")
    return packet


def _apply_prepared(auth,packet):
    report,(mapping,archives,sources)=packet
    if report["snapshot_manifests"]!=verify_sources(sources):
        raise ValueError("Snapshot changed before coordinated apply")
    with auth.identity.transaction() as identity:
        owner=resolve_owner(identity,mapping["target_username"])
        try:
            with auth.workspaces.workspace(owner) as c:
                reports=report["plans"]
                results={"portfolio_watchlist":write_snapshot(c,owner,mapping,reports["portfolio_watchlist"]["sha256"])}
                for category,snapshot in archives.items():
                    results[category]=write_history(c,owner,snapshot,reports[category]["sha256"])
                if report["snapshot_manifests"]!=verify_sources(sources):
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
    parser.add_argument("--alerts-backup",type=Path,help="Verified private gb_alerts.db snapshot; omit only when unavailable")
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
            packet=_confirmed_packet(*inputs,args.expected_sha256,confirm_dev=args.confirm_dev,
                                     alerts_backup=args.alerts_backup)
            auth=from_vault(args.directory or DEFAULT_DIR,args.port)
            result=_apply_prepared(auth,packet)
        else:
            result=preflight(*inputs,alerts_backup=args.alerts_backup)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        print("PREFLIGHT FAILED:", type(exc).__name__, file=sys.stderr)
        return 1
    finally:
        if auth:auth.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
