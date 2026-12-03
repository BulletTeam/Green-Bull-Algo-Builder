"""Owner-scoped portfolio workspace operations."""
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


class PortfolioMixin:
    def holdings(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"SELECT id,symbol,exchange,quantity,average_price,revision FROM gb_private.manual_holdings ORDER BY exchange,symbol LIMIT 101").mappings().all()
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
                    revision=revision+1,updated_at=clock_timestamp() WHERE id=:i AND revision=:r""",s=sym,e=ex,q=qty,p=px,i=mid,r=rev)
                    if result.rowcount!=1:raise Denied("stale_or_missing")
                else:
                    if q(c,"SELECT count(*) FROM gb_private.manual_holdings").scalar_one()>=100:raise Denied("workspace_limit")
                    mid=uuid.uuid4()
                    q(c,"INSERT INTO gb_private.manual_holdings(owner_id,id,symbol,exchange,quantity,average_price) VALUES(:u,:i,:s,:e,:q,:p)",u=u,i=mid,s=sym,e=ex,q=qty,p=px)
                    rev=0
        except IntegrityError:raise Denied("duplicate_instrument") from None
        return {"id":str(mid),"revision":rev+1}

    def remove_holding(self,token,b):
        with self.workspace(token) as (c,u):
            if q(c,"DELETE FROM gb_private.manual_holdings WHERE id=:i AND revision=:r",i=uid(b["id"]),r=revision(b["revision"])).rowcount!=1:raise Denied("stale_or_missing")
        return {"ok":True}

    def watchlist(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"SELECT id,symbol,exchange FROM gb_private.watch_items ORDER BY exchange,symbol LIMIT 100").mappings().all()
            return {"items":[{**dict(r),"id":str(r["id"])} for r in rows]}

    def add_watch(self,token,b):
        s,e=ticker(b["symbol"],b["exchange"])
        with self.workspace(token) as (c,u):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="watch:"+str(u))
            existing=q(c,"SELECT id FROM gb_private.watch_items WHERE symbol=:s AND exchange=:e",s=s,e=e).scalar()
            if existing:return {"id":str(existing)}
            if q(c,"SELECT count(*) FROM gb_private.watch_items").scalar_one()>=100:raise Denied("workspace_limit")
            mid=uuid.uuid4()
            q(c,"INSERT INTO gb_private.watch_items(owner_id,id,symbol,exchange) VALUES(:u,:i,:s,:e)",u=u,i=mid,s=s,e=e)
        return {"id":str(mid)}

    def remove_watch(self,token,b):
        with self.workspace(token) as (c,u):
            if q(c,"DELETE FROM gb_private.watch_items WHERE id=:i",i=uid(b["id"])).rowcount!=1:raise Denied("not_found")
        return {"ok":True}
