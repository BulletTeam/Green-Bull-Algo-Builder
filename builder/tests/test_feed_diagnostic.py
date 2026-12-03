from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class FeedDiagnosticTests(unittest.TestCase):
    def check(self, kind="CE", spot=2000, option=2000):
        feed = Mock()
        feed.has_token.return_value = True
        feed.spot_today.return_value = 200, [(spot, 1, 1, 1, 1, 1)]
        feed.option_today.return_value = 200, [(option, 1, 1, 1, 1, 1)]
        feed.contracts.return_value = 200, [dict(expiry="1970-01-04", instrument_type=kind,
                                                  strike_price=1, instrument_key="fixture")]
        with patch.object(gb, "make_feed", return_value=feed), patch.object(gb, "ist_now", return_value=(2000, 1)):
            result = gb.live_selftest("N50")
        return result, feed

    def test_today_spot_and_call_required(self):
        result, feed = self.check()
        self.assertTrue(result["all_ok"])
        feed.option_today.assert_called_once_with("fixture")
        result, feed = self.check(kind="PE")
        self.assertFalse(result["all_ok"])
        self.assertFalse(result["checks"][-1]["ok"])
        feed.option_today.assert_not_called()

    def test_previous_day_and_future_bars(self):
        for minute in (500, 2001):
            with self.subTest(minute=minute):
                self.assertFalse(self.check(spot=minute)[0]["all_ok"])
                self.assertFalse(self.check(option=minute)[0]["all_ok"])
