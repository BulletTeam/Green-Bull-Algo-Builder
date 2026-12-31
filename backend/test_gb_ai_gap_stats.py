import unittest
from gb_backend.ai.gb_ai_gap_stats import gap_fill_stats, wilson_low_pct


def up(filled):  # gap up 1%: prev 100, open 101
    return (100, 101, 102, 99.5 if filled else 100.5, 101.5)


def down(filled):  # gap down 1%
    return (100, 99, 100.5 if filled else 99.5, 98, 98.5)


class Gap(unittest.TestCase):
    def test_fill_rates_known(self):
        days = [up(i < 20) for i in range(40)] + [down(i < 6) for i in range(30)]
        r = gap_fill_stats(days)
        self.assertEqual((r["up"]["n"], r["up"]["fill_rate_pct"]), (40, 50.0))
        self.assertEqual((r["down"]["n"], r["down"]["fill_rate_pct"]), (30, 20.0))
        self.assertAlmostEqual(r["up"]["avg_gap_pct"], 1.0, places=3)
        self.assertLess(r["up"]["fill_rate_wilson_low_pct"], 50.0)

    def test_small_gaps_ignored_and_sample_guard(self):
        small = [(100, 100.1, 101, 99, 100.5)] * 50
        r = gap_fill_stats(small)
        self.assertEqual((r["up"]["state"], r["up"]["n"]), ("insufficient_sample", 0))
        few = gap_fill_stats([up(True)] * 10)
        self.assertEqual(few["up"]["state"], "insufficient_sample")
        self.assertNotIn("fill_rate_pct", few["up"])

    def test_invalid_bar_rejected(self):
        self.assertEqual(gap_fill_stats([(100, 101, 100, 99, 101)])["state"], "invalid_input")  # high < open
        self.assertEqual(gap_fill_stats([(100, 101)])["state"], "invalid_input")
        self.assertEqual(gap_fill_stats([(0, 1, 2, 1, 1)])["state"], "invalid_input")

    def test_exact_inclusive_decimal_gap_threshold_in_both_directions(self):
        up_boundary=(100,100.3,101,99,100)
        down_boundary=(100,99.7,101,99,100)
        r=gap_fill_stats([up_boundary]*30+[down_boundary]*30)
        for side in ("up","down"):
            self.assertEqual((r[side]["state"],r[side]["n"],r[side]["fill_rate_pct"],r[side]["avg_gap_pct"]),
                             ("ok",30,100.0,0.3))
        for opening,expected in (("100.299999999999999999",0),("100.300000000000000001",1),
                                 ("99.700000000000000001",0),("99.699999999999999999",1)):
            result=gap_fill_stats([("100",opening,"101","99","100")])
            self.assertEqual(sum(result[side]["n"] for side in ("up","down")),expected)

    def test_invalid_threshold_and_sample_bounds_are_not_observations(self):
        for threshold in (0,-1,float("nan"),float("inf"),True,"garbage"):
            self.assertEqual(gap_fill_stats([up(True)],threshold_pct=threshold),{"state":"invalid_input"})
        for sample in (0,-1,True,1.5,"30"):
            self.assertEqual(gap_fill_stats([up(True)],min_sample=sample),{"state":"invalid_input"})
        self.assertEqual(gap_fill_stats(None),{"state":"invalid_input"})

    def test_wilson_bounds(self):
        self.assertIsNone(wilson_low_pct(0, 0))
        self.assertAlmostEqual(wilson_low_pct(50, 100), 40.38, places=1)
        self.assertEqual(wilson_low_pct(0, 30) >= 0, True)


if __name__ == "__main__":
    unittest.main()
