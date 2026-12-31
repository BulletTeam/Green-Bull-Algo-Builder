"""Observed completed-close movement decomposition: not quotes/calibration."""
from decimal import Decimal as D
from unittest import TestCase
from gb_backend.ai.derivative_research import historical_research
from gb_backend.ai.research_evidence import canonical
from test_market_workbench import bundle,BASE,sample


class HistoricalPremiumAttributionTests(TestCase):
    def test_canonical_price_path_and_exact_residual(self):
        b=bundle(); b['items'][0]['sample']['rows'][1]=(BASE+1,5,8,4,7,10,120)
        report=historical_research(b,dict(iv_pct='20',rate_pct='5'))
        for s in report['series']:
            a=s['premium_attribution'];self.assertEqual((a['eligible_pairs'],a['nonconsecutive_pairs'],a['unmatched_spot_pairs']),(1,1,0))
            self.assertFalse(a['observed_quote'] or a['calibrated'] or a['execution_eligible'])
            sums=a['component_sums'];self.assertEqual(D(sums['observed_change']),sum(D(sums[k]) for k in ['model_spot_change','model_time_change','unexplained_change']))
            p=a['latest_pair'];self.assertEqual(p['previous_close_time'],s['points'][0]['close_time']);self.assertEqual(p['close_time'],s['points'][1]['close_time'])
            self.assertEqual(D(p['spot_only_model_close'])-D(p['previous_model_close']),D(sums['model_spot_change']))
            self.assertEqual(D(p['model_close'])-D(p['spot_only_model_close']),D(sums['model_time_change']))
        self.assertEqual(D(report['series'][0]['premium_attribution']['component_sums']['observed_change']),2)
        self.assertEqual(D(report['series'][1]['premium_attribution']['component_sums']['observed_change']),0)
        self.assertEqual(report['evidence_sha256'],canonical({k:v for k,v in report.items() if k!='evidence_sha256'})[1])

    def test_unmatched_consecutive_and_gap_remain_unknown(self):
        b=bundle();b['spot']=sample(b['spot']['rows'][:1])
        report=historical_research(b,dict(iv_pct='20',rate_pct='5'))
        for s in report['series']:
            a=s['premium_attribution'];self.assertEqual((a['eligible_pairs'],a['nonconsecutive_pairs'],a['unmatched_spot_pairs']),(0,1,1))
            self.assertIsNone(a['latest_pair']);self.assertTrue(all(v is None for v in a['component_sums'].values()))
