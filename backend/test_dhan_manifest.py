import datetime as dt
import unittest
from dhan_manifest import build, parse, preserve_starts


def row(kind, ex, sid, symbol, **kw):
    return dict(EXCH_ID=ex, SECURITY_ID=sid, INSTRUMENT=kind, SYMBOL_NAME=symbol,
                ISIN=kw.get('isin',''), SERIES='EQ', UNDERLYING_SECURITY_ID=kw.get('under',''),
                UNDERLYING_SYMBOL=kw.get('usym',''), SM_EXPIRY_DATE=kw.get('expiry',''),
                EXPIRY_FLAG=kw.get('flag',''), LOT_SIZE=kw.get('lot',''),
                STRIKE_PRICE=kw.get('strike',''), OPTION_TYPE=kw.get('option',''))


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.rows = [row('INDEX','NSE','13','NIFTY'), row('EQUITY','NSE','20','ABC',isin='ISIN1'),
                     row('OPTIDX','NSE','30','NIFTY OPTION',under='13',usym='NIFTY',flag='W',
                         expiry='2026-11-26 14:30:00',lot='65.0',strike='24000.00',option='CE'),
                     row('OPTSTK','NSE','31','ABC OPTION',under='20',usym='ABC',flag='M',
                         expiry='2026-12-31',lot='250',strike='123.45',option='PE'),
                     row('FUTSTK','NSE','32','FUT',under='20',usym='ABC',expiry='2026-12-31')]
        self.today=dt.date(2026,12,1)
        self.start=dt.date(2025,1,1)
        self.source=dict(kind='provider_csv',url='https://images.dhan.co/api-data/api-scrip-master-detailed.csv',
                         sha256='a'*64,observed_at='2026-11-30T12:00:00+00:00')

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

    def test_expired_future_observed_after_expiry_and_bounded_window(self):
        self.rows[-1].update(SM_EXPIRY_DATE='2026-01-29 14:30:00',LOT_SIZE='75')
        result,_=build(self.rows,{'ISIN1':'ABC'},self.today,self.start,source=self.source)
        future=next(x for x in result if x['spec']['instrument']=='FUTSTK')
        self.assertEqual(future['start'],'2025-10-31')
        self.assertEqual(future['end'],'2026-01-30')
        evidence=future['future_contract_evidence']
        self.assertEqual((evidence['security_id'],evidence['underlying_security_id'],evidence['expiry'],evidence['lot_size']),
                         ('32','20','2026-01-29',75))
        self.assertEqual(evidence['source'],self.source)
        self.assertEqual(evidence['underlying_symbol'],'ABC')
        self.assertNotIn('future_contract_evidence',future['spec'])
        result,stats=build(self.rows,{'ISIN1':'ABC'},self.today,dt.date(2026,2,1),source=self.source)
        future=next(x for x in result if x['spec']['instrument']=='FUTSTK')
        self.assertEqual(future['start'],future['end'])
        self.assertEqual(stats['future_windows_outside_requested_history'],1)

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


    def option_evidence(self,rows=None,stock=False,source=None):
        result,stats=build(self.rows if rows is None else rows,{'ISIN1':'ABC'},self.today,self.start,
                           stock,source=self.source if source is None else source)
        return result,stats,{e['security_id']:e for item in result for e in item.get('option_contract_evidence',[])}

    def test_exact_index_and_stock_option_metadata_no_extra_downloads(self):
        from dhan_manifest import validate_option_evidence
        result,stats,options=self.option_evidence()
        self.assertEqual(set(options),{'30','31'})
        self.assertEqual(stats['option_contracts_observed'],2)
        index,stock=options['30'],options['31']
        self.assertEqual((index['instrument'],index['exchange_segment'],index['underlying_security_id'],
                          index['underlying_symbol'],index['expiry'],index['strike_price'],index['lot_size'],index['option_type']),
                         ('OPTIDX','NSE_FNO','13','NIFTY','2026-11-26','24000',65,'CE'))
        self.assertEqual((stock['instrument'],stock['security_id'],stock['underlying_security_id'],
                          stock['expiry'],stock['strike_price'],stock['lot_size'],stock['option_type']),
                         ('OPTSTK','31','20','2026-12-31','123.45',250,'PE'))
        self.assertEqual(index['source'],self.source)
        self.assertEqual(stock['source'],self.source)
        for evidence in options.values():
            spec=dict(securityId=evidence['security_id'],instrument=evidence['instrument'],
                      exchangeSegment=evidence['exchange_segment'])
            self.assertEqual(validate_option_evidence(evidence,spec),evidence)
        self.assertFalse(any(x['endpoint']=='intraday' and x['spec']['instrument'].startswith('OPT') for x in result))
        self.assertTrue(all('option_contract_evidence' not in x['spec'] for x in result))
        self.assertEqual(sum(x['endpoint']=='rollingoption' for x in result),14)
        opted,_,more=self.option_evidence(stock=True)
        self.assertEqual(options,more)
        self.assertEqual(sum(x['endpoint']=='rollingoption' for x in opted),28)

    def test_missing_or_invalid_option_terms_rejected(self):
        for key,value in (('SECURITY_ID','0'),('SECURITY_ID','１２'),('SECURITY_ID','9'*21),
                          ('SM_EXPIRY_DATE',''),('SM_EXPIRY_DATE','2026-02-30'),
                          ('SM_EXPIRY_DATE','2026-11-26bad'),('STRIKE_PRICE',''),
                          ('STRIKE_PRICE','NaN'),('STRIKE_PRICE','-1'),('STRIKE_PRICE','0'),
                          ('LOT_SIZE',''),('LOT_SIZE','0'),('LOT_SIZE','1.5'),('LOT_SIZE','Infinity'),
                          ('OPTION_TYPE',''),('OPTION_TYPE','XX'),('UNDERLYING_SYMBOL','SENSEX')):
            with self.subTest(key=key,value=value):
                rows=self.rows[:2]+[dict(self.rows[2],**{key:value})]+self.rows[3:]
                result,stats,options=self.option_evidence(rows)
                self.assertNotIn('30',options)
                self.assertEqual(stats['rejected_derivatives'],1)
                self.assertFalse(any(x['endpoint']=='rollingoption' for x in result))

    def test_option_evidence_provenance_and_scope_fail_closed(self):
        from dhan_manifest import validate_option_evidence,validate_future_evidence
        result,_,options=self.option_evidence()
        evidence=options['30']
        spec=dict(securityId='30',exchangeSegment='NSE_FNO',instrument='OPTIDX')
        for bad in (dict(evidence,strike_price='24000.0'),dict(evidence,strike_price='NaN'),
                    dict(evidence,lot_size=True),dict(evidence,lot_size=None),dict(evidence,option_type='CALL'),
                    dict(evidence,underlying_security_id='0'),dict(evidence,expiry='2026-02-30'),
                    dict(evidence,source=dict(self.source,sha256='wrong')),
                    dict(evidence,source=dict(self.source,url='https://example.com')),
                    dict(evidence,source=dict(self.source,observed_at='2099-01-01T00:00:00+00:00')),
                    dict(evidence,source=dict(self.source,observed_at='2026-11-30T12:00:00'))):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                validate_option_evidence(bad,spec)
        with self.assertRaises(ValueError):
            validate_option_evidence(evidence,dict(spec,securityId='13'))
        future=next(x for x in result if x['spec']['instrument']=='FUTSTK')
        ev=future['future_contract_evidence']
        with self.assertRaises(ValueError):
            validate_future_evidence(dict(ev,source=dict(self.source,observed_at='2099-01-01T00:00:00+00:00')),future['spec'])
        result,stats=build(self.rows,{'ISIN1':'ABC'},self.today,self.start)
        self.assertEqual(stats['options_without_provenance'],2)
        self.assertEqual(stats['futures_without_provenance'],1)
        self.assertFalse(any('option_contract_evidence' in x or 'future_contract_evidence' in x for x in result))

    def test_option_and_cross_kind_conflicts_rejected_in_both_orders(self):
        opt=self.rows[2]
        for changed in (dict(opt,STRIKE_PRICE='24100'),dict(opt,OPTION_TYPE='PE'),
                        dict(opt,LOT_SIZE='75'),dict(opt,SM_EXPIRY_DATE='2026-12-31'),
                        dict(opt,SECURITY_ID='030'),dict(opt,INSTRUMENT='FUTIDX')):
            for pair in ([opt,changed],[changed,opt]):
                with self.subTest(pair=pair):
                    result,stats,options=self.option_evidence(self.rows[:2]+pair+self.rows[3:])
                    self.assertFalse({'30','030'}&options.keys())
                    self.assertFalse(any(x['spec']['securityId'] in ('30','030') for x in result))
                    self.assertEqual(stats['rejected_derivatives'],2)
                    self.assertFalse(any(x['endpoint']=='rollingoption' for x in result))
        _,stats,options=self.option_evidence(self.rows+[dict(opt)])
        self.assertEqual(set(options),{'30','31'})
        self.assertEqual(stats['option_contracts_observed'],2)

    def test_refresh_rejects_option_identity_and_cross_kind_reuse(self):
        old,_,_=self.option_evidence()
        opt=self.rows[2]
        for changed in (dict(opt,STRIKE_PRICE='24100'),dict(opt,OPTION_TYPE='PE'),
                        dict(opt,SM_EXPIRY_DATE='2026-12-31'),dict(opt,INSTRUMENT='FUTIDX')):
            new,_,_=self.option_evidence(self.rows[:2]+[changed]+self.rows[3:])
            with self.subTest(changed=changed),self.assertRaisesRegex(ValueError,'conflicting future or option'):
                preserve_starts(new,old)
        # Historical lot changes are observations, not a different contract ID.
        newer,_,_=self.option_evidence(self.rows[:2]+[dict(opt,LOT_SIZE='75')]+self.rows[3:],
                                       source=dict(self.source,observed_at='2026-12-01T12:00:00+00:00'))
        self.assertEqual(preserve_starts(newer,old),newer)

    def test_refresh_preserves_disappeared_option_in_archive_without_new_request(self):
        import json
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        import dhan_manifest
        import dhan_ingest
        old,_,options=self.option_evidence()
        new=[item for item in old if item['endpoint']!='rollingoption']
        new=[{key:value for key,value in item.items() if key!='option_contract_evidence'} for item in new]
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory)
            path=home/'dhan_manifest.json'
            path.write_text(json.dumps(old))
            path.chmod(0o600)
            (home/'gb_equity.db').touch()
            csv=home/'snapshot.csv'
            csv.write_text("test fixture")
            fake_legacy=MagicMock()
            fake_legacy.__enter__.return_value.execute.return_value=[]
            with patch.object(dhan_manifest,'HOME',home), \
                 patch.object(dhan_manifest,'sqlite3',SimpleNamespace(connect=lambda path:fake_legacy)), \
                 patch.object(dhan_manifest,'parse',return_value=[]), \
                 patch.object(dhan_manifest,'build',return_value=(new,{})), \
                 patch('sys.argv',['dhan_manifest','--start','2025-01-01','--csv',str(csv)]):
                dhan_manifest.main()
            stored=json.loads(path.read_text())
            self.assertFalse(any(item['endpoint']=='rollingoption' for item in stored))
            store=dhan_ingest.connect(home/'gb_dhan.db')
            try:
                rows=store.execute('select security_id from option_contract_evidence order by security_id').fetchall()
                self.assertEqual({sid for sid, in rows},set(options))
                self.assertEqual(store.execute('select count(*) from jobs').fetchone()[0],0)
            finally:
                store.close()

    def test_manifest_refresh_does_not_replace_symlink_target(self):
        import json
        import tempfile
        from pathlib import Path
        import dhan_manifest
        new,_,_=self.option_evidence()
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'dhan_manifest.json'
            target=Path(directory)/'do-not-touch'
            target.write_text(json.dumps([]))
            p.symlink_to(target)
            with self.assertRaises(OSError):
                dhan_manifest.publish_manifest(p,new)
            self.assertTrue(p.is_symlink())
            self.assertEqual(target.read_text(),'[]')

    def test_refresh_does_not_read_manifest_while_download_lock_is_held(self):
        import fcntl
        import json
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        import dhan_manifest

        old,_,_=self.option_evidence()
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory)
            manifest=home/'dhan_manifest.json'
            original=json.dumps(old)
            manifest.write_text(original)
            manifest.chmod(0o600)
            csv=home/'snapshot.csv'
            csv.write_text('master fixture')
            (home/'gb_equity.db').touch()
            legacy=MagicMock()
            legacy.__enter__.return_value.execute.return_value=[]
            (home/'.dhan_sync.lock').touch(mode=0o600)
            with (home/'.dhan_sync.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with patch.object(dhan_manifest,'HOME',home), \
                     patch.object(dhan_manifest,'sqlite3',SimpleNamespace(connect=lambda path:legacy)), \
                     patch.object(dhan_manifest,'parse',return_value=[]), \
                     patch.object(dhan_manifest,'build',return_value=(old,{})), \
                     patch.object(dhan_manifest,'preserve_starts',wraps=preserve_starts) as reconcile, \
                     patch('sys.argv',['dhan_manifest','--start','2025-01-01','--csv',str(csv)]):
                    with self.assertRaises(BlockingIOError):
                        dhan_manifest.main()
                    reconcile.assert_not_called()
            self.assertEqual(manifest.read_text(),original)
            self.assertFalse((home/'gb_dhan.db').exists())

if __name__=='__main__': unittest.main()
