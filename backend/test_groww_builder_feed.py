import unittest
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
