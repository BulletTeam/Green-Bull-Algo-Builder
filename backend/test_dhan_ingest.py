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
    def test_planner_fills_internal_hole(self):
        key=self.c.execute('select id from series').fetchone()[0]
        self.c.execute('insert into jobs(series_id,start,end) values (?,?,?)',(key,'2025-01-05','2025-01-07'))
        plan(self.c,self.manifest,dt.date(2025,1,9))
        self.assertEqual(self.c.execute('select start,end from jobs order by start').fetchall(),[('2025-01-01','2025-01-02'),('2025-01-02','2025-01-05'),('2025-01-05','2025-01-07'),('2025-01-07','2025-01-09')])
    def test_earlier_start_no_overlap(self):
        self.manifest[0]['start']='2024-12-01'
        plan(self.c,self.manifest,self.end)
        jobs=self.c.execute('select start,end from jobs order by start').fetchall()
        self.assertEqual(jobs[0][0],'2024-12-01')
        self.assertEqual(jobs[-1][1],'2025-01-02')
        self.assertTrue(all(a[1]==b[0] for a,b in zip(jobs,jobs[1:])))
    def test_invalid_window(self):
        with self.assertRaises(ValueError): list(windows(dt.date(2025,1,1),self.end,0))
    def test_active_futures_priority(self):
        spec={'securityId':'999','exchangeSegment':'NSE_FNO','instrument':'FUTIDX','interval':'1','oi':True}
        plan(self.c,[{'endpoint':'intraday','spec':spec,'start':'2025-01-01'}],self.end)
        called=[]
        def request(endpoint,spec,lo,hi):
            called.append(spec['instrument']); return {'timestamp':[]}
        run(self.c,limit=1,requester=request,delay=0)
        self.assertEqual(called,['FUTIDX'])
    def test_backfill_not_starved_by_futures(self):
        for sid in ('999','998'):
            spec={'securityId':sid,'exchangeSegment':'NSE_FNO','instrument':'FUTIDX','interval':'1','oi':True}
            plan(self.c,[{'endpoint':'intraday','spec':spec,'start':'2025-01-01'}],self.end)
        called=[]
        def request(endpoint,spec,lo,hi):
            called.append(spec['instrument'])
            return self.payload if endpoint=='rollingoption' else {'timestamp':[]}
        run(self.c,limit=2,requester=request,delay=0)
        self.assertEqual(called,['FUTIDX','OPTIDX'])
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

    def test_invalid_archive_counts_and_prices(self):
        for field,value in [('volume',True),('oi',2.5),('volume',2**53+1),
                            ('oi',2**63),('open',True),('strike',10**12),('iv',float('nan'))]:
            with self.subTest(field=field,value=value):
                p={'data':{'ce':dict(self.payload['data']['ce'],**{field:[value]})}}
                with self.assertRaises(ValueError):
                    decode(p,'rollingoption',self.spec,'2025-01-01','2025-01-02')
        p={'data':{'ce':dict(self.payload['data']['ce'],open=[5e-9],low=[5e-9])}}
        with self.assertRaises(ValueError):
            decode(p,'rollingoption',self.spec,'2025-01-01','2025-01-02')

    def test_minute_alignment_and_daily_timestamp(self):
        p={'timestamp':[self.ts+1],'open':[10],'high':[12],'low':[9],'close':[11]}
        with self.assertRaises(ValueError):
            decode(p,'intraday',{},'2025-01-01','2025-01-02')
        self.assertEqual(decode(p,'historical',{},'2025-01-01','2025-01-02')[0][0],self.ts+1)

    def test_future_window_atomic_recovery_and_unknown_counts(self):
        spec={'securityId':'999','exchangeSegment':'NSE_FNO','instrument':'FUTIDX','interval':'1','oi':True}
        plan(self.c,[{'endpoint':'intraday','spec':spec,'start':'2025-01-01'}],self.end)
        p={'timestamp':[self.ts,self.ts+60],'open':[10,11],'high':[12,13],
           'low':[9,10],'close':[11,12],'volume':[0,None],'open_interest':[200,1.5]}
        run(self.c,limit=1,requester=lambda *a:p,delay=0)
        self.assertEqual(self.c.execute("select status,rows from jobs where status!='pending'").fetchone(),('error',0))
        self.assertEqual(self.c.execute('select count(*) from bars').fetchone()[0],0)
        p['open_interest']=[200,None]
        self.c.execute("update jobs set next_try=0 where status='error'")
        self.c.commit()
        run(self.c,requester=lambda endpoint,*a:p if endpoint=='intraday' else self.payload,delay=0)
        self.assertEqual(self.c.execute("select status,rows from jobs j join series s on s.id=j.series_id where endpoint='intraday'").fetchone(),('received',2))
        self.assertEqual(self.c.execute("select volume,oi from bars b join series s on s.id=b.series_id where endpoint='intraday' order by ts").fetchall(),[(0,200),(None,None)])

    def test_future_observation_not_published(self):
        from unittest.mock import patch
        with patch('dhan_ingest.time.time',return_value=self.ts-1):
            run(self.c,requester=lambda *a:self.payload,delay=0)
        self.assertEqual(self.c.execute('select status from jobs').fetchone()[0],'error')
        self.assertEqual(self.c.execute('select count(*) from bars').fetchone()[0],0)


    def test_retained_future_metadata_survives_manifest_removal_and_reuse(self):
        from dhan_ingest import persist_manifest_evidence
        spec={'securityId':'999','exchangeSegment':'NSE_FNO','instrument':'FUTIDX','interval':'1','oi':True}
        evidence=dict(exchange_segment='NSE_FNO',security_id='999',instrument='FUTIDX',
            underlying_security_id='13',underlying_symbol='NIFTY',symbol='NIFTY FUT',
            expiry='2025-01-30',lot_size=65,
            source=dict(kind='local_csv',url=None,sha256='a'*64,observed_at='2025-01-01T01:00:00+00:00'))
        item=dict(endpoint='intraday',spec=spec,start='2025-01-01',end='2025-01-31',future_contract_evidence=evidence)
        persist_manifest_evidence(self.c,[item])
        self.assertEqual(self.c.execute('select count(*) from future_contract_evidence').fetchone()[0],1)
        self.assertEqual(self.c.execute("select count(*) from jobs where series_id in (select series_id from future_contract_evidence)").fetchone()[0],0)
        same=dict(evidence,source=dict(evidence['source'],sha256='b'*64,observed_at='2025-01-02T01:00:00+00:00'))
        persist_manifest_evidence(self.c,[dict(item,future_contract_evidence=same)])
        changed=dict(same,lot_size=75)
        persist_manifest_evidence(self.c,[dict(item,future_contract_evidence=changed)])
        self.assertEqual(self.c.execute('select count(*) from future_contract_evidence').fetchone()[0],2)
        persist_manifest_evidence(self.c,[])
        bad=dict(evidence,expiry='2025-02-27')
        with self.assertRaisesRegex(ValueError,'identity conflict'):
            plan(self.c,[dict(item,end='2025-02-28',future_contract_evidence=bad)],self.end)
        self.assertEqual(self.c.execute('select count(*) from future_contract_evidence').fetchone()[0],2)
        plan(self.c,[dict(item,future_contract_evidence=changed)],self.end)
        self.assertEqual(self.c.execute("select count(*) from jobs where series_id in (select series_id from future_contract_evidence)").fetchone()[0],1)
        # A second exact request interval must carry its own provenance.
        other=dict(item,spec=dict(spec,interval='5'),future_contract_evidence=changed)
        persist_manifest_evidence(self.c,[other])
        self.assertEqual(self.c.execute('select count(distinct series_id) from future_contract_evidence').fetchone()[0],2)

    def option_item(self, **changes):
        evidence=dict(exchange_segment="NSE_FNO",security_id="70",instrument="OPTIDX",
            underlying_security_id="13",underlying_symbol="NIFTY",symbol="NIFTY 24000 CE",
            expiry="2025-01-30",lot_size=65,strike_price="24000",option_type="CE",
            source=dict(kind="local_csv",url=None,sha256="a"*64,observed_at="2025-01-01T01:00:00+00:00"))
        evidence.update(changes)
        return dict(endpoint="intraday",spec=dict(securityId="13",exchangeSegment="IDX_I",instrument="INDEX",interval="1"),
                    start="2025-01-01",option_contract_evidence=[evidence])

    def test_retains_exact_option_terms_without_creating_option_downloads(self):
        import json
        from dhan_ingest import persist_manifest_evidence
        item=self.option_item()
        persist_manifest_evidence(self.c,[item])
        persist_manifest_evidence(self.c,[item])
        self.assertEqual(self.c.execute("select count(*) from jobs").fetchone()[0],1)
        rows=self.c.execute("select payload from option_contract_evidence").fetchall()
        self.assertEqual(len(rows),1)
        saved=json.loads(rows[0][0])
        self.assertEqual((saved["security_id"],saved["expiry"],saved["strike_price"],saved["lot_size"],saved["option_type"]),
                         ("70","2025-01-30","24000",65,"CE"))
        plan(self.c,[item],self.end)
        requests=self.c.execute("select spec from series").fetchall()
        self.assertTrue(all("option_contract_evidence" not in raw for raw, in requests))
        self.assertFalse(any(json.loads(raw)["securityId"]=="70" for raw, in requests))

    def test_option_terms_cannot_be_rebound_or_attached_to_rolling_windows(self):
        from dhan_ingest import persist_manifest_evidence
        original=self.option_item()
        persist_manifest_evidence(self.c,[original])
        with self.assertRaisesRegex(ValueError,"identity conflict"):
            persist_manifest_evidence(self.c,[self.option_item(strike_price="24100")])
        with self.assertRaisesRegex(ValueError,"underlying scope"):
            plan(self.c,[dict(self.manifest[0],
                 option_contract_evidence=original["option_contract_evidence"])],self.end)
        self.assertEqual(self.c.execute("select count(*) from option_contract_evidence").fetchone()[0],1)

    def test_future_and_option_cannot_share_one_provider_security_identity(self):
        from dhan_ingest import persist_manifest_evidence
        persist_manifest_evidence(self.c,[self.option_item()])
        future=dict(endpoint="intraday",spec=dict(securityId="70",exchangeSegment="NSE_FNO",
                    instrument="FUTIDX",interval="1",oi=True),start="2025-01-01")
        with self.assertRaisesRegex(ValueError,"identity conflict"):
            plan(self.c,[future],self.end)
        self.assertEqual(self.c.execute("select count(*) from jobs").fetchone()[0],1)

    def test_response_bounds_and_daily_identity(self):
        p=dict(timestamp=[self.ts,self.ts+60],open=[10,10],high=[12,12],
               low=[9,9],close=[11,11])
        with self.assertRaises(ValueError):
            decode(p,'historical',{},'2025-01-01','2025-01-03')
        with self.assertRaisesRegex(ValueError,'timestamp array'):
            decode(dict(timestamp=[self.ts]*1441),'intraday',{},'2025-01-01','2025-01-02')
        for endpoint,spec,lo,hi in (
            ('unknown',{},'2025-01-01','2025-01-02'),
            ('rollingoption',dict(self.spec,drvOptionType='INVALID'),'2025-01-01','2025-01-02'),
            ('intraday',{},'2025-01-02','2025-01-01')):
            with self.subTest(endpoint=endpoint),self.assertRaises(ValueError):
                decode(self.payload,endpoint,spec,lo,hi)
        p['timestamp'].reverse()
        self.assertEqual([r[0] for r in decode(p,'intraday',{},'2025-01-01','2025-01-02')],
                         [self.ts,self.ts+60])

    def test_invalid_acquisition_budget_never_calls_provider(self):
        from unittest.mock import Mock
        provider=Mock()
        for kwargs in (dict(limit=True),dict(limit=0),dict(limit=10001),
                       dict(delay=float('nan')),dict(delay=-1),dict(delay=True)):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                run(self.c,requester=provider,**kwargs)
        provider.assert_not_called()
        self.assertEqual(self.c.execute('select status from jobs').fetchone()[0],'pending')

    def test_provider_redirect_is_not_followed(self):
        from unittest.mock import patch,Mock
        from dhan_ingest import fetch
        with patch.dict('os.environ',{'DHAN_ACCESS_TOKEN':'fixture'}),patch(
            'requests.post',return_value=Mock(status_code=302)) as post:
            with self.assertRaisesRegex(ValueError,'redirect'):
                fetch('intraday',{},'2025-01-01','2025-01-02')
            self.assertIs(post.call_args.kwargs['allow_redirects'],False)

if __name__=='__main__': unittest.main()
