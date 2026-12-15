"""Owner-only private archive status; never returns credentials or bar payloads."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import text

from ..security.desk_auth import Denied

PATH = "/api/workspace/brokers/upstox-intake-status"
STATES = frozenset({"account_unavailable", "not_run", "stored", "upstox_token_expired",
                    "upstox_token_rejected", "provider_empty", "provider_unavailable",
                    "archive_conflict"})


def owner_status(auth, token, expected=None, *, read=None):
    principal = auth.me(token)
    if principal["role"] != "owner":
        raise Denied("forbidden")
    if expected is not None and expected != principal["uid"]:
        return None
    owner = UUID(principal["uid"])
    with auth.workspaces.workspace(owner) as conn:
        row = conn.execute(text("""SELECT r.data_mode, a.account_id
            FROM (SELECT CAST(:owner AS uuid) AS owner_id) p
            LEFT JOIN gb_private.routing_preferences r ON r.owner_id=p.owner_id
            LEFT JOIN gb_private.broker_accounts a ON a.owner_id=p.owner_id
              AND a.provider='upstox' AND a.account_id=r.data_account_id
        """), {"owner": owner}).one()
        if row.data_mode != "own" or row.account_id is None:
            found = conn.execute(text("""SELECT EXISTS (
                SELECT 1 FROM gb_private.broker_accounts
                WHERE owner_id=:owner AND provider='upstox')
            """), {"owner": owner}).scalar_one()
            return {"state": "account_unselected" if found else "account_missing",
                    "last_success_at": None}
    if read is None:
        from ..database.private_upstox_archive import status as read
    report = read(auth.workspaces, owner, row.account_id)
    state, stamp = report.get("state"), report.get("last_success_at")
    if stamp is not None:
        try:
            if datetime.fromisoformat(stamp).utcoffset() is None:
                stamp = None
        except (ValueError, TypeError):
            stamp = None
    return {"state": state if isinstance(state, str) and state in STATES else "unavailable",
            "last_success_at": stamp}


PRIVATE_DATES_PATH = "/api/admin/data-center/private-upstox-dates"


def owner_archive_dates(auth, token, expected=None, *, today=None):
    """Bounded metadata read scoped to the current owner's selected data account."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    from sqlalchemy.exc import SQLAlchemyError

    principal = auth.me(token)
    if principal["role"] != "owner":
        raise Denied("forbidden")
    if expected is not None and expected != principal["uid"]:
        return None
    owner = UUID(principal["uid"])
    today = today or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    first = today - timedelta(days=30)
    base = dict(first_day=first.isoformat(), last_checked_day=today.isoformat(),
                live=False, coverage_verified=False, source="owner_private_upstox")
    try:
        with auth.workspaces.workspace(owner) as conn:
            conn.exec_driver_sql("SET LOCAL statement_timeout = 850")
            rows = conn.execute(text("""WITH selected AS MATERIALIZED (
                SELECT a.owner_id,a.account_id FROM gb_private.routing_preferences r
                JOIN gb_private.broker_accounts a
                  ON (a.owner_id,a.account_id)=(r.owner_id,r.data_account_id)
                WHERE r.owner_id=:owner AND r.data_mode='own' AND a.provider='upstox'
              ), batch_dates AS (
                SELECT b.instrument,b.kind,max(b.trade_day) AS day
                FROM selected s JOIN gb_private.upstox_minute_batches b
                 ON (b.owner_id,b.account_id)=(s.owner_id,s.account_id)
                WHERE b.trade_day BETWEEN :first AND :today
                GROUP BY b.instrument,b.kind
              ), equity_date AS (
                SELECT max(e.trade_day) AS day FROM selected s JOIN gb_private.upstox_equity_daily e
                 ON (e.owner_id,e.account_id)=(s.owner_id,s.account_id)
                WHERE e.trade_day BETWEEN :first AND :today
              )
              SELECT instrument,kind,day FROM batch_dates
              UNION ALL SELECT NULL,'equity_daily',day FROM equity_date
                WHERE EXISTS (SELECT 1 FROM selected)
            """),dict(owner=owner,first=first,today=today)).all()
    except SQLAlchemyError as exc:
        state = "timeout" if getattr(getattr(exc,"orig",None),"sqlstate",None)=="57014" else "unavailable"
        return dict(base,state=state,items=[])
    after = auth.me(token)
    if after["role"] != "owner":
        raise Denied("forbidden")
    if after["uid"] != principal["uid"]:
        return None
    if not rows:
        return dict(base,state="account_unselected",items=[])
    dates = {(r.instrument,r.kind):r.day for r in rows}
    lanes = [(i,k) for i in ("BN","N50","FIN","SEN")
             for k in ("spot","expired_option","expired_future")] + [(None,"equity_daily")]
    return dict(base,state="observations",items=[
        dict(instrument=i,kind=k,last_day=dates[i,k].isoformat() if dates.get((i,k)) else None,
             state="observed" if dates.get((i,k)) else "not_observed_in_window")
        for i,k in lanes
    ])
