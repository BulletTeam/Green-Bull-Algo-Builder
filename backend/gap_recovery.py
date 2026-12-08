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
        if dt.date.fromisoformat(day).isoformat()!=day:raise ValueError('invalid session date')
        a,b = dt.time.fromisoformat(start),dt.time.fromisoformat(end)
        if segment not in ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO') or not source or a>=b or a.second or b.second or a.microsecond or b.microsecond or a.tzinfo or b.tzinfo:
            raise ValueError('invalid session')
        prepared.append((segment,day,a.isoformat(),b.isoformat(),source))
    grouped = {}
    for segment,day,start,end,source in prepared:
        grouped.setdefault((segment,day),[]).append((start,end))
    for spans in grouped.values():
        spans.sort()
        if len(spans)>12 or any(a[1]>b[0] for a,b in zip(spans,spans[1:])): raise ValueError('overlapping or excessive sessions')
    with c:
        reviewed=c.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='reviewed_days'").fetchone()
        if reviewed and any(c.execute("SELECT 1 FROM reviewed_days WHERE segment=? AND day=?",key).fetchone() for key in grouped):
            raise ValueError('legacy calendar cannot replace reviewed evidence')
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


def minute_grid(spans, interval=1):
    """Canonical IST session grid. Each reviewed split session anchors separately."""
    if type(interval) is not int or interval not in (1,3,5,15,25,30,60):
        raise ValueError('unsupported interval')
    if not isinstance(spans,(list,tuple)) or len(spans)>12:raise ValueError('invalid session spans')
    normalized=[]
    for start,end in spans:
        def boundary(value):
            if type(value) is int:return value
            t=dt.time.fromisoformat(value)
            if t.second or t.microsecond or t.tzinfo is not None:
                raise ValueError('invalid session boundary')
            return t.hour*60+t.minute
        a,b=boundary(start),boundary(end)
        if not 0<=a<b<=1440:raise ValueError('invalid session bounds')
        normalized.append((a,b))
    normalized.sort()
    if any(a[1]>b[0] for a,b in zip(normalized,normalized[1:])):
        raise ValueError('overlapping sessions')
    return {m for a,b in normalized for m in range(a,b,interval)}


def compare_grid(spans,observed,interval=1):
    expected=minute_grid(spans,interval)
    observed=set(observed)
    return dict(expected=expected,covered=expected&observed,
                missing=expected-observed,extra=observed-expected)


def expected(day, spans, interval):
    base=int(dt.datetime.combine(dt.date.fromisoformat(day),dt.time.min,IST).timestamp())
    return {base+m*60 for m in minute_grid(spans,interval)}


def reviewed_spans(c,segment,lo,hi):
    """Only reviewed, matching-source calendar rows can queue automatic repairs."""
    first,last=dt.date.fromisoformat(lo),dt.date.fromisoformat(hi)
    if (segment not in ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO') or first.isoformat()!=lo or last.isoformat()!=hi
            or not 0<(last-first).days<=366):raise ValueError('invalid reviewed calendar scope')
    if not c.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='reviewed_days'").fetchone():
        return {}
    rows=c.execute("""SELECT d.day,d.status,d.source,s.start,s.end,s.source
        FROM reviewed_days d LEFT JOIN sessions s ON s.segment=d.segment AND s.day=d.day
        WHERE d.segment=? AND d.day>=? AND d.day<? ORDER BY d.day,s.start""",(segment,lo,hi)).fetchall()
    groups={}
    from reference_ingest import source_url
    for day,status,url,start,end,span_url in rows:
        if status not in ('open','closed'):raise ValueError('invalid reviewed status')
        source_url(url,segment.split('_')[0])
        group=groups.setdefault(day,dict(status=status,spans=[]))
        if start is not None:
            if status!='open' or span_url!=url:raise ValueError('reviewed calendar mismatch')
            group['spans'].append((start,end))
    for day,group in groups.items():
        if group['status']=='open' and not group['spans']:raise ValueError('reviewed session missing')
        minute_grid(group['spans'])
    return groups


def record(c, provider, identity, day, missing, total):
    if (provider not in ('yahoo','dhan') or not isinstance(identity,str) or not 1<=len(identity)<=128
            or dt.date.fromisoformat(day).isoformat()!=day or type(missing) is not int
            or type(total) is not int or not 0<=missing<=total<=1440 or total==0):
        raise ValueError('invalid gap evidence')
    c.execute('INSERT OR REPLACE INTO gaps VALUES (?,?,?,?,?,?,?)',
              (provider,identity,day,missing,total,'candidate' if missing else 'covered',int(time.time())))


def audit_equity(c, equity, lo, hi):
    reviewed=reviewed_spans(c,'NSE_EQ',lo,hi)
    # Historical membership must be recorded on that date. Current active
    # membership is not evidence of the historical universe.
    if not equity.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='universe_history'").fetchone():
        # Remove obsolete candidates when historical membership evidence has
        # disappeared; current universe is not a substitute.
        with c:c.execute("DELETE FROM gaps WHERE provider='yahoo' AND day>=? AND day<?",(lo,hi))
        return
    with c:
        c.execute("DELETE FROM gaps WHERE provider='yahoo' AND day>=? AND day<?",(lo,hi))
        for isin,day in equity.execute("SELECT isin,observed_on FROM universe_history WHERE active=1 AND observed_on>=? AND observed_on<?",(lo,hi)):
            if reviewed.get(day,{}).get('status')!='open':continue
            present=equity.execute("SELECT 1 FROM daily_bars WHERE isin=? AND source='yahoo' AND day=?",(isin,day)).fetchone()
            record(c,'yahoo',isin,day,int(present is None),1)


def audit_dhan(c, dhan, lo, hi):
    # Index intraday only: option/future inception and illiquidity need contract calendars.
    with c:
        c.execute("DELETE FROM gaps WHERE provider='dhan' AND day>=? AND day<?",(lo,hi))
        for identity,raw in dhan.execute("SELECT id,spec FROM series WHERE endpoint='intraday'"):
            spec=json.loads(raw)
            if spec.get('instrument')!='INDEX' or spec.get('exchangeSegment')!='IDX_I': continue
            # Do not infer BSE/NSE from a numeric ID. Only an explicit mapped segment is accepted.
            mapped=c.execute('SELECT segment FROM index_map WHERE security_id=?',(str(spec.get('securityId')),)).fetchone()
            if not mapped: continue
            segment=mapped[0]
            interval=int(spec['interval'])
            grouped=reviewed_spans(c,segment,lo,hi)
            for day,group in grouped.items():
                if group['status']!='open':continue
                spans=group['spans']
                if not dhan.execute("SELECT 1 FROM jobs WHERE series_id=? AND start<=? AND end>? AND status='received'",(identity,day,day)).fetchone(): continue
                want=expected(day,spans,interval)
                if not want: continue
                got={r[0] for r in dhan.execute('SELECT ts FROM bars WHERE series_id=? AND ts BETWEEN ? AND ?',(identity,min(want),max(want)))}
                record(c,'dhan',identity,day,len(want-got),len(want))


def queue_dhan(c, dhan, limit=20):
    # Existing successful windows can be retried as one-day jobs; no candle is fabricated.
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('invalid repair limit')
    rows=c.execute("SELECT identity,day FROM gaps WHERE provider='dhan' AND status='candidate' ORDER BY checked,day DESC LIMIT ?",(limit*20,)).fetchall()
    count=0
    with dhan:
        for identity,day in rows:
            # Old candidates are not authority: revalidate current reviewed
            # mapping and actual source window before creating a retry.
            raw=dhan.execute("SELECT spec FROM series WHERE id=? AND endpoint='intraday'",(identity,)).fetchone()
            if raw is None:continue
            spec=json.loads(raw[0])
            if spec.get('instrument')!='INDEX' or spec.get('exchangeSegment')!='IDX_I':continue
            mapping=c.execute("SELECT segment FROM index_map WHERE security_id=?",(str(spec.get('securityId')),)).fetchone()
            if mapping is None:continue
            end=(dt.date.fromisoformat(day)+dt.timedelta(days=1)).isoformat()
            evidence=reviewed_spans(c,mapping[0],day,end).get(day)
            if not evidence or evidence['status']!='open':continue
            if not dhan.execute("SELECT 1 FROM jobs WHERE series_id=? AND start<=? AND end>? AND status='received'",(identity,day,day)).fetchone():continue
            want=expected(day,evidence['spans'],int(spec['interval']))
            if not want:continue
            got={r[0] for r in dhan.execute("SELECT ts FROM bars WHERE series_id=? AND ts BETWEEN ? AND ?",(identity,min(want),max(want)))}
            if not want-got:continue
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
