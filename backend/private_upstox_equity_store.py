"""Private, immutable daily archive. An explicit storage guard is mandatory."""
from datetime import date
from decimal import Decimal

from sqlalchemy import text
from gb_backend.database.private_upstox_archive import selected_account


class Conflict(Exception):
    pass


def publish(pool, owner, account, pin, isin, universe_day, evidence, rows, *, guard):
    if pool.service!="workspace" or not 1<=len(rows)<=366:
        raise ValueError("invalid private write")
    if guard() is not None:
        return "low_storage"
    payload = [dict(u=owner,a=account,i=isin,d=date.fromisoformat(row[0]),ud=universe_day,e=evidence,
                    **dict(zip(("o","h","l","c"),map(Decimal,row[1:5]))),v=row[5]) for row in rows]
    try:
        with pool.workspace(owner) as conn:
            if selected_account(conn,owner,account)!=pin:
                return "account_unavailable"
            count=0
            for entry in payload:
                inserted=conn.execute(text("""INSERT INTO gb_private.upstox_equity_daily
                    (owner_id,account_id,isin,trade_day,open,high,low,close,volume,universe_day,universe_digest)
                    VALUES(:u,:a,:i,:d,:o,:h,:l,:c,:v,:ud,:e)
                    ON CONFLICT DO NOTHING RETURNING 1"""), entry).scalar_one_or_none()
                if inserted:
                    count+=1
                    continue
                retained=conn.execute(text("""SELECT open,high,low,close,volume
                    FROM gb_private.upstox_equity_daily
                    WHERE owner_id=:u AND account_id=:a AND isin=:i AND trade_day=:d"""),entry).one()
                if tuple(retained)!=tuple(entry[k] for k in ("o","h","l","c","v")):
                    raise Conflict()
    except Conflict:
        return "archive_conflict"
    return "stored" if count else "already_stored"


def read(pool, owner, account, isin, first, last):
    """Use after canonical owner authentication; preserve the daily source label."""
    if pool.service!="workspace" or not 0<=(last-first).days<366:
        raise ValueError("invalid private read")
    with pool.workspace(owner) as conn:
        if selected_account(conn,owner,account) is None:
            return {"state":"account_unavailable","rows":[]}
        rows=conn.execute(text("""SELECT trade_day,open,high,low,close,volume
            FROM gb_private.upstox_equity_daily WHERE owner_id=:u AND account_id=:a
              AND isin=:i AND trade_day BETWEEN :first AND :last ORDER BY trade_day"""),
            dict(u=owner,a=account,i=isin,first=first,last=last)).mappings().all()
    return {"state":"stored" if rows else "unavailable","source":"private_upstox_daily",
            "adjustment_basis":"provider_unverified","timeframe":"1d",
            "rows":[dict(row,trade_day=row["trade_day"].isoformat(),
                         **{key:str(row[key]) for key in ("open","high","low","close")}) for row in rows]}
