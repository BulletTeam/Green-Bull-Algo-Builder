import unittest
from datetime import datetime, timedelta, timezone
from groww_market_window import market_window_seconds, IST, MAX_MARKET_SECONDS


class MarketWindowTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 3, 9, 15, tzinfo=IST)
        self.expiry = self.start + timedelta(days=1)

    def test_session_cap(self):
        self.assertEqual(market_window_seconds(self.start, self.expiry), MAX_MARKET_SECONDS)
        self.assertEqual(market_window_seconds(self.start + timedelta(hours=1), self.expiry), 18900)

    def test_earlier_expiry_and_floor(self):
        self.assertEqual(market_window_seconds(self.start, self.start + timedelta(seconds=120.9)), 120)
        self.assertEqual(market_window_seconds(self.start.astimezone(timezone.utc), self.expiry), MAX_MARKET_SECONDS)

    def test_outside_window(self):
        for now in (self.start - timedelta(seconds=1), self.start + timedelta(hours=6, minutes=15), self.start + timedelta(days=2)):
            with self.assertRaisesRegex(ValueError, 'outside_nominal_market_window'):
                market_window_seconds(now, self.expiry)

    def test_short_or_expired(self):
        for expiry in (self.start - timedelta(seconds=1), self.start + timedelta(seconds=4.9)):
            with self.assertRaisesRegex(ValueError, 'market_window_too_short'):
                market_window_seconds(self.start, expiry)
        with self.assertRaisesRegex(ValueError, 'market_window_too_short'):
            market_window_seconds(self.start + timedelta(seconds=MAX_MARKET_SECONDS-4), self.expiry)

    def test_naive_invalid(self):
        for now, expiry in ((self.start.replace(tzinfo=None), self.expiry), (self.start, None)):
            with self.assertRaisesRegex(ValueError, 'aware_timestamp_required'):
                market_window_seconds(now, expiry)
