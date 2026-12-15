"""One authorized, exact Upstox legacy SQLite contract/day. No network or shared writes."""
import argparse
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from uuid import UUID

from sqlalchemy import text

from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_identity import INDICES
from gb_backend.database.derivative_plans import completed_range, epoch_bounds, wall_bounds
from gb_backend.database.pg_identity import from_vault
from gb_backend.database.pg_provision import DEFAULT_DIR
from gb_backend.database.reference_plans import digest, hash_text, source
from private_upstox_intake import _review


def legacy_plan(path, code, expiry, key, day, reviewed, *, today=None):
    """Read indexed rows for one date/key from backed-up SQLite, then normalize.
    No expiry heuristic, no provenance inferred from the backing filename.
    """
    trade_day, _ = completed_range(day, day, today)
    expiry_day, _ = completed_range(expiry, expiry, today)
    segment = {"BSE_FNO":"BSE_FO", "NSE_FNO":"NSE_FO"}.get(INDICES.get(code))
    if (not segment or not isinstance(key, str) or not trade_day <= expiry_day
            or not re.fullmatch(segment+r"\|[0-9]{1,20}\|"+expiry_day.strftime("%d-%m-%Y"), key)):
        raise ValueError("invalid exact legacy contract scope")
    path = Path(path).expanduser()
    st = path.lstat()
    if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077
            or st.st_nlink != 1 or not st.st_size):
        raise ValueError("legacy archive must be owner-private")
    clock_lo, clock_hi = wall_bounds(trade_day, trade_day)
    epoch_lo, _ = epoch_bounds(trade_day, trade_day)
    witness, spans = reviewed
    with source(path) as c:
        c.execute("PRAGMA trusted_schema=OFF")
        tables = {name for (name,) in c.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name IN ('contracts','obars')")}
        if tables != {"contracts","obars"}:
            raise ValueError("legacy archive tables missing")
        types = {name: dtype.upper() for name,dtype in c.execute(
            "SELECT name,type FROM pragma_table_info('obars')")}
        if any(types.get(name) != "INTEGER" for name in ("t","o","h","l","c")):
            raise ValueError("legacy option price encoding is not integer paise")
        contracts = c.execute("""SELECT cid,ikey,instr,expiry,strike,otype,weekly,lot,symbol
            FROM contracts WHERE ikey=? LIMIT 2""", (key,)).fetchall()
        if len(contracts) != 1 or tuple(contracts[0][1:4]) != (key,code,expiry):
            raise ValueError("exact legacy contract missing or ambiguous")
        cid, *fields = contracts[0]
        rows = c.execute("""SELECT t,o,h,l,c,v,oi FROM obars WHERE cid=? AND t>=? AND t<?
            ORDER BY t LIMIT 1441""", (cid,clock_lo,clock_hi)).fetchall()
    if not rows or len(rows) > 1440:
        raise ValueError("legacy candles missing or oversized")
    slice_digest = digest([fields,day,[list(r) for r in rows]])
    contract = archive.legacy_option_identity(*fields, slice_digest)
    normalized = []
    for t,o,h,l,close,v,oi in rows:
        if any(type(n) is not int for n in (t,o,h,l,close)):
            raise ValueError("non-integer legacy price evidence")
        offset = t-clock_lo
        if any(a<=offset<b for a,b in spans):
            # For this old writer zero filling made legitimate zero inseparable
            # from missing volume/OI. Never promote the value to known zero.
            normalized.append((epoch_lo+offset*60, *(Decimal(p)/100 for p in (o,h,l,close)),
                               None if v==0 else v, None if oi==0 else oi))
    return archive.minute_batch(code,day,witness,spans,normalized,identity=contract,today=today)


def run(identity, owner, path, code, expiry, key, day, expected=None):
    if not isinstance(owner, UUID) or code not in INDICES:
        raise ValueError("invalid private archive scope")
    with identity.identity.transaction() as c:
        actor = c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active"),
                          dict(u=owner)).scalar_one_or_none()
    if actor != "owner":
        return dict(state="account_unavailable",coverage_verified=False)
    expiry_day = date.fromisoformat(expiry)
    reviewed = _review(identity.market_reader, code, day, (expiry_day, key))
    if reviewed is None:
        return dict(state="calendar_unavailable",coverage_verified=False)
    plan = legacy_plan(path,code,expiry,key,day,reviewed)
    receipt = dict(sha256=digest(plan),rows=len(plan["rows"]),coverage_verified=False,
                   provenance="private_legacy_sqlite_paise")
    if expected is None:
        return dict(receipt,state="planned")
    if hash_text(expected) != receipt["sha256"]:
        return dict(receipt,state="preview_changed")
    with identity.paper_worker_workspace(owner) as c:
        account = c.execute(text("""SELECT data_account_id FROM gb_private.routing_preferences
            WHERE owner_id=:u AND data_mode='own'"""),dict(u=owner)).scalar_one_or_none()
        binding = archive.selected_account(c,owner,account) if account is not None else None
    if binding is None:
        return dict(receipt,state="account_unavailable")
    if _review(identity.market_reader, code, day, (expiry_day,key)) != reviewed:
        return dict(receipt,state="calendar_changed")
    with identity.identity.transaction() as c:
        actor = c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active FOR SHARE"),
                          dict(u=owner)).scalar_one_or_none()
        if actor != "owner":
            return dict(receipt,state="account_unavailable")
        return dict(receipt,state=archive.publish(identity.workspaces,owner,account,binding,plan))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", type=UUID, required=True)
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--instrument", choices=sorted(INDICES), required=True)
    parser.add_argument("--expiry", required=True)
    parser.add_argument("--contract", required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--expected-sha256", help="Digest from an identical preview; omitted means read-only")
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--port", type=int, default=5433)
    args=parser.parse_args(argv)
    identity=None
    try:
        identity=from_vault(args.directory,args.port)
        report=run(identity,args.owner,args.file,args.instrument,args.expiry,args.contract,args.day,args.expected_sha256)
    except (sqlite3.Error,OSError,TypeError,ValueError,RuntimeError):
        report=dict(state="legacy_archive_unavailable",coverage_verified=False)
    finally:
        if identity is not None:
            identity.dispose()
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"] in ("planned","stored","already_stored") else 1


if __name__=="__main__":
    raise SystemExit(main())
