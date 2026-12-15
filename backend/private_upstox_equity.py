"""Owner-private daily Upstox acquisition. Never writes shared tables."""
from datetime import date, datetime
import json
import re
import time
from urllib.parse import quote
from uuid import UUID

import requests
from sqlalchemy import text
from gb_backend.database.derivative_plans import IST, ohlc
from gb_backend.database.private_upstox_archive import selected_account

ISIN = re.compile(r"IN[A-Z0-9]{9}[0-9]")
ORIGIN = "https://api.upstox.com"
CATALOG_SCAN_LIMIT = 3200


def reviewed_equities(reader, day, after, limit):
    with reader.transaction() as conn:
        rows = conn.execute(text("""SELECT i.isin,u.evidence_digest,u.listed_on
            FROM gb_market.universe_observations u
            JOIN gb_market.instruments i USING(instrument_id)
            JOIN gb_market.reference_batches b ON b.digest=u.batch_digest
            WHERE i.exchange='NSE' AND u.observed_day=:day AND u.active
              AND b.kind='universe' AND b.source='nse_equity_snapshot'
              AND u.series IN ('EQ','BE','BZ') AND i.isin>:after
            ORDER BY i.isin LIMIT :limit"""), dict(day=day,after=after,limit=limit)).all()
    if len({r.isin for r in rows}) != len(rows) or any(
            not ISIN.fullmatch(r.isin) or not re.fullmatch(r"[0-9a-f]{64}",r.evidence_digest)
            for r in rows):
        raise ValueError("invalid universe evidence")
    return rows


def daily_rows(body, first, last):
    data = body.get("data") if isinstance(body,dict) and body.get("status")=="success" else None
    rows = data.get("candles") if isinstance(data,dict) else None
    if not isinstance(rows,list) or len(rows) > (last-first).days+1:
        raise ValueError("invalid daily response")
    output = {}
    for row in rows:
        if not isinstance(row,list) or len(row)!=7 or not isinstance(row[0],str):
            raise ValueError("invalid daily candle")
        stamp = datetime.fromisoformat(row[0])
        if stamp.utcoffset() is None:
            raise ValueError("missing candle timezone")
        day = stamp.astimezone(IST).date()
        if day in output or not first <= day <= last or type(row[5]) is not int or not 0 <= row[5] < 2**63:
            raise ValueError("invalid daily scope or volume")
        output[day] = [day.isoformat(), *ohlc(row[1:5],positive=True), row[5]]
    return [output[k] for k in sorted(output)]


def query(session,url):
    with session.get(url,timeout=(4,8),allow_redirects=False,stream=True) as r:
        if r.status_code!=200:
            return r.status_code,None
        raw=bytearray()
        for chunk in r.iter_content(16384):
            raw.extend(chunk)
            if len(raw)>262144:
                raise ValueError("response size limit")
        return 200,json.loads(raw)


def planned_missing(pool, owner, account, pin, cards, day, after, limit):
    """One bounded scoped DB query before any Upstox HTTP."""
    eligible=[card for card in cards if card.listed_on is None or card.listed_on<=day]
    with pool.workspace(owner) as conn:
        if selected_account(conn,owner,account)!=pin:
            return None
        present=set(conn.execute(text("""SELECT isin FROM gb_private.upstox_equity_daily
            WHERE owner_id=:u AND account_id=:a AND trade_day=:d AND isin=ANY(CAST(:keys AS text[]))
        """),dict(u=owner,a=account,d=day,keys=[card.isin for card in eligible])).scalars())
    due=[card for card in eligible if card.isin not in present]
    return [card for card in due if card.isin>after][:limit],len(due),len(present)


def acquire(identity, owner, first, last, universe_day, publish, *, after="", limit=80,
            today=None, transport=query, wait=time.sleep, session_factory=requests.Session,
            missing_only=False, storage_guard=None, pinned_account=None):
    """Bounded acquisition for an explicit, separately installed RLS-only publisher."""
    from private_upstox_intake import _binding
    today=today or datetime.now(IST).date()
    if (not isinstance(owner,UUID) or not first<=last<today or (last-first).days>=366
            or not 0<=(today-universe_day).days<=7 or not 1<=limit<=80
            or after and not ISIN.fullmatch(after)):
        raise ValueError("invalid provider scope")
    def role(conn,lock=False):
        sql="SELECT role FROM gb_identity.users WHERE uid=:u AND active"
        return conn.execute(text(sql+(" FOR SHARE" if lock else "")),{"u":owner}).scalar_one_or_none()
    with identity.identity.transaction() as conn:
        if role(conn)!="owner":
            return {"state":"account_unavailable","stored_rows":0}
    if missing_only and first!=last:
        raise ValueError("automatic intake requires one exact reviewed day")
    cards=reviewed_equities(identity.market_reader,universe_day,"" if missing_only else after,
                           CATALOG_SCAN_LIMIT+1 if missing_only else limit)
    if missing_only and len(cards)>CATALOG_SCAN_LIMIT:
        return dict(state="catalog_over_cap",coverage_verified=False)
    if not cards:
        return {"state":"universe_unavailable","stored_rows":0}
    binding=_binding(identity,owner)
    if binding is None:
        return {"state":"account_unavailable","stored_rows":0}
    account,subject,pin,token=binding
    del binding
    if pinned_account is not None and account!=pinned_account:
        return dict(state="account_unavailable",stored_rows=0,coverage_verified=False)
    def missing(card):
        with identity.workspaces.workspace(owner) as conn:
            if selected_account(conn,owner,account)!=pin:
                return None
            stored_day = conn.execute(text("""SELECT EXISTS (
                SELECT 1 FROM gb_private.upstox_equity_daily
                WHERE owner_id=:u AND account_id=:a AND isin=:i AND trade_day=:d
            )"""), dict(u=owner,a=account,i=card.isin,d=first)).scalar_one()
            return not stored_day and (card.listed_on is None or card.listed_on<=first)

    summary={}
    if missing_only:
        checked=len(cards)
        plan=planned_missing(identity.workspaces,owner,account,pin,cards,first,after,limit)
        if plan is None:
            return dict(state="account_unavailable",stored_rows=0,coverage_verified=False)
        cards,num_missing,skipped=plan
        summary=dict(checked=checked,missing=num_missing,skipped=skipped,planned=len(cards))
        if not cards:
            del token
            return dict(state="deferred_retry" if num_missing else "sweep_finished",
                        stored_rows=0,processed_symbols=0,empty_symbols=0,
                        coverage_verified=False,**summary)
    blocked=storage_guard() if storage_guard is not None else None
    if blocked:
        return dict(state=blocked,stored_rows=0,coverage_verified=False)
    stored=processed=empty=0
    cursor=after
    state="batch_finished"
    try:
        with session_factory() as session:
            session.trust_env=False
            session.headers.update({"Authorization":"Bearer "+token,"Accept":"application/json"})
            del token
            status,body=transport(session,ORIGIN+"/v2/user/profile")
            profile=body.get("data") if isinstance(body,dict) else None
            if status==401:
                return {"state":"upstox_token_rejected","stored_rows":0}
            if status!=200 or not isinstance(profile,dict) or profile.get("user_id")!=subject or profile.get("is_active") is not True:
                return {"state":"provider_identity_unavailable","stored_rows":0}
            for card in cards:
                if missing_only:
                    needed=missing(card)
                    if needed is None:
                        state="account_unavailable"; break
                    if not needed:
                        processed+=1
                        cursor=card.isin
                        continue
                blocked=storage_guard() if storage_guard is not None else None
                if blocked:
                    state=blocked; break
                wait(1)
                with identity.workspaces.workspace(owner) as conn:
                    if selected_account(conn,owner,account)!=pin:
                        state="account_unavailable"; break
                lower=max(first,card.listed_on) if card.listed_on else first
                if lower<=last:
                    key=quote("NSE_EQ|"+card.isin,safe="")
                    status,body=transport(session,f"{ORIGIN}/v3/historical-candle/{key}/days/1/{last}/{lower}")
                    if status!=200:
                        state={401:"upstox_token_rejected",429:"rate_limited"}.get(status,"provider_unavailable")
                        break
                    rows=daily_rows(body,lower,last)
                else:
                    rows=[]
                if rows:
                    with identity.identity.transaction() as conn:
                        if role(conn,True)!="owner":
                            state="account_unavailable"; break
                        result=publish(identity.workspaces,owner,account,pin,card.isin,
                                       universe_day,card.evidence_digest,rows)
                    if result not in ("stored","already_stored"):
                        state=result if result in ("account_unavailable","archive_conflict","low_storage","calendar_changed") else "failed"
                        break
                    if result=="stored":
                        stored+=len(rows)
                else:
                    empty+=1
                processed+=1
                cursor=card.isin
    except (ValueError,TypeError,OSError,requests.RequestException):
        state="provider_unavailable"
    return dict(state=state,processed_symbols=processed,empty_symbols=empty,stored_rows=stored,
                resume_after=cursor or None,coverage_verified=False,**summary)


def main(argv=None):
    import argparse
    from functools import partial
    from pathlib import Path
    import shutil
    from gb_backend.database.pg_identity import from_vault
    from gb_backend.database.pg_provision import DEFAULT_DIR
    from private_upstox_equity_store import publish

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner",type=UUID,required=True)
    parser.add_argument("--from",dest="first",type=date.fromisoformat,required=True)
    parser.add_argument("--to",dest="last",type=date.fromisoformat,required=True)
    parser.add_argument("--universe-day",type=date.fromisoformat,required=True)
    parser.add_argument("--after",default="")
    parser.add_argument("--limit",type=int,default=20)
    parser.add_argument("--port",type=int,default=5433)
    parser.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    args=parser.parse_args(argv)
    identity=None
    try:
        identity=from_vault(args.directory,args.port)
        def guard():
            return None if shutil.disk_usage(args.directory).free>=5_000_000_000 else "low_storage"
        report=acquire(identity,args.owner,args.first,args.last,args.universe_day,
                       partial(publish,guard=guard),after=args.after,limit=args.limit)
    except Exception:
        report={"state":"private_archive_unavailable","stored_rows":0,"coverage_verified":False}
    finally:
        if identity is not None:identity.dispose()
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"]=="batch_finished" else 1


if __name__=="__main__":
    raise SystemExit(main())
