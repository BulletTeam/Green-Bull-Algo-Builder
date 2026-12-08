"""Build a storage-conscious Dhan download manifest from its detailed CSV.
Only market-data requests; no credentials or trading operations.
"""
import argparse
import csv
import datetime as dt
import io
import hashlib
import json
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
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


MAX_FUTURE_REVISIONS = 64


def future_terms(evidence):
    return tuple(evidence[k] for k in ('exchange_segment','security_id','instrument',
                                      'underlying_security_id','expiry'))


def validate_future_evidence(evidence,spec,*,now=None):
    """Observed provider-master evidence only, never historical exchange certification."""
    keys={'exchange_segment','security_id','instrument','underlying_security_id',
          'underlying_symbol','symbol','expiry','lot_size','source'}
    if not isinstance(evidence,dict) or set(evidence)!=keys:
        raise ValueError('invalid future master evidence')
    if spec.get('instrument') not in ('FUTIDX','FUTSTK') or (
            evidence['exchange_segment'],evidence['security_id'],evidence['instrument'])!=(
            spec.get('exchangeSegment'),str(spec.get('securityId')),spec.get('instrument')):
        raise ValueError('future master evidence scope mismatch')
    if evidence['exchange_segment'] not in ('NSE_FNO','BSE_FNO') or not all(
            valid_security_id(evidence[k]) for k in ('security_id','underlying_security_id')):
        raise ValueError('invalid future master identity')
    for key in ('symbol','underlying_symbol'):
        value=evidence[key]
        if not isinstance(value,str) or not 1<=len(value)<=160 or any(ord(ch)<32 for ch in value):
            raise ValueError('invalid future symbol')
    expiry=dt.date.fromisoformat(evidence['expiry'])
    if expiry.isoformat()!=evidence['expiry']:
        raise ValueError('invalid future expiry')
    lot=evidence['lot_size']
    if lot is not None and (type(lot) is not int or not 1<=lot<=1000000):
        raise ValueError('invalid observed future lot')
    source=evidence['source']
    if not isinstance(source,dict) or set(source)!={'kind','url','sha256','observed_at'}:
        raise ValueError('invalid future master provenance')
    if (source['kind'],source['url']) not in (('provider_csv',URL),('local_csv',None)):
        raise ValueError('invalid future master source')
    if not isinstance(source['sha256'],str) or not re.fullmatch('[0-9a-f]{64}',source['sha256']):
        raise ValueError('invalid future master digest')
    acquired=dt.datetime.fromisoformat(source['observed_at'])
    if (acquired.utcoffset() is None or acquired!=acquired.astimezone(dt.timezone.utc)
            or acquired.astimezone(dt.timezone.utc).isoformat()!=source['observed_at']
            or acquired>(now or dt.datetime.now(dt.timezone.utc))
            or acquired.astimezone(ZoneInfo('Asia/Kolkata')).date()>expiry):
        raise ValueError('invalid future master acquisition time')
    return evidence


def evidence_digest(evidence):
    raw=json.dumps(evidence,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def observed_lot(value):
    if value is None or value=='':return None
    try:n=Decimal(str(value))
    except (InvalidOperation,ValueError):raise ValueError('invalid future lot') from None
    if not n.is_finite() or not 1<=n<=1000000 or n!=n.to_integral_value():
        raise ValueError('invalid future lot')
    return int(n)


def validate_option_contract(contract):
    """Validate the exact provider row independently of a rolling API request."""
    c=contract
    if not isinstance(c,dict) or set(c)!={'exchange_segment','security_id','instrument','expiry',
            'strike','option_type','lot_size','expiry_flag','underlying_security_id',
            'request_underlying_id','underlying_symbol','symbol','source'}:
        raise ValueError('invalid option master evidence')
    if c['instrument'] not in ('OPTIDX','OPTSTK') or c['option_type'] not in ('CE','PE') or c['expiry_flag'] not in ('MONTH','WEEK'):
        raise ValueError('invalid option master terms')
    source=c['source']
    if not isinstance(source,dict) or set(source)!={'kind','url','sha256','observed_at'} or (
            source['kind'],source['url']) not in (('provider_csv',URL),('local_csv',None)):
        raise ValueError('invalid option source')
    acquired=dt.datetime.fromisoformat(source['observed_at'])
    if acquired.utcoffset()!=dt.timedelta(0) or acquired>dt.datetime.now(dt.timezone.utc) or not re.fullmatch('[a-f0-9]{64}',source['sha256']):
        raise ValueError('invalid option acquisition')
    if not all(valid_security_id(c[k]) for k in ('security_id','underlying_security_id','request_underlying_id')):
        raise ValueError('invalid option security id')
    if c['exchange_segment'] not in ('NSE_FNO','BSE_FNO') or dt.date.fromisoformat(c['expiry']).isoformat()!=c['expiry']:
        raise ValueError('invalid option identity')
    if any(not isinstance(c[k],str) or not 1<=len(c[k])<=160 or any(ord(ch)<32 for ch in c[k]) for k in ('symbol','underlying_symbol')):
        raise ValueError('invalid option symbol')
    strike=Decimal(c['strike'])
    if not strike.is_finite() or not 0<strike<10**12 or strike.as_tuple().exponent < -8:
        raise ValueError('invalid option strike')
    if c['lot_size'] is not None and (type(c['lot_size']) is not int or observed_lot(c['lot_size'])!=c['lot_size']):
        raise ValueError('invalid option lot')
    return c


def parse(text):
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not REQUIRED <= set(reader.fieldnames or []):
        raise ValueError('Dhan master headers missing')
    return [{k: (v or '').strip() for k, v in row.items() if k is not None}
            for row in reader]


def build(rows, equities, today, start, stock_options=False, band=3, *, source=None):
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
                         row['SM_EXPIRY_DATE'][:10],row['SYMBOL_NAME'],row.get('LOT_SIZE') or '',
                         row.get('STRIKE_PRICE'),row.get('OPTION_TYPE'),row.get('EXPIRY_FLAG'))
            contracts.setdefault((ex,int(sid)),set()).add(signature)
    manifest, eligible, option_flags, rejected = [], set(), set(), 0
    option_contracts=defaultdict(dict)
    index_names=defaultdict(list)
    for base_key,base in bases.items():
        if base['INSTRUMENT']=='INDEX':
            index_names[(base_key[0],norm(base['SYMBOL_NAME']))].append(base_key)
    def add(endpoint, spec, first=start, end=None):
        item = {'endpoint': endpoint, 'spec': spec, 'start': first.isoformat()}
        if end is not None:
            item['end'] = end.isoformat()
        manifest.append(item)
    for row in rows:
        kind, ex, sid = (row[k] for k in ('INSTRUMENT', 'EXCH_ID', 'SECURITY_ID'))
        if kind not in ('OPTIDX', 'OPTSTK', 'FUTIDX', 'FUTSTK') or ex not in ('NSE', 'BSE'):
            continue
        if not valid_security_id(sid) or len(contracts[(ex,int(sid))])!=1:
            rejected += 1
            continue
        key = (ex, row['UNDERLYING_SECURITY_ID'])
        if key not in bases and kind.endswith('IDX') and valid_security_id(key[1]):
            # Dhan derivatives may carry an exchange token (e.g. NIFTY 26000)
            # while the index request requires its master security ID (13).
            matches=index_names[(ex,norm(row['UNDERLYING_SYMBOL']))]
            if len(matches)==1:key=matches[0]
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
                if source is not None and (kind=='OPTIDX' or stock_options):
                    try:
                        strike=Decimal(row['STRIKE_PRICE'])
                        if not strike.is_finite() or not 0<strike<10**12:raise ValueError('invalid strike')
                        side=row['OPTION_TYPE']
                        contract=validate_option_contract(dict(exchange_segment=ex+'_FNO',security_id=sid,
                            instrument=kind,expiry=row['SM_EXPIRY_DATE'][:10],strike=format(strike.normalize(),'f'),
                            option_type=side,lot_size=observed_lot(row.get('LOT_SIZE')),expiry_flag=flag,
                            underlying_security_id=row['UNDERLYING_SECURITY_ID'],request_underlying_id=key[1],
                            underlying_symbol=row['UNDERLYING_SYMBOL'],symbol=row['SYMBOL_NAME'],source=dict(source)))
                        option_contracts[(key,flag)][sid]=contract
                    except (InvalidOperation,ValueError,KeyError,TypeError,OverflowError):
                        rejected+=1
        else:
            try:
                expiry = dt.date.fromisoformat(row['SM_EXPIRY_DATE'][:10])
            except ValueError:
                rejected += 1
                continue
            if expiry >= today or (source is not None and expiry>=start):
                # Start with recent history; actual contract inception may be later.
                first = start if source is not None else max(start, today - dt.timedelta(days=90))
                spec={'securityId':sid,'exchangeSegment':ex+'_FNO',
                      'instrument':kind,'interval':'1','oi':True}
                evidence=None
                if source is not None:
                    try:
                        evidence=validate_future_evidence(dict(
                            exchange_segment=spec['exchangeSegment'],security_id=sid,instrument=kind,
                            underlying_security_id=row['UNDERLYING_SECURITY_ID'],underlying_symbol=base['SYMBOL_NAME'],
                            symbol=row['SYMBOL_NAME'],expiry=expiry.isoformat(),
                            lot_size=observed_lot(row.get('LOT_SIZE')),source=dict(source)),spec)
                    except (ValueError,TypeError,OverflowError):
                        rejected += 1
                        continue
                add('intraday',spec,first,expiry+dt.timedelta(days=1))
                if evidence is not None:
                    manifest[-1]['future_contract_evidence']=evidence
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
                if strike==0 and side=='CALL' and option_contracts[( (ex,sid),flag)]:
                    manifest[-1]['option_contracts']=sorted(option_contracts[((ex,sid),flag)].values(),
                                                            key=lambda x:(x['expiry'],x['security_id']))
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
    present={json.dumps(item['spec'],sort_keys=True) for item in new}
    new.extend(item for key,item in previous.items() if key not in present and item.get('future_contract_evidence'))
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
        raw = a.csv.read_bytes()
    else:
        import requests
        response = requests.get(URL, timeout=(10,120))
        response.raise_for_status()
        raw = response.content
    observed=dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    source=dict(kind='local_csv' if a.csv else 'provider_csv',url=None if a.csv else URL,
                sha256=hashlib.sha256(raw).hexdigest(),observed_at=observed.isoformat())
    today=observed.astimezone(ZoneInfo('Asia/Kolkata')).date()
    new,stats=build(parse(raw.decode('utf-8-sig')),equities,today,a.start,a.stock_options,a.band,source=source)
    path = HOME / 'dhan_manifest.json'
    if path.exists():
        new = preserve_starts(new, json.loads(path.read_text()))
    # Persist metadata before replacing the current manifest. The same lock
    # protects the downloader and prevents an expiring contract from losing
    # its only observed master row when the next CSV no longer contains it.
    import fcntl
    from . import dhan_ingest
    with open(HOME/'.dhan_sync.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        c=dhan_ingest.connect(HOME/'gb_dhan.db')
        try:dhan_ingest.persist_manifest_evidence(c,new)
        finally:c.close()
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(new, indent=2))
        os.replace(tmp, path)
    print(json.dumps(dict(stats, series=len(new))))


if __name__ == '__main__':
    main()
