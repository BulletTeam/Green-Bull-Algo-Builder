# Local equity data adapter. This fragment is concatenated by builder/make.py.
import datetime as _db_dt
import json as _db_json
import math as _db_math
import os as _db_os
import sqlite3 as _db_sql
from contextlib import closing as _db_closing
from pathlib import Path as _DBPath

_DB_INDEX = {'^NSEI':'N50','^NSEBANK':'BN','^BSESN':'SEN'}
_DB_INFO = {'name':'longName','sector':'sector','summary':'longBusinessSummary',
            'mcap':'marketCap','pe':'trailingPE','pb':'priceToBook','roe':'returnOnEquity',
            'de':'debtToEquity','rev_g':'revenueGrowth','margin':'profitMargins',
            'div_y':'dividendYield','revenue':'totalRevenue','eps':'trailingEps',
            'hi52':'fiftyTwoWeekHigh','lo52':'fiftyTwoWeekLow',
            'inst_pct':'heldPercentInstitutions','insider_pct':'heldPercentInsiders'}


def db_market_home():
    return _DBPath((DATA.get('src') or {}).get('db_dir') or _db_os.environ.get('GB_HOME') or _DBPath.home()/'greenbull-data').expanduser().resolve()


def db_market_open(home, name):
    path = _DBPath(home).resolve()/name
    return _db_sql.connect(path.as_uri()+'?mode=ro', uri=True, timeout=2)


def db_market_today():
    return _db_dt.datetime.now(_db_dt.timezone(_db_dt.timedelta(hours=5,minutes=30))).date()


def db_market_universe(home):
    with _db_closing(db_market_open(home,'gb_equity.db')) as c:
        rows=c.execute('''SELECT u.symbol, (SELECT s.payload FROM snapshots s
            WHERE s.isin=u.isin AND dataset='info' AND source='yahoo'
            ORDER BY observed_on DESC LIMIT 1) FROM universe u WHERE active=1 ORDER BY symbol''').fetchall()
    result=[]
    for sym,raw in rows:
        try: sector=_db_json.loads(raw or '{}').get('sector')
        except (ValueError,AttributeError): sector=None
        result.append((sym,sector if isinstance(sector,str) and sector else 'Unknown'))
    return result


def db_market_isin(c,sym):
    rows=c.execute('SELECT isin FROM universe WHERE symbol=? AND active=1',(sym,)).fetchall()
    if len(rows)!=1: raise ValueError('symbol absent or ambiguous in NSE universe')
    return rows[0][0]


def _db_market_daily_uncached(home,sym,today=None):
    today=today or db_market_today()
    first=(today-_db_dt.timedelta(days=740)).isoformat()
    if sym in _DB_INDEX:
        # Legacy Upstox uses naive IST epoch minutes, not Unix UTC seconds.
        epoch=_db_dt.date(1970,1,1)
        lo=(_db_dt.date.fromisoformat(first)-epoch).days*1440
        hi=(today-epoch).days*1440
        with _db_closing(db_market_open(home,'gb.db')) as c:
            raw=c.execute('''SELECT t,o,h,l,c,v FROM bars WHERE instr=? AND t>=? AND t<? ORDER BY t''',(_DB_INDEX[sym],lo,hi))
            grouped={}
            invalid=set()
            for t,o,h,l,cl,v in raw:
                if type(t) is not int or not 555 <= t%1440 < 930: continue
                d=(epoch+_db_dt.timedelta(days=t//1440)).isoformat()
                if (not all(type(x) in (int,float) and _db_math.isfinite(x) and x>0 for x in (o,h,l,cl))
                        or h<max(o,l,cl) or l>min(o,cl)
                        or type(v) not in (int,float) or not _db_math.isfinite(v) or v<0):
                    invalid.add(d)
                    continue
                if d not in grouped: grouped[d]=[o,h,l,cl,0.0,set()]
                r=grouped[d]
                if t%1440 in r[5]:
                    invalid.add(d)
                    continue
                r[1]=max(r[1],h); r[2]=min(r[2],l); r[3]=cl; r[4]+=v; r[5].add(t%1440)
            rows=[(d,*r[:5]) for d,r in grouped.items() if d not in invalid and len(r[5])==375]
    else:
        with _db_closing(db_market_open(home,'gb_equity.db')) as c:
            isin=db_market_isin(c,sym)
            rows=c.execute('''SELECT day,open,high,low,close,volume FROM daily_bars
                 WHERE isin=? AND source='yahoo' AND day>=? AND day<? ORDER BY day''',(isin,first,today.isoformat())).fetchall()
    return db_validate_daily(rows,today)


_DB_DAILY_CACHE={}
_DB_DAILY_LOCK=threading.Lock()


def _db_daily_file_revision(path):
    # Include SQLite sidecars: a WAL commit need not modify the main file.
    result=[]
    for suffix in ('','-wal','-journal'):
        try:
            stat=_DBPath(str(path)+suffix).stat()
            result.append((stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns))
        except FileNotFoundError:
            if not suffix:raise
            result.append(None)
    return tuple(result)


def db_market_daily(home,sym,today=None):
    today=today or db_market_today()
    path=_DBPath(home).resolve()/('gb.db' if sym in _DB_INDEX else 'gb_equity.db')
    revision=_db_daily_file_revision(path)
    key=(str(path),sym,today)
    with _DB_DAILY_LOCK:
        hit=_DB_DAILY_CACHE.get(key)
        if hit and hit[0]==revision and revision[2] is None:
            return list(hit[1])
    rows=_db_market_daily_uncached(home,sym,today)
    after=_db_daily_file_revision(path)
    if revision==after and revision[2] is None:
        with _DB_DAILY_LOCK:
            _DB_DAILY_CACHE.pop(key,None)
            _DB_DAILY_CACHE[key]=(revision,tuple(rows))
            while len(_DB_DAILY_CACHE)>32:
                _DB_DAILY_CACHE.pop(next(iter(_DB_DAILY_CACHE)))
    return list(rows)


def db_validate_daily(rows,today):
    out=[]
    for day,o,h,l,cl,v in rows:
        if any(x is None or not _db_math.isfinite(x) or x<=0 for x in (o,h,l,cl)) or h<max(o,l,cl) or l>min(o,cl): continue
        if v is None or not _db_math.isfinite(v) or v<0: continue
        d=_db_dt.date.fromisoformat(day)
        t=(d-_db_dt.date(1970,1,1)).days*86400+9*3600+15*60
        out.append((t,o,h,l,cl,v))
    if len(out)<2: raise ValueError('insufficient completed local price history')
    last=_db_dt.date(1970,1,1)+_db_dt.timedelta(days=out[-1][0]//86400)
    if (today-last).days>7: raise ValueError('local price history is stale (>7 calendar days)')
    return out


def db_market_info(home,sym):
    with _db_closing(db_market_open(home,'gb_equity.db')) as c:
        isin=db_market_isin(c,sym)
        row=c.execute("SELECT payload,fetched_at FROM snapshots WHERE isin=? AND dataset='info' AND source='yahoo' ORDER BY observed_on DESC LIMIT 1",(isin,)).fetchone()
    if not row: raise ValueError('fundamentals not downloaded')
    raw=_db_json.loads(row[0]); info={k:raw.get(v) for k,v in _DB_INFO.items()}
    info['name']=info['name'] or sym
    info['observed_at']=row[1]; info['source']='yahoo_local'
    return info


_DB_REFRESH_LOCK=threading.Lock()


def db_refresh_universe():
    with _DB_REFRESH_LOCK:
        try: rows=db_market_universe(db_market_home())
        except (OSError,ValueError,_db_sql.Error): rows=[]
        if rows!=UNIVERSE:
            UNIVERSE[:]=rows
            SECTOR_OF.clear(); SECTOR_OF.update(rows)
            with _AI_UNI_LOCK: _AI_UNI_CACHE.clear()
        return len(rows)


def md_get(kind,key,fn_name,*args):
    # Explicit DEMO is disabled for this market analytics path, not substituted on failure.
    empty={} if kind=='info' else []
    if MD_SRC.get('pref')=='demo': return empty,True,'DEMO analytics disabled'
    try:
        if kind=='daily' and (not str(key).startswith('^') or key in _DB_INDEX):
            return db_market_daily(db_market_home(),key),False,None
        if kind=='info' and not str(key).startswith('^'):
            return db_market_info(db_market_home(),key),False,None
        # Global indices and news have no local archive yet; allow real online data only.
        ck=(kind,key,'db_first_online'); now=time.time()
        with MD_LOCK:
            hit=MD_CACHE.get(ck)
            if hit and now-hit[0]<MD_TTL.get(kind,600): return hit[1],False,None
        val=getattr(MDATA['yahoo'],fn_name)(*args)
        with MD_LOCK:
            MD_CACHE[ck]=(now,val,False,None)
            if len(MD_CACHE)>600: MD_CACHE.pop(next(iter(MD_CACHE)))
        return val,False,None
    except Exception as exc:
        err='Data unavailable: '+str(exc)[:100]
        with MD_LOCK: MD_SRC['fail'][kind]=err
        return empty,False,err



def db_scan_entries(c, today, coverage):
    # One read-only connection and one snapshot; the (isin,day,source) PK
    # provides indexed history ranges. Never open a connection per missing symbol.
    first=(today-_db_dt.timedelta(days=740)).isoformat()
    end=today.isoformat()
    universe=c.execute("SELECT symbol, min(isin), count(*) FROM universe WHERE active=1 GROUP BY symbol ORDER BY symbol").fetchall()
    coverage['universe_total']=sum(n for _,_,n in universe)
    coverage['ambiguous_symbols']=sum(n for _,_,n in universe if n!=1)
    candidates=c.execute("""SELECT u.symbol,u.isin,
         (SELECT s.payload FROM snapshots s WHERE s.isin=u.isin AND dataset='info' AND source='yahoo'
           ORDER BY observed_on DESC LIMIT 1)
         FROM universe u WHERE u.active=1 AND EXISTS (
          SELECT 1 FROM daily_bars b WHERE b.isin=u.isin AND b.day>=? AND b.day<? AND b.source='yahoo')
         ORDER BY u.symbol""",(first,end)).fetchall()
    unique={sym:isin for sym,isin,n in universe if n==1}
    coverage['history_symbols']=len(candidates)
    coverage['eligible_symbols']=0
    coverage['excluded_symbols']=0
    coverage['asof']=None
    for sym,isin,raw in candidates:
        if unique.get(sym)!=isin:
            coverage['excluded_symbols']+=1
            continue
        try:
            sector=_db_json.loads(raw or '{}').get('sector')
        except (ValueError,AttributeError):
            sector=None
        sector=sector if isinstance(sector,str) and sector else 'Unknown'
        rows=c.execute("""SELECT day,open,high,low,close,volume FROM daily_bars
             WHERE isin=? AND source='yahoo' AND day>=? AND day<? ORDER BY day""",(isin,first,end))
        try:
            daily=db_validate_daily(rows,today)
        except (ValueError,TypeError,OverflowError):
            coverage['excluded_symbols']+=1
            continue
        if len(daily)<60:
            coverage['excluded_symbols']+=1
            continue
        coverage['eligible_symbols']+=1
        asof=(_db_dt.date(1970,1,1)+_db_dt.timedelta(days=daily[-1][0]//86400)).isoformat()
        coverage['asof']=max(coverage['asof'] or asof,asof)
        yield sym,sector,daily,False,None


_DB_SCAN_LOCK=threading.Lock()
_DB_SCAN_CACHE={'key':None,'at':0,'value':None}
_DB_RANK_SIGNATURE=None

def db_equity_signature(home):
    stamps=[]
    for suffix in ('','-wal'):
        try:
            s=(home/('gb_equity.db'+suffix)).stat()
            stamps.append((s.st_ino,s.st_size,s.st_mtime_ns))
        except OSError:
            stamps.append(None)
    return tuple(stamps)


def _db_scan_snapshot(home,today):
    coverage={'universe_total':None,'history_symbols':None,'eligible_symbols':None,'excluded_symbols':None,'asof':None}
    try:
        with _db_closing(db_market_open(home,'gb_equity.db')) as c:
            deadline=time.monotonic()+25
            c.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
            c.execute('BEGIN')
            result=_scan_entries({}, entries=db_scan_entries(c,today,coverage))
    except (OSError,_db_sql.Error) as exc:
        result=_scan_entries({}, entries=())
        result['errors']=['Local equity database unavailable: '+type(exc).__name__]
    result.update(coverage)
    if not result['errors'] and not coverage['eligible_symbols']:
        result['errors']=['No verified recent stock history with at least 60 valid daily candles']
    return result


def scan(p):
    import copy
    started=time.monotonic()
    coverage={'universe_total':None,'history_symbols':None,'eligible_symbols':None,'excluded_symbols':None,'asof':None}
    cached=False
    if MD_SRC.get('pref')=='demo':
        result=_scan_entries(p,entries=())
        result.update(coverage,demo=True,errors=['DEMO analytics disabled'])
    elif not _DB_SCAN_LOCK.acquire(timeout=30):
        result=_scan_entries(p,entries=())
        result.update(coverage,errors=['Scanner busy — retry'])
    else:
        try:
            home=db_market_home()
            today=db_market_today()
            key=(str(home),today,db_equity_signature(home))
            hit=_DB_SCAN_CACHE
            if hit['key']==key and hit['value'] is not None and time.monotonic()-hit['at']<30 and not p.get('refresh'):
                snapshot=hit['value']
                cached=True
            else:
                snapshot=_db_scan_snapshot(home,today)
                if snapshot.get('eligible_symbols') and not snapshot['errors'] and key[2]==db_equity_signature(home):
                    hit.update(key=key,at=time.monotonic(),value=snapshot)
                else:
                    hit.update(key=None,value=None)
            result=scan_summary(snapshot['rows'],p,False,snapshot['errors'])
            result.update({k:snapshot.get(k) for k in ('universe_total','history_symbols','eligible_symbols','excluded_symbols','ambiguous_symbols','asof')})
            result=copy.deepcopy(result)
        finally:
            _DB_SCAN_LOCK.release()
    result['coverage_note']='Stored daily history only; stale or insufficient stocks omitted. Individual dates may differ.'
    result['source']='yahoo_local'
    result['cached']=cached
    result['elapsed_ms']=round((time.monotonic()-started)*1000)
    return result


def score_universe_quant(syms=None,include_fundamentals=True,delivery_map=None,data_override=None):
    if data_override is not None:
        return _score_universe_core(syms,include_fundamentals,delivery_map,data_override)
    db_refresh_universe()
    if MD_SRC.get('pref')=='demo':
        return {'ok':False,'demo_blocked':True,'rows':[],'message':'DEMO analytics disabled'}
    requested=list(dict.fromkeys(syms or [s for s,_ in UNIVERSE]))
    try:
        with _db_closing(db_market_open(db_market_home(),'gb_equity.db')) as c:
            first=(db_market_today()-_db_dt.timedelta(days=740)).isoformat()
            end=db_market_today().isoformat()
            available={s for s, in c.execute("""SELECT u.symbol FROM universe u WHERE u.active=1
                AND EXISTS(SELECT 1 FROM daily_bars b WHERE b.isin=u.isin AND b.source='yahoo' AND b.day>=? AND b.day<?)""",(first,end))}
    except (OSError,_db_sql.Error):
        available=set()
    covered=[s for s in requested if s in available]
    if not covered:
        return {'ok':False,'demo_blocked':False,'rows':[],'error':'No local equity histories for ranking','requested_symbols':len(requested),'history_symbols':0}
    key=(str(db_market_home()),db_market_today(),db_equity_signature(db_market_home()))
    global _DB_RANK_SIGNATURE
    with _AI_UNI_LOCK:
        if _DB_RANK_SIGNATURE!=key:
            _AI_UNI_CACHE.clear()
            _DB_RANK_SIGNATURE=key
    result=dict(_score_universe_core(covered,include_fundamentals,delivery_map,data_override))
    result.update(requested_symbols=len(requested),history_symbols=len(covered),source='yahoo_local')
    return result


def analyze_equity_full(sym,horizon='both',capital=500000,risk_pct=1.0,holding=None,data_override=None,include_fundamentals=True):
    db_refresh_universe()
    if data_override is None:
        rows,demo,err=md_daily('^NSEI')
        if demo or len(rows)<130:
            return {'ok':False,'symbol':sym,'demo_blocked':demo,'error':'Verified benchmark history insufficient','verdict':None}
    return _analyze_equity_core(sym,horizon,capital,risk_pct,holding,data_override,include_fundamentals)


def db_require_portfolio(hs,minimum=2):
    data={}
    for sym in {h['symbol'] for h in hs}:
        rows,demo,err=md_daily(sym)
        if demo or len(rows)<minimum: raise ValueError('Portfolio price unavailable: '+sym)
        data[sym]=rows
    return data


def db_require_aligned(data):
    # Legacy analytics sums arrays positionally. Reject mismatched dates until it is replaced.
    dates=[tuple(r[0]//86400 for r in rows[-250:]) for rows in data.values()]
    if dates and any(d!=dates[0] for d in dates[1:]):
        raise ValueError('Portfolio history dates differ; aligned analysis required')
    return dates[0] if dates else ()


def mkt_portfolio_analytics(uid):
    db_refresh_universe()
    hs=[h for h in STORE.list_holdings(uid) if (h.get('status') or 'OPEN')=='OPEN' and (h.get('qty') or 0)>0]
    dates=db_require_aligned(db_require_portfolio(hs))
    if dates:
        benchmark,demo,err=md_daily('^NSEI')
        if len(benchmark)>=len(dates) and tuple(r[0]//86400 for r in benchmark[-len(dates):])!=dates:
            raise ValueError('Portfolio benchmark dates differ; aligned analysis required')
    return _portfolio_analytics_core(uid)


def analyze_equity_portfolio_quant(uid,capital=None,data_override=None,holdings=None):
    db_refresh_universe()
    if data_override is None:
        hs=holdings if holdings is not None else [h for h in STORE.list_holdings(uid) if (h.get('status') or 'OPEN')=='OPEN' and (h.get('qty') or 0)>0 and (h.get('asset_type') or 'EQ')=='EQ']
        try:
            db_require_portfolio(hs,60)
            if hs:
                bench,demo,err=md_daily('^NSEI')
                if demo or len(bench)<130: raise ValueError('Verified benchmark history insufficient')
        except ValueError as exc: return {'ok':False,'demo_blocked':MD_SRC.get('pref')=='demo','error':str(exc)}
    return _analyze_portfolio_core(uid,capital,data_override,holdings)


def mkt_ai(b,key):
    if MD_SRC.get('pref')=='demo': return {'text':'DEMO analytics disabled','rule_based':True}
    sym=str(b.get('sym') or '').upper()
    if sym:
        rows,demo,err=md_daily(sym)
        if len(rows)<60: return {'text':'Verified local history insufficient: '+sym,'rule_based':True}
    elif not scan({}).get('total'):
        return {'text':'Verified local universe history unavailable','rule_based':True}
    return _market_ai_core(b,key)


def mkt_api(path,b,uid):
    if path=='universe': db_refresh_universe()
    if path=='source' and b.get('pref'):
        with _AI_UNI_LOCK: _AI_UNI_CACHE.clear()
    result=_market_api_dispatch(path,b,uid)
    if path=='source': result['database_first']=True
    return result
