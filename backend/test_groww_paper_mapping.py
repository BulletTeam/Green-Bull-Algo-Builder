import unittest
from datetime import date, datetime, timezone
from groww_paper_mapping import resolve_options, current_expiry_choices


def spot():
    return dict(exchange='NSE', segment='CASH', exchange_token='26000', trading_symbol='NIFTY', groww_symbol='NSE-NIFTY', instrument_type='INDEX')


def option(side='CE', token='100', expiry='2026-12-10', **changes):
    row = dict(exchange='NSE', segment='FNO', exchange_token=token, trading_symbol='FIXTURE'+token,
               groww_symbol='NSE-FIXTURE-'+token, instrument_type=side, underlying_symbol_raw='NIFTY',
               underlying_exchange_token_raw='26000', expiry_date_raw=expiry, strike_price_raw='24000.00',
               lot_size_raw='65', tick_size_raw='0.05')
    row.update(changes)
    return row


class Tests(unittest.TestCase):
    def resolve(self, *rows, **kwargs):
        args = dict(exchange='NSE', spot_symbol='NIFTY', spot_token='26000', as_of=date(2026,12,3))
        args.update(kwargs)
        return resolve_options({r['groww_symbol']:r for r in rows}, **args)

    def test_exact_mapping(self):
        result = self.resolve(spot(),option(),option('PE','101'))
        self.assertEqual(result['expiry'],'2026-12-10')
        self.assertEqual(result['options'][0]['lot_size'],65)
        self.assertFalse(result['execution_eligible'])
        self.assertFalse(result['master_date_verified'])

    def test_earliest_expiry_and_dte(self):
        rows = (spot(),option(),option('PE','101'),option('CE','102','2026-12-17'),option('PE','103','2026-12-17'))
        self.assertEqual(self.resolve(*rows,min_dte=8)['expiry'],'2026-12-17')
        self.assertEqual(self.resolve(*rows)['expiry'],'2026-12-10')

    def test_cross_exchange_not_used(self):
        result = self.resolve(spot(),option(),option('PE','101'),option('PE','102',exchange='BSE'))
        self.assertEqual(len(result['options']),2)

    def test_spot_mismatch(self):
        for kwargs in ({'spot_token':'99'},{'spot_symbol':'BANKNIFTY'}):
            with self.assertRaisesRegex(ValueError,'unverified_spot'):self.resolve(spot(),option(),**kwargs)

    def test_underlying_conflict(self):
        for changes in ({'underlying_symbol_raw':'OTHER'},{'underlying_exchange_token_raw':'99'}):
            with self.assertRaisesRegex(ValueError,'conflicting_underlying'):self.resolve(spot(),option(**changes))

    def test_duplicate_decimal_strike(self):
        with self.assertRaisesRegex(ValueError,'ambiguous_option'):self.resolve(spot(),option(),option('CE','102',strike_price_raw='24000'))

    def test_invalid_metadata(self):
        for changes in ({'lot_size_raw':'1.5'},{'strike_price_raw':'NaN'},{'tick_size_raw':'0'},{'expiry_date_raw':'20261210'}):
            with self.assertRaises(ValueError):self.resolve(spot(),option(**changes))

    def test_no_silent_expiry_fallback(self):
        with self.assertRaisesRegex(ValueError,'incomplete_option_sides'):self.resolve(spot(),option(),option('PE','102','2026-12-17'))

    def test_no_eligible(self):
        with self.assertRaisesRegex(ValueError,'no_eligible_options'):self.resolve(spot(),option(expiry='2026-12-01'))


    def test_current_expiry_cutoff_and_listed_dates(self):
        rows = (spot(), option(expiry='2026-12-03'), option('PE','101','2026-12-03'),
                option('CE','102','2026-12-09'), option('PE','103','2026-12-09'),
                option('CE','104','2026-12-17'), option('PE','105','2026-12-17'))
        catalog={r['groww_symbol']:r for r in rows}
        args=dict(exchange='NSE',spot_symbol='NIFTY',spot_token='26000')
        before=current_expiry_choices(catalog,now=datetime(2026,12,3,9,59,tzinfo=timezone.utc),**args)
        self.assertEqual(before['expiries'],['2026-12-03','2026-12-09','2026-12-17'])
        after=current_expiry_choices(catalog,now=datetime(2026,12,3,10,0,tzinfo=timezone.utc),**args)
        self.assertEqual(after['default_expiry'],'2026-12-09')
        self.assertFalse(after['exchange_calendar_verified'])
        self.assertFalse(after['execution_eligible'])
        with self.assertRaisesRegex(ValueError,'timezone_required'):
            current_expiry_choices(catalog,now=datetime(2026,12,3),**args)

    def test_two_expiries_are_explicit_and_keep_contract_lots(self):
        rows = (spot(),option(),option('PE','101'),
                option('CE','102','2026-12-17',lot_size_raw='75'),
                option('PE','103','2026-12-17',lot_size_raw='75'))
        self.assertEqual(len(self.resolve(*rows)['options']),2)
        result=self.resolve(*rows,expiry_count=2)
        self.assertEqual(result['expiries'],['2026-12-10','2026-12-17'])
        self.assertEqual([(o['expiry'],o['lot_size']) for o in result['options']],
                         [('2026-12-10',65)]*2+[('2026-12-17',75)]*2)
        self.assertFalse(result['execution_eligible'])
        self.assertFalse(result['master_date_verified'])

    def test_two_expiries_fail_closed(self):
        near=(spot(),option(),option('PE','101'))
        with self.assertRaisesRegex(ValueError,'insufficient_listed_expiries'):
            self.resolve(*near,expiry_count=2)
        with self.assertRaisesRegex(ValueError,'incomplete_option_sides'):
            self.resolve(*near,option('CE','102','2026-12-17'),
                         option('CE','103','2026-12-24'),option('PE','104','2026-12-24'),
                         expiry_count=2)
        for n in (0,3,True,'2'):
            with self.assertRaisesRegex(ValueError,'invalid_expiry_count'):
                self.resolve(*near,expiry_count=n)
