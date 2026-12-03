import hashlib
import json
import unittest
from datetime import date,timedelta
from gb_history_batch import date_windows,prepare,execute,MAX_DAYS

TODAY=date(2026,1,1)
ISIN='INE000A01001'


def read(path,kind,ids,start,end):
    return dict(kind=kind,start=start,end=end,instruments=[dict(instrument_id=i,isin=i) for i in ids],
                observations=[dict(instrument_id=i,trade_day=start,close='100') for i in ids] if start!='2024-01-02' else [])


def report(plan):
    return dict(kind=plan['kind'],start=plan['start'],end=plan['end'],observations=len(plan['observations']),
                sha256=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest())


def prepared():
    return prepare('fixture',[ISIN],'2023-01-01','2025-01-03',TODAY,read=read,report=report)


class Tests(unittest.TestCase):
    def test_windows(self):
        windows=list(date_windows('2023-01-01','2025-01-03',TODAY))
        self.assertEqual(windows[0],('2023-01-01','2024-01-01'))
        self.assertEqual(windows[-1][1],'2025-01-03')
        self.assertTrue(all(date.fromisoformat(b)+timedelta(days=1)==date.fromisoformat(c) for (_,b),(c,_) in zip(windows,windows[1:])))
        self.assertTrue(all((date.fromisoformat(b)-date.fromisoformat(a)).days<366 for a,b in windows))

    def test_bounds(self):
        for a,b in [('2025-01-02','2025-01-01'),('2025-01-01','2026-01-01'),((TODAY-timedelta(days=MAX_DAYS+1)).isoformat(),'2025-12-31')]:
            with self.assertRaises(ValueError):list(date_windows(a,b,TODAY))

    def test_manifest(self):
        m,p=prepared();self.assertEqual(m['observations'],2);self.assertEqual(m['by_isin'][ISIN],2)
        self.assertEqual(m,prepared()[0]);self.assertEqual(len(p),3);self.assertEqual(m['windows'][1]['observations'],0)

    def test_apply_and_empty(self):
        m,p=prepared();calls=[]
        r=execute(m,p,m['sha256'],report=report,apply=lambda p,h:calls.append(h) or {'state':'already_imported'})
        self.assertEqual(r['state'],'complete');self.assertEqual(len(calls),2)
        self.assertEqual(r['windows'][1]['state'],'empty_skipped')

    def test_changed_before_write(self):
        m,p=prepared();p[-1]['observations'][0]['close']='200';calls=[]
        with self.assertRaises(ValueError):execute(m,p,m['sha256'],report=report,apply=lambda *args:calls.append(args))
        self.assertEqual(calls,[])
        with self.assertRaises(ValueError):execute(m,p,'wrong',report=report,apply=lambda *args:calls.append(args))

    def test_partial(self):
        m,p=prepared();calls=[]
        def apply(p,h):
            calls.append(h)
            if len(calls)==2:raise RuntimeError('private error')
            return {'state':'imported'}
        r=execute(m,p,m['sha256'],report=report,apply=apply)
        self.assertEqual(r['state'],'partial_or_failed');self.assertEqual(r['windows'][0]['state'],'imported')
        self.assertEqual(r['windows'][-1]['error_type'],'RuntimeError');self.assertNotIn('private error',str(r))

    def test_empty_manifest(self):
        def empty(*args):
            p=read(*args);p['observations']=[];return p
        m,p=prepare('fixture',[ISIN],'2024-01-01','2024-12-31',TODAY,read=empty,report=report)
        self.assertEqual(m['observations'],0)
        with self.assertRaises(ValueError):execute(m,p,m['sha256'],report=report,apply=lambda *a:None)

if __name__=='__main__':unittest.main()
