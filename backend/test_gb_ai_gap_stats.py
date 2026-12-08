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

    def test_zero_gap_never_counted_and_invalid_parameters(self):
        flat=[(100,100,101,99,100)]*30
        r=gap_fill_stats(flat,threshold_pct=0)
        self.assertEqual((r["up"]["n"],r["down"]["n"]),(0,0))
        for kwargs in (dict(threshold_pct=True),dict(threshold_pct=float("nan")),
                       dict(threshold_pct=-1),dict(min_sample=0),dict(min_sample=True)):
            self.assertEqual(gap_fill_stats(flat,**kwargs)["state"],"invalid_input")
        self.assertEqual(gap_fill_stats(None)["state"],"invalid_input")
        self.assertEqual(gap_fill_stats([up(True)]*10001)["state"],"invalid_input")

    def test_interval_counts_and_explicit_sample_evidence(self):
        for counts in ((-1,10),(11,10),(True,10),(1,-1)):
            with self.assertRaises(ValueError):wilson_low_pct(*counts)
        with self.assertRaises(ValueError):wilson_low_pct(1,10,float("inf"))
        r=gap_fill_stats([up(True),up(False)],min_sample=3)
        self.assertEqual(r["up"],{"state":"insufficient_sample","n":2,"filled":1})
        self.assertEqual(r["observations"],2)

    def test_wilson_bounds(self):
        self.assertIsNone(wilson_low_pct(0, 0))
        self.assertAlmostEqual(wilson_low_pct(50, 100), 40.38, places=1)
        self.assertEqual(wilson_low_pct(0, 30) >= 0, True)


if __name__ == "__main__":
    unittest.main()
