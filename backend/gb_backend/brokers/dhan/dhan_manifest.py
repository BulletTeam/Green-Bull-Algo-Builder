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
from decimal import Decimal, InvalidOperation
import os
import sqlite3
import stat
import tempfile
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
    _evidence_expiry(evidence['expiry'])
    lot=evidence['lot_size']
    if lot is not None and (type(lot) is not int or not 1<=lot<=1000000):
        raise ValueError('invalid observed future lot')
    _validate_source(evidence['source'],now=now)
    return evidence


def _evidence_expiry(value):
    if not isinstance(value,str):
        raise ValueError('invalid contract expiry')
    expiry=dt.date.fromisoformat(value)
    if expiry.isoformat()!=value or expiry==dt.date.max:
        raise ValueError('invalid contract expiry')
    return expiry


def _master_expiry(value):
    if not isinstance(value,str):
        raise ValueError('invalid master expiry')
    expiry=_evidence_expiry(value[:10])
    if len(value)>10:
        # Detailed masters may carry an ISO expiry timestamp. Do not accept
        # arbitrary suffixes or silently truncate malformed dates.
        if value[10] not in (' ','T') or dt.datetime.fromisoformat(value).date()!=expiry:
            raise ValueError('invalid master expiry timestamp')
    return expiry


def _validate_source(source,*,now=None):
    if not isinstance(source,dict) or set(source)!={'kind','url','sha256','observed_at'}:
        raise ValueError('invalid future master provenance')
    if (source['kind'],source['url']) not in (('provider_csv',URL),('local_csv',None)):
        raise ValueError('invalid future master source')
    if not isinstance(source['sha256'],str) or not re.fullmatch('[0-9a-f]{64}',source['sha256']):
        raise ValueError('invalid future master digest')
    if not isinstance(source['observed_at'],str):raise ValueError('invalid contract master acquisition time')
    acquired=dt.datetime.fromisoformat(source['observed_at'])
    if (acquired.utcoffset() is None or acquired!=acquired.astimezone(dt.timezone.utc)
            or acquired.astimezone(dt.timezone.utc).isoformat()!=source['observed_at']
            or acquired>(now or dt.datetime.now(dt.timezone.utc))):
        raise ValueError('invalid contract master acquisition time')
    # A provider CSV can retain expired instruments. Its acquisition time
    # records when the row was observed, not when the contract was tradable.
    return source


def observed_strike(value):
    if isinstance(value,bool) or value is None or not isinstance(value,(str,int,Decimal)):
        raise ValueError('invalid observed option strike')
    raw=str(value)
    if len(raw)>48 or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',raw):
        raise ValueError('invalid observed option strike')
    try:n=Decimal(raw)
    except InvalidOperation:raise ValueError('invalid observed option strike') from None
    if not n.is_finite() or not 0<n<=Decimal('1000000000'):
        raise ValueError('invalid observed option strike')
    # Plain decimal text, not a float or a strike rounded to an integer.
    return format(n.normalize(),'f')


def option_terms(evidence):
    return tuple(evidence[k] for k in ('exchange_segment','security_id','instrument',
                                      'underlying_security_id','expiry','strike_price','option_type'))


def validate_option_evidence(evidence,spec,*,now=None):
    """Exact OPTIDX/OPTSTK identity; no rolling-ATM or historical tradeability claim."""
    keys={'exchange_segment','security_id','instrument','underlying_security_id',
          'underlying_symbol','symbol','expiry','lot_size','strike_price','option_type','source'}
    if not isinstance(evidence,dict) or set(evidence)!=keys:
        raise ValueError('invalid option master evidence')
    if spec.get('instrument') not in ('OPTIDX','OPTSTK') or (
            evidence['exchange_segment'],evidence['security_id'],evidence['instrument'])!=(
            spec.get('exchangeSegment'),str(spec.get('securityId')),spec.get('instrument')):
        raise ValueError('option master evidence scope mismatch')
    if evidence['exchange_segment'] not in ('NSE_FNO','BSE_FNO') or not all(
            valid_security_id(evidence[k]) for k in ('security_id','underlying_security_id')):
        raise ValueError('invalid option master identity')
    for key in ('symbol','underlying_symbol'):
        value=evidence[key]
        if not isinstance(value,str) or not 1<=len(value)<=160 or any(ord(ch)<32 for ch in value):
            raise ValueError('invalid option symbol')
    _evidence_expiry(evidence['expiry'])
    lot=evidence['lot_size']
    if type(lot) is not int or not 1<=lot<=1000000:
        raise ValueError('invalid observed option lot')
    strike=evidence['strike_price']
    if not isinstance(strike,str) or observed_strike(strike)!=strike:
        raise ValueError('invalid option strike evidence')
    if evidence['option_type'] not in ('CE','PE'):
        raise ValueError('invalid option type')
    _validate_source(evidence['source'],now=now)
    return evidence


def _option_spec(evidence):
    # Identity for evidence validation only; never a downloader request.
    return {'securityId':evidence['security_id'],'exchangeSegment':evidence['exchange_segment'],
            'instrument':evidence['instrument']}


def evidence_digest(evidence):
    raw=json.dumps(evidence,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def observed_lot(value):
    if value is None or value=='':return None
    if isinstance(value,bool):raise ValueError('invalid observed lot')
    try:n=Decimal(str(value))
    except (InvalidOperation,ValueError):raise ValueError('invalid future lot') from None
    if not n.is_finite() or not 1<=n<=1000000 or n!=n.to_integral_value():
        raise ValueError('invalid future lot')
    return int(n)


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
        if not valid_security_id(sid):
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
                         row.get('STRIKE_PRICE') or '',row.get('OPTION_TYPE') or '',
                         row.get('EXPIRY_FLAG') or '')
            contracts.setdefault((ex,int(sid)),set()).add(signature)
    manifest, eligible, option_flags, rejected = [], set(), set(), 0
    option_evidence = {}
    unproven_options = unproven_futures = empty_future_windows = 0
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
        base = bases.get(key)
        if base is None:
            continue
        if norm(row['UNDERLYING_SYMBOL']) != norm(base['SYMBOL_NAME']):
            rejected += 1
            continue
        if (kind.endswith('IDX')) != (base['INSTRUMENT'] == 'INDEX'):
            rejected += 1
            continue
        try:
            expiry=_master_expiry(row['SM_EXPIRY_DATE'])
            lot=observed_lot(row.get('LOT_SIZE'))
            spec={'securityId':sid,'exchangeSegment':ex+'_FNO','instrument':kind}
            terms=dict(exchange_segment=spec['exchangeSegment'],security_id=sid,instrument=kind,
                       underlying_security_id=key[1],underlying_symbol=base['SYMBOL_NAME'],
                       symbol=row['SYMBOL_NAME'],expiry=expiry.isoformat(),lot_size=lot)
            # Validate identity and fields even when a caller has no provenance.
            if not all(isinstance(terms[k],str) and 1<=len(terms[k])<=160
                       and not any(ord(ch)<32 for ch in terms[k])
                       for k in ('symbol','underlying_symbol')):
                raise ValueError('invalid contract symbol')
            if kind.startswith('OPT'):
                option_type=row.get('OPTION_TYPE')
                strike=observed_strike(row.get('STRIKE_PRICE'))
                if option_type not in ('CE','PE') or lot is None:
                    raise ValueError('incomplete option contract terms')
                terms.update(strike_price=strike,option_type=option_type)
            evidence=None
            if source is not None:
                terms['source']=dict(source)
                evidence=(validate_option_evidence(terms,spec) if kind.startswith('OPT')
                          else validate_future_evidence(terms,spec))
        except (ValueError,TypeError,OverflowError,InvalidOperation):
            rejected+=1
            continue
        eligible.add(key)
        if kind.startswith('OPT'):
            if evidence is not None:
                option_evidence.setdefault(key,{})[sid]=evidence
            else:
                unproven_options+=1
            flag={'M':'MONTH','W':'WEEK'}.get(row['EXPIRY_FLAG'])
            if flag:
                option_flags.add((key,flag))
        else:
            # For an expired future request its final 90 days, not a window
            # anchored to today that may start after expiry. End is exclusive.
            stop=expiry+dt.timedelta(days=1)
            first=max(start,min(today,expiry)-dt.timedelta(days=90))
            if first>=stop:
                # Retain observed identity even outside the requested history;
                # zero-width interval produces no downloader jobs.
                empty_future_windows+=1
                first=stop
            spec.update(interval='1',oi=True)
            add('intraday',spec,first,stop)
            if evidence is not None:
                manifest[-1]['future_contract_evidence']=evidence
            else:
                unproven_futures+=1
    for key, row in sorted(bases.items()):
        ex, sid = key
        index = row['INSTRUMENT'] == 'INDEX'
        if index or key in eligible:
            add('intraday', {'securityId': sid, 'exchangeSegment': 'IDX_I' if index else 'NSE_EQ',
                             'instrument': row['INSTRUMENT'], 'interval': '1' if index else '15', 'oi': False})
            # One metadata list per underlying, outside the API spec. Capture
            # exact option IDs without adding unsupported expired-option ID
            # downloads or changing the rolling-option stock opt-in.
            if key in option_evidence:
                manifest[-1]['option_contract_evidence']=[option_evidence[key][k] for k in sorted(option_evidence[key],key=int)]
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
                                   'eligible_underlyings': len(eligible), 'rejected_derivatives': rejected,
                                   'option_contracts_observed':sum(len(v) for v in option_evidence.values()),
                                   'options_without_provenance':unproven_options,
                                   'futures_without_provenance':unproven_futures,
                                   'future_windows_outside_requested_history':empty_future_windows}


def preserve_starts(new, old):
    # The request digest deliberately excludes dates; an expiry change on a
    # retained provider security ID would merge distinct futures histories.
    # Reject the refresh before touching the previous durable manifest.
    identities={}
    def register(segment,sid,kind,expiry,terms):
        key=(segment,int(sid))
        prior=identities.get(key)
        if prior is not None:
            if prior[:3]!=(sid,kind,expiry) or (prior[3] is not None and terms is not None and prior[3]!=terms):
                raise ValueError('conflicting future or option contract identity')
            if terms is None:terms=prior[3]
        identities[key]=(sid,kind,expiry,terms)
    for item in [*old,*new]:
        spec=item['spec']
        if spec.get('instrument') in ('FUTIDX','FUTSTK'):
            sid=str(spec['securityId'])
            if not valid_security_id(sid) or not item.get('end'):
                raise ValueError('conflicting future identity or unknown expiry')
            expiry=dt.date.fromisoformat(item['end'])-dt.timedelta(days=1)
            evidence=item.get('future_contract_evidence')
            terms=None
            if evidence is not None:
                validate_future_evidence(evidence,spec)
                if evidence['expiry']!=expiry.isoformat():
                    raise ValueError('conflicting future evidence expiry')
                terms=future_terms(evidence)
            register(spec['exchangeSegment'],sid,spec['instrument'],expiry.isoformat(),terms)
        options=item.get('option_contract_evidence',[])
        if not isinstance(options,list):
            raise ValueError('invalid option contract evidence collection')
        for evidence in options:
            validate_option_evidence(evidence,_option_spec(evidence))
            segment=evidence['exchange_segment']
            expected='OPTIDX' if spec.get('instrument')=='INDEX' else 'OPTSTK' if spec.get('instrument')=='EQUITY' else None
            if (item.get('endpoint')!='intraday' or evidence['instrument']!=expected
                    or str(spec.get('securityId'))!=evidence['underlying_security_id']
                    or (expected=='OPTIDX' and spec.get('exchangeSegment')!='IDX_I')
                    or (expected=='OPTSTK' and (spec.get('exchangeSegment')!='NSE_EQ' or segment!='NSE_FNO'))):
                raise ValueError('option evidence underlying scope mismatch')
            register(segment,evidence['security_id'],evidence['instrument'],evidence['expiry'],option_terms(evidence))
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


def publish_manifest(path,new):
    """Preserve old contract evidence and publish one complete refresh under the ingest lock."""
    import fcntl
    from . import dhan_ingest
    lock_fd=os.open(path.parent/'.dhan_sync.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        lock_stat=os.fstat(lock_fd)
        if (not stat.S_ISREG(lock_stat.st_mode) or lock_stat.st_uid!=os.getuid()
                or lock_stat.st_mode&0o022 or lock_stat.st_nlink!=1):
            raise PermissionError('unsafe Dhan ingest lock')
        fcntl.flock(lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            manifest_fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except FileNotFoundError:
            old=[]
        else:
            with os.fdopen(manifest_fd,'r',encoding='utf-8') as f:
                info=os.fstat(f.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
                        or info.st_mode&0o022 or info.st_nlink!=1):
                    raise PermissionError('unsafe Dhan manifest')
                raw=f.read(64*1024*1024+1)
            if len(raw)>64*1024*1024:
                raise ValueError('oversized Dhan manifest')
            old=json.loads(raw)
            if not isinstance(old,list):
                raise ValueError('invalid prior Dhan manifest')
        new=preserve_starts(new,old)
        # Expired contracts can disappear from a later master file. Keep both
        # generations' evidence, but publish only the selected new downloads.
        c=dhan_ingest.connect(path.parent/'gb_dhan.db')
        try:
            dhan_ingest.persist_manifest_evidence(c,[*old,*new])
        finally:
            c.close()
        fd,tmp=tempfile.mkstemp(prefix='.dhan-manifest-',dir=path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as out:
                json.dump(new,out,indent=2,allow_nan=False)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp,path)
            root_fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(root_fd)
            finally:
                os.close(root_fd)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    finally:
        os.close(lock_fd)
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
    new=publish_manifest(HOME / 'dhan_manifest.json',new)
    print(json.dumps(dict(stats, series=len(new))))


if __name__ == '__main__':
    main()
