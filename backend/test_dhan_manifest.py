import datetime as dt
import unittest
from dhan_manifest import build, parse, preserve_starts


def row(kind, ex, sid, symbol, **kw):
    return dict(EXCH_ID=ex, SECURITY_ID=sid, INSTRUMENT=kind, SYMBOL_NAME=symbol,
                ISIN=kw.get('isin',''), SERIES='EQ', UNDERLYING_SECURITY_ID=kw.get('under',''),
                UNDERLYING_SYMBOL=kw.get('usym',''), SM_EXPIRY_DATE=kw.get('expiry',''),
                EXPIRY_FLAG=kw.get('flag',''))


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.rows = [row('INDEX','NSE','13','NIFTY'), row('EQUITY','NSE','20','ABC',isin='ISIN1'),
                     row('OPTIDX','NSE','30','OPT',under='13',usym='NIFTY',flag='W'),
                     row('OPTSTK','NSE','31','OPT',under='20',usym='ABC',flag='M'),
                     row('FUTSTK','NSE','32','FUT',under='20',usym='ABC',expiry='2026-12-31')]
        self.today=dt.date(2026,12,1)
        self.start=dt.date(2025,1,1)

    def run_build(self, stock=False):
        return build(self.rows, {'ISIN1':'ABC'}, self.today, self.start, stock, 3)

    def test_default_index_options(self):
        result, stats = self.run_build()
        opts=[x for x in result if x['endpoint']=='rollingoption']
        self.assertEqual(len(opts),14)
        self.assertEqual({x['spec']['securityId'] for x in opts},{13})
        self.assertEqual(stats['matched_equities'],1)

    def test_stock_options_opt_in(self):
        result,_ = self.run_build(True)
        self.assertEqual(sum(x['endpoint']=='rollingoption' for x in result),28)

    def test_future_uses_contract_id(self):
        result,_ = self.run_build()
        future=next(x for x in result if x['spec']['instrument']=='FUTSTK')
        self.assertEqual(future['spec']['securityId'],'32')
        self.assertTrue(future['spec']['oi'])
        self.assertEqual(future['end'],'2027-01-01')

    def test_wrong_underlying_symbol_rejected(self):
        self.rows[2]['UNDERLYING_SYMBOL']='SENSEX'
        result,stats=self.run_build()
        self.assertEqual(stats['rejected_derivatives'],1)
        self.assertFalse(any(x['endpoint']=='rollingoption' for x in result))

    def test_expired_future_skipped(self):
        self.rows[-1]['SM_EXPIRY_DATE']='2026-11-01'
        result,_=self.run_build()
        self.assertFalse(any(x['spec']['instrument']=='FUTSTK' for x in result))

    def test_bad_schema(self):
        with self.assertRaises(ValueError): parse('a,b\n1,2')

    def test_no_index(self):
        self.rows=self.rows[1:]
        with self.assertRaises(ValueError): self.run_build()

    def test_preserve_start(self):
        spec={'securityId':'1'}
        self.assertEqual(preserve_starts([{'spec':spec,'start':'2026-12-01'}],[{'spec':spec,'start':'2026-11-01'}])[0]['start'],'2026-11-01')


if __name__=='__main__': unittest.main()
