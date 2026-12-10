import datetime as dt
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'90z_db_first.py'
if not SOURCE.exists(): SOURCE=ROOT.parent/'builder/src_py/90z_db_first.py'

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.home=Path(self.tmp.name)
        self.c=sqlite3.connect(self.home/'gb_equity.db')
        self.c.executescript("create table universe(isin,symbol,active); create table snapshots(isin,dataset,source,observed_on,payload,fetched_at); create table daily_bars(isin,source,day,open,high,low,close,volume); insert into universe values('I','ABC',1),('J','OLD',0),('K','XYZ',1); insert into snapshots values('I','info','yahoo','2026-11-30','{\"sector\":\"Technology\",\"trailingPE\":12}','2026-11-30'); insert into daily_bars values('I','yahoo','2026-11-27',10,12,9,11,100),('I','yahoo','2026-11-30',11,13,10,12,200),('I','yahoo','2026-12-01',12,14,11,13,300);")
        self.c.commit()
        def forbidden(*args): raise AssertionError('provider called')
        self.ns=dict(DATA={'src':{'db_dir':str(self.home)}},UNIVERSE=[('OLD','old')],SECTOR_OF={'OLD':'old'},threading=threading,time=time,MD_SRC={'pref':'yahoo','fail':{}},MDATA={'demo':None,'yahoo':None},MD_LOCK=threading.Lock(),MD_CACHE={},MD_TTL={},_AI_UNI_LOCK=threading.Lock(),_AI_UNI_CACHE={},_scan_entries=lambda p,entries=None:{'rows':[{'sym':e[0],'sector':e[1]} for e in (entries or ())], 'errors':[],'total':0},scan_summary=lambda rows,p,demo,errs:{'rows':rows,'total':len(rows),'errors':list(errs),'demo':demo},_market_api_dispatch=lambda p,b,u:{},_market_ai_core=forbidden,_portfolio_analytics_core=forbidden,_score_universe_core=forbidden,_analyze_equity_core=forbidden,_analyze_portfolio_core=forbidden)
        exec(compile(SOURCE.read_text(),str(SOURCE),'exec'),self.ns)
        self.ns['db_market_today']=lambda:dt.date(2026,12,1)
        self.ns['md_daily']=lambda s:self.ns['md_get']('daily',s,'daily',s)
    def tearDown(self): self.c.close(); self.tmp.cleanup()
    def test_dynamic_universe(self):
        self.assertEqual(self.ns['db_refresh_universe'](),2)
        self.assertEqual(self.ns['UNIVERSE'],[('ABC','Technology'),('XYZ','Unknown')])
    def test_prices_local_completed_only(self):
        rows,demo,err=self.ns['md_daily']('ABC')
        self.assertEqual([r[4] for r in rows],[11,12]); self.assertFalse(demo); self.assertIsNone(err)
    def test_warm_daily_cache_copies_and_invalidates_on_database_change(self):
        from unittest.mock import patch
        first=self.ns['db_market_daily'](self.home,'ABC')
        first.clear()
        with patch.dict(self.ns,{'db_market_open':lambda *args: self.fail('warm DB roundtrip')}):
            self.assertEqual([r[4] for r in self.ns['db_market_daily'](self.home,'ABC')],[11,12])
        self.c.execute("update daily_bars set close=12.5 where day='2026-11-30'")
        self.c.commit()
        self.assertEqual(self.ns['db_market_daily'](self.home,'ABC')[-1][4],12.5)

    def test_timestamp_independent(self):
        rows,_,_=self.ns['md_daily']('ABC')
        self.assertEqual(dt.date(1970,1,1)+dt.timedelta(days=rows[-1][0]//86400),dt.date(2026,11,30))
    def test_info(self):
        v,demo,err=self.ns['md_get']('info','ABC','quote_info','ABC')
        self.assertEqual(v['pe'],12); self.assertIsNone(v['roe']); self.assertEqual(v['source'],'yahoo_local')
    def test_missing_no_demo(self):
        rows,demo,err=self.ns['md_daily']('XYZ')
        self.assertEqual(rows,[]); self.assertFalse(demo); self.assertTrue(err)
    def test_demo_block(self):
        self.ns['MD_SRC']['pref']='demo'
        self.assertEqual(self.ns['md_daily']('ABC')[:2],([],True))
        self.assertTrue(self.ns['score_universe_quant']()['demo_blocked'])
    def test_stale(self):
        self.ns['db_market_today']=lambda:dt.date(2027,1,1)
        self.assertEqual(self.ns['md_daily']('ABC')[0],[])
    def test_portfolio_missing(self):
        with self.assertRaisesRegex(ValueError,'XYZ'): self.ns['db_require_portfolio']([{'symbol':'ABC'},{'symbol':'XYZ'}])
    def test_benchmark_missing_blocks_verdict(self):
        self.assertIsNone(self.ns['analyze_equity_full']('ABC')['verdict'])
    def test_benchmark_regular_minutes(self):
        with sqlite3.connect(self.home/'gb.db') as c:
            c.execute('create table bars(instr,t,o,h,l,c,v)')
            start=(dt.date(2026,11,27)-dt.date(1970,1,1)).days*1440
            for offset,n in [(0,375),(3*1440,375),(2*1440,1)]:
                c.executemany('insert into bars values(?,?,?,?,?,?,?)',[('N50',start+offset+555+i,10,12,9,11,0) for i in range(n)])
        c.close()
        rows,demo,err=self.ns['md_daily']('^NSEI')
        self.assertEqual(len(rows),2); self.assertIsNone(err)
    def test_benchmark_duplicate_cannot_replace_missing_minute(self):
        with sqlite3.connect(self.home/'gb.db') as c:
            c.execute('create table bars(instr,t,o,h,l,c,v)')
            start=(dt.date(2026,11,26)-dt.date(1970,1,1)).days*1440
            for offset in (0,1440,4*1440):
                times=list(range(555,930))
                if offset==1440:
                    times[10]=times[9]
                c.executemany('insert into bars values(?,?,?,?,?,?,?)',
                    [('N50',start+offset+t,10,12,9,11,1) for t in times])
        rows,demo,error=self.ns['md_daily']('^NSEI')
        self.assertIsNone(error)
        self.assertFalse(demo)
        self.assertEqual([dt.date(1970,1,1)+dt.timedelta(days=r[0]//86400) for r in rows],
                         [dt.date(2026,11,26),dt.date(2026,11,30)])
    def test_screen_ai_no_data(self):
        self.assertIn('insufficient',self.ns['mkt_ai']({'sym':'XYZ'},'key')['text'])
    def test_portfolio_alignment(self):
        rows,_,_=self.ns['md_daily']('ABC')
        self.assertEqual(len(self.ns['db_require_aligned']({'ABC':rows,'XYZ':rows})),2)
        with self.assertRaisesRegex(ValueError,'dates differ'):
            self.ns['db_require_aligned']({'ABC':rows,'XYZ':rows[1:]})
    def test_scan_coverage(self):
        result=self.ns['scan']({})
        self.assertEqual(result['universe_total'],2)
        self.assertEqual(result['history_symbols'],1)
        self.assertEqual(result['eligible_symbols'],0)
        self.assertEqual(result['excluded_symbols'],1)
        self.assertTrue(result['errors'])
    def test_scan_missing_db_no_creation(self):
        self.c.close()
        (self.home/'gb_equity.db').unlink()
        result=self.ns['scan']({})
        self.assertIsNone(result['universe_total'])
        self.assertTrue(result['errors'])
        self.assertFalse((self.home/'gb_equity.db').exists())
    def test_scan_demo_block(self):
        self.ns['MD_SRC']['pref']='demo'
        result=self.ns['scan']({})
        self.assertTrue(result['demo'])
        self.assertEqual(result['total'],0)

if __name__=='__main__': unittest.main()
