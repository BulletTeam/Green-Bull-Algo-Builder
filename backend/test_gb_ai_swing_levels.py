import unittest
from gb_backend.ai.gb_ai_swing_levels import swings, levels

# (high, low, close): a clear peak at index 3 (110) and a trough at index 7 (90)
BARS = [(100, 95, 98), (102, 97, 101), (105, 99, 104), (110, 103, 108), (106, 100, 101),
        (103, 96, 97), (99, 92, 93), (96, 90, 95), (100, 93, 99), (103, 96, 102), (104, 98, 103)]


class Swing(unittest.TestCase):
    def test_peak_and_trough(self):
        s = swings(BARS, 2)
        self.assertIn((3, "high", 110), s)
        self.assertIn((7, "low", 90), s)

    def test_no_lookahead_last_bars_not_confirmed(self):
        extended = BARS + [(130, 120, 125)]  # huge bar cannot create a swing without n later bars
        self.assertEqual([x for x in swings(extended, 2) if x[0] >= len(BARS) - 1], [])

    def test_ties_are_not_swings(self):
        flat = [(100, 95, 98)] * 7
        self.assertEqual(swings(flat, 2), [])

    def test_clustering_and_kind(self):
        bars = BARS + [(105, 99, 100), (111, 104, 109), (107, 101, 103), (104, 98, 100), (101, 96, 99)]
        r = levels(bars, 2, tol_pct=1.0)
        res = [x for x in r["levels"] if x["kind"] == "resistance"]
        top = max(res, key=lambda x: x["price"])
        self.assertEqual(top["touches"], 2)  # 110 and 111 merge
        self.assertEqual(r["levels"][0]["price"], min(r["levels"], key=lambda x: abs(x["price"] - r["last_close"]))["price"])

    def test_no_swings_state(self):
        self.assertEqual(levels([(100, 95, 98)] * 7)["state"], "no_swings")

    def test_close_bounds_and_clustering_tolerance(self):
        for bad in (None,{},[(100,90,101)],[(100,90,89)],[(1e100,90,95)],
                    [(100,90,float("nan"))],[(100,90,95)]*10001):
            with self.subTest(value=str(bad)[:100]),self.assertRaises(ValueError):
                swings(bad)
        for tol in (True,-1,float("nan"),float("inf"),101):
            with self.assertRaises(ValueError):levels(BARS,tol_pct=tol)
        with self.assertRaises(ValueError):swings(BARS,251)

    def test_levels_have_explicit_confirmation_index(self):
        for width in (1,2,3):
            result=levels(BARS,width)
            for level in result["levels"]:
                self.assertEqual(level["confirmed_index"],level["last_index"]+width)
                self.assertLess(level["confirmed_index"],len(BARS))

    def test_invalid_input_raises(self):
        for bad in ([(95, 100, 98)], [(0, 0, 0)], [(100, 95)], [(True, 95, 98)]):
            with self.assertRaises(ValueError):
                swings(bad, 2)
        with self.assertRaises(ValueError):
            swings(BARS, 0)


if __name__ == "__main__":
    unittest.main()
