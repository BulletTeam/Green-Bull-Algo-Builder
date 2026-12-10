"""Read bounded pages from existing derivative archives without writing SQLite.

All timestamps become UTC epoch seconds; trade dates are IST. The legacy
Upstox clock stores IST wall minutes, not UTC minutes. Dhan's source timestamp
and acquisition epoch are preserved; Upstox acquisition time is unknown.
"""
from datetime import date,datetime,time,timedelta,timezone
from decimal import Decimal,InvalidOperation
from zoneinfo import ZoneInfo
import re
import json

from gb_backend.brokers.dhan.dhan_manifest import (
    MAX_FUTURE_REVISIONS,validate_future_evidence,future_terms,evidence_digest,
)
from .reference_plans import source,digest,hash_text,canonical
from .derivative_identity import (
    ARCHIVES,INDICES,integer,count,decimal_number,dhan_identity,
    upstox_option_identity,upstox_future_identity,verify_identity,dhan_contract_master,
)

IST=ZoneInfo("Asia/Kolkata")
EPOCH=date(1970,1,1)
WALL_EPOCH=datetime(1970,1,1,tzinfo=IST)
MAX_PAGE=2000
MAX_JOBS=2000
LANE_ARCHIVE={"dhan_history":"dhan","upstox_futures":"upstox_future_proxy","upstox_options":"upstox_option"}
ARCHIVE_LANE={v:k for k,v in LANE_ARCHIVE.items()}
LANE_ARCHIVE.update({k+"_recent":v for k,v in tuple(LANE_ARCHIVE.items())})


def completed_range(first,last,today=None):
    if not isinstance(first,str) or not isinstance(last,str):
        raise ValueError("invalid archive date scope")
    a,b=date.fromisoformat(first),date.fromisoformat(last)
    today=today or datetime.now(IST).date()
    if (a.isoformat(),b.isoformat())!=(first,last) or not date(1990,1,1)<=a<=b<today:
        raise ValueError("completed archive dates required")
    if (b-a).days>=366:
        raise ValueError("archive page window exceeds 366 calendar days")
    return a,b


def epoch_bounds(a,b):
    return (int(datetime.combine(a,time.min,IST).timestamp()),
            int(datetime.combine(b+timedelta(days=1),time.min,IST).timestamp()))


def wall_bounds(a,b):
    return ((a-EPOCH).days*1440,((b-EPOCH).days+1)*1440)


def source_key(archive,value):
    if archive=="dhan":return hash_text(value)
    if archive=="upstox_option":return integer(value,1,9007199254740991)
    if archive=="upstox_future_proxy" and isinstance(value,str) and value in INDICES:return value
    raise ValueError("invalid archive keyset cursor")


def cursor_value(archive,after):
    if after is None:return None
    if not isinstance(after,dict) or set(after)!={"key","time"}:
        raise ValueError("invalid derivative cursor")
    key=source_key(archive,after["key"])
    stamp=after["time"]
    if stamp is not None:integer(stamp)
    return dict(key=key,time=stamp)


def wall_timestamp(t):
    integer(t)
    if not 555<=t%1440<=939:
        raise ValueError("outside retained legacy session clock")
    value=WALL_EPOCH+timedelta(minutes=t)
    return int(value.timestamp()),value.date().isoformat()


def observation_day(ts):
    integer(ts)
    try:value=datetime.fromtimestamp(ts,IST)
    except (OverflowError,OSError,ValueError):
        raise ValueError("archive timestamp outside supported dates") from None
    return value.date().isoformat()


def revision_epoch(value,ts,now):
    integer(value,1)
    if value<ts or value>int(now.timestamp()):
        raise ValueError("invalid Dhan acquisition epoch")
    return value


def ohlc(values,*,paise=False,positive=False):
    if len(values)!=4:raise ValueError("invalid OHLC shape")
    if paise:values=[Decimal(integer(x))/100 for x in values]
    if any(type(x) not in (str,int,float,Decimal) or len(str(x))>96 for x in values):
        raise ValueError("invalid archived OHLC")
    try:raw=[Decimal(str(x)) for x in values]
    except (InvalidOperation,TypeError,ValueError):raise ValueError("invalid archived OHLC") from None
    if any(not x.is_finite() for x in raw):
        raise ValueError("missing or nonfinite archive OHLC")
    if not raw[2]<=min(raw[0],raw[3])<=max(raw[0],raw[3])<=raw[1]:
        raise ValueError("archive OHLC ordering")
    return [decimal_number(x,positive=positive) for x in raw]


def row(ts,revision,day,prices,volume,oi,iv=None,strike=None,spot=None,*,legacy=False):
    # Legacy fetchers substituted zero for absent OI and sometimes volume.
    # Retain the raw stored zero but flag ambiguity, never promote it to proof.
    return dict(ts=ts,revision_epoch=revision,trade_day=day,
                **dict(zip(("open","high","low","close"),prices)),
                volume=count(volume),oi=count(oi),iv=decimal_number(iv,nullable=True),
                observed_strike=decimal_number(strike,nullable=True),
                spot=decimal_number(spot,nullable=True),
                volume_zero_ambiguous=legacy and count(volume)==0,
                oi_zero_ambiguous=legacy and count(oi)==0)


def dhan_row(raw,identity,now):
    ts,o,h,l,c,v,iv,oi,strike,spot,fetched=raw
    day=observation_day(ts)
    if identity["interval_minutes"] and ts%60:
        raise ValueError("Dhan minute timestamp is not minute aligned")
    rev=revision_epoch(fetched,ts,now)
    return row(ts,rev,day,ohlc([o,h,l,c],positive=True),v,oi,iv,strike,spot)


def option_row(raw,identity):
    t,o,h,l,c,v,oi=raw
    ts,day=wall_timestamp(t)
    if day>identity["expiry"]:raise ValueError("option observation after archived expiry")
    return row(ts,0,day,ohlc([o,h,l,c],paise=True),v,oi,legacy=True)


def future_row(raw):
    t,v,oi=raw
    ts,day=wall_timestamp(t)
    return row(ts,0,day,[None]*4,v,oi,legacy=True)


def job_snapshot(first,end,status,attempts,rows):
    a,b=date.fromisoformat(first),date.fromisoformat(end)
    if a.isoformat()!=first or b.isoformat()!=end or b<=a or (b-a).days>365:
        raise ValueError("invalid Dhan source job window")
    if status not in ("pending","received","empty","error"):
        raise ValueError("invalid Dhan source job status")
    integer(attempts,0,2147483647);integer(rows,0,2147483647)
    item=dict(first_day=first,end_exclusive=end,status=status,attempts=attempts,reported_rows=rows)
    return dict(item,snapshot_digest=digest(item))


def _jobs(c,key,first,last):
    rows=c.execute("""SELECT start,end,status,attempts,rows FROM jobs
        WHERE series_id=? AND start<=? AND end>? ORDER BY start,end LIMIT ?""",
        (key,last,first,MAX_JOBS+1)).fetchall()
    if len(rows)>MAX_JOBS:raise ValueError("oversized source job window")
    return [job_snapshot(*r) for r in rows]


def _legacy_state(raw):
    if raw is None:return None
    done,rows=raw
    if done is not None and (type(done) is not int or done not in (0,1)):
        raise ValueError("invalid archived downloader status")
    if rows is not None:integer(rows,0,2147483647)
    return dict(downloader_done=bool(done) if done is not None else None,
                downloader_reported_rows=rows,coverage_verified=False)


def _check_legacy_state(value,archive):
    if archive=="dhan":
        if value is not None:raise ValueError("unexpected legacy state")
        return
    if archive=="upstox_option":
        if value is None:return
        if not isinstance(value,dict) or set(value)!={"downloader_done","downloader_reported_rows","coverage_verified"}:
            raise ValueError("invalid option downloader evidence")
        done=value["downloader_done"]
        if done is not None and type(done) is not bool:raise ValueError("invalid source status")
        if _legacy_state((int(done) if done is not None else None,value["downloader_reported_rows"]))!=value:
            raise ValueError("invalid option state")
        return
    if not isinstance(value,dict) or set(value)!={"recent_expiry_status","coverage_verified","contract_mapping_available"}:
        raise ValueError("invalid proxy downloader evidence")
    if value["coverage_verified"] is not False or value["contract_mapping_available"] is not False:
        raise ValueError("proxy provenance must remain unverified")
    entries=value["recent_expiry_status"]
    if not isinstance(entries,list) or len(entries)>36:raise ValueError("invalid proxy expiry state")
    seen=set()
    for item in entries:
        if not isinstance(item,dict) or set(item)!={"expiry","downloader_done","downloader_reported_rows","coverage_verified"}:
            raise ValueError("invalid proxy expiry evidence")
        expiry=item["expiry"]
        if date.fromisoformat(expiry).isoformat()!=expiry or expiry in seen:
            raise ValueError("invalid or duplicate proxy expiry")
        seen.add(expiry)
        _check_legacy_state({k:v for k,v in item.items() if k!="expiry"},"upstox_option")


def _select_series(c,archive,after,first,last,lo,hi):
    key=after["key"] if after else None
    same=after is not None and after["time"] is not None
    if archive=="dhan":
        sql="SELECT id,endpoint,spec FROM series WHERE id"+("=?" if same else ">?")+" ORDER BY id LIMIT 1"
        raw=c.execute(sql,(key if key is not None else "",)).fetchone()
        if raw:return raw[0],dhan_identity(*raw)
    elif archive=="upstox_option":
        sql="""SELECT cid,ikey,instr,expiry,strike,otype,weekly,lot,symbol FROM contracts
            WHERE cid"""+("=?" if same else ">?")+"""
            AND (expiry BETWEEN ? AND ? OR (expiry>=? AND EXISTS(
                SELECT 1 FROM obars b WHERE b.cid=contracts.cid AND b.t>=? AND b.t<?)))
            ORDER BY cid LIMIT 1"""
        raw=c.execute(sql,(key if key is not None else 0,first,last,first,lo,hi)).fetchone()
        if raw:return raw[0],upstox_option_identity(*raw[1:])
    else:
        # fvol has no independent contract master; select only actual retained
        # proxy identities. Distinct indexed prefix avoids scanning bar bodies.
        sql="SELECT DISTINCT instr FROM fvol WHERE instr"+("=?" if same else ">?")+" ORDER BY instr LIMIT 1"
        raw=c.execute(sql,(key if key is not None else "",)).fetchone()
        if raw:return raw[0],upstox_future_identity(raw[0])
    if same:raise ValueError("checkpoint series disappeared; review source")
    return None,None


def _dhan_page(c,key,identity,lo,hi,after,limit,now,first,last):
    rows=c.execute("""SELECT ts,o,h,l,c,volume,iv,oi,strike,spot,fetched_at FROM bars
        WHERE series_id=? AND ts>=? AND ts<? AND ts>? ORDER BY ts LIMIT ?""",
        (key,lo,hi,after,limit+1)).fetchall()
    selected=rows[:limit]
    # Job snapshots are bounded per date window and describe provider fetch
    # outcomes only; a received job is not a complete-candle guarantee.
    jobs=_jobs(c,key,first,last)
    return [dhan_row(r,identity,now) for r in selected],jobs,None,selected[-1][0] if selected else None,len(rows)>limit


def _option_page(c,key,identity,lo,hi,after,limit):
    schema=c.execute("SELECT type FROM pragma_table_info('obars') WHERE name='o'").fetchone()
    if schema is None or schema[0].upper()!="INTEGER":
        raise ValueError("legacy option price encoding is not integer paise")
    rows=c.execute("""SELECT t,o,h,l,c,v,oi FROM obars
        WHERE cid=? AND t>=? AND t<? AND t>? ORDER BY t LIMIT ?""",
        (key,lo,hi,after,limit+1)).fetchall()
    selected=rows[:limit]
    state=_legacy_state(c.execute("SELECT done,rows FROM ostate WHERE cid=?",(key,)).fetchone())
    return [option_row(r,identity) for r in selected],[],state,selected[-1][0] if selected else None,len(rows)>limit


def _future_page(c,key,lo,hi,after,limit):
    rows=c.execute("""SELECT t,v,oi FROM fvol WHERE instr=? AND t>=? AND t<? AND t>?
        ORDER BY t LIMIT ?""",(key,lo,hi,after,limit+1)).fetchall()
    selected=rows[:limit]
    # Expiry statuses are retained separately from the proxy observations.
    # They cannot identify which exact contract provided a given minute.
    states=c.execute("SELECT expiry,done,rows FROM fstate WHERE instr=? ORDER BY expiry DESC LIMIT 36",(key,)).fetchall()
    state=dict(recent_expiry_status=[dict(expiry=date.fromisoformat(ex).isoformat(),**_legacy_state((done,n))) for ex,done,n in states],
               coverage_verified=False,contract_mapping_available=False)
    return [future_row(r) for r in selected],[],state,selected[-1][0] if selected else None,len(rows)>limit


def verify_future_contract_evidence(identity,entries,now):
    if identity["archive"]!="dhan" or identity["instrument_kind"] not in ("FUTIDX","FUTSTK"):
        raise ValueError("future contract evidence requires a Dhan futures series")
    if not isinstance(entries,list) or not 1<=len(entries)<=MAX_FUTURE_REVISIONS:
        raise ValueError("invalid future contract evidence bound")
    previous=None
    for entry in entries:
        if not isinstance(entry,dict) or set(entry)!={"digest","evidence"}:
            raise ValueError("invalid future contract evidence entry")
        value=validate_future_evidence(entry["evidence"],identity["metadata"]["spec"],now=now)
        if entry["digest"]!=evidence_digest(value):
            raise ValueError("future contract evidence digest mismatch")
        if previous is not None and (future_terms(previous)!=future_terms(value) or
                value["source"]["observed_at"]<=previous["source"]["observed_at"]):
            raise ValueError("conflicting or unordered future contract evidence")
        previous=value
    return entries


def _future_contract_evidence(c,identity,now):
    if identity["archive"]!="dhan" or identity["instrument_kind"] not in ("FUTIDX","FUTSTK"):
        return []
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='future_contract_evidence'").fetchone():
        return []  # Existing archives have no master evidence; do not infer it.
    rows=c.execute("""SELECT evidence_digest,payload FROM future_contract_evidence
        WHERE series_id=? ORDER BY observed_at,evidence_digest LIMIT ?""",
        (identity["source_key"],MAX_FUTURE_REVISIONS+1)).fetchall()
    entries=[dict(digest=d,evidence=json.loads(raw)) for d,raw in rows]
    return verify_future_contract_evidence(identity,entries,now) if entries else []


def verify_option_contract_evidence(identity,entries,now):
    if not isinstance(entries,list) or not 1<=len(entries)<=64:
        raise ValueError("invalid option contract evidence bound")
    previous=None
    for entry in entries:
        if not isinstance(entry,dict) or set(entry)!={"digest","evidence"}:
            raise ValueError("invalid option contract evidence entry")
        current=dhan_contract_master(entry["evidence"],source_series=identity,now=now)
        if current["option_type"] is None:
            raise ValueError("option evidence requires a Dhan option")
        if entry["digest"]!=current["evidence_digest"]:
            raise ValueError("option contract evidence digest mismatch")
        if previous and (previous["contract_id"]!=current["contract_id"]
                or previous["source"]["observed_at"]>=current["source"]["observed_at"]):
            raise ValueError("conflicting or unordered option contract evidence")
        previous=current
    return previous


def _option_contract_evidence(c,identity,now):
    if (identity["archive"]!="dhan" or identity["identity_kind"]!="provider_security"
            or identity["instrument_kind"] not in ("OPTIDX","OPTSTK")):
        return []
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='option_contract_evidence'").fetchone():
        return []
    rows=c.execute("""SELECT DISTINCT evidence_digest,payload,observed_at FROM option_contract_evidence
        WHERE segment=? AND security_id=? ORDER BY observed_at,evidence_digest LIMIT 65""",
        (identity["segment"],str(int(identity["metadata"]["security_id"])))).fetchall()
    return [dict(digest=d,evidence=json.loads(raw)) for d,raw,_ in rows]


def _check_exact_option_observation(row,contract):
    if contract is None:return
    if row["trade_day"]>contract["expiry"]:
        raise ValueError("option observation after master expiry")
    if row["observed_strike"] is not None and row["observed_strike"]!=decimal_number(contract["strike"],positive=True):
        raise ValueError("option observation strike contradicts exact master evidence")


def read_page(path,archive,first,last,after=None,limit=MAX_PAGE,*,today=None,now=None):
    if archive not in ARCHIVES:raise ValueError("unknown derivative archive")
    now=now or datetime.now(timezone.utc)
    today=today or now.astimezone(IST).date()
    a,b=completed_range(first,last,today)
    integer(limit,1,MAX_PAGE)
    after=cursor_value(archive,after)
    lo,hi=epoch_bounds(a,b) if archive=="dhan" else wall_bounds(a,b)
    if after and after["time"] is not None and not lo<=after["time"]<hi:
        raise ValueError("derivative cursor outside selected window")
    with source(path) as c:
        key,identity=_select_series(c,archive,after,first,last,lo,hi)
        if identity is None:return None,None
        source_key(archive,key)
        prior=after["time"] if after and after["key"]==key and after["time"] is not None else lo-1
        if archive=="dhan":
            observations,jobs,state,last_key,more=_dhan_page(c,key,identity,lo,hi,prior,limit,now,first,last)
        elif archive=="upstox_option":
            observations,jobs,state,last_key,more=_option_page(c,key,identity,lo,hi,prior,limit)
        else:
            observations,jobs,state,last_key,more=_future_page(c,key,lo,hi,prior,limit)
        contract_evidence=_future_contract_evidence(c,identity,now)
        option_evidence=_option_contract_evidence(c,identity,now)
    if option_evidence:
        option_contract=verify_option_contract_evidence(identity,option_evidence,now)
        for row in observations:_check_exact_option_observation(row,option_contract)
    scope=dict(first=first,last=last,after=after,source_native_key=key,limit=limit,
               legacy_downloader_state=state)
    if contract_evidence:scope["future_contract_evidence"]=contract_evidence
    if option_evidence:scope["option_contract_evidence"]=option_evidence
    next_cursor=dict(key=key,time=last_key if more else None)
    plan=dict(version=1,archive=archive,identity=identity,scope=scope,observations=observations,jobs=jobs)
    return plan,next_cursor


def report(plan):
    return dict(sha256=digest(plan),archive=plan["archive"],series_id=plan["identity"]["series_id"],
                identity_kind=plan["identity"]["identity_kind"],observations=len(plan["observations"]),
                source_jobs=len(plan["jobs"]),first=plan["scope"]["first"],last=plan["scope"]["last"],
                live=False,coverage_verified=False)


def verify_plan(plan,*,now=None,today=None):
    if not isinstance(plan,dict) or set(plan)!={"version","archive","identity","scope","observations","jobs"} or type(plan["version"]) is not int or plan["version"]!=1:
        raise ValueError("invalid derivative plan")
    if now is None:now=datetime.now(timezone.utc)
    if not isinstance(now,datetime) or now.utcoffset() is None:
        raise ValueError("aware archive acquisition clock required")
    archive=plan["archive"]
    identity=verify_identity(plan["identity"])
    if archive!=identity["archive"]:raise ValueError("archive scope mismatch")
    scope=plan["scope"]
    required_scope={"first","last","after","source_native_key","limit","legacy_downloader_state"}
    if not isinstance(scope,dict) or not required_scope<=set(scope)<=required_scope|{"future_contract_evidence","option_contract_evidence"}:
        raise ValueError("invalid derivative source scope")
    if "future_contract_evidence" in scope:
        verify_future_contract_evidence(identity,scope["future_contract_evidence"],now)
    option_contract=verify_option_contract_evidence(identity,scope["option_contract_evidence"],now) if "option_contract_evidence" in scope else None
    a,b=completed_range(scope["first"],scope["last"],today or now.astimezone(IST).date())
    limit=integer(scope["limit"],1,MAX_PAGE)
    native=source_key(archive,scope["source_native_key"])
    previous=cursor_value(archive,scope["after"])
    if archive!="upstox_option" and native!=identity["source_key"]:
        raise ValueError("source native identity mismatch")
    if previous is not None:
        if previous["time"] is None and native<=previous["key"] or previous["time"] is not None and native!=previous["key"]:
            raise ValueError("source cursor identity mismatch")
    rows=plan["observations"]
    if not isinstance(rows,list) or len(rows)>limit:raise ValueError("invalid derivative page size")
    if not isinstance(plan["jobs"],list) or len(plan["jobs"])>MAX_JOBS:
        raise ValueError("invalid derivative job evidence")
    if archive!="dhan" and plan["jobs"]:raise ValueError("unexpected source jobs")
    _check_legacy_state(scope["legacy_downloader_state"],archive)
    last_ts=-1
    fields={"ts","revision_epoch","trade_day","open","high","low","close","volume","oi","iv",
            "observed_strike","spot","volume_zero_ambiguous","oi_zero_ambiguous"}
    for r in rows:
        if not isinstance(r,dict) or set(r)!=fields:raise ValueError("invalid observation fields")
        ts=integer(r["ts"])
        if ts<=last_ts:raise ValueError("duplicate or unordered timestamp")
        last_ts=ts
        day=observation_day(ts)
        if day!=r["trade_day"] or not a.isoformat()<=day<=b.isoformat():
            raise ValueError("observation outside source date scope")
        values=[r[k] for k in ("open","high","low","close")]
        if archive=="dhan":
            expected=dhan_row((ts,*values,r["volume"],r["iv"],r["oi"],r["observed_strike"],r["spot"],r["revision_epoch"]),identity,now)
        else:
            wall=int((datetime.fromtimestamp(ts,IST)-WALL_EPOCH).total_seconds())//60
            # Reconstruct the actual wall-minute identity, not a UTC minute.
            # For aware datetimes with identical IST zone, this is wall time.
            if archive=="upstox_option":
                if any(x is None for x in values):raise ValueError("missing stored option price")
                paise=[count(Decimal(x)*100) for x in values]
                expected=option_row((wall,*paise,r["volume"],r["oi"]),identity)
            else:expected=future_row((wall,r["volume"],r["oi"]))
        if canonical(expected)!=canonical(r):
            raise ValueError("observation normalization mismatch")
        _check_exact_option_observation(r,option_contract)
        if previous and previous["time"] is not None:
            native_time=ts if archive=="dhan" else wall
            if native_time<=previous["time"]:raise ValueError("observation before cursor")
    seen=set()
    for job in plan["jobs"]:
        key=(job["first_day"],job["end_exclusive"])
        if key in seen or not key[0]<=scope["last"] or not key[1]>scope["first"]:
            raise ValueError("job outside source scope or duplicate")
        seen.add(key)
        if canonical(job_snapshot(*key,job["status"],job["attempts"],job["reported_rows"]))!=canonical(job):
            raise ValueError("invalid source job evidence")
    return report(plan)
