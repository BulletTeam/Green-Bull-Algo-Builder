"""Bounded, explicit, owner-private historical intake. No global archive fallback."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from uuid import UUID

MAX_DAYS = 14
MAX_CONTRACTS = 16
MAX_JOBS = 128
IST = timezone(timedelta(hours=5, minutes=30))
GOOD = frozenset(("stored", "already_stored"))
STATUS = GOOD | {"calendar_unavailable", "calendar_changed", "provider_empty",
                 "account_unavailable", "provider_unavailable", "upstox_token_rejected",
                 "upstox_token_expired", "archive_conflict"}
STOP = {"account_unavailable", "provider_unavailable", "upstox_token_rejected",
        "upstox_token_expired", "archive_conflict", "calendar_changed", "failed"}


def plan(first, last, spot, options, *, today=None):
    today = today or datetime.now(IST).date()
    if not (first <= last < today and (last-first).days < MAX_DAYS):
        raise ValueError("invalid completed date range")
    if not spot and not options or len(options) > MAX_CONTRACTS or len(set(options)) != len(options):
        raise ValueError("invalid contract plan")
    if (1 + (last-first).days) * (int(spot) + len(options)) > MAX_JOBS:
        raise ValueError("too many planned items")
    if any(not (last <= expiry < today and (expiry-first).days <= 45)
           for expiry, _ in options):
        raise ValueError("invalid contract date range")
    return tuple((day.isoformat(), option)
                 for day in (first+timedelta(days=i) for i in range(1+(last-first).days))
                 for option in ([None] if spot else [])+list(options))


def execute(jobs, intake):
    counts = Counter()
    last = None
    for day, option in jobs:
        r = intake(day, option)
        state = r.get("state")
        state = state if isinstance(state, str) and state in STATUS else "failed"
        counts[state] += 1
        stamp = r.get("last_success_at")
        if stamp is not None:
            try:
                parsed = datetime.fromisoformat(stamp)
                if parsed.utcoffset() is not None and (last is None or parsed > last):
                    last = parsed
            except (ValueError, TypeError):
                pass
        if state in STOP:
            break
    return dict(counts=dict(counts), planned=len(jobs), pending=len(jobs)-sum(counts.values()),
                last_success_at=last.isoformat() if last else None, coverage_verified=False)


def main(argv=None):
    import private_upstox_intake as single
    from sqlalchemy import text
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", type=UUID, required=True)
    parser.add_argument("--instrument", choices=sorted(single.INDEX_SEGMENTS), required=True)
    parser.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    parser.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    parser.add_argument("--spot", action="store_true")
    parser.add_argument("--option", metavar=("EXPIRY", "CONTRACT_KEY"), nargs=2,
                        action="append", default=[])
    args = parser.parse_args(argv)
    identity = None
    try:
        options = [(date.fromisoformat(expiry), key) for expiry, key in args.option]
        jobs = plan(args.first, args.last, args.spot, options)
        for day, option in jobs:
            single.validate_scope(args.owner, args.instrument, day, option=option)
        identity = single.from_vault(single.DEFAULT_DIR, 5433)
        with identity.identity.transaction() as c:
            role = c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active"),
                             {"u": args.owner}).scalar_one_or_none()
        selected = single._binding(identity, args.owner) if role == "owner" else None
        if selected is None:
            report = execute(jobs, lambda *_: {"state": "account_unavailable"})
        else:
            pin = selected[0], selected[2]
            del selected
            report = execute(jobs, lambda day, option: single.ingest(
                identity, args.owner, args.instrument, day, option=option, pin=pin, resume=True))
    except Exception:
        report = {"state":"private_archive_unavailable", "coverage_verified":False}
    finally:
        if identity is not None:
            identity.dispose()
    print(json.dumps(report, sort_keys=True))
    return 0 if report.get("planned", -1) == sum(report.get("counts", {}).get(s, 0) for s in GOOD) else 1


if __name__ == "__main__":
    raise SystemExit(main())
