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
