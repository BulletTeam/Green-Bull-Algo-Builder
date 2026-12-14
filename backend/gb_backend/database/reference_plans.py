"""Bounded read-only import plans from the existing reviewed SQLite archives.

Source URLs are validated by the existing reference importer. An official
hostname or archived row is not proof of independently verified exchange data.
"""
from contextlib import contextmanager
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from zoneinfo import ZoneInfo

from reference_ingest import source_url, categories, date_value
from .pg_market import instrument,isin_valid,iso_day

IST=ZoneInfo("Asia/Kolkata")
SEGMENTS=("NSE_EQ","NSE_FNO","BSE_EQ","BSE_FNO")
MAX_ROWS=10000
MAX_WINDOW=366
DIGEST=re.compile(r"[0-9a-f]{64}\Z")
SYMBOL=re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,39}\Z")
SERIES=re.compile(r"[A-Z0-9_-]{1,12}\Z")


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def hash_text(v):
    if not isinstance(v,str) or not DIGEST.fullmatch(v):raise ValueError("invalid source digest")
    return v


def strict_text(v,limit):
    if not isinstance(v,str) or not 1<=len(v)<=limit or any(ord(c)<32 and c not in "\t\n\r" for c in v):
        raise ValueError("invalid source text")
    return v


def checked_url(v,exchange):
    strict_text(v,2048)
    # Refuse URL fragments/query strings carrying private credentials in central records.
    from urllib.parse import urlsplit
    parsed=urlsplit(v)
    if parsed.query or parsed.fragment:raise ValueError("reference URL must be a public path")
    return source_url(v,exchange)


def checked_day(value,optional=False):
    if value is None and optional:return None
    return iso_day(value).isoformat()


def scope_days(first,last,today=None):
    a,b=iso_day(first),iso_day(last)
    if not 0<=(b-a).days<MAX_WINDOW or b>=(today or datetime.now(IST).date()):
        raise ValueError("select a completed reference window of up to 366 days")
    return a,b


def observation_stamp(value,now=None):
    v=datetime.fromisoformat(value)
    if v.utcoffset() is None or v>(now or datetime.now(timezone.utc)):
        raise ValueError("invalid acquisition timestamp")
    return v.astimezone(timezone.utc).isoformat()


def minute_of_day(value):
    from datetime import time
    t=time.fromisoformat(value)
    if t.second or t.microsecond or t.tzinfo is not None:raise ValueError("invalid reference session boundary")
    return 60*t.hour+t.minute


@contextmanager
def source(path):
    path=Path(path).expanduser()
    if path.is_symlink() or not path.is_file():raise FileNotFoundError("source unavailable")
    conn=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        yield conn
    finally:conn.close()


def session_row(segment,day,status,url,spans):
    if segment not in SEGMENTS or status not in ("open","closed"):raise ValueError("invalid calendar identity")
    day=checked_day(day)
    url=checked_url(url,segment.split("_")[0])
    out=[]
    for start,end,span_url in spans:
        a,b=minute_of_day(start),minute_of_day(end)
        if span_url!=url or not 0<=a<b<1440:raise ValueError("invalid session source or boundaries")
        out.append([a,b])
    out.sort()
    if len(out)>12 or any(a[1]>b[0] for a,b in zip(out,out[1:])):raise ValueError("overlapping session spans")
    if (status=="open")!=bool(out):raise ValueError("session status and spans disagree")
    row=dict(segment=segment,trade_day=day,status=status,source_url=url,spans=out)
    return dict(row,evidence_digest=digest(row))


def calendar_source_review(day,review):
    """Validate source validity independently of the date-range query scope."""
    if not isinstance(review,dict) or set(review)!={'fetched_at','valid_from','valid_through'}:
        raise ValueError('calendar source retrieval evidence required')
    first,last=checked_day(review['valid_from']),checked_day(review['valid_through'])
    if not first<=checked_day(day)<=last or (iso_day(last)-iso_day(first)).days>=MAX_WINDOW:
        raise ValueError('calendar day outside source validity')
    return dict(fetched_at=observation_stamp(review['fetched_at']),valid_from=first,valid_through=last)


def official_calendar_plans(raw,*,today=None):
    """Exact source rows grouped into bounded completed-year import windows."""
    from reference_ingest import parse_sessions
    today=today or datetime.now(IST).date()
    groups,reviews=parse_sessions(raw)
    by_year={}
    for (segment,day),(status,url,spans) in sorted(groups.items()):
        review=calendar_source_review(day,reviews[(segment,day)])
        if iso_day(day)>=today:continue  # declared future dates are not historical coverage
        row=session_row(segment,day,status,url,[(a,b,u) for a,b,u in spans])
        by_year.setdefault(day[:4],[]).append(dict(row,source_review=review))
    for _,rows in sorted(by_year.items()):
        first=min(r['trade_day'] for r in rows);last=max(r['trade_day'] for r in rows)
        scope_days(first,last,today)
        yield dict(version=1,kind='calendar',source='official_exchange_circular',
                   scope=dict(first=first,last=last),observations=rows)


def current_nse_index_session_plan(raw, *, today=None):
    """An explicit, reviewed NSE cash session, never a calendar inference."""
    from reference_ingest import parse_sessions
    today=today or datetime.now(IST).date()
    if type(today) is not date:
        raise ValueError('invalid calendar day')
    day=today.isoformat()
    groups,reviews=parse_sessions(raw)
    key=('NSE_EQ',day)
    if set(groups)!={key}:
        raise ValueError('a single exact current NSE_EQ session is required')
    review=calendar_source_review(day,reviews[key])
    status,url,spans=groups[key]
    row=session_row(*key,status,url,spans)
    return dict(version=1,kind='calendar',source='official_exchange_circular',
                scope=dict(first=day,last=day,current_session=True),
                observations=[dict(row,source_review=review)])


def calendar_plan(path,first,last,*,today=None):
    scope_days(first,last,today)
    with source(path) as c:
        # Only reviewed_days; the older gap importer can create unreviewed sessions.
        rows=c.execute("""SELECT segment,day,status,source FROM reviewed_days
            WHERE day BETWEEN ? AND ? ORDER BY segment,day LIMIT ?""",(first,last,MAX_ROWS+1)).fetchall()
        if len(rows)>MAX_ROWS:raise ValueError("oversized calendar archive")
        spans={}
        for seg,day,a,b,url in c.execute("""SELECT segment,day,start,end,source FROM sessions
            WHERE day BETWEEN ? AND ? ORDER BY segment,day,start""",(first,last)):
            spans.setdefault((seg,day),[]).append((a,b,url))
        observations=[session_row(seg,day,status,url,spans.get((seg,day),[])) for seg,day,status,url in rows]
    return dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",scope=dict(first=first,last=last),
                observations=observations)


def _unique_action_fields(pairs):
    obj={}
    for key,value in pairs:
        if key in obj:raise ValueError("duplicate action payload key")
        obj[key]=value
    return obj


def action_row(report,event,url,observed,symbol,series,ex,record,purpose,tags,raw,*,now=None):
    hash_text(report);hash_text(event)
    url=checked_url(url,"NSE")
    observed=observation_stamp(observed,now)
    if (not isinstance(symbol,str) or not SYMBOL.fullmatch(symbol)
            or not isinstance(series,str) or not SERIES.fullmatch(series)):
        raise ValueError("invalid action identity")
    ex,record=checked_day(ex,True),checked_day(record,True)
    strict_text(purpose,4096);strict_text(raw,16384);strict_text(tags,512)
    if sha256(raw.encode()).hexdigest()!=event:raise ValueError("action payload digest mismatch")
    payload=json.loads(raw,object_pairs_hook=_unique_action_fields)
    if not isinstance(payload,dict) or not all(isinstance(v,str) for v in payload.values()):
        raise ValueError("invalid raw action payload")
    if (payload.get("SYMBOL"),payload.get("SERIES"),payload.get("PURPOSE"))!=(symbol,series,purpose):
        raise ValueError("action metadata disagrees with original payload")
    if date_value(payload.get("EX-DATE",""))!=ex or date_value(payload.get("RECORD DATE",""))!=record:
        raise ValueError("action dates disagree with original payload")
    if json.loads(tags)!=categories(purpose):raise ValueError("action category mismatch")
    return dict(report_digest=report,event_digest=event,source_url=url,observed_at=observed,symbol=symbol,
                series=series,ex_day=ex,record_day=record,purpose=purpose,categories=categories(purpose),raw_payload=raw)


def action_cursor(value):
    if value is None:return ("","")
    if not isinstance(value,list) or len(value)!=2:raise ValueError("invalid action cursor")
    return tuple(hash_text(x) for x in value)


def actions_plan(path,after=None,limit=500,*,now=None):
    cursor=action_cursor(after)
    if type(limit) is not int or not 1<=limit<=1000:raise ValueError("invalid action page size")
    with source(path) as c:
        rows=c.execute("""SELECT o.report,o.event,r.source,r.observed_at,e.symbol,e.series,e.ex_day,e.record_day,
               e.purpose,e.categories,e.raw_json
            FROM action_observations o JOIN action_reports r ON r.digest=o.report
            JOIN action_events e ON e.id=o.event
            WHERE (o.report,o.event)>(?,?) ORDER BY o.report,o.event LIMIT ?""",(*cursor,limit+1)).fetchall()
        # Orphaned join keys must not silently disappear.
        if c.execute("""SELECT 1 FROM action_observations o LEFT JOIN action_reports r ON r.digest=o.report
            LEFT JOIN action_events e ON e.id=o.event WHERE r.digest IS NULL OR e.id IS NULL LIMIT 1""").fetchone():
            raise ValueError("orphan action observation")
        # An inner join cannot distinguish a genuinely empty archive from a
        # reviewed report whose links were lost. Check the declared count in
        # the same read-only snapshot before publishing any remaining page.
        if c.execute("""SELECT 1 FROM action_reports r WHERE r.digest>=?
            AND (typeof(r.rows)<>'integer' OR r.rows<1 OR r.rows<>(
                SELECT count(*) FROM action_observations o WHERE o.report=r.digest))
            LIMIT 1""",(cursor[0],)).fetchone():
            raise ValueError("action report row count mismatch")
        rows,next_page=rows[:limit],len(rows)>limit
        out=[action_row(*r,now=now) for r in rows]
    return dict(version=1,kind="actions",source="reviewed_sqlite_actions",scope=dict(after=after,limit=limit),
                observations=out,next=list(rows[-1][:2]) if next_page else None)


def _universe_number(value,*,lot=False):
    """Canonical JSON-safe exchange metadata; absent values are not zero."""
    if value is None or isinstance(value,str) and not value.strip():return None
    if isinstance(value,bool) or not isinstance(value,(str,int,float,Decimal)):
        raise ValueError("invalid exchange metadata")
    raw=str(value).strip()
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",raw):
        raise ValueError("invalid exchange metadata")
    try:number=Decimal(raw)
    except InvalidOperation as exc:raise ValueError("invalid exchange metadata") from exc
    if not number.is_finite() or number<0:raise ValueError("invalid exchange metadata")
    if lot:
        if not 1<=number<=2147483647 or number!=number.to_integral_value():
            raise ValueError("invalid market lot")
        return int(number)
    if not number:return "0"
    # PostgreSQL's unconstrained numeric storage bounds, not a default value.
    if number.adjusted()>131071 or number.as_tuple().exponent < -16383:
        raise ValueError("exchange metadata exceeds numeric storage bounds")
    result=format(number,"f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def universe_row(isin,symbol,name,series,listed,active,stamp,*,now=None,
                 paid_up_value=None,market_lot=None,face_value=None):
    ins=instrument(isin,symbol)
    if not SERIES.fullmatch(series or "") or type(active) is not int or active not in (0,1):
        raise ValueError("invalid universe metadata")
    if name is not None:strict_text(name,512)
    listed=checked_day(listed,True)
    # Legacy universe stores date-only update stamps. Preserve that granularity,
    # never invent a source observation timestamp.
    try:
        observed=date.fromisoformat(stamp)
    except ValueError:
        observed=datetime.fromisoformat(observation_stamp(stamp,now)).astimezone(IST).date()
    if observed>(now or datetime.now(timezone.utc)).astimezone(IST).date():
        raise ValueError("future universe observation")
    row=dict(instrument_id=ins["instrument_id"],symbol=symbol,series=series,name=name,listed_on=listed,
             active=bool(active),observed_day=observed.isoformat())
    metadata=dict(paid_up_value=_universe_number(paid_up_value),
                  market_lot=_universe_number(market_lot,lot=True),
                  face_value=_universe_number(face_value))
    # Preserve immutable evidence digests of legacy rows that carried no
    # exchange metadata. Newly observed values participate in the digest.
    evidence=digest(dict(row,**metadata)) if any(v is not None for v in metadata.values()) else digest(row)
    return dict(row,**metadata,evidence_digest=evidence)


UNIVERSE_METADATA=("name","series","listed_on","paid_up_value","market_lot","face_value")


def universe_diff(previous_rows,current_rows):
    """Compare complete normalized snapshots by the ISIN-derived instrument ID.

    The previous state must retain inactive rows for all previously seen ISINs
    to distinguish a relisting from a first listing. Current absence closes
    only a previously active interval. A caller must reject incomplete source
    snapshots before invoking this function. Observation dates and digests are
    intentionally not compared as business changes; the caller stores them.
    """
    def indexed(rows):
        result={}
        for row in rows:
            key=row["instrument_id"]
            if not isinstance(key,str) or not key or key in result or type(row["active"]) is not bool:
                raise ValueError("invalid or duplicate universe identity")
            result[key]=row
        return result
    previous,current=indexed(previous_rows),indexed(current_rows)
    events=[]
    for key in sorted(previous.keys()|current.keys()):
        before,after=previous.get(key),current.get(key)
        was_active=before is not None and before["active"]
        is_active=after is not None and after["active"]
        def event(kind,**fields):
            events.append(dict(type=kind,instrument_id=key,**fields))
        if was_active and not is_active:event("delisted")
        if not is_active:continue
        if not was_active:event("relisted" if before is not None else "listed")
        if before is None:continue
        if before["symbol"]!=after["symbol"]:
            event("symbol_changed",old=before["symbol"],new=after["symbol"])
        old={field:before.get(field) for field in UNIVERSE_METADATA}
        new={field:after.get(field) for field in UNIVERSE_METADATA}
        if old!=new:event("metadata_changed",old=old,new=new)
    return events


def universe_cursor(value):
    if value is None:return ("","")
    if not isinstance(value,list) or len(value)!=2:raise ValueError("invalid universe cursor")
    return isin_valid(value[0]),checked_day(value[1])


def universe_plan(path,after=None,limit=250,*,now=None):
    cursor=universe_cursor(after)
    if type(limit) is not int or not 1<=limit<=1000:raise ValueError("invalid universe page size")
    with source(path) as c:
        rows=c.execute("""SELECT h.isin,h.observed_on,h.symbol,h.series,h.active,u.symbol
            FROM universe_history h JOIN universe u ON h.isin=u.isin
            WHERE (h.isin,h.observed_on)>(?,?) ORDER BY h.isin,h.observed_on LIMIT ?""",
            (*cursor,limit+1)).fetchall()
        if c.execute("""SELECT 1 FROM universe_history h LEFT JOIN universe u ON h.isin=u.isin
            WHERE u.isin IS NULL LIMIT 1""").fetchone():raise ValueError("orphan universe history")
        rows,more=rows[:limit],len(rows)>limit
        # Current company name/listing date are not point-in-time evidence in
        # the historical table. Never retroactively attach them.
        observations=[universe_row(i,s,None,series,None,active,day,now=now)
                      for i,day,s,series,active,_ in rows]
        identities={i:instrument(i,current) for i,_,_,_,_,current in rows}
    return dict(version=1,kind="universe",source="stored_sqlite_nse_catalog",scope=dict(after=after,limit=limit),
                instruments=[identities[i] for i in sorted(identities)],observations=observations,
                next=list(rows[-1][:2]) if more else None)


def report(plan):
    if plan["kind"] not in ("calendar","actions","universe") or len(plan["observations"])>MAX_ROWS:
        raise ValueError("invalid reference plan")
    return dict(sha256=digest(plan),kind=plan["kind"],source=plan["source"],
                scope=plan["scope"],observations=len(plan["observations"]),next=plan.get("next"),
                live=False,provider_verified=False)
