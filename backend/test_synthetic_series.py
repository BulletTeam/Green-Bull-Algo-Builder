from copy import deepcopy
import unittest

from gb_backend.market_data.synthetic_series import build_synthetic_series


class SyntheticSeriesTests(unittest.TestCase):
    def leg(self, key, points, **terms):
        return dict(series_id=key, source="test observation", interval_seconds=60,
                    currency="INR", bars=[dict(ts=ts, close=v, observed_at=ts+60) for ts,v in points], **terms)

    def test_alignment_is_sorted_exact_and_retains_acquisition_and_missing_scope(self):
        left = self.leg("a", [(180, "8.5"), (60, "5.25")])
        right = self.leg("b", [(60, "2.5"), (120, "3")])
        original = deepcopy([left, right])
        result = build_synthetic_series("spread", [left, right])
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["points"], [{"ts": 60, "close": "2.75", "observed_at": [120,120]}])
        self.assertEqual(result["gaps"], [{"ts":120,"missing":["a"]}, {"ts":180,"missing":["b"]}])
        self.assertEqual(result["sources"][0]["series_id"], "a")
        self.assertEqual([left, right], original)
        reversed_input = dict(left, bars=list(reversed(left["bars"])))
        self.assertEqual(result, build_synthetic_series("spread", [reversed_input, right]))

    def test_ratio_and_signed_basket_preserve_zero_and_avoid_dividing_by_zero(self):
        left = self.leg("a", [(60, "0"), (120, "4"), (180, None)])
        right = self.leg("b", [(60, "2"), (120, "0"), (180, "5")])
        ratio = build_synthetic_series("ratio", [left, right])
        self.assertEqual([p["close"] for p in ratio["points"]], ["0"])
        self.assertEqual(ratio["gaps"], [{"ts":120,"reason":"zero_denominator"}, {"ts":180,"missing":["a"]}])
        weighted = build_synthetic_series("weighted", [left, right], weights=["-2", "0.5"])
        self.assertEqual([p["close"] for p in weighted["points"]], ["1", "-8"])
        self.assertFalse(weighted["execution_eligible"])
        self.assertEqual(build_synthetic_series("spread", [self.leg("a", []), right])["state"], "unavailable")

    def test_straddle_requires_same_underlying_expiry_strike_and_distinct_exact_contracts(self):
        terms = dict(underlying_id="NSE:NIFTY", expiry="2026-01-27", strike="25000")
        call = self.leg("ce", [(60,"3.1")], option_type="CE", **terms)
        put = self.leg("pe", [(60,"4.2")], option_type="PE", **terms)
        r = build_synthetic_series("straddle", [put, call])
        self.assertEqual((r["state"],r["points"][0]["close"]), ("available","7.3"))
        for changes in (dict(expiry="2026-02-24"),dict(strike="24000"),dict(underlying_id="BSE:SENSEX"),
                        dict(option_type="CE"),dict(series_id="ce"),dict(currency="USD"),
                        dict(interval_seconds=300),dict(strike=None)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                build_synthetic_series("straddle", [call, dict(put, **changes)])

    def test_duplicate_or_invalid_observations_do_not_silently_revise_the_series(self):
        other = self.leg("b", [(60, "1")])
        for points in ([(60,"1"), (60,"2")], [(60,"NaN")], [(60,"-1")], [(True,"1")]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                build_synthetic_series("spread", [self.leg("a", points), other])

    def test_ratio_does_not_depend_on_callers_decimal_settings(self):
        from decimal import Inexact, ROUND_DOWN, localcontext

        legs = [self.leg("a", [(60, "2")]), self.leg("b", [(60, "3")])]
        baseline = build_synthetic_series("ratio", legs)
        with localcontext() as ctx:
            ctx.prec = 3
            ctx.rounding = ROUND_DOWN
            ctx.traps[Inexact] = True
            self.assertEqual(build_synthetic_series("ratio", legs), baseline)

    def test_recorded_closes_keep_gaps_and_late_acquisition_after_replay(self):
        import gzip
        import json
        from datetime import date, datetime
        from pathlib import Path

        with gzip.open(Path(__file__).parent / "fixtures/gb_01_02/AADHARHFC.NS.json.gz", "rt") as src:
            rows = json.load(src)["rows"][:3]
        def series(field, index):
            points = [{
                "ts": (date.fromisoformat(row[1]) - date(1970, 1, 1)).days * 86400,
                "close": str(row[index]), "observed_at": int(datetime.fromisoformat(row[-1]).timestamp())
            } for row in rows]
            return dict(series_id="AADHARHFC.NS:" + field, source="yahoo", currency="INR",
                        interval_seconds=86400, bars=points)
        raw, adjusted = series("raw", 6), series("adjusted", 8)
        removed = adjusted["bars"].pop(1)
        result = build_synthetic_series("ratio", [raw, adjusted])
        self.assertEqual([p["ts"] for p in result["points"]], [raw["bars"][i]["ts"] for i in (0, 2)])
        self.assertEqual(result["gaps"], [{"ts":removed["ts"], "missing":[adjusted["series_id"]]}])
        self.assertEqual(result["points"][0]["observed_at"], [raw["bars"][0]["observed_at"]]*2)
        self.assertEqual(result["state"], "partial")
