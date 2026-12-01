"""Audit verified exchange sessions; queue bounded repairs, never invent bars."""
import argparse
import csv
import datetime as dt
import json
import os
import sqlite3
import time
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))


def connect(path):
    c = sqlite3.connect(path, timeout=60)
    c.executescript('''CREATE TABLE IF NOT EXISTS sessions (
        segment TEXT, day TEXT, start TEXT, end TEXT, source TEXT NOT NULL,
        PRIMARY KEY(segment,day,start));
    CREATE TABLE IF NOT EXISTS index_map (security_id TEXT PRIMARY KEY, segment TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS gaps (
        provider TEXT, identity TEXT, day TEXT, missing INTEGER NOT NULL,
        expected INTEGER NOT NULL, status TEXT NOT NULL, checked INTEGER NOT NULL,
        PRIMARY KEY(provider,identity,day));''')
    return c


def import_calendar(c, rows):
    prepared = []
    for r in rows:
        segment, day, start, end, source = (r[k].strip() for k in ('segment','day','start','end','source'))
        dt.date.fromisoformat(day)
        a,b = dt.time.fromisoformat(start),dt.time.fromisoformat(end)
        if segment not in ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO') or not source or a>=b or a.second or b.second or a.tzinfo or b.tzinfo:
            raise ValueError('invalid session')
        prepared.append((segment,day,a.isoformat(),b.isoformat(),source))
    grouped = {}
    for segment,day,start,end,source in prepared:
        grouped.setdefault((segment,day),[]).append((start,end))
    for spans in grouped.values():
        spans.sort()
        if any(a[1]>b[0] for a,b in zip(spans,spans[1:])): raise ValueError('overlapping sessions')
    with c:
        for segment,day in grouped: c.execute('DELETE FROM sessions WHERE segment=? AND day=?',(segment,day))
        c.executemany('INSERT INTO sessions VALUES (?,?,?,?,?)',prepared)
    return len(prepared)


def import_index_map(c, rows):
    prepared = []
    for r in rows:
        sid, segment = r['security_id'].strip(), r['segment'].strip()
        if not sid.isdigit() or segment not in ('NSE_EQ','BSE_EQ'): raise ValueError('invalid index mapping')
        prepared.append((sid,segment))
    if len({r[0] for r in prepared}) != len(prepared): raise ValueError('duplicate index mapping')
    with c: c.executemany('INSERT OR REPLACE INTO index_map VALUES (?,?)',prepared)
    return len(prepared)


def expected(day, spans, interval):
    if interval not in (1,5,15,25,60): raise ValueError('unsupported interval')
    result=set()
    for start,end in spans:
        a=int(dt.datetime.fromisoformat(day+'T'+start).replace(tzinfo=IST).timestamp())
        b=int(dt.datetime.fromisoformat(day+'T'+end).replace(tzinfo=IST).timestamp())
        result.update(range(a,b,interval*60))
    return result


def record(c, provider, identity, day, missing, total):
    c.execute('INSERT OR REPLACE INTO gaps VALUES (?,?,?,?,?,?,?)',
              (provider,identity,day,missing,total,'candidate' if missing else 'covered',int(time.time())))


def audit_equity(c, equity, lo, hi):
    days=[r[0] for r in c.execute("SELECT DISTINCT day FROM sessions WHERE segment='NSE_EQ' AND day>=? AND day<?",(lo,hi))]
    with c:
        for isin,listed in equity.execute('SELECT isin,listed_on FROM universe WHERE active=1 AND listed_on IS NOT NULL'):
            present={r[0] for r in equity.execute("SELECT day FROM daily_bars WHERE isin=? AND source='yahoo' AND day>=? AND day<?",(isin,lo,hi))}
            for day in days:
                if day>=listed: record(c,'yahoo',isin,day,int(day not in present),1)


def audit_dhan(c, dhan, lo, hi):
    # Index intraday only: option/future inception and illiquidity need contract calendars.
    with c:
        for identity,raw in dhan.execute("SELECT id,spec FROM series WHERE endpoint='intraday'"):
            spec=json.loads(raw)
            if spec.get('instrument')!='INDEX' or spec.get('exchangeSegment')!='IDX_I': continue
            # Do not infer BSE/NSE from a numeric ID. Only an explicit mapped segment is accepted.
            mapped=c.execute('SELECT segment FROM index_map WHERE security_id=?',(str(spec.get('securityId')),)).fetchone()
            if not mapped: continue
            segment=mapped[0]
            interval=int(spec['interval'])
            sessions=c.execute('SELECT day,start,end FROM sessions WHERE segment=? AND day>=? AND day<? ORDER BY day,start',(segment,lo,hi)).fetchall()
            grouped={}
            for day,start,end in sessions: grouped.setdefault(day,[]).append((start,end))
            for day,spans in grouped.items():
                if not dhan.execute("SELECT 1 FROM jobs WHERE series_id=? AND start<=? AND end>? AND status='received'",(identity,day,day)).fetchone(): continue
                want=expected(day,spans,interval)
                if not want: continue
                got={r[0] for r in dhan.execute('SELECT ts FROM bars WHERE series_id=? AND ts BETWEEN ? AND ?',(identity,min(want),max(want)))}
                record(c,'dhan',identity,day,len(want-got),len(want))


def queue_dhan(c, dhan, limit=20):
    # Existing successful windows can be retried as one-day jobs; no candle is fabricated.
    rows=c.execute("SELECT identity,day FROM gaps WHERE provider='dhan' AND status='candidate' ORDER BY checked,day DESC").fetchall()
    count=0
    with dhan:
        for identity,day in rows:
            end=(dt.date.fromisoformat(day)+dt.timedelta(days=1)).isoformat()
            result=dhan.execute('INSERT OR IGNORE INTO jobs(series_id,start,end) VALUES (?,?,?)',(identity,day,end))
            count+=result.rowcount
            if count>=limit: break
            # An existing job is left intact; a persistent gap remains a candidate.
            # Existing one-day received jobs are not reset endlessly; manual review required.
    return count


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['calendar','index-map','audit','queue','status'])
    p.add_argument('--csv',type=Path)
    p.add_argument('--from',dest='lo',default='2026-01-01')
    p.add_argument('--to',dest='hi',default=dt.datetime.now(IST).date().isoformat())
    a=p.parse_args()
    lo,hi=map(dt.date.fromisoformat,(a.lo,a.hi))
    if lo>=hi or hi>dt.datetime.now(IST).date(): p.error('use a completed, exclusive end date')
    HOME.mkdir(parents=True,exist_ok=True)
    c=connect(HOME/'gb_gaps.db')
    try:
        if a.command in ('calendar','index-map'):
            if not a.csv: p.error('--csv required')
            with a.csv.open(newline='',encoding='utf-8-sig') as f:
                fn=import_calendar if a.command=='calendar' else import_index_map
                print(fn(c,csv.DictReader(f)))
        elif a.command=='audit':
            for name,fn in [('gb_equity.db',audit_equity),('gb_dhan.db',audit_dhan)]:
                path=HOME/name
                if path.is_file():
                    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as src: fn(c,src,a.lo,a.hi)
        elif a.command=='queue':
            path=HOME/'gb_dhan.db'
            if path.is_file():
                with sqlite3.connect(path,timeout=60) as src: print('queued',queue_dhan(c,src))
        print(c.execute('SELECT provider,status,count(*),sum(missing),sum(expected) FROM gaps GROUP BY provider,status').fetchall())
    finally: c.close()

if __name__=='__main__': main()
