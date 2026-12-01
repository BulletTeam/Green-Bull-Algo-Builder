import datetime as dt
import unittest
from dhan_ingest import connect, plan, run, decode, windows, IST, AuthError

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=connect(':memory:')
        self.spec={'securityId':'13','exchangeSegment':'NSE_FNO','instrument':'OPTIDX','expiryFlag':'MONTH','expiryCode':1,'strike':'ATM','drvOptionType':'CALL','interval':'1'}
        self.manifest=[{'endpoint':'rollingoption','spec':self.spec,'start':'2025-01-01'}]
        self.end=dt.date(2025,1,2)
        plan(self.c,self.manifest,self.end)
        self.ts=int(dt.datetime(2025,1,1,9,15,tzinfo=IST).timestamp())
        self.payload={'data':{'ce':{'timestamp':[self.ts],'open':[10],'high':[12],'low':[9],'close':[11],'volume':[5],'oi':[7],'strike':[24000],'iv':[15],'spot':[24010]}}}
    def tearDown(self): self.c.close()
    def test_windows(self):
        self.assertEqual(list(windows(dt.date(2025,1,1),dt.date(2025,2,1),30)),[('2025-01-01','2025-01-31'),('2025-01-31','2025-02-01')])
    def test_plan_repeat_and_extend(self):
        plan(self.c,self.manifest,self.end)
        plan(self.c,self.manifest,dt.date(2025,1,3))
        self.assertEqual(self.c.execute('select start,end from jobs order by start').fetchall(),[('2025-01-01','2025-01-02'),('2025-01-02','2025-01-03')])
    def test_success_idempotent(self):
        run(self.c,requester=lambda *a:self.payload,delay=0)
        run(self.c,requester=lambda *a:self.fail('completed job called again'),delay=0)
        self.assertEqual(self.c.execute('select status,rows from jobs').fetchone(),('received',1))
        self.assertEqual(self.c.execute('select strike,oi from bars').fetchone(),(24000,7))
    def test_invalid_ohlc(self):
        self.payload['data']['ce']['high']=[8]
        run(self.c,requester=lambda *a:self.payload,delay=0)
        self.assertEqual(self.c.execute('select status from jobs').fetchone()[0],'error')
        self.assertEqual(self.c.execute('select count(*) from bars').fetchone()[0],0)
    def test_empty(self):
        run(self.c,requester=lambda *a:{'data':{'ce':{'timestamp':[]}}},delay=0)
        self.assertEqual(self.c.execute('select status from jobs').fetchone()[0],'empty')
    def test_auth(self):
        def f(*a): raise AuthError()
        with self.assertRaises(AuthError): run(self.c,requester=f,delay=0)
        self.assertEqual(self.c.execute('select status from jobs').fetchone()[0],'pending')
    def test_futures(self):
        p={'timestamp':[self.ts],'open':[10],'high':[12],'low':[9],'close':[11],'open_interest':[200]}
        self.assertEqual(decode(p,'intraday',{},'2025-01-01','2025-01-02')[0][7],200)
    def test_outside_window(self):
        with self.assertRaises(ValueError): decode(self.payload,'rollingoption',self.spec,'2025-01-02','2025-01-03')

if __name__=='__main__': unittest.main()
