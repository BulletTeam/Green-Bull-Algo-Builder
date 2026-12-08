import unittest
from gb_backend.ai.gb_ai_confluence import confluence


def R(**kw):
    return [dict(timeframe=k, bias=v) for k, v in kw.items()]


class Confluence(unittest.TestCase):
    def test_all_bull(self):
        r = confluence(R(**{"15m": "bull", "1h": "bull", "1d": "bull"}))
        self.assertEqual((r["direction"], r["score"], r["agreement_pct"], r["conflicting_timeframes"]), ("bull", 1.0, 100.0, []))

    def test_higher_timeframe_outweighs(self):
        r = confluence(R(**{"5m": "bear", "15m": "bear", "1d": "bull"}))  # -1-2+4 = +1 / 7
        self.assertEqual(r["score"], round(1 / 7, 4))
        self.assertEqual(r["direction"], "mixed")
        self.assertEqual(sorted(r["conflicting_timeframes"]), ["15m", "1d", "5m"])

    def test_unknown_bias_is_missing_not_neutral(self):
        r = confluence(R(**{"15m": "bull", "1h": "bull", "1d": None}))
        self.assertEqual((r["missing_timeframes"], r["score"]), (["1d"], 1.0))

    def test_insufficient(self):
        r = confluence(R(**{"1d": "bull", "1h": None}))
        self.assertEqual((r["state"], r["direction"]), ("insufficient", None))
        self.assertEqual(confluence([])["state"], "insufficient")

    def test_duplicate_or_bad_reading_invalid(self):
        self.assertEqual(confluence([dict(timeframe="1d", bias="bull"), dict(timeframe="1d", bias="bear")])["state"], "invalid_input")
        self.assertEqual(confluence([dict(bias="bull")])["state"], "invalid_input")

    def test_mixed_is_not_directional_consensus(self):
        r=confluence(R(**{"5m":"bear","15m":"bear","1d":"bull"}))
        self.assertEqual(r["direction"],"mixed")
        self.assertIsNone(r["agreement_pct"])
        self.assertEqual(r["weighted_bias"],{"bull":4,"bear":3,"neutral":0})
        self.assertEqual(r["total_weight"],7)
        self.assertFalse(r["execution_eligible"])

    def test_invalid_scopes_and_non_scalar_bias(self):
        for bad in (None,{},[dict(timeframe="garbage",bias="bull")]):
            self.assertEqual(confluence(bad)["state"],"invalid_input")
        for bound in (0,True,7,1.5):
            self.assertEqual(confluence([],min_valid=bound)["state"],"invalid_input")
        r=confluence(R(**{"1d":"bull","1h":"bull","1w":[]}))
        self.assertEqual(r["missing_timeframes"],["1w"])
        self.assertEqual(r["agreement_pct"],100.0)

    def test_bear(self):
        self.assertEqual(confluence(R(**{"1h": "bear", "1d": "bear"}))["direction"], "bear")


if __name__ == "__main__":
    unittest.main()
