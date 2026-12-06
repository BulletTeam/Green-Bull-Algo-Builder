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
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

HOME = Path(os.environ.get('GB_HOME', str(Path.home()/'greenbull-data')))
MAX_BYTES = 32*1024*1024
HOSTS = {'NSE': {'www.nseindia.com','www.nseindia.in','nsearchives.nseindia.com','archives.nseindia.com'},
         'BSE': {'www.bseindia.com','bseindia.com'}}
SEGMENTS = {'NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO'}


def source_url(source, exchange):
    u = urlsplit(source)
    if u.scheme != 'https' or u.hostname not in HOSTS[exchange] or u.username or u.password or u.port is not None or not u.path:
        raise ValueError('official exchange source URL required')
    return source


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
    source_url(source,'NSE')
    digest=hashlib.sha256(raw).hexdigest()
    if c.execute('SELECT 1 FROM action_reports WHERE digest=?',(digest,)).fetchone(): return 0
    prepared={}
    for r in csv_rows(raw,{'SYMBOL','SERIES','PURPOSE','EX-DATE','RECORD DATE'}):
        sym,series,purpose=r['SYMBOL'],r['SERIES'],r['PURPOSE']
        if not sym or not series or not purpose: raise ValueError('missing action identity')
        ex,record=date_value(r['EX-DATE']),date_value(r['RECORD DATE'])
        payload=json.dumps(r,sort_keys=True,ensure_ascii=False)
        key=hashlib.sha256(payload.encode()).hexdigest()
        prepared[key]=(key,sym,series,ex,record,purpose,json.dumps(categories(purpose)),payload)
    if not prepared: raise ValueError('empty actions report')
    with c:
        c.execute('INSERT INTO action_reports VALUES (?,?,?,?)',(digest,source,dt.datetime.now(dt.timezone.utc).isoformat(),len(prepared)))
        c.executemany('INSERT OR IGNORE INTO action_events VALUES (?,?,?,?,?,?,?,?)',prepared.values())
        c.executemany('INSERT INTO action_observations VALUES (?,?)',[(digest,k) for k in prepared])
    return len(prepared)


def import_sessions(c,raw):
    # Explicit reviewed rows only: never infer holidays, normal hours, or special sessions.
    groups={}
    for r in csv_rows(raw,{'SEGMENT','DAY','STATUS','START','END','SOURCE'}):
        segment,day,status=r['SEGMENT'],date_value(r['DAY'],True),r['STATUS']
        if segment not in SEGMENTS or status not in ('open','closed'): raise ValueError('invalid segment or status')
        source=source_url(r['SOURCE'],segment.split('_')[0])
        spans=[]
        if status=='closed':
            if r['START'] or r['END']: raise ValueError('closed day has hours')
        else:
            a,b=dt.time.fromisoformat(r['START']),dt.time.fromisoformat(r['END'])
            if a>=b or any(t.second or t.microsecond or t.tzinfo for t in (a,b)): raise ValueError('invalid session times')
            spans=[(a.isoformat(),b.isoformat(),source)]
        key=(segment,day)
        if key in groups and groups[key][:2]!=(status,source): raise ValueError('conflicting session evidence')
        groups.setdefault(key,(status,source,[]))[2].extend(spans)
    if not groups: raise ValueError('empty calendar')
    for status,source,spans in groups.values():
        spans.sort()
        if any(a[1]>b[0] for a,b in zip(spans,spans[1:])): raise ValueError('overlapping session times')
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


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['actions','calendar'])
    p.add_argument('--file',type=Path); p.add_argument('--source')
    p.add_argument('--bundled-calendar',action='store_true',help='import exact published NSE dates; unlisted dates remain unknown')
    a=p.parse_args()
    if a.bundled_calendar:
        if a.command!='calendar' or a.file or a.source:p.error('bundled calendar is an explicit calendar-only import')
        a.file=Path(__file__).resolve().parent/'reference_data/nse_reviewed_sessions.csv'
    if a.file is None:p.error('--file or --bundled-calendar required')
    HOME.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(HOME).free<5_000_000_000: p.error('storage reserve reached')
    raw=read_file(a.file)
    if a.command=='actions':
        if not a.source: p.error('--source required')
        with closing(actions_connect(HOME/'gb_actions.db')) as c: print('Action observations:',import_actions(c,raw,a.source))
    else:
        from gap_recovery import connect
        with closing(connect(HOME/'gb_gaps.db')) as c: print('Reviewed calendar days:',import_sessions(c,raw))

if __name__=='__main__': main()
