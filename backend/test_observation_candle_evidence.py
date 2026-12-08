"""Direct evidence tests for the shared observed-candle accumulator."""
from unittest import TestCase
from gb_backend.market_data.observation_candles import ObservationCandles

T=1796200020000


def tick(stamp,price):
    return dict(source="groww_sdk_snapshot",segment="nse_cm",token="2885",
                execution_eligible=False,broker_time_ms=stamp,ltp=str(price))


class CandleEvidenceTests(TestCase):
    def setUp(self):
        self.c=ObservationCandles("groww_sdk_snapshot","nse_cm","2885",60)

    def test_retransmission_and_same_timestamp_price_changes(self):
        start=T//60000*60000
        for stamp,price in ((start+1,"100"),(start+1,"100.0"),
                            (start+1,"103"),(start+1,"103"),
                            (start+59000,"99")):
            self.assertIsNone(self.c.push(tick(stamp,price)))
        closed=self.c.push(tick(start+180000,"105"))
        self.assertEqual([closed[k] for k in ("open","high","low","close")],["100","103","99","99"])
        self.assertEqual(closed["observations"],3)
        self.assertEqual((closed["first_observed_ms"],closed["last_observed_ms"]),(start+1,start+59000))
        self.assertFalse(closed["complete"])
        self.assertFalse(closed["continuity_verified"])
        self.assertIsNone(closed["volume"])
        self.assertEqual(self.c.snapshot()["start_ms"],start+180000)
        self.assertEqual(self.c.snapshot()["observations"],1)

    def test_invalid_observations_do_not_mutate_state(self):
        self.c.push(tick(T,"100"))
        original=self.c.snapshot()
        for bad in (None,[],tick(T-1,"99"),tick(8640000000000001,"100"),
                    tick(T,"NaN"),dict(tick(T,"100"),execution_eligible=True)):
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.c.push(bad)
            self.assertEqual(self.c.snapshot(),original)
        self.c.push(tick(T+1,"101"))
        self.assertEqual(self.c.snapshot()["last_observed_ms"],T+1)
        self.assertEqual(self.c.snapshot()["first_observed_ms"],T)
