"""Owner-scoped portfolio workspace operations."""
import json
import re
from decimal import Decimal, InvalidOperation
from . import shared
from .shared import (
    uuid,
    IntegrityError,
    Denied,
    q,
    uid,
    ticker,
    positive,
    revision,
)


def insert_holding(c,owner,mid,symbol,exchange,quantity,price):
    if q(c,"SELECT count(*) FROM gb_private.manual_holdings WHERE owner_id=:u",u=owner).scalar_one()>=100:
        raise Denied("workspace_limit")
    q(c,"INSERT INTO gb_private.manual_holdings(owner_id,id,symbol,exchange,quantity,average_price) VALUES(:u,:i,:s,:e,:q,:p)",
      u=owner,i=mid,s=symbol,e=exchange,q=quantity,p=price)


def add_watch_row(c,owner,symbol,exchange):
    existing=q(c,"SELECT id FROM gb_private.watch_items WHERE owner_id=:u AND symbol=:s AND exchange=:e",u=owner,s=symbol,e=exchange).scalar()
    if existing:return existing,False
    if q(c,"SELECT count(*) FROM gb_private.watch_items WHERE owner_id=:u",u=owner).scalar_one()>=100:raise Denied("workspace_limit")
    mid=uuid.uuid4()
    q(c,"INSERT INTO gb_private.watch_items(owner_id,id,symbol,exchange) VALUES(:u,:i,:s,:e)",
      u=owner,i=mid,s=symbol,e=exchange)
    return mid,True


def selected_ids(values):
    if (not isinstance(values,list) or len(values)>100 or
            any(not isinstance(v,str) or not 1<=len(v)<=128 for v in values)
            or len(values)!=len(set(values))):
        raise ValueError("invalid legacy selection")
    return set(values)


def legacy_amount(value):
    # Reject invalid or resource-amplifying decimal encodings before formatting.
    if type(value) not in (str,int,float,Decimal) or len(str(value))>40:
        raise ValueError("invalid legacy amount")
    try:number=Decimal(str(value))
    except InvalidOperation:raise ValueError("invalid legacy amount") from None
    if not number.is_finite() or number<=0 or not -20<=number.adjusted()<=20 or abs(number.as_tuple().exponent)>40:
        raise ValueError("invalid legacy amount")
    return positive(format(number,"f"))


def legacy_selection(payload,holding_ids,watchlist_ids):
    """Strict, non-lossy selection of fields supported by current manual tables.

    The complete original record remains in the immutable archive. Never
    activate old trades, broker holdings, strategies, or unknown instruments.
    """
    holdings=[];watches=set();seen=set()
    records=payload["records"]
    by_h={r["holding_id"]:r for r in records["portfolios"]}
    by_w={r["list_id"]:r for r in records["watchlists"]}
    if len(by_h)!=len(records["portfolios"]) or len(by_w)!=len(records["watchlists"]):
        raise ValueError("ambiguous legacy record identity")
    if not holding_ids<=by_h.keys() or not watchlist_ids<=by_w.keys():
        raise Denied("not_found")
    for key in sorted(holding_ids):
        r=by_h[key]
        if r["asset_type"]!="EQ" or r["status"]!="OPEN":
            raise Denied("unsupported_legacy_holding")
        symbol,exchange=ticker(r["symbol"],r["exchange"])
        # The canonical validator rejects precision that cannot be stored.
        qty=legacy_amount(r["qty"])
        price=legacy_amount(r["avg_price"])
        if (exchange,symbol) in seen:raise Denied("duplicate_instrument")
        seen.add((exchange,symbol))
        holdings.append((key,symbol,exchange,qty,price))
    for key in sorted(watchlist_ids):
        rows=json.loads(by_w[key]["symbols_json"])
        if not isinstance(rows,list):raise ValueError("invalid legacy watchlist")
        for r in rows:
            if not isinstance(r,dict) or not {"symbol","exchange"}<=r.keys():
                raise ValueError("explicit watchlist instrument required")
            symbol,exchange=ticker(r["symbol"],r["exchange"])
            watches.add((symbol,exchange))
            if len(watches)>100:raise Denied("workspace_limit")
    return holdings,sorted(watches)


def adopt_legacy_portfolio(c,owner,body):
    from legacy_import import plan
    source=uid(body["source_id"])
    checksum=body["snapshot_hash"]
    if not isinstance(checksum,str) or not re.fullmatch("[0-9a-f]{64}",checksum):
        raise ValueError("invalid archive checksum")
    holdings=selected_ids(body["holding_ids"]);watches=selected_ids(body["watchlist_ids"])
    if not holdings and not watches:raise ValueError("empty legacy selection")
    row=q(c,"SELECT snapshot_hash,payload FROM gb_private.legacy_imports WHERE owner_id=:u AND source_id=:s",
          u=owner,s=source).mappings().first()
    if row is None:raise Denied("not_found")
    if row["snapshot_hash"]!=checksum or plan(row["payload"])["sha256"]!=checksum:
        raise Denied("stale_or_missing")
    selected,watch_rows=legacy_selection(row["payload"],holdings,watches)
    q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="holdings:"+str(owner))
    q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="watch:"+str(owner))
    out=[]
    for legacy_id,symbol,exchange,qty,price in selected:
        mid=uuid.uuid5(source,"holding:"+legacy_id)
        previous=q(c,"""SELECT id,quantity,average_price FROM gb_private.manual_holdings
            WHERE owner_id=:u AND exchange=:e AND symbol=:s""",u=owner,e=exchange,s=symbol).mappings().first()
        if previous is not None:
            if previous["id"]!=mid or previous["quantity"]!=qty or previous["average_price"]!=price:
                raise Denied("duplicate_instrument")
            state="already_adopted"
        else:
            insert_holding(c,owner,mid,symbol,exchange,qty,price)
            state="adopted"
        out.append(dict(legacy_id=legacy_id,id=str(mid),state=state))
    watch=[]
    for symbol,exchange in watch_rows:
        mid,created=add_watch_row(c,owner,symbol,exchange)
        watch.append(dict(symbol=symbol,exchange=exchange,id=str(mid),state="adopted" if created else "already_present"))
    return dict(source_id=str(source),snapshot_hash=checksum,holdings=out,watchlist=watch,
                source="manual_unverified",original_archive_preserved=True,execution_eligible=False)


class PortfolioMixin:
    def holdings(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"SELECT id,symbol,exchange,quantity,average_price,revision FROM gb_private.manual_holdings WHERE owner_id=:u ORDER BY exchange,symbol LIMIT 101",u=u).mappings().all()
            result={"source":"manual_unverified","items":[{**dict(r),"id":str(r["id"]),"quantity":str(r["quantity"]),"average_price":str(r["average_price"])} for r in rows[:100]],"truncated":len(rows)>100}
            # Owner-scoped holdings and their stored-price evidence share one response.
            if hasattr(self,"manual_holding_valuation"):
                result["valuation"]=self.manual_holding_valuation(rows[:100],result["truncated"])
            return result

    def save_holding(self,token,b):
        sym,ex=ticker(b["symbol"],b["exchange"])
        qty,px=positive(b["quantity"]),positive(b["average_price"])
        try:
            with self.workspace(token) as (c,u):
                # Serialize additions per trader, so list size cannot grow without bound.
                q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="holdings:"+str(u))
                if "id" in b:
                    mid=uid(b["id"]);rev=revision(b["revision"])
                    result=q(c,"""UPDATE gb_private.manual_holdings SET symbol=:s,exchange=:e,quantity=:q,average_price=:p,
                    revision=revision+1,updated_at=clock_timestamp() WHERE owner_id=:u AND id=:i AND revision=:r""",u=u,s=sym,e=ex,q=qty,p=px,i=mid,r=rev)
                    if result.rowcount!=1:raise Denied("stale_or_missing")
                else:
                    mid=uuid.uuid4()
                    insert_holding(c,u,mid,sym,ex,qty,px)
                    rev=0
        except IntegrityError:raise Denied("duplicate_instrument") from None
        return {"id":str(mid),"revision":rev+1}

    def remove_holding(self,token,b):
        with self.workspace(token) as (c,u):
            if q(c,"DELETE FROM gb_private.manual_holdings WHERE owner_id=:u AND id=:i AND revision=:r",u=u,i=uid(b["id"]),r=revision(b["revision"])).rowcount!=1:raise Denied("stale_or_missing")
        return {"ok":True}

    def watchlist(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"SELECT id,symbol,exchange FROM gb_private.watch_items WHERE owner_id=:u ORDER BY exchange,symbol LIMIT 100",u=u).mappings().all()
            return {"items":[{**dict(r),"id":str(r["id"])} for r in rows]}

    def add_watch(self,token,b):
        s,e=ticker(b["symbol"],b["exchange"])
        with self.workspace(token) as (c,u):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="watch:"+str(u))
            mid,_=add_watch_row(c,u,s,e)
        return {"id":str(mid)}

    def remove_watch(self,token,b):
        with self.workspace(token) as (c,u):
            if q(c,"DELETE FROM gb_private.watch_items WHERE owner_id=:u AND id=:i",u=u,i=uid(b["id"])).rowcount!=1:raise Denied("not_found")
        return {"ok":True}
