"""Capture dated NSE/BSE BOD proof; later ingest exactly one completed private contract day."""
import argparse
from datetime import date, datetime
import json
from pathlib import Path
from uuid import UUID

import requests
from sqlalchemy import text

from credential_vault import create_private, read_private, seal, unseal
from gb_backend.brokers.upstox import upstox
from gb_backend.database import private_upstox_active as active
from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_plans import IST, completed_range, epoch_bounds
from gb_backend.database.pg_identity import from_vault
from gb_backend.database.pg_provision import DEFAULT_DIR
from private_upstox_intake import RejectedToken, _binding, _review


def _role(c,owner,lock=False):
    return c.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active"+(" FOR SHARE" if lock else "")),
                     dict(u=owner)).scalar_one_or_none()


def _bod_fetch(url):
    if url not in active.BOD_URLS.values():
        raise ValueError("unexpected BOD URL")
    with requests.Session() as session:
        session.trust_env=False
        with session.get(url,stream=True,timeout=(4,18),allow_redirects=False) as resp:
            if resp.status_code!=200:
                raise ValueError("BOD unavailable")
            body=resp.raw.read(active.MAX_COMPRESSED+1)
            return body,resp.headers.get("Last-Modified")


def _scope(owner):
    if not isinstance(owner,UUID):
        raise ValueError("invalid archive owner")
    return "private-upstox-bod:"+str(owner)


def capture(auth,owner,code,key,path,*,fetch=_bod_fetch,now=None):
    scope=_scope(owner)
    with auth.identity.transaction() as c:
        if _role(c,owner)!="owner" or auth.broker_key is None:
            return dict(state="account_unavailable",coverage_verified=False)
    proof=active.capture_contract(fetch,code,key,now or datetime.now(IST))
    create_private(path,seal(auth.broker_key,scope,proof))
    return dict(state="bod_captured",bod_day=proof["metadata"]["bod_day"],coverage_verified=False)


def _fetch(token,subject,key,day,*,session_factory=requests.Session):
    with session_factory() as s:
        s.trust_env=False
        s.headers.update({"Authorization":"Bearer "+token,"Accept":"application/json"})

        def query(url):
            status,body=upstox.get(url,session=s)
            if status==401:
                raise RejectedToken()
            return status, body

        status,body=query("https://api.upstox.com/v2/user/profile")
        data=body.get("data") if isinstance(body,dict) else None
        if status!=200 or not isinstance(data,dict) or data.get("is_active") is not True or data.get("user_id")!=subject:
            raise ValueError("provider account proof unavailable")
        # The shared client uses official V3 historical candles for the exact
        # instrument key, irrespective of its human-facing spot name.
        return upstox.fetch_spot_1m(key,day,day,request=query)


def batch(proof,day,review,raw,*,today=None):
    proof=active.verify_active(proof)
    target,_=completed_range(day,day,today)
    lo,hi=epoch_bounds(target,target)
    witness,spans=review
    rows=[]
    if not isinstance(raw,list) or len(raw)>1440:
        raise ValueError("invalid candle response")
    for row in raw:
        if not isinstance(row,list) or len(row)!=7 or not isinstance(row[0],str):
            raise ValueError("invalid minute shape")
        local=datetime.fromisoformat(row[0])
        if local.utcoffset() is None or local.second or local.microsecond:
            raise ValueError("invalid minute timestamp")
        ts=int(local.timestamp())
        if not lo<=ts<hi:
            raise ValueError("foreign candle day")
        if any(a<=(ts-lo)//60<b for a,b in spans):
            rows.append([ts,*row[1:]])
    rows.sort(key=lambda r:r[0])
    return archive.minute_batch(proof["underlying"],day,witness,spans,rows,identity=proof,today=today)


def capture_batch(auth,owner,approved,path,*,fetch=_bod_fetch,now=None):
    scope=_scope(owner)+":batch"
    with auth.identity.transaction() as c:
        key=auth.broker_key
        if _role(c,owner)!="owner" or key is None:
            return dict(state="account_unavailable",coverage_verified=False)
    proofs=active.capture_contracts(fetch,approved,now or datetime.now(IST))
    data=dict(version=1,proofs=proofs)
    day,_=active.verify_manifest(data)
    create_private(path,seal(key,scope,data))
    return dict(state="bod_captured",bod_day=day,contracts=len(proofs),coverage_verified=False)


def ingest(auth,owner,path,day,*,fetch=_fetch,today=None):
    # No same-day candle publication or unverifiable expiry-session hours.
    target,_=completed_range(day,day,today)
    scope=_scope(owner)
    with auth.identity.transaction() as c:
        if _role(c,owner)!="owner" or auth.broker_key is None:
            return dict(state="account_unavailable",coverage_verified=False)
    proof=active.verify_active(unseal(auth.broker_key,scope,read_private(path)))
    return _ingest_proof(auth,owner,proof,day,target,fetch,today)


def ingest_batch(auth,owner,path,day,*,fetch=_fetch,today=None):
    target,_=completed_range(day,day,today)
    scope=_scope(owner)+":batch"
    with auth.identity.transaction() as c:
        key=auth.broker_key
        if _role(c,owner)!="owner" or key is None:
            return dict(state="account_unavailable",coverage_verified=False)
    captured_day,proofs=active.verify_manifest(unseal(key,scope,read_private(path)))
    if day!=captured_day:
        return dict(state="active_contract_evidence_unavailable",coverage_verified=False)
    try:
        selected=_binding(auth,owner)
    except (OSError,ValueError):
        selected=None
    if selected is None:
        return dict(state="account_unavailable",coverage_verified=False)
    pinned=(selected[0],selected[2])
    del selected
    items=[]
    for proof in proofs:
        result=_ingest_proof(auth,owner,proof,day,target,fetch,today,pinned=pinned)
        items.append(dict(series_id=proof["series_id"],result=result))
        if result["state"] in ("upstox_token_rejected","account_unavailable","account_changed"):
            break
    successful=sum(x["result"]["state"] in ("stored","already_stored") for x in items)
    return dict(state="selected_contracts_stored" if successful==len(proofs) else "partial_or_unavailable",
                requested=len(proofs),attempted=len(items),stored=successful,items=items,coverage_verified=False)


def _ingest_proof(auth,owner,proof,day,target,fetch,today,*,pinned=None):
    expiry=date.fromisoformat(proof["expiry"])
    if proof["metadata"]["bod_day"]!=day or expiry <= target or expiry <= (today or datetime.now(IST).date()):
        return dict(state="active_contract_evidence_unavailable",coverage_verified=False)
    code,key=proof["underlying"],proof["source_key"]
    review=_review(auth.market_reader,code,day,(expiry,key))
    # Do not treat a reviewed half day or a split session like ordinary hours.
    # NSE uses official regular non-expiry transitions; BSE relies on its
    # independently reviewed exchange span rather than inheriting NSE rules.
    nse_end = 945 if day >= "2026-12-07" else 940 if day >= "2026-08-03" else 930
    ends = (nse_end,) if proof["segment"]=="NSE_FNO" else (930,940,945)
    if (review is None or target.weekday()>=5 or len(review[1])!=1
            or review[1][0][0]!=555 or review[1][0][1] not in ends):
        return dict(state="calendar_unavailable",coverage_verified=False)
    try:
        selected=_binding(auth,owner)
    except (OSError,ValueError):
        selected=None
    if selected is None:
        return dict(state="account_unavailable",coverage_verified=False)
    account,subject,binding,token=selected
    del selected
    if pinned is not None and (account,binding)!=pinned:
        del token
        return dict(state="account_changed",coverage_verified=False)
    p=auth.workspaces

    def output(state):
        return dict(archive.status(p,owner,account),state=state,coverage_verified=False)

    try:
        raw=fetch(token,subject,key,target)
        if not raw:
            return output(archive.report_failure(p,owner,account,binding,"provider_empty"))
        plan=batch(proof,day,review,raw,today=today)
    except RejectedToken:
        return output(archive.report_failure(p,owner,account,binding,"upstox_token_rejected"))
    except (OSError,TypeError,ValueError,requests.RequestException):
        return output(archive.report_failure(p,owner,account,binding,"provider_unavailable"))
    finally:
        del token
    if _review(auth.market_reader,code,day,(expiry,key))!=review:
        return output("calendar_changed")
    with auth.identity.transaction() as c:
        if _role(c,owner,lock=True)!="owner":
            return dict(state="account_unavailable",coverage_verified=False)
        state=archive.publish(p,owner,account,binding,plan,today=today)
        result=output(state)
        if state in ("stored","already_stored"):
            result["minute_rows"]=len(plan["rows"])
        return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",type=UUID,required=True)
    p.add_argument("--file",type=Path,required=True)
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--port",type=int,default=5433)
    sub=p.add_subparsers(dest="cmd",required=True)
    capture_cmd=sub.add_parser("capture")
    capture_cmd.add_argument("--instrument",choices=sorted(active.INDEX_KEYS),required=True)
    capture_cmd.add_argument("--contract",required=True)
    ingest_cmd=sub.add_parser("ingest")
    ingest_cmd.add_argument("--day",required=True)
    bulk_capture=sub.add_parser("capture-batch")
    bulk_capture.add_argument("--include",action="append",required=True,help="Instrument=exact broker key; repeat up to 16")
    bulk_ingest=sub.add_parser("ingest-batch")
    bulk_ingest.add_argument("--day",required=True)
    a=p.parse_args(argv)
    auth=None
    try:
        auth=from_vault(a.directory,a.port)
        if a.cmd=="capture":
            report=capture(auth,a.owner,a.instrument,a.contract,a.file)
        elif a.cmd=="ingest":
            report=ingest(auth,a.owner,a.file,a.day)
        elif a.cmd=="capture-batch":
            report=capture_batch(auth,a.owner,[x.split("=",1) for x in a.include],a.file)
        else:
            report=ingest_batch(auth,a.owner,a.file,a.day)
    except Exception:
        report=dict(state="active_contract_evidence_unavailable",coverage_verified=False)
    finally:
        if auth is not None:
            auth.dispose()
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"] in ("bod_captured","stored","already_stored","selected_contracts_stored") else 1


if __name__=="__main__":
    raise SystemExit(main())
