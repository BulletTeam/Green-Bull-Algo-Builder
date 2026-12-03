"""Bounded, explicit multi-year development import from existing SQLite history."""
import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

MAX_DAYS = 1830
WINDOW_DAYS = 366
MAX_ISINS = 25


def date_windows(start, end, today):
    a,b = dt.date.fromisoformat(start),dt.date.fromisoformat(end)
    if a.isoformat()!=start or b.isoformat()!=end or not 0 <= (b-a).days < MAX_DAYS or b>=today:
        raise ValueError('Choose at most 1830 calendar days ending before today IST')
    while a<=b:
        last=min(b,a+dt.timedelta(days=WINDOW_DAYS-1))
        yield a.isoformat(),last.isoformat()
        a=last+dt.timedelta(days=1)


def prepare(path,isins,start,end,today,*,read,report):
    ids=sorted(set(isins))
    if not 1<=len(ids)<=MAX_ISINS or any(not re.fullmatch(r'[A-Z0-9]{12}',i) for i in ids):
        raise ValueError('Select 1 to 25 exact ISINs')
    batches=[];plans=[];counts={i:0 for i in ids}
    for first,last in date_windows(start,end,today):
        plan=read(path,'daily',ids,first,last)
        info=report(plan)
        if info['start']!=first or info['end']!=last or info['kind']!='daily':
            raise ValueError('Unexpected batch scope')
        mapping={r['instrument_id']:r['isin'] for r in plan['instruments']}
        if sorted(mapping.values())!=ids:
            raise ValueError('Unexpected catalog identities')
        per={i:0 for i in ids}
        for row in plan['observations']:
            if not first<=row['trade_day']<=last:
                raise ValueError('Unexpected observation date')
            per[mapping[row['instrument_id']]]+=1
        if sum(per.values())!=info['observations']:
            raise ValueError('Unexpected observation count')
        for i in ids:counts[i]+=per[i]
        batches.append(dict(start=first,end=last,sha256=info['sha256'],observations=info['observations'],by_isin=per))
        plans.append(plan)
    manifest=dict(version=1,source='stored_sqlite_yahoo',start=start,end=end,isins=ids,
                  windows=batches,observations=sum(counts.values()),by_isin=counts,live=False,
                  point_in_time_verified=False,session_coverage_verified=False)
    manifest['sha256']=hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return manifest,plans


def execute(manifest,plans,expected,*,report,apply):
    canonical={k:v for k,v in manifest.items() if k!='sha256'}
    digest=hashlib.sha256(json.dumps(canonical,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if expected!=digest or manifest['sha256']!=digest or len(plans)!=len(manifest['windows']):
        raise ValueError('Manifest changed or confirmation mismatch')
    if not manifest['observations']:
        raise ValueError('No stored observations to import')
    # Validate every batch before any writes, using the exact pinned plans.
    if any(report(p)['sha256']!=w['sha256'] for p,w in zip(plans,manifest['windows'])):
        raise ValueError('Batch changed')
    results=[]
    for p,w in zip(plans,manifest['windows']):
        item=dict(start=w['start'],end=w['end'],sha256=w['sha256'])
        if not w['observations']:
            results.append(dict(item,state='empty_skipped'));continue
        try:
            info=apply(p,w['sha256'])
            if info['state'] not in ('imported','already_imported'):
                raise ValueError('Unexpected import state')
            results.append(dict(item,state=info['state']))
        except Exception as exc:
            # Earlier transactions may be committed. Do not pretend all-or-nothing.
            results.append(dict(item,state='failed',error_type=type(exc).__name__))
            return dict(state='partial_or_failed',manifest_sha256=digest,windows=results)
    return dict(state='complete',manifest_sha256=digest,windows=results)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=('plan','apply'));p.add_argument('--db',type=Path,required=True)
    p.add_argument('--isin',action='append',required=True);p.add_argument('--from',dest='start',required=True)
    p.add_argument('--to',dest='end',required=True);p.add_argument('--expected-sha256');p.add_argument('--confirm-dev',action='store_true')
    p.add_argument('--directory',type=Path);p.add_argument('--port',type=int,default=5433)
    a=p.parse_args()
    if a.mode=='apply' and not(a.confirm_dev and a.expected_sha256):
        p.error('apply requires --confirm-dev and --expected-sha256')
    pool=None
    try:
        from pg_market import read_plan,report,apply_plan
        manifest,plans=prepare(a.db,a.isin,a.start,a.end,dt.datetime.now(ZoneInfo('Asia/Kolkata')).date(),read=read_plan,report=report)
        if a.mode=='plan':
            result=manifest
        else:
            if a.expected_sha256!=manifest['sha256']:
                raise ValueError('Manifest changed')
            from pg_provision import DEFAULT_DIR,credentials
            from credential_vault import LocalVault
            from pg_runtime import RuntimePool
            pw=credentials(LocalVault(a.directory or DEFAULT_DIR),a.port)
            pool=RuntimePool('ingest',pw['ingest'],port=a.port)
            result=execute(manifest,plans,a.expected_sha256,report=report,apply=lambda p,h:apply_plan(pool,p,h))
        print(json.dumps(result,sort_keys=True))
        return int(result.get('state')=='partial_or_failed')
    except Exception as exc:
        print('HISTORY IMPORT FAILED:',type(exc).__name__,file=sys.stderr);return 1
    finally:
        if pool:pool.dispose()

if __name__=='__main__':raise SystemExit(main())
