"""Synthetic series fixtures; no data provider, live route or broker call."""
from copy import deepcopy
from unittest import TestCase

from gb_backend.market_data.synthetic_series import build_series


def bar(ts, opening, high, low, close, seen="2025-01-03T00:00:00Z"):
    return dict(ts=ts,open=opening,high=high,low=low,close=close,observed_at=seen)


def leg(name,*bars, **fields):
    return dict(series_id=name,source="archive_fixture",interval_minutes=1,bars=list(bars),**fields)


class SyntheticSeriesTests(TestCase):
    def setUp(self):
        self.ts=1735776000
        self.a=leg("a",bar(self.ts,"10","15","8","12"))
        self.b=leg("b",bar(self.ts,"4","9","2","6"))

    def test_spread_has_conservative_envelope_and_exact_open_close(self):
        r=build_series([self.a,self.b],mode="spread")
        b=r["bars"][0]
        self.assertEqual((b["open"],b["close"],b["low_bound"],b["high_bound"]),("6","6","-1","13"))
        self.assertEqual(r["extrema"],"conservative_envelope_not_observed_high_low")
        self.assertEqual(r["state"],"aligned")
        self.assertFalse(r["execution_eligible"])
        self.assertFalse(r["live"])

    def test_ratio_zero_and_missing_rows_are_not_filled(self):
        b=deepcopy(self.b)
        b["bars"][0]["low"]="0"
        b["bars"].append(bar(self.ts+60,1,1,1,1))
        r=build_series([self.a,b],mode="ratio")
        self.assertEqual(r["state"],"unavailable")
        self.assertEqual(r["zero_denominator_intervals"],1)
        self.assertEqual(r["missing_intervals"],1)
        self.assertEqual(r["bars"],[])
        ok=build_series([self.a,self.b],mode="ratio")["bars"][0]
        self.assertEqual((ok["open"],ok["close"]),("2.5","2"))
        self.assertNotEqual(ok["low_bound"],ok["high_bound"])

    def test_cutoff_filters_later_acquisitions_and_preserves_gaps(self):
        b=deepcopy(self.b)
        b["bars"][0]["observed_at"]="2025-01-04T00:00:00Z"
        r=build_series([self.a,b],mode="weighted",weights=["0.25","-2"],as_of="2025-01-03T06:00:00+05:30")
        self.assertEqual(r["as_of"],"2025-01-03T00:30:00+00:00")
        self.assertEqual(r["missing_intervals"],1)
        self.assertEqual(r["bars"],[])
        r=build_series([self.a,b],mode="weighted",weights=["0.25","-2"])
        self.assertEqual(r["bars"][0]["open"],"-5.5")
        self.assertEqual(r["bars"][0]["source_observed_at"][1],"2025-01-04T00:00:00+00:00")

    def test_straddle_requires_exact_contracts_and_counterparts(self):
        ce=dict(underlying="NIFTY",expiry="2025-01-09",strike="26000",option_type="CE")
        call=dict(self.a,contract=ce)
        put=dict(self.b,contract=dict(ce,option_type="PE"))
        r=build_series([call,put],mode="straddle")
        self.assertEqual(r["bars"][0]["close"],"18")
        for change in (dict(option_type="CE"),dict(expiry="2025-01-16"),dict(strike="26100")):
            with self.subTest(change=change),self.assertRaises(ValueError):
                build_series([call,dict(put,contract=dict(put["contract"],**change))],mode="straddle")

    def test_invalid_identity_bar_and_scope_fail_closed(self):
        for malformed in (dict(self.b,series_id="a"),dict(self.b,interval_minutes=True),
                          dict(self.b,bars=[*self.b["bars"],*self.b["bars"]]),
                          dict(self.b,bars=[dict(self.b["bars"][0],observed_at="2024-01-01T00:00:00Z")]),
                          dict(self.b,bars=[dict(self.b["bars"][0],close="1e999")]),
                          dict(self.b,bars=[dict(self.b["bars"][0],close="10")])):
            with self.subTest(malformed=malformed),self.assertRaises(ValueError):
                build_series([self.a,malformed],mode="spread")
