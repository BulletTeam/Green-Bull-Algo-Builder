"""Explicit operator intake: one owner-selected, expired index future, one reviewed day."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from urllib.parse import quote, urlencode
from uuid import UUID

import requests
from sqlalchemy import text

from config import INSTR, V2
from gb_backend.brokers.upstox import upstox
from gb_backend.database import private_upstox_archive as archive
from gb_backend.database import private_upstox_futures as future
from gb_backend.database.derivative_identity import INDICES
from gb_backend.database.derivative_plans import completed_range, epoch_bounds
from gb_backend.database.pg_identity import from_vault
from gb_backend.database.pg_provision import DEFAULT_DIR
from private_upstox_intake import _binding, _review, RejectedToken


def fetch_exact(token, subject, code, key, expiry, day, *, session_factory=requests.Session):
    with session_factory() as s:
        s.trust_env = False
        s.headers.update({"Authorization": "Bearer "+token, "Accept":"application/json"})

        def query(url):
            status, body = upstox.get(url, session=s)
            if status == 401:
                raise RejectedToken()
            if status != 200 or not isinstance(body,dict) or body.get("status")!="success":
                raise ValueError("provider proof unavailable")
            return body.get("data")

        profile = query("https://api.upstox.com/v2/user/profile")
        if not isinstance(profile,dict) or profile.get("user_id")!=subject or profile.get("is_active") is not True:
            raise ValueError("provider account proof unavailable")
        under = INSTR[code]["key"]
        contracts = query(V2+"/future/contract?"+urlencode({"instrument_key":under,"expiry_date":expiry}))
        if not isinstance(contracts,list) or len(contracts)>1024 or any(not isinstance(r,dict) for r in contracts):
            raise ValueError("invalid expired future lookup")
        matches = [row for row in contracts if row.get("instrument_key")==key]
        if len(matches)!=1:
            raise ValueError("exact expired future not found")
        row=matches[0]
        proof=future.contract(code,key,expiry,row.get("lot_size"),row.get("trading_symbol"))
        if (row.get("instrument_type")!="FUT" or row.get("underlying_type")!="INDEX"
            or row.get("underlying_key")!=under or row.get("expiry")!=expiry
            or row.get("segment")!=key.split("|")[0] or row.get("exchange_token")!=key.split("|")[1]):
            raise ValueError("expired future identity mismatch")
        data = query(V2+"/historical-candle/"+quote(key,safe="")+"/1minute/"+day+"/"+day)
        rows = data.get("candles") if isinstance(data,dict) else None
        if not isinstance(rows,list) or len(rows)>1440:
            raise ValueError("invalid futures candle response")
        return proof,rows


def as_batch(code,day,review,proof,rows,*,today=None):
    """Normalize only the secured session, preserving exact observed volume and OI."""
    checked = future.verify_future(proof)
    target, _ = completed_range(day,day,today)
    lo, hi = epoch_bounds(target,target)
    witness,spans=review
    normalized=[]
    if not isinstance(rows,list) or len(rows)>1440:
        raise ValueError("invalid future candle response")
    for row in rows:
        if not isinstance(row,list) or len(row)!=7 or not isinstance(row[0],str):
            raise ValueError("invalid future candle shape")
        t=datetime.fromisoformat(row[0])
        if t.utcoffset() is None or t.second or t.microsecond or not lo<=int(t.timestamp())<hi:
            raise ValueError("invalid future timestamp")
        ts=int(t.timestamp())
        if any(a<=(ts-lo)//60<b for a,b in spans):
            normalized.append([ts,*row[1:]])
    normalized.sort(key=lambda row:row[0])
    return archive.minute_batch(code,day,witness,spans,normalized,identity=checked,today=today)


def ingest(identity,owner,code,day,expiry,key,*,today=None,fetch=fetch_exact):
    target, _ = completed_range(day,day,today)
    ex, _ = completed_range(expiry,expiry,today)
    # Preflight exact key format and bounded requested scope before any broker call.
    if not isinstance(owner,UUID) or code not in INDICES or not 0<=(ex-target).days<=100:
        raise ValueError("invalid expired future scope")
    future.contract_key(code,key,expiry)
    with identity.identity.transaction() as c:
        actor = c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active"),
                          dict(u=owner)).scalar_one_or_none()
    if actor!="owner":
        return dict(state="account_unavailable",coverage_verified=False)
    review=_review(identity.market_reader,code,day,(ex,key))
    if review is None:
        return dict(state="calendar_unavailable",coverage_verified=False)
    try:
        selection=_binding(identity,owner)
    except (OSError,ValueError):
        selection=None
    if selection is None:
        return dict(state="account_unavailable",coverage_verified=False)
    account,subject,binding,token=selection
    del selection
    pool=identity.workspaces

    def output(state):
        return dict(archive.status(pool,owner,account),state=state,coverage_verified=False)

    try:
        proof,raw=fetch(token,subject,code,key,expiry,day)
        if not raw:
            return output(archive.report_failure(pool,owner,account,binding,"provider_empty"))
        if proof["source_key"]!=key or proof["expiry"]!=expiry:
            raise ValueError("wrong exact future evidence")
        batch=as_batch(code,day,review,proof,raw,today=today)
    except RejectedToken:
        return output(archive.report_failure(pool,owner,account,binding,"upstox_token_rejected"))
    except (KeyError,ValueError,TypeError,OSError,requests.RequestException):
        return output(archive.report_failure(pool,owner,account,binding,"provider_unavailable"))
    finally:
        del token
    if _review(identity.market_reader,code,day,(ex,key))!=review:
        return output("calendar_changed")
    with identity.identity.transaction() as c:
        actor=c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active FOR SHARE"),
                        dict(u=owner)).scalar_one_or_none()
        if actor!="owner":
            return dict(state="account_unavailable",coverage_verified=False)
        state=archive.publish(pool,owner,account,binding,batch,today=today)
        out=output(state)
        if state in ("stored","already_stored"):
            out.update(minute_rows=len(batch["rows"]),observed_contract_volume=future.volume_receipt(batch["rows"]))
        return out


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",type=UUID,required=True)
    p.add_argument("--instrument",choices=sorted(INDICES),required=True)
    p.add_argument("--day",required=True)
    p.add_argument("--expiry",required=True)
    p.add_argument("--contract",required=True)
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--port",type=int,default=5433)
    a=p.parse_args(argv)
    identity=None
    try:
        identity=from_vault(a.directory,a.port)
        report=ingest(identity,a.owner,a.instrument,a.day,a.expiry,a.contract)
    except Exception:
        report=dict(state="private_archive_unavailable",coverage_verified=False)
    finally:
        if identity is not None:
            identity.dispose()
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"] in ("stored","already_stored") else 1


if __name__=="__main__":
    raise SystemExit(main())
