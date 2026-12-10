import unittest
from unittest.mock import patch
from contextlib import contextmanager
from datetime import datetime
from groww_paper_candles import IST,EPOCH,bounds
from groww_builder_feed import GrowwPaperFeed


def catalog():
    spot=dict(exchange='NSE',segment='CASH',trading_symbol='NIFTY',instrument_type='INDEX',
              exchange_token='26000',groww_symbol='NSE-NIFTY')
    rows={spot['groww_symbol']:spot}
    for i,side in enumerate(('CE','PE')):
        row=dict(exchange='NSE',segment='FNO',trading_symbol='FIXTURE'+side,instrument_type=side,
                 exchange_token=str(100+i),groww_symbol='NSE-FIXTURE-'+side,
                 underlying_symbol_raw='NIFTY',underlying_exchange_token_raw='26000',
                 expiry_date_raw='2026-12-10',strike_price_raw='24000',lot_size_raw='65',tick_size_raw='0.05')
        rows[row['groww_symbol']]=row
    return rows


class Session:
    def __enter__(self):return self
    def __exit__(self,*args):pass


class Tests(unittest.TestCase):
    def setUp(self):
        self.minute=int((datetime(2026,12,3,9,17)-EPOCH).total_seconds()/60)
        self.cred=['fixture-token','FIXTURE']
        self.calls=[]
        self.gap=False
        def reader(s,token,ucc,**kw):
            self.calls.append((token,ucc,kw))
            start,end=bounds(kw['now'])
            first=int((start-EPOCH).total_seconds()/60)
            rows=[(first+i,100,102,99,101,10) for i in range(2)]
            return {'rows':rows[1:] if self.gap else rows,'missing_minutes':int(self.gap)}
        self.feed=GrowwPaperFeed(lambda:tuple(self.cred),catalog_loader=catalog,candle_reader=reader,
                                 session_factory=Session,pause=lambda _:None)
        self.feed.set_minute(self.minute)
        self.key='NSE_INDEX|Nifty 50'

    def test_adapter_contracts_and_rows(self):
        st,contracts=self.feed.contracts(self.key)
        self.assertEqual(st,200)
        self.assertEqual({c['instrument_type'] for c in contracts},{'CE','PE'})
        self.assertEqual(contracts[0]['lot_size'],65)
        self.assertEqual(len(self.feed.spot_today(self.key)[1]),2)
        self.assertEqual(len(self.feed.option_today(contracts[0]['instrument_key'])[1]),2)
        self.assertEqual([c[2]['segment'] for c in self.calls],['CASH','FNO'])
        self.assertEqual(self.calls[0][2]['now'].tzinfo,IST)

    def test_previous_day_selection_is_fenced_before_candle_request(self):
        self.feed.contracts(self.key)
        self.feed.set_minute(self.minute+1440)
        with self.assertRaises(ValueError):self.feed.option_today('NSE-FIXTURE-CE')
        with self.assertRaises(ValueError):self.feed.spot_identity()
        self.assertFalse(self.calls)
        self.feed.contracts(self.key)
        self.assertEqual(len(self.feed.spot_today(self.key)[1]),2)

    def test_cache_clock_regression_cannot_preserve_old_rows(self):
        from groww_builder_feed import PaperMinuteCache
        clock=[20]
        cache=PaperMinuteCache(clock=lambda:clock[0])
        cache.put(('fixture-scope',),[(1,100,102,99,101,10)])
        clock[0]=19
        self.assertIsNone(cache.get(('fixture-scope',)))
        clock[0]=20
        self.assertIsNone(cache.get(('fixture-scope',)))

    def test_contract_selection_waits_for_in_progress_public_read(self):
        from threading import Event,Thread
        self.feed.contracts(self.key)
        entered=Event();release=Event();started=Event();selected=Event()
        failures=[]
        def read(*args):
            entered.set()
            if not release.wait(2):raise RuntimeError("fixture wait timed out")
            return 200,[]
        def replace():
            started.set()
            try:self.feed.contracts(self.key)
            except Exception as exc:failures.append(exc)
            finally:selected.set()
        with patch.object(self.feed,'_read',side_effect=read):
            reading=Thread(target=self.feed.spot_today,args=(self.key,))
            reading.start()
            self.assertTrue(entered.wait(1))
            refreshing=Thread(target=replace)
            refreshing.start()
            try:
                self.assertTrue(started.wait(1))
                self.assertFalse(selected.wait(.15))
            finally:
                release.set()
                reading.join(2);refreshing.join(2)
        self.assertTrue(selected.is_set())
        self.assertFalse(failures)

    def test_gap_rejected(self):
        self.feed.contracts(self.key)
        self.gap=True
        self.assertEqual(self.feed.spot_today(self.key),(200,[]))

    def test_cross_account_and_unknown_option_rejected(self):
        self.feed.contracts(self.key)
        with self.assertRaises(ValueError):self.feed.option_today('NSE-UNKNOWN')
        self.cred[1]='OTHER'
        with self.assertRaisesRegex(ValueError,'account changed'):self.feed.spot_today(self.key)
        self.assertFalse(self.calls)

    def test_unsupported_index(self):
        with self.assertRaisesRegex(ValueError,'underlying unsupported'):self.feed.contracts('NSE_INDEX|Nifty Fin Service')

    def test_minimum_expiry(self):
        with self.assertRaisesRegex(ValueError,'no_eligible_options'):self.feed.contracts(self.key,min_dte=8)

    def test_same_minute_rotation_does_not_mix_spot_and_option(self):
        self.feed.contracts(self.key)
        self.feed.spot_today(self.key)
        self.cred[0]='renewed-token'
        self.feed.set_minute(self.minute)
        with self.assertRaisesRegex(ValueError,'within paper minute'):
            self.feed.option_today('NSE-FIXTURE-CE')
        self.assertEqual(len(self.calls),1)
        self.feed.set_minute(self.minute+1)
        self.feed.contracts(self.key)
        self.feed.spot_today(self.key)
        self.assertEqual(self.calls[-1][0],'renewed-token')

    def test_production_path_verifies_once_per_minute_and_on_error(self):
        self.feed.candle_reader=None
        self.feed.contracts(self.key)
        def read(session,token,**kw):
            start,end=bounds(kw['now'])
            first=int((start-EPOCH).total_seconds()/60)
            n=int((end-start).total_seconds()/60)
            return {'rows':[(first+i,100,102,99,101,10) for i in range(n)],'missing_minutes':0}
        with patch('groww_builder_feed.verify_account',return_value='fixture-token') as verify, \
             patch('groww_builder_feed._fetch_verified',side_effect=read) as fetch:
            self.feed.spot_today(self.key)
            self.feed.option_today('NSE-FIXTURE-CE')
            self.assertEqual(verify.call_count,1)
            self.assertEqual(fetch.call_count,2)
            fetch.side_effect=ValueError('fixture denial')
            with self.assertRaisesRegex(ValueError,'unavailable'):
                self.feed.option_today('NSE-FIXTURE-PE')
            fetch.side_effect=read
            self.feed.spot_today(self.key)
            self.assertEqual(verify.call_count,2)
            self.feed.set_minute(self.minute+1)
            self.feed.spot_today(self.key)
            self.assertEqual(verify.call_count,3)
            self.cred[0]='new-token'
            with self.assertRaisesRegex(ValueError,'within paper minute'):
                self.feed.option_today('NSE-FIXTURE-PE')
            self.assertEqual(verify.call_count,3)

    def test_identity_denial_prevents_candle_request(self):
        self.feed.candle_reader=None
        self.feed.contracts(self.key)
        with patch('groww_builder_feed.verify_account',side_effect=ValueError('account mismatch')), \
             patch('groww_builder_feed._fetch_verified') as fetch:
            with self.assertRaisesRegex(ValueError,'unavailable'):
                self.feed.spot_today(self.key)
            fetch.assert_not_called()

    def test_rotation_during_verification_prevents_candle_request(self):
        self.feed.candle_reader=None
        self.feed.contracts(self.key)
        def rotate(*args):
            self.cred[0]='new-token'
            return 'fixture-token'
        with patch('groww_builder_feed.verify_account',side_effect=rotate), \
             patch('groww_builder_feed._fetch_verified') as fetch:
            with self.assertRaisesRegex(ValueError,'unavailable'):
                self.feed.spot_today(self.key)
            fetch.assert_not_called()


    def test_shared_transport_guard_prevents_broker_io_when_busy(self):
        self.feed.contracts(self.key)
        @contextmanager
        def busy():
            raise ValueError("transport busy")
            yield
        self.feed.transport_guard=busy
        with self.assertRaisesRegex(ValueError,"transport busy"):
            self.feed.spot_today(self.key)
        self.assertFalse(self.calls)

    def test_explicit_two_expiry_feed_and_exact_option_reads(self):
        rows=catalog()
        for side,token in (('CE','102'),('PE','103')):
            near=rows['NSE-FIXTURE-'+side]
            far=dict(near,groww_symbol='NSE-FAR-'+side,exchange_token=token,
                     expiry_date_raw='2026-12-17',lot_size_raw='75')
            rows[far['groww_symbol']]=far
        self.feed.catalog_loader=lambda:rows
        _,near=self.feed.contracts(self.key)
        self.assertEqual(len(near),2)
        with self.assertRaisesRegex(ValueError,'option mapping mismatch'):
            self.feed.option_today('NSE-FAR-CE')
        _,both=self.feed.contracts(self.key,expiry_count=2)
        self.assertEqual({(c['expiry'],c['lot_size']) for c in both},
                         {('2026-12-10',65),('2026-12-17',75)})
        self.assertEqual(len(self.feed.option_today('NSE-FAR-CE')[1]),2)
        self.assertEqual(self.calls[-1][2]['groww_symbol'],'NSE-FAR-CE')
        self.feed.contracts(self.key)
        with self.assertRaisesRegex(ValueError,'option mapping mismatch'):
            self.feed.option_today('NSE-FAR-CE')

    def test_failed_expiry_selection_invalidates_mapping(self):
        self.feed.contracts(self.key)
        with self.assertRaisesRegex(ValueError,'insufficient_listed_expiries'):
            self.feed.contracts(self.key,expiry_count=2)
        with self.assertRaisesRegex(ValueError,'option mapping mismatch'):
            self.feed.option_today('NSE-FIXTURE-CE')
        with self.assertRaisesRegex(ValueError,'spot mapping mismatch'):
            self.feed.spot_today(self.key)
        self.assertFalse(self.calls)
