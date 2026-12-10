"""NSE quarterly filings: versioned metadata and compressed XBRL facts."""
import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
BASE = 'https://www.nseindia.com'
PAGE = '/companies-listing/corporate-filings-shareholding-pattern'
MAX_XML = 8 * 1024 * 1024
MAX_INDEX_ROWS = 2000
MAX_XML_FACTS = 100000
RESERVE = 5_000_000_000
IST = ZoneInfo('Asia/Kolkata')


def connect(path):
    c = sqlite3.connect(path, timeout=60)
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS shp_filings (
        id TEXT PRIMARY KEY, isin TEXT NOT NULL, symbol TEXT NOT NULL,
        period TEXT NOT NULL, published_day TEXT, promoter REAL, public REAL,
        url TEXT, metadata TEXT NOT NULL, observed_at TEXT NOT NULL,
        xml_gzip BLOB, facts_gzip BLOB, status TEXT NOT NULL, attempts INTEGER DEFAULT 0,
        retry_after INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS shp_period ON shp_filings(isin,period,published_day);
    CREATE TABLE IF NOT EXISTS shp_sync (
        isin TEXT PRIMARY KEY, checked INTEGER NOT NULL, status TEXT NOT NULL);''')
    return c


def day(value):
    if not isinstance(value,str):
        return None
    value=value.strip()
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?)?',value):
        try:
            stamp=dt.datetime.fromisoformat(value)
            return (stamp.astimezone(IST) if stamp.tzinfo is not None else stamp).date().isoformat()
        except (ValueError,OverflowError):
            return None
    for fmt in ('%d-%b-%Y','%d-%b-%Y %H:%M:%S','%d-%m-%Y','%d-%m-%Y %H:%M:%S'):
        try: return dt.datetime.strptime(value,fmt).date().isoformat()
        except ValueError: pass
    return None


def pct(value):
    try:
        x = float(str(value).strip().rstrip('%'))
        return x if 0 <= x <= 100 else None
    except (ValueError, TypeError): return None


def safe_url(url):
    if (not isinstance(url,str) or not 1<=len(url)<=2048 or
            any(ch.isspace() or ord(ch)<32 or ord(ch)==127 for ch in url)
            or any(ch in url for ch in ('?', '#', '\\'))):
        return False
    try:
        u=urlsplit(url)
    except ValueError:
        return False
    return (u.scheme=='https' and u.netloc.lower() in ('nsearchives.nseindia.com','archives.nseindia.com')
            and u.path.lower().endswith('.xml'))


def save_index(c, isin, symbol, payload, stamp):
    if (not isinstance(isin,str) or not re.fullmatch(r'[A-Z0-9]{12}',isin) or
            not isinstance(symbol,str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9&._-]{0,39}',symbol)):
        raise ValueError('invalid requested instrument')
    if not isinstance(payload,list) or len(payload)>MAX_INDEX_ROWS:
        raise ValueError('unexpected or oversized NSE response')
    try:
        observed=dt.datetime.fromisoformat(stamp)
        if observed.utcoffset() is None:
            raise ValueError('missing offset')
        observed_day=observed.astimezone(IST).date().isoformat()
    except (TypeError,ValueError,OverflowError) as exc:
        raise ValueError('timezone-aware filing observation required') from exc
    prepared = []
    for row in payload:
        if not isinstance(row,dict): raise ValueError('invalid filing')
        if row.get('symbol') != symbol or (row.get('isin') and row['isin'] != isin):
            raise ValueError('instrument mismatch')
        period = day(row.get('date'))
        if not period or period>observed_day: raise ValueError('invalid reporting period')
        # Never substitute quarter end or original submission for an unknown revision date.
        raw_day=row.get('broadcastDate')
        published=None if raw_day is None or (isinstance(raw_day,str) and raw_day.strip() in ('','-')) else day(raw_day)
        if published is None and raw_day is not None and (not isinstance(raw_day,str) or raw_day.strip() not in ('','-')):
            raise ValueError('invalid filing publication date')
        if published is not None and not period<=published<=observed_day:
            raise ValueError('publication outside filing chronology')
        candidate=row.get('xbrl')
        url=candidate if safe_url(candidate) else None
        raw = json.dumps(row,sort_keys=True,ensure_ascii=False,allow_nan=False)
        if len(raw.encode('utf-8'))>65536:raise ValueError('oversized filing metadata')
        key = hashlib.sha256((isin+raw).encode()).hexdigest()
        prepared.append((key,isin,symbol,period,published,pct(row.get('pr_and_prgrp')),
                         pct(row.get('public_val')),url,raw,stamp,'pending' if url else 'no_xml'))
    with c:
        c.executemany('''INSERT OR IGNORE INTO shp_filings
            (id,isin,symbol,period,published_day,promoter,public,url,metadata,observed_at,status)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)''',prepared)
    return len(prepared)


def parse_xml(raw):
    if not isinstance(raw,bytes) or len(raw)>MAX_XML:
        raise ValueError('unsafe XML')
    content=raw.decode('utf-8-sig')
    upper=content.upper()
    if '<!DOCTYPE' in upper or '<!ENTITY' in upper:
        raise ValueError('unsafe XML')
    root = ET.fromstring(content)
    local = lambda tag: tag.rsplit('}',1)[-1]
    if local(root.tag) != 'xbrl': raise ValueError('not an XBRL instance')
    contexts = {}
    for e in root:
        if local(e.tag)=='context' and e.get('id'):
            key=e.get('id')
            if key in contexts:raise ValueError('duplicate XBRL context')
            contexts[key] = ET.tostring(e,encoding='unicode')
    facts = []
    for e in root:
        ref = e.get('contextRef')
        if ref and ref in contexts:
            facts.append({'tag':e.tag,'context':ref,'unit':e.get('unitRef'),
                          'decimals':e.get('decimals'),'value':e.text})
            if len(facts)>MAX_XML_FACTS:raise ValueError('XBRL fact limit')
    if not facts: raise ValueError('no XBRL facts')
    return gzip.compress(json.dumps({'contexts':contexts,'facts':facts},ensure_ascii=False).encode(),mtime=0)


def session():
    import requests
    s = requests.Session()
    s.headers.update({'User-Agent':'GreenBull research data client/1.0','Referer':BASE+PAGE})
    r = s.get(BASE+PAGE,timeout=30)
    r.raise_for_status()
    return s


def download(s,url):
    if not safe_url(url): raise ValueError('untrusted archive URL')
    with s.get(url,timeout=(10,60),stream=True,allow_redirects=False) as r:
        if r.status_code != 200: raise ValueError('archive response not OK')
        data = bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>MAX_XML: raise ValueError('archive exceeds size limit')
    return bytes(data)


def run_xml(c, fetch, limit=100, space=lambda: True, delay=1):
    if type(limit) is not int or not 1<=limit<=1000:raise ValueError('filing limit must be 1–1000')
    for key,url,attempts,prior_status in c.execute('''SELECT id,url,attempts,status FROM shp_filings
        WHERE status IN ('pending','error') AND retry_after<=?
        ORDER BY attempts,period DESC,id LIMIT ?''',(int(time.time()),limit)).fetchall():
        if not space(): break
        try:
            if not safe_url(url):raise ValueError('untrusted archive URL')
            raw = fetch(url)
            facts = parse_xml(raw)
            original=gzip.compress(raw,mtime=0)
        except InterruptedError:
            raise
        except (ValueError,ET.ParseError,OSError):
            with c:
                c.execute("""UPDATE shp_filings SET status='error',attempts=attempts+1,retry_after=?
                             WHERE id=? AND attempts=? AND status=?""",
                          (int(time.time())+min(86400,60*2**min(attempts,10)),key,attempts,prior_status))
        else:
            if not space():break
            with c:
                c.execute("""UPDATE shp_filings SET xml_gzip=?,facts_gzip=?,status='stored',
                           attempts=attempts+1,retry_after=0 WHERE id=? AND attempts=? AND status=?""",
                          (original,facts,key,attempts,prior_status))
        if delay: time.sleep(delay)


def main():
    import fcntl
    p = argparse.ArgumentParser()
    p.add_argument('command',choices=['sync','status'])
    p.add_argument('--limit',type=int,default=30)
    p.add_argument('--xml-limit',type=int,default=100)
    a = p.parse_args()
    if min(a.limit,a.xml_limit)<1 or a.xml_limit>1000: p.error('positive limits required; XML limit at most 1000')
    HOME.mkdir(parents=True,exist_ok=True)
    with open(HOME/'.shp.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        c = connect(HOME/'gb_shareholding.db')
        try:
            if a.command=='sync':
                if not (HOME/'gb_equity.db').is_file(): p.error('initialize equity universe first')
                with sqlite3.connect(HOME/'gb_equity.db') as equity:
                    universe = equity.execute('SELECT isin,symbol FROM universe WHERE active=1').fetchall()
                state = dict(c.execute('SELECT isin,checked FROM shp_sync'))
                due = sorted(universe,key=lambda x: (state.get(x[0],0),x[1]))
                s = session()
                try:
                    for isin,symbol in due[:a.limit]:
                        if not shutil.disk_usage(HOME).free>=RESERVE: break
                        if time.time()-state.get(isin,0)<86400: continue
                        status = 'ok'
                        try:
                            r=s.get(BASE+'/api/corporate-share-holdings-master',params={'index':'equities','symbol':symbol},timeout=30)
                            if r.status_code in (401,403,429): break
                            r.raise_for_status()
                            if not save_index(c,isin,symbol,r.json(),dt.datetime.now(IST).isoformat()): status='empty'
                        except Exception: status='error'
                        with c: c.execute('INSERT OR REPLACE INTO shp_sync VALUES (?,?,?)',(isin,int(time.time()),status))
                        time.sleep(1)
                    run_xml(c,lambda url:download(s,url),a.xml_limit,lambda:shutil.disk_usage(HOME).free>=RESERVE)
                finally: s.close()
            print(c.execute('SELECT status,count(*) FROM shp_filings GROUP BY status').fetchall())
        finally: c.close()


if __name__=='__main__': main()
