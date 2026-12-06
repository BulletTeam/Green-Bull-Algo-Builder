"""Dhan historical ingestion, with durable window checkpoints (no order APIs)."""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import sqlite3
import time
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
FIELDS = ('open','high','low','close','volume','iv','oi','strike','spot')
HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))


def connect(path):
    c = sqlite3.connect(path, timeout=60)
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS series (
        id TEXT PRIMARY KEY, endpoint TEXT NOT NULL, spec TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS bars (
        series_id TEXT NOT NULL, ts INTEGER NOT NULL, o REAL, h REAL, l REAL,
        c REAL, volume REAL, iv REAL, oi REAL, strike REAL, spot REAL,
        fetched_at INTEGER NOT NULL, PRIMARY KEY(series_id,ts)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS jobs (
        series_id TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
        next_try INTEGER NOT NULL DEFAULT 0, rows INTEGER NOT NULL DEFAULT 0,
        error TEXT, PRIMARY KEY(series_id,start,end));''')
    return c


def windows(start, end, days):
    if days <= 0: raise ValueError('window size must be positive')
    while start < end:
        stop = min(start + dt.timedelta(days=days), end)
        yield start.isoformat(), stop.isoformat()
        start = stop


def plan(c, manifest, end):
    for item in manifest:
        endpoint, spec = item['endpoint'], dict(item['spec'])
        if endpoint not in ('historical','intraday','rollingoption'):
            raise ValueError('unsupported endpoint')
        if not {'securityId','exchangeSegment','instrument'} <= spec.keys():
            raise ValueError('missing instrument identity')
        if {'fromDate','toDate'} & spec.keys():
            raise ValueError('dates belong outside spec')
        if endpoint == 'rollingoption':
            if not {'expiryFlag','expiryCode','strike','drvOptionType','interval'} <= spec.keys():
                raise ValueError('missing rolling identity')
            spec['requiredData'] = list(FIELDS)
        raw = json.dumps(spec,sort_keys=True,separators=(',',':'))
        key = hashlib.sha256((endpoint+raw).encode()).hexdigest()
        start = dt.date.fromisoformat(item['start'])
        stop = min(end,dt.date.fromisoformat(item['end'])) if item.get('end') else end
        # Subtract all previously planned intervals, including recovery jobs.
        # A later job must never hide a hole earlier in the same window.
        days = {'rollingoption':30,'intraday':90,'historical':365}[endpoint]
        with c:
            c.execute('INSERT OR IGNORE INTO series VALUES (?,?,?)',(key,endpoint,raw))
            cursor, finish = start.isoformat(), stop.isoformat()
            existing = c.execute('SELECT start,end FROM jobs WHERE series_id=? AND end>? AND start<? ORDER BY start,end',
                                 (key,cursor,finish)).fetchall()
            for lo,hi in existing + [(finish,finish)]:
                if cursor < lo:
                    for a,b in windows(dt.date.fromisoformat(cursor),dt.date.fromisoformat(min(lo,finish)),days):
                        c.execute('INSERT OR IGNORE INTO jobs(series_id,start,end) VALUES (?,?,?)',(key,a,b))
                cursor = max(cursor,hi)
                if cursor >= finish: break


def decode(payload, endpoint, spec, lo, hi):
    if endpoint == 'rollingoption':
        payload = payload['data']['ce' if spec['drvOptionType']=='CALL' else 'pe']
    if payload is None or not isinstance(payload,dict) or 'timestamp' not in payload:
        raise ValueError('invalid response')
    ts = payload['timestamp']
    if not isinstance(ts,list):
        raise ValueError('invalid timestamp array')
    arrays = {}
    for f in FIELDS:
        a = payload.get('open_interest' if f=='oi' and endpoint!='rollingoption' else f)
        if a is None or a == []:
            if ts and f in FIELDS[:4]:
                raise ValueError('missing OHLC')
            a = [None]*len(ts)
        if not isinstance(a,list) or len(a)!=len(ts):
            raise ValueError('array length mismatch')
        arrays[f] = a
    rows = []
    seen = set()
    for i,t in enumerate(ts):
        if type(t) is not int or t < 0 or t in seen:
            raise ValueError('invalid or duplicate timestamp')
        if endpoint != 'historical' and t % 60:
            raise ValueError('unaligned minute timestamp')
        seen.add(t)
        try:
            day = dt.datetime.fromtimestamp(t,IST).date().isoformat()
        except (OverflowError,OSError,ValueError):
            raise ValueError('invalid timestamp') from None
        if not lo <= day < hi:
            raise ValueError('timestamp outside requested window')
        vals = [arrays[f][i] for f in FIELDS]
        # Validate the complete response before committing any bars. The SQLite
        # cache uses REAL for counts: reject values outside its safe integer range
        # rather than silently rounding volume/OI before PostgreSQL publication.
        for field,value in zip(FIELDS,vals):
            if value is None:
                continue
            is_count = field in ('volume','oi')
            limit = 2**53 if is_count else 10**12
            if type(value) not in (int,float) or value < 0 or value >= limit or not math.isfinite(value):
                raise ValueError('invalid numeric data: '+field)
            if is_count and value != int(value):
                raise ValueError('nonintegral count: '+field)
        o,h,l,cl = vals[:4]
        # The canonical archive stores positive OHLC at eight decimal places.
        if None in (o,h,l,cl) or min(o,h,l,cl)<=5e-9 or h<max(o,l,cl) or l>min(o,cl):
            raise ValueError('invalid OHLC')
        rows.append((t,*vals))
    return rows


class AuthError(Exception): pass
class RateError(Exception): pass


def fetch(endpoint,spec,lo,hi):
    import requests
    token = os.environ.get('DHAN_ACCESS_TOKEN')
    if not token:
        raise AuthError('DHAN_ACCESS_TOKEN missing')
    body = dict(spec,fromDate=lo,toDate=hi)
    if endpoint=='intraday':
        body.update(fromDate=lo+' 00:00:00',toDate=hi+' 00:00:00')
    r = requests.post('https://api.dhan.co/v2/charts/'+endpoint,json=body,
                      headers={'access-token':token},timeout=(10,90))
    if r.status_code in (401,403): raise AuthError('authorization failed')
    if r.status_code==429: raise RateError('rate limit')
    r.raise_for_status()
    return r.json()


def run(c, limit=100, requester=fetch, delay=1):
    # Reserve capacity for contracts that will expire, without starving old spot/options.
    jobs = c.execute('''WITH ready AS (
        SELECT j.series_id,j.start,j.end,j.attempts,s.endpoint,s.spec,
        CASE WHEN s.endpoint='intraday' AND json_extract(s.spec,'$.instrument') IN ('FUTIDX','FUTSTK') THEN 0 ELSE 1 END AS kind
        FROM jobs j JOIN series s ON s.id=j.series_id
        WHERE j.status!='received' AND j.next_try<=?), ranked AS (
        SELECT *,row_number() OVER (PARTITION BY kind ORDER BY attempts,end,series_id,start) AS rn FROM ready)
        SELECT series_id,start,end,attempts,endpoint,spec FROM ranked
        ORDER BY rn,kind LIMIT ?''', (int(time.time()),limit)).fetchall()
    for key,lo,hi,attempts,endpoint,raw in jobs:
        try:
            spec=json.loads(raw)
            rows=decode(requester(endpoint,spec,lo,hi),endpoint,spec,lo,hi)
            stamp=int(time.time())
            if any(r[0]>stamp for r in rows):
                raise ValueError('observation after acquisition time')
            with c:
                c.executemany('INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                              [(key,*r,stamp) for r in rows])
                c.execute('UPDATE jobs SET status=?,attempts=attempts+1,rows=?,error=NULL,next_try=? WHERE series_id=? AND start=? AND end=?',
                          ('received' if rows else 'empty',len(rows),0 if rows else stamp+86400,key,lo,hi))
        except (AuthError,RateError):
            raise
        except Exception as exc:
            with c:
                c.execute('UPDATE jobs SET status=\'error\',attempts=attempts+1,error=?,next_try=? WHERE series_id=? AND start=? AND end=?',
                          (type(exc).__name__,int(time.time())+min(86400,60*2**min(attempts,10)),key,lo,hi))
        if delay: time.sleep(delay)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['sync','status','retry'])
    p.add_argument('--manifest',type=Path,default=HOME/'dhan_manifest.json')
    p.add_argument('--limit',type=int,default=100)
    a=p.parse_args()
    if a.limit<1: p.error('limit must be positive')
    import fcntl
    HOME.mkdir(parents=True,exist_ok=True)
    with open(HOME/'.dhan_sync.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        c=connect(HOME/'gb_dhan.db')
        try:
            if a.command=='retry':
                with c: c.execute("UPDATE jobs SET next_try=0 WHERE status!='received'")
            if a.command=='sync':
                if not os.environ.get('DHAN_ACCESS_TOKEN'): raise AuthError('DHAN_ACCESS_TOKEN missing')
                today=dt.datetime.now(IST).date()
                end=today+dt.timedelta(days=1) if dt.datetime.now(IST).hour>=18 else today
                plan(c,json.loads(a.manifest.read_text()),end)
                run(c,a.limit)
            print(c.execute('SELECT status,count(*),sum(rows) FROM jobs GROUP BY status').fetchall())
        finally: c.close()

if __name__=='__main__': main()
