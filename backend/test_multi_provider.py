import datetime as dt
import io
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock
import broker_router as b
import exchange_eod as e

DAY='2026-11-30'; DAY2='2026-11-27'; ISIN='INE000A01001'
ROW=(DAY,10,12,9,11,100,None)
HEADER='TradDt,Src,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol\n'
def report(ex='NSE',close=11): return (HEADER+f'{DAY},{ex},{ISIN},ABC,EQ,10,12,9,{close},100\n').encode()
class Adapter:
    def __init__(self,name,rows): self.name=name; self.rows=rows; self.calls=0
    def fetch(self,*args):
        self.calls+=1
        if isinstance(self.rows,Exception): raise self.rows
        return self.rows

class Tests(unittest.TestCase):
    def setUp(self): self.c=b.connect(':memory:'); self.e=e.connect(':memory:')
    def tearDown(self): self.c.close(); self.e.close()
    def route(self,adapters,days=(DAY,)): return b.route(self.c,adapters,'NSE',ISIN,days,lambda:1000)
    def test_fallback(self):
        a=Adapter('first',b.Unavailable()); z=Adapter('second',[ROW]); self.assertEqual(self.route([a,z]),[]); self.assertEqual(z.calls,1)
    def test_partial(self):
        self.assertEqual(self.route([Adapter('first',[ROW])],(DAY,DAY2)),[DAY2])
    def test_no_repeat(self):
        a=Adapter('first',[ROW]); self.route([a]); self.route([a]); self.assertEqual(a.calls,1)
    def test_rate_limit(self):
        a=Adapter('first',b.RateLimited()); self.route([a]); self.route([a]); self.assertEqual(a.calls,1)
    def test_invalid(self):
        self.assertEqual(self.route([Adapter('first',[(DAY,10,8,9,11,100,None)])]),[DAY]); self.assertEqual(self.c.execute('select count(*) from daily').fetchone()[0],0)
    def test_conflicts(self):
        self.route([Adapter('first',[ROW])]); self.route([Adapter('second',[(DAY,10,12,9,12,100,None),(DAY2,*ROW[1:])])],(DAY,DAY2)); self.assertEqual(b.disagreements(self.c,'NSE',ISIN,DAY),[('first','second')])
    def test_upstox(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'upstox_token.txt'; p.write_text('fake'); p.chmod(0o600)
            s=Mock(); s.get.return_value.status_code=200; s.get.return_value.json.return_value={'data':{'candles':[[DAY+'T00:00:00+05:30',*ROW[1:]]]}}
            self.assertEqual(b.UpstoxDaily(d,s).fetch('NSE',ISIN,DAY,'2026-12-01'),[ROW]); self.assertFalse(s.get.call_args.kwargs['allow_redirects'])
            p.chmod(0o644)
            with self.assertRaises(b.Unavailable): b.token(d,p.name)
    def test_import_and_duplicate(self):
        self.assertEqual(e.store(self.e,report(),'NSE',DAY),1); self.assertEqual(e.store(self.e,report(),'NSE',DAY),0)
    def test_exchange_separate(self):
        e.store(self.e,report(),'NSE',DAY); e.store(self.e,report('BSE'),'BSE',DAY); self.assertEqual(self.e.execute('select count(*) from eod').fetchone()[0],2)
    def test_revision(self):
        e.store(self.e,report(),'NSE',DAY)
        with self.assertRaises(ValueError): e.store(self.e,report(close=12),'NSE',DAY)
        self.assertEqual(self.e.execute('select c from eod').fetchone()[0],11)
    def test_wrong_exchange(self):
        with self.assertRaises(ValueError): e.store(self.e,report(),'BSE',DAY)
    def test_zip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.zip'
            with zipfile.ZipFile(p,'w') as z: z.writestr('sample.csv',report())
            self.assertEqual(e.read_report(p),report())
            with zipfile.ZipFile(p,'a') as z: z.writestr('other.csv',report())
            with self.assertRaises(ValueError): e.read_report(p)

    def test_exchange_volume_does_not_round_or_accept_fractional_counts(self):
        for v in (b'9007199254740993',b'1.5',b'NaN',b'-1'):
            raw=report().replace(b',100\n',b','+v+b'\n')
            with self.subTest(volume=v),self.assertRaises(ValueError):
                e.store(self.e,raw,'NSE',DAY)
        self.assertEqual(self.e.execute('select count(*) from reports').fetchone()[0],0)
        raw=report().replace(b',100\n',b',9007199254740991\n')
        self.assertEqual(e.store(self.e,raw,'NSE',DAY),1)
        self.assertEqual(int(self.e.execute('select volume from eod').fetchone()[0]),9007199254740991)

    def test_exchange_rejects_ambiguous_headers_and_ragged_rows(self):
        for raw in (report().replace(b'TtlTradgVol\n',b'TtlTradgVol,TtlTradgVol\n').replace(b',100\n',b',100,100\n'),
                    report().replace(b',100\n',b'\n'),
                    report().replace(b',100\n',b',100,extra\n')):
            with self.subTest(raw=raw),self.assertRaises(ValueError):e.parse(raw,'NSE',DAY)

    def test_exchange_report_path_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.csv';p.write_bytes(report())
            link=Path(d)/'link.csv';link.symlink_to(p)
            with self.assertRaises(ValueError):e.read_report(link)

if __name__=='__main__': unittest.main()
