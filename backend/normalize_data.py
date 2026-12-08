"""Offline normalization of existing Yahoo and NSE archives; never fetches data."""
import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import sqlite3
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
from pathlib import Path

HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
STATEMENTS = ('income_stmt', 'balance_sheet', 'cashflow')
INFO = {'marketCap':'market_cap', 'trailingPE':'pe', 'priceToBook':'pb',
        'returnOnEquity':'roe_fraction', 'debtToEquity':'debt_equity_percent',
        'profitMargins':'profit_margin_fraction', 'trailingEps':'eps',
        'heldPercentInstitutions':'institution_fraction', 'heldPercentInsiders':'insider_fraction'}
SCHEMA = '''CREATE TABLE IF NOT EXISTS facts (
 source TEXT, isin TEXT, dataset TEXT, period TEXT, observed_at TEXT,
 metric TEXT, context TEXT, value REAL NOT NULL, unit TEXT, published_day TEXT,
 version TEXT, PRIMARY KEY(source,isin,dataset,period,metric,context,version));
CREATE INDEX IF NOT EXISTS facts_lookup ON facts(isin,dataset,metric,observed_at,period);
CREATE TABLE IF NOT EXISTS normalized_inputs (
 source TEXT, input_id TEXT, digest TEXT, status TEXT, detail TEXT,
 PRIMARY KEY(source,input_id));
CREATE TABLE IF NOT EXISTS statement_filing_dates (
 isin TEXT NOT NULL, period TEXT NOT NULL, frequency TEXT NOT NULL, published_day TEXT NOT NULL,
 fetched_at TEXT NOT NULL, digest TEXT NOT NULL, source_url TEXT NOT NULL, raw_json TEXT NOT NULL,
 PRIMARY KEY(digest,raw_json));
CREATE INDEX IF NOT EXISTS filing_lookup ON statement_filing_dates(isin,frequency,period);'''


def connect(path):
    c = sqlite3.connect(path, timeout=60)
    c.executescript(SCHEMA)
    return c


def num(x):
    if isinstance(x, bool): return None
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError): return None


def day(x):
    return dt.date.fromisoformat(str(x)[:10]).isoformat()


def import_result_filings(c, raw, source, fetched_at):
    """Archive official NSE result announcements, retaining the exact response hash and row."""
    from reference_ingest import source_url, MAX_BYTES
    source_url(source, 'NSE')
    if urlsplit(source).path != '/api/corporates-financial-results' or len(raw) > MAX_BYTES:
        raise ValueError('official NSE corporate financial results response required')
    observed = dt.datetime.fromisoformat(fetched_at)
    if observed.tzinfo is None or observed > dt.datetime.now(dt.timezone.utc):
        raise ValueError('invalid retrieval time')
    digest = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw)
    if not isinstance(data, list) or not data:
        raise ValueError('empty or malformed results response')
    rows = []
    for item in data:
        frequency = {'Annual':'annual', 'Quarterly':'quarterly'}.get(item['period'])
        if frequency is None or item.get('broadCastDate') in (None, '', '-'):
            continue
        isin = item['isin']
        if not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]', isin):
            raise ValueError('invalid filing ISIN')
        period = dt.datetime.strptime(item['toDate'], '%d-%b-%Y').date()
        start = dt.datetime.strptime(item['fromDate'], '%d-%b-%Y').date()
        # Results labelled quarterly can also contain cumulative YTD figures.
        lo, hi = (80,100) if frequency == 'quarterly' else (350,380)
        if not lo <= (period-start).days <= hi:
            continue
        broadcast = dt.datetime.strptime(item['broadCastDate'], '%d-%b-%Y %H:%M:%S').replace(tzinfo=ZoneInfo('Asia/Kolkata'))
        if broadcast.date() < period or broadcast > observed:
            raise ValueError('invalid result announcement date')
        rows.append((isin,period.isoformat(),frequency,broadcast.date().isoformat(),
                     observed.astimezone(dt.timezone.utc).isoformat(),digest,source,
                     json.dumps(item,ensure_ascii=False,sort_keys=True)))
    with c:
        c.executemany('INSERT OR IGNORE INTO statement_filing_dates VALUES (?,?,?,?,?,?,?,?)', rows)
    return len(rows)


def filing_evidence(c, isin, dataset):
    frequency = 'quarterly' if dataset.startswith('quarterly_') else 'annual'
    grouped = {}
    for period, published, fetched, digest in c.execute(
        'SELECT period,published_day,fetched_at,digest FROM statement_filing_dates '
        'WHERE isin=? AND frequency=? ORDER BY period,fetched_at,digest', (isin,frequency)
    ):
        grouped.setdefault(period, []).append((published,fetched,digest))
    # No statement scope in Yahoo. Qualify only when every retained matching
    # report (including amendments and standalone/consolidated) agrees on the date.
    return {period: (rows[0][0], max(r[1] for r in rows), sorted({r[2] for r in rows}))
            for period,rows in grouped.items() if len({r[0] for r in rows}) == 1}


def financial_rows(isin, dataset, observed, raw, version, *, filings=None, currency=None):
    payload = json.loads(raw)
    if dataset == 'info':
        if not isinstance(payload, dict): raise ValueError('invalid info')
        for key, metric in INFO.items():
            v = num(payload.get(key))
            if v is not None:
                yield ('yahoo',isin,dataset,day(observed),observed,metric,'',v,None,None,version)
        return
    if dataset.removeprefix('quarterly_') not in STATEMENTS: return
    labels, periods, values = (payload[k] for k in ('index','columns','data'))
    if len(labels) != len(values) or len(set(labels)) != len(labels):
        raise ValueError('invalid statement rows')
    dates = [day(p) for p in periods]
    if len(set(dates)) != len(dates): raise ValueError('duplicate periods')
    for metric, row in zip(labels,values):
        if not isinstance(metric,str) or len(row)!=len(dates): raise ValueError('invalid statement shape')
        for period, x in zip(dates,row):
            v = num(x)
            if v is not None and period <= day(observed):
                unit = ('shares' if metric in ('Ordinary Shares Number','Share Issued','Basic Average Shares','Diluted Average Shares')
                        else currency if metric in ('Net Income Common Stockholders','Common Stock Equity','Total Debt',
                             'Cash And Cash Equivalents','EBITDA','Common Stock Dividend Paid') else None)
                evidence = (filings or {}).get(period)
                if evidence is None:
                    yield ('yahoo',isin,dataset,period,observed,metric,'',v,unit,None,version)
                    continue
                published, retrieved, hashes = evidence
                available = max(dt.datetime.fromisoformat(observed),dt.datetime.fromisoformat(retrieved))
                linked_version = hashlib.sha256(json.dumps([version,hashes]).encode()).hexdigest()
                yield ('yahoo',isin,dataset,period,available.isoformat(),metric,'',v,unit,published,linked_version)


def ownership_rows(filing, version):
    key, isin, period, published, promoter, public, observed, compressed = filing
    for metric,x in [('promoter_pct',promoter),('public_pct',public)]:
        v=num(x)
        if v is not None and 0 <= v <= 100:
            yield ('nse',isin,'ownership',period,observed,metric,'',v,'percent',published,version)
    if not compressed: return
    data=json.loads(gzip.decompress(compressed))
    for fact in data['facts']:
        v=num(fact.get('value'))
        if v is None: continue
        ref=fact['context']
        context=data['contexts'].get(ref)
        if not context: continue
        root=ET.fromstring(context)
        instants=[e.text for e in root.iter() if e.tag.rsplit('}',1)[-1]=='instant']
        if instants != [period]: continue
        # Preserve exact XBRL fact and context; do not guess aggregate FII/DII or unit scales.
        yield ('nse',isin,'ownership_xbrl',period,observed,fact['tag'],context,v,fact.get('unit'),published,version)


def store(c, source, identity, digest, rows):
    old=c.execute('SELECT digest,status FROM normalized_inputs WHERE source=? AND input_id=?',(source,identity)).fetchone()
    if old == (digest,'ok'): return False
    try:
        values=list(rows)
        # Conflicting duplicate facts within a filing are not resolved arbitrarily.
        unique={}
        for row in values:
            k=row[:3]+(row[3],row[5],row[6],row[10])
            if k in unique and unique[k]!=row: raise ValueError('conflicting duplicate fact')
            unique[k]=row
        with c:
            for row in unique.values():
                # The canonical financial store keys a scalar by its observed
                # time, not by the digest of its enclosing source document.
                # Downloading the XBRL for an existing ownership filing can
                # change the document digest without changing the scalar.
                # Retain the first exact observation/version; never introduce
                # another version at the same observation time or hide a
                # conflicting value via INSERT OR IGNORE.
                existing=c.execute("""SELECT value,unit,published_day FROM facts
                    WHERE source=? AND isin=? AND dataset=? AND period=?
                      AND metric=? AND context=? AND observed_at=?""",
                    (*row[:4],row[5],row[6],row[4])).fetchall()
                if existing:
                    if any(tuple(x)!=tuple(row[7:10]) for x in existing):
                        raise ValueError('conflicting retained financial observation')
                    continue
                c.execute('INSERT INTO facts VALUES (?,?,?,?,?,?,?,?,?,?,?)',row)
            c.execute('INSERT OR REPLACE INTO normalized_inputs VALUES (?,?,?,?,?)',(source,identity,digest,'ok',str(len(unique))))
        return True
    except Exception as exc:
        with c: c.execute('INSERT OR REPLACE INTO normalized_inputs VALUES (?,?,?,?,?)',(source,identity,digest,'error',type(exc).__name__))
        return False


def asof(c, isin, dataset, cutoff):
    # Conservative observation-time PIT: even old filings acquired today cannot be used yesterday.
    return c.execute('''SELECT metric,period,value,unit,observed_at FROM facts f
        WHERE isin=? AND dataset=? AND substr(observed_at,1,10) < ?
          AND (published_day IS NULL OR published_day < ?)
          AND NOT EXISTS (SELECT 1 FROM facts n WHERE n.isin=f.isin AND n.dataset=f.dataset
            AND n.metric=f.metric AND n.period=f.period AND n.context=f.context
            AND n.source=f.source AND substr(n.observed_at,1,10) < ?
            AND (n.published_day IS NULL OR n.published_day < ?)
            AND n.observed_at>f.observed_at) ORDER BY period,metric''',
        (isin,dataset,cutoff,cutoff,cutoff,cutoff)).fetchall()


def normalize(c, home):
    p=home/'gb_equity.db'
    if p.is_file():
        with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as src:
            for isin,dataset,observed,source,payload in src.execute('SELECT isin,dataset,fetched_at,source,payload FROM snapshots'):
                if source!='yahoo' or (dataset!='info' and dataset.removeprefix('quarterly_') not in STATEMENTS): continue
                digest=hashlib.sha256((observed+payload).encode()).hexdigest()
                identity=json.dumps([isin,dataset,observed[:10]])
                filings = filing_evidence(c,isin,dataset) if dataset != 'info' else {}
                # Currency is evidence from this issuer's archived Yahoo info on the same
                # acquisition day, observed no later than the statement; never infer from listing.
                info = src.execute("SELECT payload FROM snapshots WHERE isin=? AND source='yahoo' "
                                   "AND dataset='info' AND substr(fetched_at,1,10)=? AND fetched_at<=? "
                                   "ORDER BY fetched_at DESC LIMIT 1",(isin,observed[:10],observed)).fetchone()
                currency = json.loads(info[0]).get('financialCurrency') if info else None
                if not isinstance(currency,str) or not re.fullmatch('[A-Z]{3}',currency):
                    currency = None
                version = hashlib.sha256(json.dumps([digest,currency]).encode()).hexdigest() if currency else digest
                aggregate = hashlib.sha256(json.dumps([version,filings],sort_keys=True).encode()).hexdigest()
                store(c,'yahoo',identity,aggregate,financial_rows(isin,dataset,observed,payload,version,
                                                                   filings=filings,currency=currency))
    p=home/'gb_shareholding.db'
    if p.is_file():
        with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as src:
            for row in src.execute('SELECT id,isin,period,published_day,promoter,public,observed_at,facts_gzip FROM shp_filings'):
                digest=hashlib.sha256(json.dumps(row[:-1]).encode()+(row[-1] or b'')).hexdigest()
                store(c,'nse',row[0],digest,ownership_rows(row,digest))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['sync','status','filings'])
    p.add_argument('--file',type=Path)
    p.add_argument('--source')
    p.add_argument('--fetched-at')
    a=p.parse_args()
    HOME.mkdir(parents=True,exist_ok=True)
    c=connect(HOME/'gb_normalized.db')
    try:
        if a.command=='filings':
            if not (a.file and a.source and a.fetched_at):
                p.error('filings requires --file, --source and --fetched-at')
            from reference_ingest import read_file
            print('Reviewed result filings:',import_result_filings(c,read_file(a.file),a.source,a.fetched_at))
        if a.command in ('filings','sync'): normalize(c,HOME.resolve())
        print(c.execute('SELECT source,status,count(*) FROM normalized_inputs GROUP BY source,status').fetchall())
        print(c.execute('SELECT dataset,count(*) FROM facts GROUP BY dataset').fetchall())
    finally: c.close()

if __name__=='__main__': main()
