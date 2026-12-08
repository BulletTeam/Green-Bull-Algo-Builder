import io
import unittest
import zipfile
from unittest.mock import MagicMock, patch
import exchange_sync as m
from test_multi_provider import report, DAY

DELIVERY=b'SYMBOL, SERIES, DATE1, TTL_TRD_QNTY, DELIV_QTY, DELIV_PER\nABC, EQ, 30-Nov-2026, 100, 40, 40\nXYZ, EQ, 30-Nov-2026, 50, -, -\n'

class Tests(unittest.TestCase):
    def setUp(self): self.c=m.connect(':memory:')
    def tearDown(self): self.c.close()
    def plan(self,kinds=m.KINDS): m.plan(self.c,kinds,DAY,'2026-12-01')
    def test_urls(self):
        self.assertTrue(m.url_for('nse_eod',DAY).endswith('20261130_F_0000.csv.zip'))
        self.assertTrue(m.url_for('bse_eod',DAY).endswith('20261130_F_0000.CSV'))
        self.assertTrue(m.url_for('nse_delivery',DAY).endswith('30112026.csv'))
    def test_delivery_null_and_duplicate(self):
        self.assertEqual(m.import_delivery(self.c,DELIVERY,DAY),2)
        self.assertEqual(m.import_delivery(self.c,DELIVERY,DAY),0)
        self.assertEqual(self.c.execute('select delivery_qty,delivery_pct from delivery order by symbol').fetchall(),[(40,40),(None,None)])
    def test_wrong_date_and_ratio(self):
        for raw in (DELIVERY.replace(b'30-Nov',b'29-Nov'),DELIVERY.replace(b'40, 40',b'40, 90')):
            with self.assertRaises(ValueError): m.import_delivery(self.c,raw,DAY)
        self.assertEqual(self.c.execute('select count(*) from delivery').fetchone()[0],0)
    def test_revision_preserved(self):
        m.import_delivery(self.c,DELIVERY,DAY)
        with self.assertRaises(ValueError): m.import_delivery(self.c,DELIVERY.replace(b'40, 40',b'50, 50'),DAY)
    def test_zip(self):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z: z.writestr('a.csv',report())
        self.assertEqual(m.unpack(out.getvalue()),report())
    def test_sync_idempotent(self):
        self.plan(); self.plan()
        def fetch(k,d): return DELIVERY if k=='nse_delivery' else report('BSE' if k=='bse_eod' else 'NSE')
        m.run(self.c,fetch,lambda:True,clock=lambda:1000,delay=0)
        self.assertEqual(self.c.execute('select status,count(*) from report_jobs group by status').fetchall(),[('stored',3)])
        m.run(self.c,lambda *a:self.fail('repeat'),lambda:True,clock=lambda:1000,delay=0)
    def test_404_retry(self):
        self.plan(('nse_eod',))
        def fetch(*a): raise m.HTTPError(404)
        m.run(self.c,fetch,lambda:True,clock=lambda:1000,delay=0)
        self.assertEqual(self.c.execute('select status,next_try from report_jobs').fetchone(),('unavailable',605800))
    def test_rate_limit_isolates_exchange(self):
        self.plan(); calls=[]
        def fetch(k,d):
            calls.append(k)
            if k.startswith('nse'): raise m.HTTPError(429)
            return report('BSE')
        m.run(self.c,fetch,lambda:True,clock=lambda:1000,delay=0)
        self.assertEqual(calls,['bse_eod','nse_delivery'])
        self.assertEqual(self.c.execute("select status from report_jobs where kind='nse_eod'").fetchone(),('pending',))
    def test_storage_guard(self):
        self.plan(); m.run(self.c,lambda *a:self.fail('download'),lambda:False,delay=0)
        self.assertEqual(self.c.execute("select count(*) from report_jobs where status='pending'").fetchone()[0],3)
    def test_http_redirect_and_size(self):
        s=MagicMock(); r=s.get.return_value.__enter__.return_value; r.status_code=302
        with self.assertRaises(m.HTTPError): m.download(s,'nse_eod',DAY)
        self.assertFalse(s.get.call_args.kwargs['allow_redirects'])
        r.status_code=200; r.iter_content.return_value=[b'123',b'456']
        with patch.object(m.eod,'MAX_BYTES',5):
            with self.assertRaisesRegex(ValueError,'too large'): m.download(s,'nse_eod',DAY)

    def test_delivery_exact_counts_and_zero_volume_ratio(self):
        for raw in (DELIVERY.replace(b'100, 40, 40',b'9223372036854775808, 40, 40'),
                    DELIVERY.replace(b'100, 40, 40',b'0, 0, 1'),
                    DELIVERY.replace(b'DELIV_PER\n',b'DELIV_PER, DELIV_PER\n'),
                    DELIVERY.replace(b'100, 40, 40',b'100, 40, 40, extra')):
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                m.import_delivery(self.c,raw,DAY)
        self.assertEqual(self.c.execute('select count(*) from delivery').fetchone()[0],0)
        exact=DELIVERY.replace(b'100, 40, 40',b'9007199254740993, -, -')
        m.import_delivery(self.c,exact,DAY)
        self.assertEqual(self.c.execute("select volume from delivery where symbol='ABC'").fetchone()[0],9007199254740993)

    def test_reserve_rechecked_after_download_without_state_change(self):
        self.plan(('nse_eod',))
        fetch=MagicMock(return_value=report())
        space=MagicMock(side_effect=[True,False])
        m.run(self.c,fetch,space,clock=lambda:1000,delay=0)
        fetch.assert_called_once()
        self.assertEqual(self.c.execute('select status,attempts from report_jobs').fetchone(),('pending',0))
        self.assertEqual(self.c.execute('select count(*) from reports').fetchone()[0],0)

    def test_invalid_report_budget_never_calls_fetch(self):
        self.plan(('nse_eod',));fetch=MagicMock()
        for kwargs in (dict(limit=True),dict(limit=101),dict(delay=float('nan')),dict(delay=-1)):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                m.run(self.c,fetch,lambda:True,**kwargs)
        fetch.assert_not_called()
        for kinds,lo,hi in (([],DAY,'2026-12-01'),(('nse_eod','nse_eod'),DAY,'2026-12-01'),
                            (('nse_eod',),'2024-01-01','2026-12-01')):
            with self.assertRaises(ValueError):m.plan(self.c,kinds,lo,hi)

if __name__=='__main__': unittest.main()
