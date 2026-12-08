import unittest
from gb_backend.ai.gb_ai_stop_suggest import atr, suggest

# constant range 4, no gaps -> true range 4 each bar
FLAT = [(102 + i * 0.0, 98.0, 100.0) for i in range(20)]
# trough at index 7 (low 90) confirmed by 2 later bars; then recovery
BARS = [(100, 95, 98), (102, 97, 101), (105, 99, 104), (110, 103, 108), (106, 100, 101), (103, 96, 97),
        (99, 92, 93), (96, 90, 95), (100, 93, 99), (103, 96, 102), (104, 98, 103), (106, 100, 105),
        (107, 101, 106), (108, 102, 107), (109, 103, 108), (110, 104, 109)]


class Stop(unittest.TestCase):
    def test_atr_known(self):
        self.assertEqual(atr(FLAT, 14), 4.0)
        self.assertIsNone(atr(FLAT[:14], 14))

    def test_atr_stop_and_target_long_short(self):
        r = suggest(FLAT, "BUY", 100, atr_mult=2, rr_target=2)
        self.assertEqual((r["atr_stop"]["stop"], r["atr_stop"]["target"], r["atr_stop"]["rr"]), (92.0, 116.0, 2.0))
        s = suggest(FLAT, "SELL", 100)
        self.assertEqual((s["atr_stop"]["stop"], s["atr_stop"]["target"]), (108.0, 84.0))

    def test_swing_stop_uses_confirmed_low_below_entry(self):
        r = suggest(BARS, "BUY", 108, atr_period=5)
        self.assertEqual(r["swing_stop"]["stop"], 90)
        self.assertEqual(r["swing_stop"]["swing_index"], 7)

    def test_no_swing_beyond_entry_is_none_not_guess(self):
        self.assertIsNone(suggest(BARS, "BUY", 85, atr_period=5)["swing_stop"])
        self.assertIsNone(suggest(FLAT, "BUY", 100)["swing_stop"])

    def test_insufficient_bars_and_invalid(self):
        self.assertEqual(suggest(FLAT[:5], "BUY", 100)["state"], "insufficient_bars")
        for args in ((FLAT, "HOLD", 100), (FLAT, "BUY", 0), (FLAT, "BUY", True)):
            with self.assertRaises(ValueError):
                suggest(*args)
        with self.assertRaises(ValueError):
            atr([(95, 100, 98)], 1)


    def test_nonfinite_and_malformed_assumptions_rejected_before_warmup(self):
        for kwargs in (dict(atr_mult=True),dict(atr_mult=float("inf")),dict(rr_target=float("nan")),
                       dict(rr_target="2"),dict(swing_n=0),dict(swing_n=251)):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                suggest(FLAT[:2],"BUY",100,**kwargs)

    def test_unusable_levels_are_not_reported_as_valid_stops(self):
        self.assertIsNone(suggest([(100,100,100)]*20,"BUY",100)["atr_stop"])
        self.assertIsNone(suggest(FLAT,"SELL",5,atr_mult=2,rr_target=2)["atr_stop"])
        self.assertIsNone(suggest(FLAT,"BUY",5,atr_mult=2)["atr_stop"])
        self.assertIsNone(suggest(FLAT,"SELL",100,atr_mult=1e308)["atr_stop"])
        tiny=[(1.000001,0.999999,1.0)]*20
        result=suggest(tiny,"BUY",1)["atr_stop"]
        self.assertLess(result["stop"],1)
        self.assertGreater(result["target"],1)
        self.assertGreater(result["rr"],0)


if __name__ == "__main__":
    unittest.main()
