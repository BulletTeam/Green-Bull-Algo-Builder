"""Build a storage-conscious Dhan download manifest from its detailed CSV.
Only market-data requests; no credentials or trading operations.
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

URL = 'https://images.dhan.co/api-data/api-scrip-master-detailed.csv'
HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
INDEX_NAMES = {('NSE', 'NIFTY'), ('NSE', 'NIFTY50'), ('NSE', 'BANKNIFTY'),
               ('NSE', 'NIFTYBANK'), ('NSE', 'FINNIFTY'),
               ('NSE', 'NIFTYFINANCIALSERVICES'), ('BSE', 'SENSEX')}
REQUIRED = {'EXCH_ID', 'SECURITY_ID', 'INSTRUMENT', 'ISIN', 'SYMBOL_NAME',
            'UNDERLYING_SECURITY_ID', 'UNDERLYING_SYMBOL', 'SM_EXPIRY_DATE', 'EXPIRY_FLAG'}


def norm(value):
    return ''.join(c for c in value.upper() if c.isalnum())


def valid_security_id(sid):
    return isinstance(sid,str) and 1<=len(sid)<=20 and sid.isascii() and sid.isdecimal() and int(sid)>0


def parse(text):
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not REQUIRED <= set(reader.fieldnames or []):
        raise ValueError('Dhan master headers missing')
    return [{k: (v or '').strip() for k, v in row.items() if k is not None}
            for row in reader]


def build(rows, equities, today, start, stock_options=False, band=3):
    if not 0 <= band <= 3 or start > today:
        raise ValueError('invalid band or date')
    bases = {}
    for row in rows:
        ex, sid, kind = (row[k] for k in ('EXCH_ID', 'SECURITY_ID', 'INSTRUMENT'))
        if not sid.isdigit():
            continue
        if kind == 'INDEX' and (ex, norm(row['SYMBOL_NAME'])) in INDEX_NAMES:
            bases[(ex, sid)] = row
        elif kind == 'EQUITY' and ex == 'NSE' and row['ISIN'] in equities:
            # Reject alternate series with a conflicting symbol.
            if row['SYMBOL_NAME'] == equities[row['ISIN']] and row.get('SERIES', 'EQ') == 'EQ':
                bases[(ex, sid)] = row
    if not any(r['INSTRUMENT'] == 'INDEX' for r in bases.values()):
        raise ValueError('no configured index matched; inspect master')
    # Dhan FNO security IDs must not refer to competing contracts in the same
    # exchange segment. Check before filtering eligible underlying rows, so a
    # contradictory unselected row cannot silently validate a selected future.
    contracts = {}
    for row in rows:
        ex,sid,kind = (row[k] for k in ('EXCH_ID','SECURITY_ID','INSTRUMENT'))
        if ex in ('NSE','BSE') and kind in ('OPTIDX','OPTSTK','FUTIDX','FUTSTK') and valid_security_id(sid):
            signature = (sid,kind,row['UNDERLYING_SECURITY_ID'],norm(row['UNDERLYING_SYMBOL']),
                         row['SM_EXPIRY_DATE'][:10],row['SYMBOL_NAME'])
            contracts.setdefault((ex,int(sid)),set()).add(signature)
    manifest, eligible, option_flags, rejected = [], set(), set(), 0
    def add(endpoint, spec, first=start, end=None):
        item = {'endpoint': endpoint, 'spec': spec, 'start': first.isoformat()}
        if end is not None:
            item['end'] = end.isoformat()
        manifest.append(item)
    for row in rows:
        kind, ex, sid = (row[k] for k in ('INSTRUMENT', 'EXCH_ID', 'SECURITY_ID'))
        if kind not in ('OPTIDX', 'OPTSTK', 'FUTIDX', 'FUTSTK') or ex not in ('NSE', 'BSE'):
            continue
        if kind.startswith('FUT') and (not valid_security_id(sid) or len(contracts[(ex,int(sid))])!=1):
            rejected += 1
            continue
        key = (ex, row['UNDERLYING_SECURITY_ID'])
        base = bases.get(key)
        if base is None:
            continue
        if norm(row['UNDERLYING_SYMBOL']) != norm(base['SYMBOL_NAME']):
            rejected += 1
            continue
        if (kind.endswith('IDX')) != (base['INSTRUMENT'] == 'INDEX'):
            rejected += 1
            continue
        eligible.add(key)
        if kind.startswith('OPT'):
            flag = {'M': 'MONTH', 'W': 'WEEK'}.get(row['EXPIRY_FLAG'])
            if flag:
                option_flags.add((key, flag))
        else:
            try:
                expiry = dt.date.fromisoformat(row['SM_EXPIRY_DATE'][:10])
            except ValueError:
                rejected += 1
                continue
            if expiry >= today:
                # Start with recent history; actual contract inception may be later.
                first = max(start, today - dt.timedelta(days=90))
                add('intraday', {'securityId': sid, 'exchangeSegment': ex+'_FNO',
                                 'instrument': kind, 'interval': '1', 'oi': True},
                    first, expiry + dt.timedelta(days=1))
    for key, row in sorted(bases.items()):
        ex, sid = key
        index = row['INSTRUMENT'] == 'INDEX'
        if index or key in eligible:
            add('intraday', {'securityId': sid, 'exchangeSegment': 'IDX_I' if index else 'NSE_EQ',
                             'instrument': row['INSTRUMENT'], 'interval': '1' if index else '15', 'oi': False})
    for (ex, sid), flag in sorted(option_flags):
        index = bases[(ex, sid)]['INSTRUMENT'] == 'INDEX'
        if not index and not stock_options:
            continue
        for strike in range(-band, band+1):
            for side in ('CALL', 'PUT'):
                add('rollingoption', {'securityId': int(sid), 'exchangeSegment': ex+'_FNO',
                    'instrument': 'OPTIDX' if index else 'OPTSTK', 'interval': '1' if index else '15',
                    'expiryFlag': flag, 'expiryCode': 1, 'strike': 'ATM' if not strike else f'ATM{strike:+d}',
                    'drvOptionType': side})
    # Unique API spec, independent of CSV row order.
    unique = {json.dumps(x['spec'], sort_keys=True): x for x in manifest}
    return list(unique.values()), {'matched_equities': sum(r['INSTRUMENT']=='EQUITY' for r in bases.values()),
                                   'eligible_underlyings': len(eligible), 'rejected_derivatives': rejected}


def preserve_starts(new, old):
    # The request digest deliberately excludes dates; an expiry change on a
    # retained provider security ID would merge distinct futures histories.
    # Reject the refresh before touching the previous durable manifest.
    futures = {}
    for item in [*old,*new]:
        spec = item['spec']
        if spec.get('instrument') not in ('FUTIDX','FUTSTK'):
            continue
        sid = str(spec['securityId'])
        if not valid_security_id(sid) or not item.get('end'):
            raise ValueError('conflicting future identity or unknown expiry')
        key = (spec['exchangeSegment'],int(sid))
        value = (spec['instrument'],item['end'])
        if key in futures and futures[key]!=value:
            raise ValueError('conflicting future contract expiry or kind')
        futures[key] = value
    previous = {}
    for item in old:
        key = json.dumps(item['spec'], sort_keys=True)
        if key not in previous or item['start']<previous[key]['start']:
            previous[key] = item
    for item in new:
        match = previous.get(json.dumps(item['spec'], sort_keys=True))
        if match:
            item['start'] = min(item['start'], match['start'])
    return new


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--start', required=True, type=dt.date.fromisoformat)
    p.add_argument('--stock-options', action='store_true')
    p.add_argument('--band', type=int, default=3)
    p.add_argument('--csv', type=Path, help='use a local detailed master for testing')
    a = p.parse_args()
    if not (HOME / 'gb_equity.db').is_file():
        p.error('run equity_ingest.py universe first')
    with sqlite3.connect(HOME / 'gb_equity.db') as c:
        equities = dict(c.execute('SELECT isin,symbol FROM universe WHERE active=1'))
    if a.csv:
        raw = a.csv.read_text(encoding='utf-8-sig')
    else:
        import requests
        response = requests.get(URL, timeout=(10,120))
        response.raise_for_status()
        raw = response.content.decode('utf-8-sig')
    today = dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()
    new, stats = build(parse(raw), equities, today, a.start, a.stock_options, a.band)
    path = HOME / 'dhan_manifest.json'
    if path.exists():
        new = preserve_starts(new, json.loads(path.read_text()))
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(new, indent=2))
    os.replace(tmp, path)
    print(json.dumps(dict(stats, series=len(new))))


if __name__ == '__main__':
    main()
