"""Bounded exchange report downloads and NSE delivery archive, no broker tokens."""
import argparse
import csv
import datetime as dt
import hashlib
import io
import math
import shutil
import time
import zipfile
from contextlib import closing
from zoneinfo import ZoneInfo

import exchange_eod as eod

KINDS=('nse_eod','bse_eod','nse_delivery')
RESERVE=5_000_000_000


def url_for(kind,day):
    d=dt.date.fromisoformat(day)
    if kind=='nse_eod': return f'https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip'
    if kind=='bse_eod': return f'https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{d:%Y%m%d}_F_0000.CSV'
    if kind=='nse_delivery': return f'https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv'
    raise ValueError('unsupported report')


def connect(path):
    c=eod.connect(path)
    c.executescript('''CREATE TABLE IF NOT EXISTS delivery (
      day TEXT,symbol TEXT,series TEXT,volume INTEGER,delivery_qty INTEGER,delivery_pct REAL,
      PRIMARY KEY(day,symbol,series));
    CREATE TABLE IF NOT EXISTS delivery_reports(day TEXT PRIMARY KEY,digest TEXT,rows INTEGER);
    CREATE TABLE IF NOT EXISTS report_jobs(kind TEXT,day TEXT,status TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0,next_try INTEGER NOT NULL DEFAULT 0,detail TEXT,
      PRIMARY KEY(kind,day));''')
    return c


def nullable(s,cast):
    s=s.strip()
    return None if s in ('','-') else cast(s)


def delivery_rows(raw,day):
    if not isinstance(raw,bytes) or not 0<len(raw)<=eod.MAX_BYTES or dt.date.fromisoformat(day).isoformat()!=day:
        raise ValueError('invalid delivery report scope')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),skipinitialspace=True)
    fields={'SYMBOL','SERIES','DATE1','TTL_TRD_QNTY','DELIV_QTY','DELIV_PER'}
    if not fields<=set(reader.fieldnames or []) or len(reader.fieldnames)!=len(set(reader.fieldnames)):
        raise ValueError('delivery headers missing or duplicated')
    rows=[]; seen=set()
    for r in reader:
        if None in r or any(r.get(k) is None for k in fields):raise ValueError('invalid delivery row shape')
        if dt.datetime.strptime(r['DATE1'].strip(),'%d-%b-%Y').date().isoformat()!=day: raise ValueError('date mismatch')
        sym,series=r['SYMBOL'].strip(),r['SERIES'].strip()
        if not sym or len(sym)>80 or not series or len(series)>16 or (sym,series) in seen: raise ValueError('invalid or duplicate identity')
        seen.add((sym,series))
        v=nullable(r['TTL_TRD_QNTY'],int); q=nullable(r['DELIV_QTY'],int); p=nullable(r['DELIV_PER'],float)
        if v is None or not 0<=v<=2**63-1 or (q is not None and not 0<=q<=v) or (p is not None and (not math.isfinite(p) or not 0<=p<=100)):
            raise ValueError('invalid delivery numbers')
        if q is not None and p is not None and (abs(100*q/v-p)>.02 if v else p!=0): raise ValueError('delivery ratio mismatch')
        rows.append((day,sym,series,v,q,p))
    if not rows: raise ValueError('empty delivery report')
    return rows


def import_delivery(c,raw,day):
    digest=hashlib.sha256(raw).hexdigest()
    old=c.execute('SELECT digest FROM delivery_reports WHERE day=?',(day,)).fetchone()
    if old==(digest,): return 0
    if old: raise ValueError('delivery revision requires review')
    rows=delivery_rows(raw,day)
    with c:
        c.executemany('INSERT INTO delivery VALUES (?,?,?,?,?,?)',rows)
        c.execute('INSERT INTO delivery_reports VALUES (?,?,?)',(day,digest,len(rows)))
    return len(rows)


def unpack(raw):
    if not isinstance(raw,bytes) or len(raw)>eod.MAX_BYTES: raise ValueError('invalid or oversized report')
    if not raw.startswith(b'PK\x03\x04'): return raw
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files=[x for x in z.infolist() if not x.is_dir()]
        if len(files)!=1 or not files[0].filename.lower().endswith('.csv') or files[0].file_size>eod.MAX_BYTES: raise ValueError('invalid zip')
        with z.open(files[0]) as stream:result=stream.read(eod.MAX_BYTES+1)
        if len(result)>eod.MAX_BYTES:raise ValueError('report too large')
        return result


class HTTPError(Exception):
    def __init__(self,status): self.status=status


def download(session,kind,day):
    with session.get(url_for(kind,day),timeout=(10,60),stream=True,allow_redirects=False) as r:
        if r.status_code!=200: raise HTTPError(r.status_code)
        raw=bytearray()
        for chunk in r.iter_content(65536):
            raw.extend(chunk)
            if len(raw)>eod.MAX_BYTES: raise ValueError('report too large')
    return bytes(raw)


def plan(c,kinds,lo,hi):
    # Explicit calendar-date range; absent reports are not evidence of holidays.
    d,end=map(dt.date.fromisoformat,(lo,hi))
    if not 0<(end-d).days<=366 or d.isoformat()!=lo or end.isoformat()!=hi or not kinds or any(k not in KINDS for k in kinds) or len(set(kinds))!=len(kinds): raise ValueError('invalid plan')
    with c:
        while d<end:
            for kind in kinds:
                c.execute("INSERT OR IGNORE INTO report_jobs(kind,day,status) VALUES (?,?,'pending')",(kind,d.isoformat()))
            d+=dt.timedelta(days=1)


def run(c,fetch,space,limit=20,clock=time.time,delay=1):
    if type(limit) is not int or not 1<=limit<=100 or type(delay) not in (int,float) or not math.isfinite(delay) or not 0<=delay<=60:
        raise ValueError('invalid report acquisition budget')
    jobs=c.execute("SELECT kind,day,attempts FROM report_jobs WHERE status!='stored' AND next_try<=? ORDER BY attempts,day DESC,kind LIMIT ?",(int(clock()),limit)).fetchall()
    blocked=set()
    for kind,day,attempts in jobs:
        host='BSE' if kind=='bse_eod' else 'NSE'
        if host in blocked: continue
        if not space(): break
        stamp=int(clock()); status='stored'; detail=None; retry=0
        try:
            raw=unpack(fetch(kind,day))
            if not space():break  # no data/state write after the reserve is exhausted
            if kind=='nse_delivery': import_delivery(c,raw,day)
            else: eod.store(c,raw,host,day)
        except HTTPError as exc:
            detail=str(exc.status); status='unavailable' if exc.status==404 else 'http_error'
            retry=stamp+(7*86400 if exc.status==404 else 3600)
            if exc.status in (401,403,429): blocked.add(host)
        except Exception as exc:
            status='error'; detail=type(exc).__name__; retry=stamp+86400
        with c: c.execute('UPDATE report_jobs SET status=?,attempts=?,next_try=?,detail=? WHERE kind=? AND day=?',(status,attempts+1,retry,detail,kind,day))
        if delay: time.sleep(delay)


def main():
    import fcntl
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['sync','status'])
    p.add_argument('--from',dest='lo'); p.add_argument('--to',dest='hi')
    p.add_argument('--kind',choices=KINDS,action='append'); p.add_argument('--limit',type=int,default=20)
    a=p.parse_args(); today=dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()
    eod.HOME.mkdir(parents=True,exist_ok=True)
    with open(eod.HOME/'.exchange_sync.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with closing(connect(eod.HOME/'gb_exchange.db')) as c:
            if a.command=='sync':
                if not a.lo or not a.hi or dt.date.fromisoformat(a.hi)>today or not 1<=a.limit<=100: p.error('provide completed date range and limit 1..100')
                import requests
                plan(c,a.kind or KINDS,a.lo,a.hi)
                with requests.Session() as s:
                    s.headers.update({'User-Agent':'GreenBull market research/1.0'})
                    run(c,lambda k,d:download(s,k,d),lambda:shutil.disk_usage(eod.HOME).free>=RESERVE,a.limit)
            print(c.execute('SELECT kind,status,count(*) FROM report_jobs GROUP BY kind,status').fetchall())

if __name__=='__main__': main()
