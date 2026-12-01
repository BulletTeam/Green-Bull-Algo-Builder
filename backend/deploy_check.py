"""Read-only deployment checks; live probes are opt-in and never place orders."""
import argparse
import datetime as dt
import importlib
import math
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
RESERVE = 5_000_000_000
DBS = ('gb.db','gb_opt.db','gb_equity.db','gb_dhan.db','gb_shareholding.db','gb_normalized.db','gb_gaps.db')
MODULES = ('numpy','pandas','requests','yfinance','starlette','uvicorn')


def private_token(home, name, env=None):
    if env and os.environ.get(env): return os.environ[env].strip()
    p = home/name
    if not p.is_file(): raise ValueError('token missing')
    if p.stat().st_mode & 0o077: raise ValueError('token file permissions must be 600')
    token = p.read_text().strip()
    if not token: raise ValueError('token empty')
    return token


def integrity(home):
    result = {}
    for name in DBS:
        p = home/name
        if not p.is_file():
            result[name] = 'not_initialized'
            continue
        try:
            with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)) as c:
                result[name] = 'ok' if c.execute('PRAGMA quick_check(1)').fetchone() == ('ok',) else 'corrupt'
        except sqlite3.Error: result[name] = 'unavailable'
    return result


def sample_days(today):
    return (today-dt.timedelta(days=7)).isoformat(), today.isoformat()


def valid_ohlc(values):
    if len(values)!=4 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in values): return False
    o,h,l,c = values
    return h>=max(o,l,c) and l<=min(o,c)


def dhan_probe(requests, token, lo, hi):
    body = dict(securityId='13',exchangeSegment='IDX_I',instrument='INDEX',expiryCode=0,oi=False,fromDate=lo,toDate=hi)
    r = requests.post('https://api.dhan.co/v2/charts/historical', json=body, headers={'access-token':token}, timeout=30, allow_redirects=False)
    if r.status_code!=200: return 'http_'+str(r.status_code)
    from dhan_ingest import decode
    rows=decode(r.json(),'historical',body,lo,hi)
    return 'ok:'+str(len(rows)) if rows else 'empty'


def upstox_probe(requests, token, lo, hi):
    from urllib.parse import quote
    key=quote('NSE_INDEX|Nifty 50',safe='')
    end=(dt.date.fromisoformat(hi)-dt.timedelta(days=1)).isoformat()
    url='https://api.upstox.com/v3/historical-candle/'+key+'/days/1/'+end+'/'+lo
    r=requests.get(url,headers={'Authorization':'Bearer '+token,'Accept':'application/json'},timeout=30,allow_redirects=False)
    if r.status_code!=200: return 'http_'+str(r.status_code)
    rows=r.json()['data']['candles']
    if not isinstance(rows,list) or any(not isinstance(x,list) or len(x)<6 or not lo<=str(x[0])[:10]<hi or not valid_ohlc(x[1:5]) for x in rows):
        return 'invalid_response'
    return 'ok:'+str(len(rows)) if rows else 'empty'


def live(home, requests, today):
    lo,hi=sample_days(today)
    out={}
    for name,file,env,probe in [('dhan','dhan_access_token.txt','DHAN_ACCESS_TOKEN',dhan_probe),('upstox','upstox_token.txt',None,upstox_probe)]:
        try: out[name]=probe(requests,private_token(home,file,env),lo,hi)
        except Exception as exc: out[name]='error:'+type(exc).__name__
    return out


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--live',action='store_true',help='request a seven-day Nifty sample from each broker; do not store it')
    a=p.parse_args()
    HOME.mkdir(parents=True,exist_ok=True)
    ok=True
    free=shutil.disk_usage(HOME).free
    print('Free bytes:',free)
    ok &= free>=RESERVE
    for name in MODULES:
        try: importlib.import_module(name); print(name,'ok')
        except Exception as exc: print(name,type(exc).__name__); ok=False
    for name,status in integrity(HOME).items():
        print(name,status); ok &= status in ('ok','not_initialized')
    if a.live:
        import requests
        for name,status in live(HOME,requests,dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()).items():
            print(name,status); ok &= status.startswith('ok:')
    return 0 if ok else 1

if __name__=='__main__': raise SystemExit(main())
