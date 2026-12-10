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
from .dhan_manifest import (MAX_FUTURE_REVISIONS,valid_security_id,validate_future_evidence,
                            future_terms,validate_option_evidence,option_terms,evidence_digest)

IST = ZoneInfo('Asia/Kolkata')
FIELDS = ('open','high','low','close','volume','iv','oi','strike','spot')
HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
MAX_OPTION_EVIDENCE = 100000
MAX_OPTION_REVISIONS = 64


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
        error TEXT, PRIMARY KEY(series_id,start,end));
    CREATE TABLE IF NOT EXISTS future_contract_evidence (
        series_id TEXT NOT NULL REFERENCES series(id), segment TEXT NOT NULL,
        security_id TEXT NOT NULL, observed_at TEXT NOT NULL, evidence_digest TEXT NOT NULL,
        payload TEXT NOT NULL, PRIMARY KEY(series_id,evidence_digest));
    CREATE INDEX IF NOT EXISTS future_contract_lookup
        ON future_contract_evidence(segment,security_id,observed_at);
    CREATE INDEX IF NOT EXISTS future_contract_series
        ON future_contract_evidence(series_id,observed_at);
    CREATE TABLE IF NOT EXISTS option_contract_evidence (
        underlying_series_id TEXT NOT NULL REFERENCES series(id),
        segment TEXT NOT NULL, security_id TEXT NOT NULL, observed_at TEXT NOT NULL,
        evidence_digest TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(underlying_series_id,evidence_digest));
    CREATE INDEX IF NOT EXISTS option_contract_lookup
        ON option_contract_evidence(segment,security_id,observed_at);''')
    return c


def windows(start, end, days):
    if type(days) is not int or not 1<=days<=366 or type(start) is not dt.date or type(end) is not dt.date:
        raise ValueError('invalid window scope')
    while start < end:
        stop = min(start + dt.timedelta(days=days), end)
        yield start.isoformat(), stop.isoformat()
        start = stop


def retain_future(c,key,spec,item):
    evidence=item.get('future_contract_evidence')
    if spec.get('instrument') not in ('FUTIDX','FUTSTK'):
        if evidence is not None:raise ValueError('future metadata on a non-future series')
        return
    sid=str(spec.get('securityId'))
    if not valid_security_id(sid):raise ValueError('invalid future security ID')
    segment=spec.get('exchangeSegment')
    if c.execute("SELECT 1 FROM option_contract_evidence WHERE segment=? AND security_id=? LIMIT 1",
                 (segment,str(int(sid)))).fetchone():
        raise ValueError('retained option/future contract identity conflict')
    previous=c.execute("""SELECT series_id,evidence_digest,payload FROM future_contract_evidence
        WHERE segment=? AND security_id=? ORDER BY observed_at,evidence_digest""",
        (segment,str(int(sid)))).fetchall()
    prior=[json.loads(raw) for _,_,raw in previous]
    # Legacy manifests remain readable but cannot extend a known contract
    # beyond its retained expiry or silently reuse an old provider ID.
    for old in prior:
        expected_end=(dt.date.fromisoformat(old['expiry'])+dt.timedelta(days=1)).isoformat()
        if (old['instrument']!=spec['instrument'] or old['security_id']!=sid
                or item.get('end')!=expected_end):
            raise ValueError('retained future contract identity conflict')
    if evidence is None:return
    validate_future_evidence(evidence,spec)
    expected_end=(dt.date.fromisoformat(evidence['expiry'])+dt.timedelta(days=1)).isoformat()
    if item.get('end')!=expected_end:
        raise ValueError('future evidence expiry/window mismatch')
    if any(future_terms(old)!=future_terms(evidence) for old in prior):
        raise ValueError('retained future contract identity conflict')
    checksum=evidence_digest(evidence)
    series_previous=[(d,json.loads(raw)) for series,d,raw in previous if series==key]
    if any(d==checksum for d,_ in series_previous):return
    # Keep the first observation and each actual metadata change per series,
    # not daily copies of identical terms or evidence from a different interval.
    terms=lambda x:{k:v for k,v in x.items() if k!='source'}
    if any(old['source']['observed_at']==evidence['source']['observed_at']
           and terms(old)!=terms(evidence) for old in prior):
        raise ValueError('conflicting future metadata at acquisition time')
    latest=series_previous[-1][1] if series_previous else None
    if latest:
        if terms(latest)==terms(evidence):return
        if evidence['source']['observed_at']<=latest['source']['observed_at']:
            raise ValueError('out-of-order future metadata change')
    if len(series_previous)>=MAX_FUTURE_REVISIONS:
        raise ValueError('future metadata revision bound exceeded')
    payload=json.dumps(evidence,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    c.execute("INSERT INTO future_contract_evidence VALUES (?,?,?,?,?,?)",
              (key,segment,str(int(sid)),evidence['source']['observed_at'],checksum,payload))


def retain_options(c,underlying_key,spec,item):
    """Record exact master terms separately from relative rolling candles."""
    options=item.get('option_contract_evidence',[])
    if not isinstance(options,list) or len(options)>MAX_OPTION_EVIDENCE:
        raise ValueError('invalid bounded option evidence collection')
    if not options:return
    parent=spec.get('instrument')
    segment=spec.get('exchangeSegment')
    expected={'INDEX':'OPTIDX','EQUITY':'OPTSTK'}.get(parent)
    underlying=str(spec.get('securityId'))
    if (item['endpoint']!='intraday' or expected is None or not valid_security_id(underlying)
            or segment!={'INDEX':'IDX_I','EQUITY':'NSE_EQ'}[parent]):
        raise ValueError('option evidence underlying scope mismatch')
    for evidence in options:
        if not isinstance(evidence,dict):
            raise ValueError('invalid option master evidence')
        option_segment=evidence.get('exchange_segment')
        sid=evidence.get('security_id')
        validate_option_evidence(evidence,dict(exchangeSegment=option_segment,
                                               securityId=sid,instrument=expected))
        if (evidence['underlying_security_id']!=underlying
                or (parent=='EQUITY' and option_segment!='NSE_FNO')):
            raise ValueError('option evidence underlying scope mismatch')
        identity=(option_segment,str(int(sid)))
        if c.execute("SELECT 1 FROM future_contract_evidence WHERE segment=? AND security_id=? LIMIT 1",
                     identity).fetchone():
            raise ValueError('retained option/future contract identity conflict')
        prior=c.execute("""SELECT underlying_series_id,evidence_digest,payload FROM option_contract_evidence
            WHERE segment=? AND security_id=? ORDER BY observed_at,evidence_digest""",identity).fetchall()
        observations=[(series,d,json.loads(raw)) for series,d,raw in prior]
        if any(option_terms(old)!=option_terms(evidence) for _,_,old in observations):
            raise ValueError('retained option contract identity conflict')
        digest=evidence_digest(evidence)
        previous=[(d,old) for series,d,old in observations if series==underlying_key]
        if any(d==digest for d,_ in previous):continue
        terms=lambda value:{k:v for k,v in value.items() if k!='source'}
        observed_at=evidence['source']['observed_at']
        if any(old['source']['observed_at']==observed_at and terms(old)!=terms(evidence)
               for _,_,old in observations):
            raise ValueError('conflicting option metadata at acquisition time')
        if previous:
            latest=previous[-1][1]
            if terms(latest)==terms(evidence):continue
            if observed_at<=latest['source']['observed_at']:
                raise ValueError('out-of-order option metadata change')
        if len(previous)>=MAX_OPTION_REVISIONS:
            raise ValueError('option metadata revision bound exceeded')
        payload=json.dumps(evidence,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
        c.execute("INSERT INTO option_contract_evidence VALUES (?,?,?,?,?,?)",
                  (underlying_key,*identity,observed_at,digest,payload))


def persist_manifest_evidence(c,manifest):
    """Persist selected master rows even if a downloader run is delayed."""
    with c:
        for item in manifest:
            if item.get('future_contract_evidence') is None and 'option_contract_evidence' not in item:continue
            endpoint,spec=item['endpoint'],item['spec']
            if endpoint!='intraday':raise ValueError('unsupported contract metadata endpoint')
            raw=json.dumps(spec,sort_keys=True,separators=(',',':'))
            key=hashlib.sha256((endpoint+raw).encode()).hexdigest()
            c.execute('INSERT OR IGNORE INTO series VALUES (?,?,?)',(key,endpoint,raw))
            retain_future(c,key,spec,item)
            retain_options(c,key,spec,item)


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
            retain_future(c,key,spec,item)
            retain_options(c,key,spec,item)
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
    if endpoint not in ('historical','intraday','rollingoption'):
        raise ValueError('unsupported endpoint')
    first,last=dt.date.fromisoformat(lo),dt.date.fromisoformat(hi)
    if first.isoformat()!=lo or last.isoformat()!=hi or first>=last:
        raise ValueError('invalid requested window')
    if endpoint == 'rollingoption':
        side=spec.get('drvOptionType')
        if side not in ('CALL','PUT') or not isinstance(payload,dict) or not isinstance(payload.get('data'),dict):
            raise ValueError('invalid rolling option response')
        payload = payload['data'].get('ce' if side=='CALL' else 'pe')
    if payload is None or not isinstance(payload,dict) or 'timestamp' not in payload:
        raise ValueError('invalid response')
    ts = payload['timestamp']
    # The date window itself bounds the maximum number of distinct bars.
    # This also bounds the allocation of absent optional arrays.
    maximum=(last-first).days*(1 if endpoint=='historical' else 1440)
    if not isinstance(ts,list) or len(ts)>maximum:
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
    seen = set();daily_seen=set()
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
        if endpoint=='historical':
            if day in daily_seen:raise ValueError('duplicate daily observation')
            daily_seen.add(day)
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
    return sorted(rows,key=lambda row:row[0])


class AuthError(Exception): pass
class RateError(Exception): pass


def fetch(endpoint,spec,lo,hi):
    if endpoint not in ('historical','intraday','rollingoption'):raise ValueError('unsupported endpoint')
    import requests
    token = os.environ.get('DHAN_ACCESS_TOKEN')
    if not token:
        raise AuthError('DHAN_ACCESS_TOKEN missing')
    body = dict(spec,fromDate=lo,toDate=hi)
    if endpoint=='intraday':
        body.update(fromDate=lo+' 00:00:00',toDate=hi+' 00:00:00')
    r = requests.post('https://api.dhan.co/v2/charts/'+endpoint,json=body,
                      headers={'access-token':token},timeout=(10,90),allow_redirects=False)
    if 300<=r.status_code<400:raise ValueError('unexpected provider redirect')
    if r.status_code in (401,403): raise AuthError('authorization failed')
    if r.status_code==429: raise RateError('rate limit')
    r.raise_for_status()
    return r.json()


def run(c, limit=100, requester=fetch, delay=1):
    if type(limit) is not int or not 1<=limit<=10000 or type(delay) not in (int,float) or not 0<=delay<=60:
        raise ValueError('invalid acquisition budget')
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
    if not 1<=a.limit<=10000: p.error('limit must be between 1 and 10000')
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
