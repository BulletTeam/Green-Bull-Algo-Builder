"""Bounded owner-private automatic expired index futures intake.

No direct provider transport is permitted here. A trusted deployment must inject
its persistent account-shared request-budget context. Current Main has no such
provider budget bootstrap, so this command deliberately fails closed until
that separately reviewed integration exists. No active futures or proxy data.
"""
import argparse
from datetime import date, datetime, timedelta
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat
import time
from urllib.parse import quote, urlencode
from uuid import UUID

from config import INSTR, OPT_START, V2
from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_identity import INDICES
from gb_backend.database.derivative_plans import IST
from gb_backend.database.market_inspector import calendar_rows
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from gb_backend.security.credential_vault import read_private
from private_upstox_auto import save, secure_directory
from private_upstox_auto_spot import _role
from private_upstox_future_intake import (
    DEFAULT_DIR, MAX_FUTURE_SCOPE_DAYS, catalog_identity, from_vault, ingest,
)
from private_upstox_intake import _binding, _review

FIRST=date.fromisoformat(OPT_START)
MAX_GROUPS=8
MAX_ITEMS=12
MAX_ATTEMPTS=4
MAX_REQUESTS=8  # Additional per-cycle cap, never substitutes for shared budget.
STOP=frozenset(("account_unavailable","calendar_changed","calendar_unavailable",
                "provider_unavailable","upstox_token_rejected","upstox_token_expired",
                "shared_upstox_budget_unavailable","rate_limited","upstox_plus_required",
                "archive_conflict","paused","low_storage","deadline_reached","runtime_configuration_unavailable"))
COMPLETED=frozenset(("stored","already_stored","incomplete_candles","provider_empty"))


class StopCycle(RuntimeError):
    """Trusted shared-budget adapter may raise this before a denied request."""
    def __init__(self,state):
        super().__init__(state)
        self.state=state if state in STOP or state=="cycle_bounded" else "provider_unavailable"


def _scope(owner,account,first,codes):
    return dict(owner=str(owner),account=str(account),first=first.isoformat(),
                codes=list(codes),order="newest_first")


def _cursor(state,scope,first,last,codes):
    try:
        body=json.loads(read_private(state/"last-cycle.json"))
    except FileNotFoundError:
        return last,0,"",""
    if not isinstance(body,dict) or set(body)!={"scope","cursor"}:
        raise ValueError("invalid futures cursor")
    if body["scope"]!=scope:
        return last,0,"",""
    raw=body["cursor"]
    if not isinstance(raw,list) or len(raw)!=4:
        raise ValueError("invalid futures cursor")
    day=date.fromisoformat(raw[0]);idx,expiry,key=raw[1:]
    if (day.isoformat()!=raw[0] or day<first or type(idx) is not int
            or not 0<=idx<len(codes) or not isinstance(expiry,str)
            or not isinstance(key,str) or len(key)>128
            or (expiry and date.fromisoformat(expiry).isoformat()!=expiry)
            or (not expiry and key)):
        raise ValueError("invalid futures cursor range")
    return (last,0,"","") if day>last else (day,idx,expiry,key)


def _advance(day,idx,first,last,codes):
    if idx+1<len(codes):
        return day,idx+1,"","",False
    if day>first:
        return day-timedelta(days=1),0,"","",False
    return last,0,"","",True


def _calendar(reader,code,day):
    with reader.transaction() as c:
        row=reviewed_calendar_day(calendar_rows(c,day,day),INDICES[code],day)
    if row["status"]!="open" or not row["source_review"] or not row["spans"]:
        return None
    return row["evidence_digest"],row["spans"]


class Discovery:
    """Use only the injected account-shared, metered request transport."""
    def __init__(self,request,subject,stop):
        if not callable(request):
            raise StopCycle("shared_upstox_budget_unavailable")
        self.request,self.subject,self.stop=request,subject,stop
        self.calls=0
        self.verified=False
        self.expiry_cache={}
        self.catalog_cache={}

    def _query(self,url):
        blocked=self.stop()
        if blocked:
            raise StopCycle(blocked)
        if self.calls>=MAX_REQUESTS:
            raise StopCycle("cycle_bounded")
        self.calls+=1
        status,body=self.request(url)
        if status==401:
            raise StopCycle("upstox_token_rejected")
        if status==429:
            raise StopCycle("rate_limited")
        errors=body.get("errors") if isinstance(body,dict) else None
        if isinstance(errors,list) and any(isinstance(e,dict) and
                (e.get("errorCode")=="UDAPI1149" or e.get("error_code")=="UDAPI1149") for e in errors):
            raise StopCycle("upstox_plus_required")
        if status!=200 or not isinstance(body,dict) or body.get("status")!="success":
            raise StopCycle("provider_unavailable")
        return body.get("data")

    def _verify(self):
        if not self.verified:
            profile=self._query("https://api.upstox.com/v2/user/profile")
            if (not isinstance(profile,dict) or profile.get("user_id")!=self.subject
                    or profile.get("is_active") is not True):
                raise StopCycle("account_unavailable")
            self.verified=True

    def expiries(self,code):
        self._verify()
        if code not in self.expiry_cache:
            data=self._query(V2+"/expiries?"+urlencode({"instrument_key":INSTR[code]["key"]}))
            if not isinstance(data,list) or len(data)>500:
                raise StopCycle("provider_unavailable")
            dates=[]
            for item in data:
                parsed=date.fromisoformat(item)
                if parsed.isoformat()!=item:
                    raise StopCycle("provider_unavailable")
                dates.append(parsed)
            if len(dates)!=len(set(dates)):
                raise StopCycle("provider_unavailable")
            self.expiry_cache[code]=tuple(sorted(dates))
        return self.expiry_cache[code]

    def contracts(self,code,expiry):
        self._verify()
        scope=code,expiry
        if scope not in self.catalog_cache:
            rows=self._query(V2+"/future/contract?"+urlencode(
                {"instrument_key":INSTR[code]["key"],"expiry_date":expiry}))
            if not isinstance(rows,list) or len(rows)>1024:
                raise StopCycle("provider_unavailable")
            by_key={}
            for row in rows:
                if not isinstance(row,dict):
                    raise StopCycle("provider_unavailable")
                key=row.get("instrument_key")
                if key in by_key:
                    raise StopCycle("provider_unavailable")
                by_key[key]=catalog_identity(code,key,expiry,row)
            self.catalog_cache[scope]=by_key
        return self.catalog_cache[scope]

    def fetch(self,token,subject,code,key,expiry,day):
        # The only callable passed into intake is this budgeted context. The
        # intake still re-pins owner, calendar and exact catalog identity.
        if subject!=self.subject or not self.verified:
            raise StopCycle("account_unavailable")
        proof=self.catalog_cache.get((code,expiry),{}).get(key)
        if proof is None:
            raise StopCycle("provider_unavailable")
        data=self._query(V2+"/historical-candle/"+quote(key,safe="")+"/1minute/"+day+"/"+day)
        rows=data.get("candles") if isinstance(data,dict) else None
        if not isinstance(rows,list) or len(rows)>1440:
            raise StopCycle("provider_unavailable")
        return proof,rows


def run(identity,owner,state,*,budget_request_factory=None,guard=lambda:None,
        clock=time.monotonic,budget=75,limit=MAX_ATTEMPTS,today=None,first=FIRST,
        instruments=None,intake=ingest,calendar=_calendar,review=_review):
    """Cursor is a sweep hint, never evidence; only trusted budget bootstrap injects transport."""
    if (type(first) is not date or first<FIRST or type(limit) is not int
            or not 1<=limit<=MAX_ATTEMPTS or type(budget) is not int or not 1<=budget<=75):
        raise ValueError("invalid futures sweep bounds")
    codes=tuple(sorted(INDICES)) if instruments is None else tuple(instruments)
    if not codes or len(codes)!=len(set(codes)) or any(x not in INDICES for x in codes):
        raise ValueError("invalid futures sweep instruments")
    today=today or datetime.now(IST).date()
    if type(today) is not date or first>=today:
        raise ValueError("invalid completed futures dates")
    last=today-timedelta(days=1)
    result=dict(state="completed_bounded_cycle",coverage_verified=False,attempted=0,
                checked=0,groups=0,stored=0,already_stored=0,incomplete_candles=0,
                provider_empty=0,calendar_unavailable=0,expiry_session_unavailable=0,
                no_expired_catalog=0,wraps=0,metered_request_attempts=0)
    if not callable(budget_request_factory):
        return dict(result,state="shared_upstox_budget_unavailable")
    deadline=clock()+budget
    def stop():
        return guard() or ("deadline_reached" if clock()>=deadline else None)
    blocked=stop()
    if blocked:
        return dict(result,state=blocked)
    selected=_binding(identity,owner) if _role(identity,owner)=="owner" else None
    if selected is None:
        return dict(result,state="account_unavailable")
    account,subject,binding,token=selected
    del selected
    scope=_scope(owner,account,first,codes)
    day,idx,after_expiry,after_key=_cursor(state,scope,first,last,codes)

    def checkpoint(pos):
        save(state,dict(scope=scope,cursor=[pos[0].isoformat(),*pos[1:]]))

    discover=None
    try:
        # Contract: the factory supplies a process/account-pinned, persistent
        # shared-budget context, not an ordinary requests.Session. All request
        # attempts, including retries, are budgeted by that trusted adapter.
        with budget_request_factory(owner,account,subject,token) as request:
            del token
            discover=Discovery(request,subject,stop)
            for _ in range(MAX_GROUPS):
                blocked=stop()
                if blocked:
                    raise StopCycle(blocked)
                code=codes[idx]
                label=day.isoformat()
                result["groups"]+=1
                generic=calendar(identity.market_reader,code,label)
                if generic is None:
                    result["calendar_unavailable"]+=1
                else:
                    # Check account binding before any catalog or history call.
                    with identity.workspaces.workspace(owner) as c:
                        if archive.selected_account(c,owner,account)!=binding:
                            raise StopCycle("account_unavailable")
                    if result["attempted"]>=limit or result["checked"]>=MAX_ITEMS:
                        raise StopCycle("cycle_bounded")
                    expiries=[x for x in discover.expiries(code)
                        if day<=x<today and (x-day).days<=MAX_FUTURE_SCOPE_DAYS]
                    if not expiries:
                        result["no_expired_catalog"]+=1
                    for ex in expiries:
                        expiry=ex.isoformat()
                        if expiry<after_expiry or (expiry==after_expiry and after_key=="~"):
                            continue
                        # Existing expiry-specific review refuses the shortened
                        # settlement day until exact exchange evidence exists.
                        if day==ex and label>="2026-12-07":
                            result["expiry_session_unavailable"]+=1
                            checkpoint((day,idx,expiry,"~"))
                            continue
                        catalog=discover.contracts(code,expiry)
                        if not catalog:
                            result["no_expired_catalog"]+=1
                            checkpoint((day,idx,expiry,"~"))
                        for key,proof in sorted(catalog.items()):
                            if expiry==after_expiry and key<=after_key:
                                continue
                            if result["checked"]>=MAX_ITEMS or result["attempted"]>=limit:
                                raise StopCycle("cycle_bounded")
                            blocked=stop()
                            if blocked:
                                raise StopCycle(blocked)
                            exact_review=review(identity.market_reader,code,label,(ex,key))
                            if exact_review!=generic:
                                raise StopCycle("calendar_changed")
                            result["checked"]+=1
                            before=discover.calls
                            try:
                                receipt=intake(identity,owner,code,label,expiry,key,today=today,
                                               pin=(account,binding),expected_review=exact_review,
                                               expected_identity=proof,resume=True,fetch=discover.fetch)
                            finally:
                                if discover.calls>before:
                                    result["attempted"]+=1
                            status=receipt.get("state")
                            if status in STOP:
                                raise StopCycle(status)
                            if status not in COMPLETED:
                                raise StopCycle("provider_unavailable")
                            result[status]+=1
                            checkpoint((day,idx,expiry,key))
                day,idx,after_expiry,after_key,wrapped=_advance(day,idx,first,last,codes)
                checkpoint((day,idx,after_expiry,after_key))
                if wrapped:
                    result["wraps"]+=1
                    result["state"]="sweep_finished"
                    break
    except StopCycle as exc:
        result["state"]=exc.state
    except (KeyError,ValueError,TypeError,OSError):
        result["state"]="provider_unavailable"
    finally:
        if discover is not None:
            result["metered_request_attempts"]=discover.calls
    return result


def _lock(path):
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid()
                or st.st_mode&0o077 or st.st_nlink!=1):
            raise ValueError("unsafe futures lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd)
        raise


def main(argv=None,*,budget_request_factory=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",type=UUID,required=True)
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--pg-data-directory",type=Path,required=True)
    p.add_argument("--state-directory",type=Path,required=True)
    p.add_argument("--scheduler-home",type=Path,required=True)
    p.add_argument("--scheduler-state-directory",type=Path,required=True)
    p.add_argument("--port",type=int,default=5433)
    a=p.parse_args(argv)
    identity=None
    locks=[]
    try:
        if not callable(budget_request_factory):
            raise StopCycle("shared_upstox_budget_unavailable")
        if not all(path.is_absolute() for path in (a.directory,a.pg_data_directory,
                    a.state_directory,a.scheduler_home,a.scheduler_state_directory)):
            raise ValueError("absolute runtime paths required")
        parent=secure_directory(a.scheduler_state_directory)
        if a.state_directory!=parent/"futures":
            raise ValueError("future state must share scheduler root")
        state=secure_directory(a.state_directory)
        options=secure_directory(parent/"options")
        # The separate candidate timer cannot overlap the existing cycle or
        # an option-only catch-up. No changes to their scheduling allocation.
        for path in (parent/"cycle.lock",options/"options.lock",state/"futures.lock"):
            locks.append(_lock(path))
        def guard():
            if os.path.lexists(a.scheduler_home/".central_sync.pause"):
                return "paused"
            if not (a.pg_data_directory/"PG_VERSION").is_file():
                return "runtime_configuration_unavailable"
            return ("low_storage" if min(shutil.disk_usage(a.pg_data_directory).free,
                   shutil.disk_usage(state).free)<5_000_000_000 else None)
        blocked=guard()
        if blocked:
            report=dict(state=blocked,coverage_verified=False)
        else:
            identity=from_vault(a.directory,a.port)
            report=run(identity,a.owner,state,budget_request_factory=budget_request_factory,guard=guard)
    except BlockingIOError:
        report=dict(state="already_running",coverage_verified=False)
    except StopCycle as exc:
        report=dict(state=exc.state,coverage_verified=False)
    except Exception:
        report=dict(state="private_archive_unavailable",coverage_verified=False)
    finally:
        if identity is not None:
            identity.dispose()
        for fd in reversed(locks):
            os.close(fd)
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"] in ("completed_bounded_cycle","sweep_finished","cycle_bounded") else 1


if __name__=="__main__":
    raise SystemExit(main())
