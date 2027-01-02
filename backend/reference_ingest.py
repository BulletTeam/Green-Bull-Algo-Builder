"""Import reviewed exchange reference files without guessing dates or adjustment factors."""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

HOME = Path(os.environ.get('GB_HOME', str(Path.home()/'greenbull-data')))
MAX_BYTES = 32*1024*1024
HOSTS = {'NSE': {'www.nseindia.com','www.nseindia.in','nsearchives.nseindia.com','archives.nseindia.com'},
         'BSE': {'www.bseindia.com','bseindia.com'}}
SEGMENTS = {'NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO'}


def source_url(source, exchange):
    if (not isinstance(source,str) or not 1<=len(source)<=2048 or
            any(ch.isspace() or ord(ch)<32 or ord(ch)==127 for ch in source)
            or any(ch in source for ch in ('?', '#', '\\'))):
        raise ValueError('official exchange source URL required')
    u = urlsplit(source)
    if u.scheme != 'https' or u.netloc.lower() not in HOSTS.get(exchange,()) or not u.path:
        raise ValueError('official exchange source URL required')
    return source


def calendar_source_url(source, exchange):
    """Accept narrowly scoped public circular locators only for calendar evidence."""
    # Preserve the existing generic exchange URL contract everywhere else.
    try:
        return source_url(source, exchange)
    except ValueError:
        pass
    if (not isinstance(source, str) or not 1 <= len(source) <= 2048 or
            any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in source)):
        raise ValueError('official exchange source URL required')
    if exchange == 'NSE' and re.fullmatch(
            r'https://(?:nsearchives\.nseindia\.in|www\.archive\.nseclearing\.in)'
            r'/content/circulars/(?:CMPT|CMTR|FAOP)[0-9]+\.pdf', source):
        return source
    if exchange == 'BSE':
        notice = re.fullmatch(
            r'https://www\.bseindia\.com/markets/MarketInfo/DispNewNoticesCirculars\.aspx'
            r'\?page=([0-9]{8})-[1-9][0-9]{0,5}', source)
        if notice:
            try:
                dt.datetime.strptime(notice.group(1), '%Y%m%d')
            except ValueError:
                pass
            else:
                return source
    raise ValueError('official exchange source URL required')


def date_value(value, required=False):
    value = value.strip()
    if value in ('','-') and not required: return None
    for fmt in ('%Y-%m-%d','%d-%b-%Y'):
        try: return dt.datetime.strptime(value,fmt).date().isoformat()
        except ValueError: pass
    raise ValueError('invalid date')


def csv_rows(raw, required):
    if len(raw)>MAX_BYTES: raise ValueError('file too large')
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    headers = [h.strip().upper() for h in (reader.fieldnames or [])]
    if len(headers)!=len(set(headers)) or not required<=set(headers): raise ValueError('missing or duplicate headers')
    reader.fieldnames = headers
    for row in reader:
        if None in row or any(v is None for v in row.values()): raise ValueError('malformed CSV row')
        yield {k:v.strip() for k,v in row.items()}


def categories(purpose):
    rules = {'dividend':r'\bdividend\b','split':r'\b(split|sub[ -]?division)\b',
             'bonus':r'\bbonus\b','rights':r'\brights?\b','buyback':r'\bbuy[ -]?back\b',
             'merger':r'\b(amalgamation|merger|demerger)\b'}
    return [k for k,v in rules.items() if re.search(v,purpose,re.I)] or ['other']


def actions_connect(path):
    c=sqlite3.connect(path,timeout=30)
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS action_reports (
      digest TEXT PRIMARY KEY,source TEXT NOT NULL,observed_at TEXT NOT NULL,rows INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS action_events (
      id TEXT PRIMARY KEY, symbol TEXT NOT NULL, series TEXT NOT NULL, ex_day TEXT,
      record_day TEXT, purpose TEXT NOT NULL, categories TEXT NOT NULL, raw_json TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS action_symbol_day ON action_events(symbol,series,ex_day);
    CREATE TABLE IF NOT EXISTS action_observations (
      report TEXT,event TEXT,PRIMARY KEY(report,event));''')
    return c


def import_actions(c, raw, source):
    from gb_backend.database.reference_plans import MAX_ROWS,action_row
    source_url(source,'NSE')
    digest=hashlib.sha256(raw).hexdigest()
    stamp=dt.datetime.now(dt.timezone.utc).isoformat()
    prepared={}
    for r in csv_rows(raw,{'SYMBOL','SERIES','PURPOSE','EX-DATE','RECORD DATE'}):
        sym,series,purpose=r['SYMBOL'],r['SERIES'],r['PURPOSE']
        ex,record=date_value(r['EX-DATE']),date_value(r['RECORD DATE'])
        payload=json.dumps(r,sort_keys=True,ensure_ascii=False)
        key=hashlib.sha256(payload.encode()).hexdigest()
        tags=json.dumps(categories(purpose))
        action_row(digest,key,source,stamp,sym,series,ex,record,purpose,tags,payload)
        prepared[key]=(key,sym,series,ex,record,purpose,tags,payload)
        if len(prepared)>MAX_ROWS:raise ValueError('action report row limit')
    if not prepared: raise ValueError('empty actions report')
    with c:
        c.execute('BEGIN IMMEDIATE')
        existing=c.execute('SELECT source,observed_at,rows FROM action_reports WHERE digest=?',(digest,)).fetchone()
        if existing is not None:
            if existing[0]!=source:raise ValueError('action report source conflict')
            rows=c.execute("""SELECT e.* FROM action_observations o
                LEFT JOIN action_events e ON o.event=e.id WHERE o.report=?""",(digest,)).fetchall()
            if existing[2]!=len(prepared) or set(rows)!=set(prepared.values()):
                raise ValueError('action report evidence conflict')
            for row in rows:
                action_row(digest,row[0],source,existing[1],*row[1:])
            return 0
        c.execute('INSERT INTO action_reports VALUES (?,?,?,?)',(digest,source,stamp,len(prepared)))
        c.executemany('INSERT INTO action_events VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING',prepared.values())
        c.executemany('INSERT INTO action_observations VALUES (?,?)',[(digest,k) for k in prepared])
        rows=c.execute("""SELECT e.* FROM action_observations o
            JOIN action_events e ON o.event=e.id WHERE o.report=?""",(digest,)).fetchall()
        if set(rows)!=set(prepared.values()):raise ValueError('action report evidence conflict')
    return len(prepared)


def parse_sessions(raw):
    """One parser for reviewed cache rows and direct PostgreSQL source evidence."""
    groups={}
    reviews={}
    for r in csv_rows(raw,{'SEGMENT','DAY','STATUS','START','END','SOURCE'}):
        segment,day,status=r['SEGMENT'],date_value(r['DAY'],True),r['STATUS']
        if segment not in SEGMENTS or status not in ('open','closed'): raise ValueError('invalid segment or status')
        source=calendar_source_url(r['SOURCE'],segment.split('_')[0])
        spans=[]
        if status=='closed':
            if r['START'] or r['END']: raise ValueError('closed day has hours')
        else:
            a,b=dt.time.fromisoformat(r['START']),dt.time.fromisoformat(r['END'])
            if a>=b or any(t.second or t.microsecond or t.tzinfo for t in (a,b)): raise ValueError('invalid session times')
            spans=[(a.isoformat(),b.isoformat(),source)]
        key=(segment,day)
        meta_fields={'FETCHED_AT','VALID_FROM','VALID_THROUGH'}
        provided=meta_fields & set(r)
        if provided and provided!=meta_fields:raise ValueError('incomplete calendar source evidence')
        review=dict(fetched_at=r['FETCHED_AT'],valid_from=r['VALID_FROM'],valid_through=r['VALID_THROUGH']) if provided else None
        if key in reviews and reviews[key]!=review:raise ValueError('conflicting calendar source evidence')
        reviews[key]=review
        if key in groups and groups[key][:2]!=(status,source): raise ValueError('conflicting session evidence')
        groups.setdefault(key,(status,source,[]))[2].extend(spans)
    if not groups: raise ValueError('empty calendar')
    for status,source,spans in groups.values():
        spans.sort()
        if any(a[1]>b[0] for a,b in zip(spans,spans[1:])): raise ValueError('overlapping session times')
    return groups,reviews


def import_sessions(c,raw):
    # Explicit reviewed rows only; the cache is not canonical when PG is enabled.
    groups,reviews=parse_sessions(raw)
    from gb_backend.database.reference_plans import calendar_source_review
    for key,review in reviews.items():
        if review is not None:calendar_source_review(key[1],review)
    c.execute('''CREATE TABLE IF NOT EXISTS reviewed_days (
      segment TEXT,day TEXT,status TEXT,source TEXT,PRIMARY KEY(segment,day))''')
    with c:
        # Acquire write lock before checking old evidence, reject conflicting revisions.
        c.execute('BEGIN IMMEDIATE')
        for (segment,day),(status,source,spans) in groups.items():
            previous=c.execute('SELECT status,source FROM reviewed_days WHERE segment=? AND day=?',(segment,day)).fetchone()
            old=c.execute('SELECT start,end,source FROM sessions WHERE segment=? AND day=? ORDER BY start',(segment,day)).fetchall()
            if (previous and previous!=(status,source)) or ((previous or old) and old!=spans): raise ValueError('calendar revision requires review')
            c.execute('INSERT OR IGNORE INTO reviewed_days VALUES (?,?,?,?)',(segment,day,status,source))
            c.executemany('INSERT OR IGNORE INTO sessions VALUES (?,?,?,?,?)',[(segment,day,*s) for s in spans])
    return len(groups)


def read_file(path):
    with path.open('rb') as f: raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError('file too large')
    return raw


def load_official_calendar(pool,raw,*,today=None,check=lambda:None):
    """Publish exact completed exchange rows directly, with their retrieval evidence."""
    from gb_backend.database.reference_plans import official_calendar_plans,report
    from gb_backend.database.reference_store import apply_reference
    if pool.service!='ingest':raise ValueError('ingest service required')
    results=[]
    for plan in official_calendar_plans(raw,today=today):
        check()
        results.append(apply_reference(pool,plan,report(plan)['sha256'],check=check))
    return results


def _check_isins(isins):
    if not isinstance(isins,(list,tuple)) or not 1<=len(isins)<=25:
        raise ValueError('select 1 to 25 ISINs')
    if any(not isinstance(i,str) or not re.fullmatch(r'[A-Z0-9]{12}',i) for i in isins) or len(set(isins))!=len(isins):
        raise ValueError('invalid or duplicate ISIN')


def financial_reference_plan(path,isins,first,last):
    """Preview the canonical financial plan without opening a PostgreSQL session."""
    from gb_backend.database.pg_market import read_plan,report
    from normalize_data import STATEMENTS
    _check_isins(isins)
    plan=read_plan(path,'financial',isins,first,last)
    statements=(*STATEMENTS,*('quarterly_'+name for name in STATEMENTS))
    coverage={isin:{name:dict(state='missing',filing_day_known=0,filing_day_unknown=0)
                    for name in statements} for isin in plan['instruments']}
    for fact in plan['observations']:
        counts=coverage[fact['isin']].get(fact['dataset'])
        if counts is not None:
            counts['state']='available'
            counts['filing_day_unknown' if fact['published_day'] is None else 'filing_day_known']+=1
    return plan,dict(report(plan),state='planned',statement_coverage=coverage)


def load_equity_events(pool,path,isins,*,check=lambda:None):
    """Import explicit existing equity-cache instruments, never invent source rows."""
    from sqlalchemy import text
    from gb_backend.database.reference_event_plans import (MAX_EVIDENCE_BYTES,MAX_OBSERVATIONS,
        event_plan,validate_event_plan)
    from gb_backend.database.reference_event_store import apply_event_plan
    if pool.service!='ingest':raise ValueError('ingest service required')
    _check_isins(isins)
    now=dt.datetime.now(dt.timezone.utc)
    size=count=0
    plans={}
    for isin in sorted(isins):  # Deterministic PostgreSQL advisory lock order.
        check()
        plan=event_plan(path,isin,now=now)
        count+=len(plan['observations'])
        size+=sum(len(row['raw_payload'].encode('utf-8')) for row in plan['observations'])
        if count>MAX_OBSERVATIONS or size>MAX_EVIDENCE_BYTES:
            raise ValueError('selected event batch exceeds evidence limit')
        plans[isin]=(plan,validate_event_plan(plan,now=now))
    check()
    with pool.transaction() as c:
        ready=c.execute(text("""SELECT to_regclass('gb_market.equity_event_imports') IS NOT NULL
            AND to_regclass('gb_market.equity_event_observations') IS NOT NULL""")).scalar_one()
        if not ready:raise RuntimeError('equity event schema unavailable; apply registered migration')
        # Keep the canonical store's checks, but commit the whole explicit
        # selection together. No late error can leave an earlier receipt.
        scoped=SimpleNamespace(service='ingest',transaction=lambda:nullcontext(c))
        results={}
        for isin,(plan,expected) in plans.items():
            check()
            results[isin]=dict(apply_event_plan(scoped,plan,expected,check=check,now=now),isin=isin)
        check()
        return [results[isin] for isin in isins]


def main(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['actions','calendar','events','financial'])
    p.add_argument('--file',type=Path); p.add_argument('--source')
    p.add_argument('--bundled-calendar',action='store_true',help='import exact published NSE dates; unlisted dates remain unknown')
    p.add_argument('--nse-bhavcopy', action='store_true',
        help='derive exact days from official NSE daily reports and reviewed segment timings')
    p.add_argument('--central',action='store_true',help='publish official source evidence directly to PostgreSQL')
    p.add_argument('--directory',type=Path);p.add_argument('--port',type=int,default=int(os.environ.get('GB_PG_PORT','5433')))
    p.add_argument('--isin',action='append',help='events: exact equity ISIN, repeat up to 25 times')
    p.add_argument('--from',dest='first',help='financial: first reporting period day')
    p.add_argument('--to',dest='last',help='financial: last reporting period day')
    p.add_argument('--expected-sha256',help='financial or NSE Bhavcopy --central: digest from preview')
    a=p.parse_args(argv)
    if a.nse_bhavcopy:
        if (a.command != 'calendar' or not a.file or not a.first or not a.last or
                a.source or a.isin):
            p.error('calendar --nse-bhavcopy requires a reviewed timing --file and --from/--to')
        if a.central != bool(a.expected_sha256) or (
                a.expected_sha256 and not re.fullmatch(r'[0-9a-f]{64}', a.expected_sha256)):
            p.error('calendar --nse-bhavcopy --central requires the preview --expected-sha256')
        from gb_backend.database.nse_archive_calendar import archive_calendar_plan, calendar_apply_digest
        from gb_backend.database.reference_plans import report
        bundled = Path(__file__).resolve().parent/'reference_data/nse_reviewed_sessions.csv'
        plan, outcomes = archive_calendar_plan(
            read_file(a.file), a.first, a.last,
            **({'exact_raw': read_file(bundled)} if a.bundled_calendar else {}))
        apply_digest = calendar_apply_digest(plan)
        if a.central and a.expected_sha256 != apply_digest:
            p.error('NSE calendar evidence changed or confirmation mismatch')
        evidence = [dict(segment=row['segment'], trade_day=row['trade_day'],
                         source_url=row['source_url'], source_review=row['source_review'],
                         **row['archive_review']) for row in plan['observations']]
        preview = dict(report(plan), apply_sha256=apply_digest, days=outcomes, evidence=evidence,
                       state='planned' if evidence else 'unavailable')
        if not a.central or not evidence:
            print(json.dumps(preview, sort_keys=True))
            return int(not evidence)
    elif a.command!='financial' and any(x is not None for x in (a.first,a.last,a.expected_sha256)):
        p.error('period and SHA-256 arguments require financial or NSE Bhavcopy calendar mode')
    if a.command=='financial':
        if not a.file or not a.isin or not a.first or not a.last or a.source or a.bundled_calendar:
            p.error('financial requires --file, --isin, --from and --to')
        if a.central!=bool(a.expected_sha256) or (
                a.expected_sha256 and not re.fullmatch(r'[0-9a-f]{64}',a.expected_sha256)):
            p.error('financial --central requires the preview --expected-sha256')
        try:
            plan,preview=financial_reference_plan(a.file,a.isin,a.first,a.last)
        except ValueError as exc:
            p.error(str(exc))
        except sqlite3.Error:
            p.error('financial evidence archive unavailable or invalid')
        if not a.central:
            print(json.dumps(preview,sort_keys=True))
            return
        if a.expected_sha256!=preview['sha256']:
            p.error('financial plan changed or confirmation mismatch')
    if a.command=='events':
        if not a.central or not a.isin or a.source or a.bundled_calendar:
            p.error('events requires --central and --isin; no --source or bundled calendar')
        if len(a.isin)>25 or len(set(a.isin))!=len(a.isin) or any(not re.fullmatch(r'[A-Z0-9]{12}',i) for i in a.isin):
            p.error('events requires 1 to 25 distinct valid ISINs')
        a.file=a.file or HOME/'gb_equity.db'
    elif a.isin and a.command!='financial':
        p.error('--isin requires events or financial')
    if a.central and a.command not in ('calendar','events','financial'):
        p.error('central source loader requires calendar, events or financial')
    if a.bundled_calendar and not a.nse_bhavcopy:
        if a.command!='calendar' or a.file or a.source:p.error('bundled calendar is an explicit calendar-only import')
        a.file=Path(__file__).resolve().parent/'reference_data/nse_reviewed_sessions.csv'
    if a.file is None:p.error('--file or --bundled-calendar required')
    HOME.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(HOME).free<5_000_000_000: p.error('storage reserve reached')
    raw=read_file(a.file) if a.command in ('actions','calendar') and not a.nse_bhavcopy else None
    if a.central:
        from gb_backend.reliability.guardian import ingestion_guard
        from pg_provision import DEFAULT_DIR,credentials
        from credential_vault import LocalVault
        from pg_runtime import RuntimePool
        volume=Path(os.environ.get('GB_PG_DATA',str(Path.home()/'greenbull-pg/data'))).expanduser()
        def check():
            reason=ingestion_guard(HOME,5_000_000_000,volumes=(volume,))
            if reason:raise InterruptedError(reason)
        check()
        pw=credentials(LocalVault(a.directory or DEFAULT_DIR),a.port)
        pool=RuntimePool('ingest',pw['ingest'],port=a.port,pool_size=1)
        try:
            if a.command=='events':
                result=load_equity_events(pool,a.file,a.isin,check=check)
            elif a.command=='financial':
                from gb_backend.database.pg_market import apply_plan
                check()
                result=dict(apply_plan(pool,plan,a.expected_sha256),statement_coverage=preview['statement_coverage'])
            elif a.nse_bhavcopy:
                from gb_backend.database.reference_store import apply_reference
                result = dict(preview, **apply_reference(pool, plan, preview['sha256'], check=check))
            else:
                result=load_official_calendar(pool,raw,check=check)
            print(json.dumps(result,sort_keys=True))
        finally:pool.dispose()
        return
    if a.command=='actions':
        if not a.source: p.error('--source required')
        with closing(actions_connect(HOME/'gb_actions.db')) as c: print('Action observations:',import_actions(c,raw,a.source))
    else:
        from gap_recovery import connect
        with closing(connect(HOME/'gb_gaps.db')) as c: print('Reviewed calendar days:',import_sessions(c,raw))

if __name__=='__main__': raise SystemExit(main())
