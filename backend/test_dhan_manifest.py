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


    def test_conflicting_future_master_rows_rejected_in_both_orders(self):
        future=self.rows[-1]
        for changed in (dict(future,SM_EXPIRY_DATE='2027-01-28'),
                        dict(future,UNDERLYING_SECURITY_ID='13',UNDERLYING_SYMBOL='NIFTY',INSTRUMENT='FUTIDX'),
                        dict(future,INSTRUMENT='OPTSTK')):
            for pair in ([future,changed],[changed,future]):
                with self.subTest(pair=pair):
                    result,stats=build(self.rows[:-1]+pair,{'ISIN1':'ABC'},self.today,self.start)
                    self.assertFalse(any(x['spec']['instrument'].startswith('FUT') for x in result))
                    self.assertGreaterEqual(stats['rejected_derivatives'],1)

    def test_duplicate_identical_future_collapses(self):
        self.rows.append(dict(self.rows[-1]))
        result,_=self.run_build()
        self.assertEqual(sum(x['spec']['instrument']=='FUTSTK' for x in result),1)

    def test_invalid_future_security_identity_rejected(self):
        for sid in ('0','１２','9'*21):
            with self.subTest(sid=sid):
                self.rows[-1]['SECURITY_ID']=sid
                result,stats=self.run_build()
                self.assertFalse(any(x['spec']['instrument']=='FUTSTK' for x in result))
                self.assertEqual(stats['rejected_derivatives'],1)

    def test_preserve_start_rejects_future_id_expiry_reuse(self):
        result,_=self.run_build()
        future=next(x for x in result if x['spec']['instrument']=='FUTSTK')
        old=dict(future,start='2026-09-01',end='2026-11-01')
        with self.assertRaisesRegex(ValueError,'conflicting future'):
            preserve_starts([dict(future)],[old])
        with self.assertRaisesRegex(ValueError,'conflicting future'):
            preserve_starts([dict(future)],[old,dict(future)])
        matching=dict(future,start='2026-09-01')
        self.assertEqual(preserve_starts([dict(future)],[matching])[0]['start'],'2026-09-01')


    def test_futures_metadata_only_from_observed_master(self):
        source=dict(kind='provider_csv',url='https://images.dhan.co/api-data/api-scrip-master-detailed.csv',
                    sha256='a'*64,observed_at='2026-11-30T12:00:00+00:00')
        self.rows[-1]['LOT_SIZE']='65.0'
        result,_=build(self.rows,{'ISIN1':'ABC'},self.today,self.start,source=source)
        future=next(x for x in result if x['spec']['instrument']=='FUTSTK')
        evidence=future['future_contract_evidence']
        self.assertEqual((evidence['security_id'],evidence['underlying_security_id'],evidence['expiry'],evidence['lot_size']),
                         ('32','20','2026-12-31',65))
        self.assertEqual(evidence['source'],source)
        self.assertNotIn('future_contract_evidence',future['spec'])
        self.rows[-1].pop('LOT_SIZE')
        result,_=build(self.rows,{'ISIN1':'ABC'},self.today,self.start,source=source)
        self.assertIsNone(next(x for x in result if x['spec']['instrument']=='FUTSTK')['future_contract_evidence']['lot_size'])
        self.rows[-1]['LOT_SIZE']='1.5'
        result,_=build(self.rows,{'ISIN1':'ABC'},self.today,self.start,source=source)
        self.assertFalse(any(x['spec']['instrument']=='FUTSTK' for x in result))


    def test_expired_contracts_from_recorded_dhan_master(self):
        # Exact selected fields from the Dhan detailed master retrieved 2026-12-08.
        header = 'EXCH_ID,SECURITY_ID,INSTRUMENT,ISIN,SYMBOL_NAME,UNDERLYING_SECURITY_ID,UNDERLYING_SYMBOL,SM_EXPIRY_DATE,EXPIRY_FLAG,LOT_SIZE,STRIKE_PRICE,OPTION_TYPE'
        records = """NSE,13,INDEX,NA,NIFTY,13,NIFTY,0001-01-01,N,1.0,,XX
NSE,58875,FUTIDX,NA,NIFTY-Dec2026-FUT,26000,NIFTY,2026-12-29,M,65.0,-0.01000,XX
NSE,42714,OPTIDX,NA,NIFTY-Dec2026-25000-CE,26000,NIFTY,2026-12-08,W,65.0,25000.00000,CE"""
        source = dict(kind='provider_csv', url='https://images.dhan.co/api-data/api-scrip-master-detailed.csv',
                      sha256='8e99c9a72efbd02d57c77d5502c062ae4ae2433179d7d2fe06e250bc7854b6d9', observed_at='2026-12-08T00:00:00+00:00')
        rows = parse(header+'\n'+records)
        snapshot_day = dt.date(2027,1,1)
        result,_ = build(rows,{},snapshot_day,dt.date(2026,12,1),band=0,source=source)
        future = next(x for x in result if 'future_contract_evidence' in x)
        self.assertEqual((future['spec']['securityId'],future['start'],future['end']),
                         ('58875','2026-12-01','2026-12-30'))
        evidence = next(x for x in result if 'option_contracts' in x)['option_contracts'][0]
        self.assertEqual((evidence['security_id'],evidence['expiry'],evidence['strike'],evidence['option_type'],
                          evidence['lot_size'],evidence['underlying_security_id'],evidence['request_underlying_id']),
                         ('42714','2026-12-08','25000','CE',65,'26000','13'))
        self.assertEqual(evidence['source'],source)

if __name__=='__main__': unittest.main()
