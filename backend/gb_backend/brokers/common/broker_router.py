"""Provider-neutral daily equity candles. No trading endpoints or implicit DEMO."""
import datetime as dt
import math
import os
import stat
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import quote


class Unavailable(Exception): pass
class RateLimited(Unavailable): pass


def token(home, name):
    p = Path(home)/name
    try:
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            info=os.fstat(f.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
                    or info.st_mode&0o077 or info.st_nlink!=1):
                raise Unavailable("private token missing")
            raw=f.read(16385)
        if len(raw)>16384:raise Unavailable("invalid token")
        value=raw.decode("ascii").strip()
    except (OSError,UnicodeError):raise Unavailable("private token missing") from None
    if not value or any(not 33<=ord(ch)<=126 for ch in value):
        raise Unavailable("invalid token")
    return value


def candle(row, lo, hi):
    if len(row) != 7: raise ValueError('invalid candle shape')
    day = dt.date.fromisoformat(row[0]).isoformat()
    o,h,l,c,v,oi = row[1:]
    if not lo <= day < hi or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or x<=0 for x in (o,h,l,c)) or h<max(o,l,c) or l>min(o,c):
        raise ValueError('invalid OHLC or date')
    if any(x is not None and (isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or x<0) for x in (v,oi)):
        raise ValueError('invalid volume or OI')
    return day,o,h,l,c,v,oi


class UpstoxDaily:
    name = 'upstox'
    def __init__(self, home, session):
        self.home,self.session = home,session
    def fetch(self, exchange, isin, lo, hi):
        if exchange not in ('NSE','BSE') or len(isin)!=12 or not isin.isalnum(): raise Unavailable('unsupported identity')
        if (dt.date.fromisoformat(hi)-dt.date.fromisoformat(lo)).days>365: raise Unavailable('maximum 365 days per request')
        key=quote(exchange+'_EQ|'+isin,safe='')
        end=(dt.date.fromisoformat(hi)-dt.timedelta(days=1)).isoformat()
        r=self.session.get('https://api.upstox.com/v3/historical-candle/'+key+'/days/1/'+end+'/'+lo,
            headers={'Authorization':'Bearer '+token(self.home,'upstox_token.txt'),'Accept':'application/json'},timeout=30,allow_redirects=False)
        if r.status_code==429: raise RateLimited('rate limit')
        if r.status_code!=200: raise Unavailable('HTTP '+str(r.status_code))
        raw=r.json()['data']['candles']
        if not isinstance(raw,list): raise ValueError('invalid response')
        return [(str(x[0])[:10],*x[1:7]) for x in raw]


def connect(path):
    c=sqlite3.connect(path,timeout=30)
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS daily (
        exchange TEXT, isin TEXT, day TEXT, source TEXT, o REAL,h REAL,l REAL,c REAL,
        volume REAL,oi REAL,observed_at INTEGER,PRIMARY KEY(exchange,isin,day,source));
    CREATE TABLE IF NOT EXISTS cooldown (source TEXT PRIMARY KEY, until INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS attempts (exchange TEXT,isin TEXT,source TEXT,lo TEXT,hi TEXT,
        status TEXT,at INTEGER,PRIMARY KEY(exchange,isin,source,lo,hi));''')
    return c


def route(c, adapters, exchange, isin, days, clock=time.time):
    """Explicit expected session dates only; return missing days, never invent candles."""
    wanted=set(days)
    if not wanted: return []
    for day in wanted: dt.date.fromisoformat(day)
    lo=min(wanted); hi=(dt.date.fromisoformat(max(wanted))+dt.timedelta(days=1)).isoformat()
    if (dt.date.fromisoformat(hi)-dt.date.fromisoformat(lo)).days>365: raise ValueError('window exceeds 365 days')
    for adapter in adapters:
        if c.execute('SELECT 1 FROM cooldown WHERE source=? AND until>?',(adapter.name,int(clock()))).fetchone(): continue
        present={r[0] for r in c.execute('SELECT DISTINCT day FROM daily WHERE exchange=? AND isin=? AND day>=? AND day<?',(exchange,isin,lo,hi))}
        if wanted<=present: break
        status='received'
        try:
            rows=[candle(x,lo,hi) for x in adapter.fetch(exchange,isin,lo,hi)]
            if len({x[0] for x in rows})!=len(rows): raise ValueError('duplicate date')
            with c:
                c.executemany('INSERT OR REPLACE INTO daily VALUES (?,?,?,?,?,?,?,?,?,?,?)',[(exchange,isin,x[0],adapter.name,*x[1:],int(clock())) for x in rows if x[0] in wanted])
            if not rows: status='empty'
        except RateLimited:
            status='rate_limited'
            with c: c.execute('INSERT OR REPLACE INTO cooldown VALUES (?,?)',(adapter.name,int(clock())+900))
        except Exception as exc: status=type(exc).__name__
        with c: c.execute('INSERT OR REPLACE INTO attempts VALUES (?,?,?,?,?,?,?)',(exchange,isin,adapter.name,lo,hi,status,int(clock())))
    present={r[0] for r in c.execute('SELECT DISTINCT day FROM daily WHERE exchange=? AND isin=? AND day>=? AND day<?',(exchange,isin,lo,hi))}
    return sorted(wanted-present)


def disagreements(c, exchange, isin, day):
    rows=c.execute('SELECT source,o,h,l,c,volume FROM daily WHERE exchange=? AND isin=? AND day=? ORDER BY source',(exchange,isin,day)).fetchall()
    return [(a[0],b[0]) for i,a in enumerate(rows) for b in rows[i+1:] if a[1:]!=b[1:]]


def resolve_account_route(owner,saved,revision,accounts,*,source_role="primary",override=None):
    """Trusted caller supplies owner-scoped account rows, never credentials.

    Resolve one explicit personal data source and independent execution account.
    Metadata only: no automatic fallback, authentication or order authority.
    """
    from uuid import UUID
    from .routing_preferences import resolve_probe_route,public
    if not isinstance(owner,UUID) or type(revision) is not int or source_role not in ("primary","backup"):
        raise ValueError("invalid_route_scope")
    if not isinstance(accounts,(list,tuple)) or len(accounts)>100:
        raise ValueError("invalid_account_inventory")
    route=resolve_probe_route(saved,revision,override)
    if route["data_mode"]!="own":raise ValueError("central_data_not_verified")
    inventory={}
    for item in accounts:
        if not isinstance(item,dict) or item.get("owner_id")!=owner or not isinstance(item.get("account_id"),UUID):
            raise ValueError("invalid_account_scope")
        key=item["account_id"]
        if key in inventory:raise ValueError("duplicate_account_identity")
        inventory[key]=item
    providers={}
    for field in ("data_account_id","backup_account_id","execution_account_id"):
        selected=route[field]
        if selected is None:continue
        item=inventory.get(selected)
        if item is None:raise ValueError("account_unavailable")
        provider=item.get("provider")
        if provider not in ("dhan","upstox","kotak","groww"):raise ValueError("adapter_unavailable")
        providers[field]=provider
    field="data_account_id" if source_role=="primary" else "backup_account_id"
    if field not in providers:raise ValueError("selected_source_unavailable")
    return dict(public(route),source_role=source_role,scope="temporary_override" if override is not None else "saved_default",
                selected_data_account_id=str(route[field]),providers=providers,execution_eligible=False)
