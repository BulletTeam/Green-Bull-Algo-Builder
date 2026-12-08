"""Cross-engine chart research contracts on deterministic observations.

These are analytical fixtures, not market feeds, orders or trade signals.
"""
from datetime import date,timedelta
from decimal import Decimal
from unittest import TestCase
from gb_backend.ai.gb_ai_regime import analyze
from gb_backend.ai.gb_ai_structure import structure
from gb_backend.ai.gb_ai_quant import features,cost_sensitivity
from gb_backend.ai.gb_ai_swing_levels import levels
from gb_backend.ai.gb_ai_gap_stats import gap_fill_stats
from gb_backend.ai.gb_ai_confluence import confluence
from gb_backend.ai.gb_ai_iv_stats import iv_rank_percentile,term_slope


TODAY=date(2026,1,1)


def sample():
    rows=[]
    for i in range(120):
        day=(date(2025,1,1)+timedelta(days=i)).isoformat()
        close=100+i
        rows.append(dict(day=day,open=str(close),high=str(close+2),
            low=str(close-2),close=str(close),volume="1000",
            fetched_at=day+"T18:00:00+05:30"))
    return rows


class ChartResearchPipelineTests(TestCase):
    def test_source_revision_recomputes_linked_research(self):
        rows=sample()
        regime=analyze(rows,TODAY)
        shape=structure(rows,TODAY,regime=regime)
        self.assertEqual(shape["observation_sha256"],regime["observation_sha256"])
        self.assertEqual(shape["quality"],regime["quality"])
        self.assertEqual(shape["metrics"]["volume_ratio5_50"],"1.0000")
        self.assertEqual(features(rows)["downside_deviation60_pct"],"0.0000")
        revision=[dict(r) for r in rows]
        revision[-1]["volume"]=None
        with self.assertRaises(ValueError):structure(revision,TODAY,regime=regime)
        new=analyze(revision,TODAY)
        recalculated=structure(revision,TODAY,regime=new)
        self.assertNotEqual(new["observation_sha256"],regime["observation_sha256"])
        self.assertEqual(new["quality"]["missing_volume"],1)
        self.assertIsNone(recalculated["metrics"]["volume_ratio5_50"])
        self.assertIsNone(recalculated["metrics"]["amihud60_scaled"])
        self.assertEqual(features(rows),features(revision))
        self.assertFalse(recalculated["live"])
        self.assertFalse(recalculated["execution_eligible"])

    def test_chart_evidence_keeps_confirmation_and_missing_inputs_explicit(self):
        bars=[(103,97,100),(108,99,105),(105,96,102),(104,91,98),
              (106,96,100),(110,99,107),(109,98,105)]
        report=levels(bars,n=1,tol_pct=0)
        self.assertTrue(report["levels"])
        for level in report["levels"]:
            self.assertEqual(level["confirmed_index"],level["last_index"]+1)
            self.assertLess(level["confirmed_index"],len(bars))
        gap=gap_fill_stats([(100,100,102,98,101)]*35,threshold_pct=0)
        self.assertEqual(gap["up"]["n"]+gap["down"]["n"],0)
        reading=confluence([dict(timeframe="1d",bias="bull"),
                            dict(timeframe="1h",bias="bear"),
                            dict(timeframe="1w",bias=None)])
        self.assertEqual(reading["direction"],"mixed")
        self.assertEqual(reading["missing_timeframes"],["1w"])
        self.assertIsNone(reading["agreement_pct"])
        self.assertEqual(iv_rank_percentile([10]*59,12)["state"],"insufficient_history")
        self.assertEqual(term_slope([(7,12),(7,13),(30,15)])["reason"],"ambiguous_expiry")
        costs=cost_sensitivity([(True,"100","105"),(False,"105","110")])
        self.assertEqual(Decimal(costs[0]["rule_return_pct"]),5)
        self.assertLess(Decimal(costs[-1]["rule_return_pct"]),5)
