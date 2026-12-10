"""Offline normalization of existing Yahoo and NSE archives; never fetches data."""
import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path

HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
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
 PRIMARY KEY(source,input_id));'''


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


def _acquisition_local(value):
    if not isinstance(value,str):raise ValueError("invalid acquisition timestamp")
    stamp=dt.datetime.fromisoformat(value)
    return stamp.astimezone(IST) if stamp.utcoffset() is not None else stamp.replace(tzinfo=IST)


def _acquisition_key(value):
    # Existing archives retain the original time string; compare an IST
    # projection only. Malformed legacy receipts remain unavailable.
    try:return _acquisition_local(value).isoformat(timespec="microseconds")
    except (ValueError,OverflowError):return None


def filing_day(value):
    """Parse a source-reported date or timestamp, never a period/fetch fallback."""
    if not isinstance(value,str): raise ValueError('invalid filing date')
    value=value.strip()
    try:
        return dt.date.fromisoformat(value).isoformat()
    except ValueError:
        pass
    try:
        stamp=dt.datetime.fromisoformat(value)
        if stamp.tzinfo is not None:
            stamp=stamp.astimezone(IST)
        return stamp.date().isoformat()
    except ValueError:
        pass
    for fmt in ('%d-%b-%Y %H:%M:%S','%d-%b-%Y'):
        try: return dt.datetime.strptime(value,fmt).date().isoformat()
        except ValueError: pass
    raise ValueError('invalid filing date')


def statement_publications(payload, isin, dataset, dates, observed):
    # Optional source evidence attached to this exact statement snapshot:
    # filings=[{"period": "YYYY-MM-DD", "broadcastDate": <source value>}].
    # Never join an unrelated announcement or another revision by period alone.
    filings=payload.get('filings',[])
    if not isinstance(filings,list): raise ValueError('invalid statement filings')
    published={}
    for record in filings:
        if not isinstance(record,dict): raise ValueError('invalid statement filing')
        if record.get('isin',isin)!=isin or record.get('dataset',dataset)!=dataset:
            raise ValueError('mismatched statement filing')
        period=filing_day(record.get('period'))
        if period not in dates: raise ValueError('unmatched statement filing period')
        # Dissemination date takes precedence over submission date when supplied.
        raw=next((record[k] for k in ('broadcastDate','published_day','filingDate')
                  if record.get(k) not in (None,'')),None)
        if raw is None: continue
        date=filing_day(raw)
        if not period <= date <= _acquisition_local(observed).date().isoformat(): raise ValueError('filing outside observation bounds')
        if period in published and published[period]!=date:
            raise ValueError('ambiguous statement filing revision')
        published[period]=date
    return published


def financial_rows(isin, dataset, observed, raw, version):
    payload = json.loads(raw)
    acquired=_acquisition_local(observed).date().isoformat()
    if dataset == 'info':
        if not isinstance(payload, dict): raise ValueError('invalid info')
        for key, metric in INFO.items():
            v = num(payload.get(key))
            if v is not None:
                yield ('yahoo',isin,dataset,acquired,observed,metric,'',v,None,None,version)
        return
    if dataset.removeprefix('quarterly_') not in STATEMENTS: return
    labels, periods, values = (payload[k] for k in ('index','columns','data'))
    if len(labels) != len(values) or len(set(labels)) != len(labels):
        raise ValueError('invalid statement rows')
    dates = [day(p) for p in periods]
    if len(set(dates)) != len(dates): raise ValueError('duplicate periods')
    published=statement_publications(payload,isin,dataset,dates,observed)
    for metric, row in zip(labels,values):
        if not isinstance(metric,str) or len(row)!=len(dates): raise ValueError('invalid statement shape')
        for period, x in zip(dates,row):
            v = num(x)
            if v is not None and period <= acquired:
                yield ('yahoo',isin,dataset,period,observed,metric,'',v,None,published.get(period),version)


def ownership_rows(filing, version):
    key, isin, period, published, promoter, public, observed, compressed = filing
    period=filing_day(period)
    published=filing_day(published) if published not in (None,"","-") else None
    acquired=_acquisition_local(observed).date().isoformat()
    if period>acquired or published is not None and not period<=published<=acquired:
        raise ValueError('ownership filing outside observation bounds')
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
            detail=str(len(unique))
            statements=[r for r in unique.values() if r[2].removeprefix('quarterly_') in STATEMENTS]
            if statements:
                # NULL is the explicit unknown date in the DATE-compatible archive.
                detail+=f'; publication_unknown={sum(r[9] is None for r in statements)}'
            c.execute('INSERT OR REPLACE INTO normalized_inputs VALUES (?,?,?,?,?)',(source,identity,digest,'ok',detail))
        return True
    except Exception as exc:
        with c: c.execute('INSERT OR REPLACE INTO normalized_inputs VALUES (?,?,?,?,?)',(source,identity,digest,'error',type(exc).__name__))
        return False


def asof(c, isin, dataset, cutoff):
    # Conservative observation-time PIT: even old filings acquired today cannot be used yesterday.
    # Unknown statement publication is ineligible and cannot shadow a verified revision.
    c.create_function("gb_acquisition_key",1,_acquisition_key,deterministic=True)
    return c.execute('''SELECT metric,period,value,unit,observed_at FROM facts f
        WHERE isin=? AND dataset=? AND substr(gb_acquisition_key(f.observed_at),1,10) < ?
          AND (published_day < ? OR (published_day IS NULL AND dataset IN ('info','ownership','ownership_xbrl')))
          AND NOT EXISTS (SELECT 1 FROM facts n WHERE n.isin=f.isin AND n.dataset=f.dataset
            AND n.metric=f.metric AND n.period=f.period AND n.context=f.context
            AND n.source=f.source AND substr(gb_acquisition_key(n.observed_at),1,10) < ?
            AND (n.published_day < ? OR (n.published_day IS NULL AND n.dataset IN ('info','ownership','ownership_xbrl')))
            AND gb_acquisition_key(n.observed_at)>gb_acquisition_key(f.observed_at)) ORDER BY period,metric''',
        (isin,dataset,cutoff,cutoff,cutoff,cutoff)).fetchall()


def normalize(c, home):
    p=home/'gb_equity.db'
    if p.is_file():
        with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as src:
            for isin,dataset,observed,source,payload in src.execute('SELECT isin,dataset,fetched_at,source,payload FROM snapshots'):
                if source!='yahoo' or (dataset!='info' and dataset.removeprefix('quarterly_') not in STATEMENTS): continue
                digest=hashlib.sha256((observed+payload).encode()).hexdigest()
                identity=json.dumps([isin,dataset,observed[:10]])
                store(c,'yahoo',identity,digest,financial_rows(isin,dataset,observed,payload,digest))
    p=home/'gb_shareholding.db'
    if p.is_file():
        with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as src:
            for row in src.execute('SELECT id,isin,period,published_day,promoter,public,observed_at,facts_gzip FROM shp_filings'):
                digest=hashlib.sha256(json.dumps(row[:-1]).encode()+(row[-1] or b'')).hexdigest()
                store(c,'nse',row[0],digest,ownership_rows(row,digest))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['sync','status'])
    a=p.parse_args()
    HOME.mkdir(parents=True,exist_ok=True)
    c=connect(HOME/'gb_normalized.db')
    try:
        if a.command=='sync': normalize(c,HOME.resolve())
        print(c.execute('SELECT source,status,count(*) FROM normalized_inputs GROUP BY source,status').fetchall())
        print(c.execute('SELECT dataset,count(*) FROM facts GROUP BY dataset').fetchall())
        print('publication_unknown',c.execute("SELECT dataset,count(*) FROM facts WHERE source='yahoo' AND dataset<>'info' AND published_day IS NULL GROUP BY dataset").fetchall())
    finally: c.close()

if __name__=='__main__': main()
