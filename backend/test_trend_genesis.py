"""Trend Genesis contracts using existing Builder indicators on synthetic fixtures."""
from datetime import date, timedelta
import unittest

import numpy as np

from gb_backend.ai import trend_genesis as g


def history(prices):
    result=[]
    for i,p in enumerate(prices):
        day=(date(2020,1,1)+timedelta(days=i)).isoformat()
        result.append(dict(day=day,open=str(p),high=str(p+1),low=str(p-1),close=str(p),
                           volume=str(1000+i),fetched_at=day+"T18:00:00+05:30",
                           price_basis="unknown"))
    return result


def event_history():
    # Three isolated observed breakouts: continued, reversed, weak.
    return history([100]*120+[103+i for i in range(21)]+[123]*29+
                   [126]+[110]*49+[113]*50+[113]*25)


class TrendGenesisTests(unittest.TestCase):
    def test_all_thirty_channels_use_shared_math_and_prefix(self):
        rows=history([100+(i%17)*.2+i*.05 for i in range(155)])
        matrix,high,low=g.channels(rows)
        self.assertEqual(matrix.shape,(155,30))
        self.assertEqual(len(set(g.NAMES)),30)
        self.assertTrue(np.isfinite(matrix[-1]).all())
        for end in (1,20,60,100,140):
            prefix,ph,pl=g.channels(rows[:end])
            np.testing.assert_allclose(prefix,matrix[:end],equal_nan=True,rtol=1e-10,atol=1e-10)
            np.testing.assert_allclose(ph,high[:end],equal_nan=True)
            np.testing.assert_allclose(pl,low[:end],equal_nan=True)
        close=float(rows[-1]["close"])
        sma=np.mean([float(r["close"]) for r in rows[-20:]])
        self.assertAlmostEqual(matrix[-1,g.NAMES.index("sma20")],100*(sma/close-1))
        self.assertAlmostEqual(high[-1],max(float(r["high"]) for r in rows[-21:-1]))
        self.assertAlmostEqual(matrix[-1,g.NAMES.index("relative_volume20_prior")],
                               float(rows[-1]["volume"])/np.mean([float(r["volume"]) for r in rows[-21:-1]]))

    def test_missing_and_zero_volume_are_not_fabricated(self):
        rows=history([100+i*.1 for i in range(121)])
        column=g.NAMES.index("relative_volume20_prior")
        rows[-1]["volume"]="0"
        self.assertEqual(g.channels(rows)[0][-1,column],0)
        rows[-2]["volume"]=None
        self.assertTrue(np.isnan(g.channels(rows)[0][-1,column]))
        rows[-2]["volume"]="9007199254740993"
        r=g.analyze(rows)
        self.assertEqual(r["quality"]["volume_precision_limited"],1)
        self.assertIsNone(r["current_trajectory"][-1]["values"]["relative_volume20_prior"])

    def test_outcomes_and_analog_cutoff(self):
        rows=event_history()
        r=g.analyze(rows,history_capped=True)
        self.assertEqual(r["event_counts"],dict(follow_through=1,reversed=1,weak_or_failed=1,not_yet_observed=0))
        self.assertEqual(r["event_count"],3)
        self.assertEqual(set(r["best_by_outcome"]),{"follow_through","reversed","weak_or_failed"})
        self.assertEqual(r["candidate_count"],6)
        self.assertTrue(r["history_capped"])
        self.assertFalse(r["execution_eligible"])
        self.assertEqual(r["status"],"historical_matches")
        for item in r["matches"]:
            self.assertLess(item["outcome_end_day"],rows[-g.PHASE]["day"])
            self.assertGreaterEqual(item["common_channels"],g.MIN_CHANNELS)
            self.assertEqual(len(item["trajectory"]),g.PHASE)
        for event in r["recent_events"]:
            self.assertLess(event["pre_onset"][-1]["day"],event["onset_day"])
            self.assertEqual(event["early_continuation"][0]["day"],event["onset_day"])
        self.assertEqual(r,g.analyze(rows,history_capped=True))
        self.assertFalse(r["quality"]["point_in_time_verified"])

    def test_pending_event_and_no_overlap(self):
        rows=event_history()[:123]
        r=g.analyze(rows)
        self.assertEqual(r["event_counts"]["not_yet_observed"],1)
        event=r["recent_events"][0]
        self.assertFalse(event["early_complete"])
        self.assertIsNone(event["outcome"]["directional_return_pct"])
        self.assertEqual(r["matches"],[])
        self.assertEqual(g.analyze([])["status"],"insufficient_comparable_history")
        a=np.zeros((5,30));b=a.copy()
        b[:,:7]=np.nan
        self.assertEqual(g._distance(a,b),(None,23))

    def test_indicator_precision_and_acquisition_validation(self):
        row=history([100])[0]
        for bad in (dict(row,fetched_at=None),dict(row,fetched_at="invalid"),
                    {k:v for k,v in row.items() if k!="fetched_at"},
                    dict(row,volume="9223372036854775808"),
                    dict(row,open="1e-20",high="1e-20",low="1e-20",close="1e-20")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                g.validate([bad])
        g.validate([dict(row,volume="9223372036854775807")])

    def test_invalid_indicator_shape_is_rejected(self):
        from unittest.mock import patch
        engine=g._engine()
        original=engine.ma_calc
        def invalid(values,typ,n):
            return original(values,typ,n)[:-1] if typ=="sma" and n==10 else original(values,typ,n)
        with patch.object(engine,"ma_calc",side_effect=invalid):
            # Other engine functions retain the exact shared implementation.
            with self.assertRaises(ValueError):
                g.channels(history([100+i for i in range(120)]),engine)

    def test_validation_and_boundaries(self):
        rows=history([100]*121)
        for bad in (rows[::-1],rows[:120]+[rows[119]],history([100]*1001),
                    [dict(rows[0],volume="-1")],[dict(rows[0],volume="1.2")],
                    [dict(rows[0],fetched_at="2020-01-01T00:00:00")],
                    [dict(rows[0],close="NaN")]):
            with self.subTest(size=len(bad)):
                with self.assertRaises(ValueError):g.analyze(bad)


if __name__=="__main__":
    unittest.main()
