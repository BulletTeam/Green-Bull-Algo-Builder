"""Owner-scoped portfolio workspace operations."""
import json
import math
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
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



_BROKER_BOOKS=("holdings","positions","orders","trades","limits")
_GROWW_SEGMENT_BOOKS=tuple(book+"_"+segment for book in ("positions","orders","trades") for segment in ("cash","fno"))


def _report_observation_time(value):
    if not isinstance(value,str) or len(value)>40:
        return None
    try:
        stamp=datetime.fromisoformat(value)
        return value if stamp.utcoffset() is not None else None
    except (TypeError,ValueError,OverflowError):
        return None


def _portfolio_book(provider,name,report):
    unavailable=dict(state="unavailable",complete=False,count=None,data=None)
    if not isinstance(report,dict):
        return unavailable
    if report.get("applicable") is False:
        # Only the Groww adapter reports explicitly inactive per-segment books.
        if (provider=="groww" and name in _GROWW_SEGMENT_BOOKS and
                report.get("ok") is False and report.get("error")=="segment_not_active"):
            return dict(unavailable,state="not_applicable")
        return unavailable
    available=report.get("ok") is True or report.get("state")=="observed"
    data=report.get("data") if available else None
    expected_type=dict if name in ("margin","limits") else list
    if not isinstance(data,expected_type):
        return unavailable
    exact_count=True
    count=None
    if isinstance(data,list):
        count=report.get("count",len(data))
        exact_count=type(count) is int and count==len(data) and len(data)<=200
        if type(count) is not int or count<len(data):
            count=None
        data=data[:200]
    complete=(exact_count and report.get("truncated") is not True and
              (report.get("complete") is True or provider=="kotak" and "complete" not in report))
    return dict(state="reported" if complete else "partial",complete=complete,count=count,data=data)


_DISPLAY_NAMES=("symbol","tradingsymbol","trading_symbol","segment","exchange")
_DISPLAY_TEXT=_DISPLAY_NAMES+("product","status","side")
_DISPLAY_NUMERIC=re.compile(r"[-+]?\d{1,16}(?:\.\d{1,8})?",re.ASCII)
_DISPLAY_VALUE=re.compile(r"[A-Za-z0-9][A-Za-z0-9&._ /-]{0,79}",re.ASCII)
_DISPLAY_COLUMNS={
    "holdings":_DISPLAY_NAMES+("quantity","qty","available_quantity","market_value","average_price","avg_price","ltp","pnl"),
    "positions":_DISPLAY_NAMES+("product","quantity","qty","net_quantity","average_price","avg_price","ltp","pnl",
                               "realised_pnl","unrealised_pnl","day_buy_quantity","day_sell_quantity"),
    "orders":_DISPLAY_NAMES+("side","quantity","qty","filled_quantity","price","status"),
    "trades":_DISPLAY_NAMES+("side","quantity","qty","filled_quantity","price","filled_price"),
    "limits":("available_margin","used_margin","available_cash","cash","margin","margin_used","total_margin",
              "net","Net","MarginUsed","CollateralValue","payin_amount"),
}


def _preview_data_fields(raw, fields):
    out={}
    if not isinstance(raw,dict):return out
    for k in fields:
        v=raw.get(k)
        if k in _DISPLAY_TEXT:
            if isinstance(v,str) and _DISPLAY_VALUE.fullmatch(v):out[k]=v
        elif (type(v) in (int,float) and abs(v)<=9007199254740991 and math.isfinite(v) or
              isinstance(v,str) and _DISPLAY_NUMERIC.fullmatch(v) and abs(Decimal(v))<=9007199254740991):
            out[k]=v
    return out


def _preview_reports(books):
    """Retain display columns only. Unstored data stays unavailable, never zero."""
    if not isinstance(books,dict):return None
    result={}
    usable=False
    for k in ("holdings","positions","orders","trades","limits","margin",*_GROWW_SEGMENT_BOOKS):
        book=books.get(k)
        if not isinstance(book,dict):continue
        state=book.get("state")
        if state not in ("reported","partial","unavailable","not_applicable"):continue
        clean={"state":state,"complete":False,"count":None,"data":None}
        raw=book.get("data")
        if state in ("reported","partial"):
            fields=_DISPLAY_COLUMNS["limits" if k=="margin" else k.split("_",1)[0]]
            if isinstance(raw,list) and k not in ("limits","margin") and len(raw)<=200:
                data=[_preview_data_fields(row,fields) for row in raw]
                data=[row for row in data if any(x in row for x in _DISPLAY_NAMES[:3])]
                count=book.get("count")
                complete=state=="reported" and book.get("complete") is True and type(count) is int and count==len(data)==len(raw)
                clean=dict(state="reported" if complete else "partial",complete=complete,
                           count=count if type(count) is int and count>=len(data) else None,data=data)
            elif isinstance(raw,dict) and k in ("limits","margin"):
                data=_preview_data_fields(raw,fields)
                if data:clean=dict(state=state,complete=state=="reported" and book.get("complete") is True,count=None,data=data)
                else:clean["state"]="unavailable"
            else:clean["state"]="unavailable"
        if len(json.dumps({**result,k:clean},ensure_ascii=True))>124000:
            clean=dict(state="unavailable",complete=False,count=None,data=None)
        if clean["state"] in ("reported","partial") and clean.get("data") is not None:usable=True
        result[k]=clean
    return result if usable else None


def _saved_portfolio_entry(row):
    books=row["reports"]
    complete=bool(books) and all(b["complete"] or b["state"]=="not_applicable" for b in books.values())
    return dict(account_id=str(row["account_id"]),provider=row["provider"],
                source=row["provider"]+"_account_observation",state="reported" if complete else "partial",complete=complete,
                observed_at=row["observed_at"].isoformat(),account_identity_verified=True,reports=books,
                execution_eligible=False,live_orders_enabled=False)


def insert_holding(c,owner,mid,symbol,exchange,quantity,price):
    if q(c,"SELECT count(*) FROM gb_private.manual_holdings").scalar_one()>=100:
        raise Denied("workspace_limit")
    q(c,"INSERT INTO gb_private.manual_holdings(owner_id,id,symbol,exchange,quantity,average_price) VALUES(:u,:i,:s,:e,:q,:p)",
      u=owner,i=mid,s=symbol,e=exchange,q=quantity,p=price)


def add_watch_row(c,owner,symbol,exchange):
    existing=q(c,"SELECT id FROM gb_private.watch_items WHERE symbol=:s AND exchange=:e",s=symbol,e=exchange).scalar()
    if existing:return existing,False
    if q(c,"SELECT count(*) FROM gb_private.watch_items").scalar_one()>=100:raise Denied("workspace_limit")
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


def legacy_selection(payload,holding_ids,watchlist_ids):
    """Strict, non-lossy selection of fields supported by current manual tables.

    The complete original record remains in the immutable archive. Never
    activate old trades, broker holdings, strategies, or unknown instruments.
    """
    holdings=[];watches=set();seen=set()
    records=payload["records"]
    by_h={r["holding_id"]:r for r in records["portfolios"]}
    by_w={r["list_id"]:r for r in records["watchlists"]}
    if not holding_ids<=by_h.keys() or not watchlist_ids<=by_w.keys():
        raise Denied("not_found")
    for key in sorted(holding_ids):
        r=by_h[key]
        if r["asset_type"]!="EQ" or r["status"]!="OPEN":
            raise Denied("unsupported_legacy_holding")
        symbol,exchange=ticker(r["symbol"],r["exchange"])
        # The canonical validator rejects precision that cannot be stored.
        qty=positive(format(Decimal(str(r["qty"])),"f"))
        price=positive(format(Decimal(str(r["avg_price"])),"f"))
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
                    mid=uuid.uuid4()
                    insert_holding(c,u,mid,sym,ex,qty,px)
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
            mid,_=add_watch_row(c,u,s,e)
        return {"id":str(mid)}

    def remove_watch(self,token,b):
        with self.workspace(token) as (c,u):
            if q(c,"DELETE FROM gb_private.watch_items WHERE id=:i",i=uid(b["id"])).rowcount!=1:raise Denied("not_found")
        return {"ok":True}


    def portfolio_preview(self,token):
        """Read a bounded inventory and the last verified report without contacting a broker."""
        with self.workspace(token) as (c,owner):
            rows=q(c,"""SELECT a.account_id,a.provider,right(a.canonical_account_id,4) AS masked_tail,
                     v.account_id IS NOT NULL AS configured,p.observed_at,p.reports
                FROM gb_private.broker_accounts a
                LEFT JOIN gb_private.broker_credentials v ON (v.owner_id,v.account_id)=(a.owner_id,a.account_id)
                LEFT JOIN gb_private.portfolio_report_preview p
                  ON (p.owner_id,p.account_id)=(v.owner_id,v.account_id)
                 AND p.observed_at<=now()
                WHERE a.owner_id=:u ORDER BY a.provider,a.account_id LIMIT 12""",u=owner).mappings().all()
        return {"items":[dict(id=str(r["account_id"]),provider=r["provider"],account=r["masked_tail"],
                              configured=r["configured"],live_orders_enabled=False) for r in rows],
                "vault_available":self.broker_key is not None,
                "saved_reports":[_saved_portfolio_entry(r) for r in rows if r["observed_at"] is not None]}

    def broker_portfolio(self,token,b,*,retain_verified_report=False):
        """Explicit read-only account selection. Never net across separate accounts."""
        if not isinstance(b,dict) or set(b)!={"account_ids"} or not isinstance(b["account_ids"],list) or not 1<=len(b["account_ids"])<=6:
            raise ValueError("invalid portfolio account selection")
        ids=[uid(x) for x in b["account_ids"]]
        if len(set(ids))!=len(ids):raise ValueError("duplicate portfolio account")
        def inventory(c,owner):
            out={}
            for account in ids:
                row=q(c,"""SELECT a.provider,a.canonical_account_id,v.envelope
                    FROM gb_private.broker_accounts a LEFT JOIN gb_private.broker_credentials v
                    ON v.owner_id=a.owner_id AND v.account_id=a.account_id
                    WHERE a.owner_id=:u AND a.account_id=:i""",u=owner,i=account).mappings().first()
                if row is None:raise Denied("not_found")
                out[account]=(row["provider"],row["canonical_account_id"],bytes(row["envelope"]) if row["envelope"] is not None else None)
            return out
        with self.workspace(token) as (c,owner):
            selected=inventory(c,owner)
        results=[]
        for account in ids:
            provider,_,envelope=selected[account]
            item=dict(account_id=str(account),provider=provider,source=provider+"_account_observation",
                      state="unavailable",complete=False,observed_at=None,reports=None,
                      account_identity_verified=False,execution_eligible=False,live_orders_enabled=False)
            if envelope is None:item["reason"]="credentials_missing"
            elif provider not in ("dhan","upstox","kotak","groww"):item["reason"]="adapter_unavailable"
            else:
                try:
                    if provider in ("dhan","upstox"):r=self.native_account_snapshot(token,{"id":str(account)})
                    elif provider=="groww":r=self.groww_snapshot(token,{"id":str(account)})
                    else:
                        request={"id":str(account)}
                        try:
                            r=self.kotak_session_refresh(token,request)
                        except Denied as exc:
                            if exc.code!="kotak_session_required":raise
                            # One explicit portfolio fetch may open the already opted-in
                            # encrypted read-only session. Do not bypass the read limit.
                            r=self._kotak_snapshot(token,request,"auto")
                            if isinstance(r,dict) and r.get("session_retained") is True:
                                raise Denied("rate_limited")
                    if not isinstance(r,dict):raise Denied("invalid_report")
                    if r.get("account_id")!=str(account) or r.get("provider")!=provider:
                        raise Denied("stale_or_missing")
                    if r.get("live_orders_enabled") is not False or not isinstance(r.get("reports"),dict):
                        raise Denied("invalid_report")
                    required=("holdings","margin")+_GROWW_SEGMENT_BOOKS if provider=="groww" else _BROKER_BOOKS
                    books={name:_portfolio_book(provider,name,r["reports"].get(name)) for name in required}
                    verified=r.get("account_ucc_matched") is True or r.get("account_independently_verified") is True
                    observed_at=_report_observation_time(r.get("observed_at"))
                    complete=(verified and observed_at is not None and r.get("complete") is True
                              and all(book["complete"] or book["state"]=="not_applicable" for book in books.values()))
                    item.update(state="reported" if complete else "partial",complete=complete,
                        observed_at=observed_at,reports=books,account_identity_verified=verified)
                    if not verified:item["reason"]="account_identity_unverified"
                    elif observed_at is None:item["reason"]="observation_time_unavailable"
                except Denied as exc:
                    if exc.code in ("not_found","stale_or_missing","forbidden"):raise
                    item["reason"]=exc.code if exc.code in ("rate_limited","kotak_session_required","broker_vault_unavailable") else "broker_report_unavailable"
            results.append(item)
        with self.workspace(token) as (c,principal):
            if principal!=owner or inventory(c,principal)!=selected:raise Denied("stale_or_missing")
            if retain_verified_report:
                now=datetime.now(timezone.utc)
                for account,item in zip(ids,results):
                    if item["account_identity_verified"] is not True or item["observed_at"] is None:continue
                    at=datetime.fromisoformat(item["observed_at"])
                    if not now-timedelta(days=7)<=at<=now:continue
                    books=_preview_reports(item["reports"])
                    envelope=selected[account][2]
                    if books is None or envelope is None:continue
                    q(c,"""INSERT INTO gb_private.portfolio_report_preview AS p
                        (owner_id,account_id,observed_at,reports)
                        VALUES(:u,:i,:t,CAST(:r AS jsonb))
                        ON CONFLICT(owner_id,account_id) DO UPDATE SET
                            observed_at=excluded.observed_at,reports=excluded.reports
                        WHERE p.observed_at<excluded.observed_at""",
                      u=owner,i=account,t=at,r=json.dumps(books))
        return dict(source="selected_broker_observations",accounts=results,complete=all(x["complete"] for x in results),
                    atomic_snapshot=False,account_total_pnl=None,execution_eligible=False,live_orders_enabled=False)
