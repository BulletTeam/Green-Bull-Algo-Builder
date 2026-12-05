from datetime import date, timedelta
from decimal import Decimal
import unittest
from gb_backend.ai.workspace_research import analyze, weekly_bars, intraday_cycles

TODAY = date(2026,1,1)


def history(count):
    result = []
    for i in range(count):
        day = (date(2025,1,1) + timedelta(days=i)).isoformat()
        result.append(dict(day=day, open=str(99+i), high=str(101+i), low=str(98+i),
                           close=str(100+i), volume=str(10+i), fetched_at=day+'T18:00:00+05:30'))
    return dict(bars=result, source='stored_yahoo_daily', symbol='TEST',exchange='NSE',
                instrument={'id':'test','isin':'test'},status='stored_history')


class WorkspaceResearchTests(unittest.TestCase):
    def test_prior_range_and_independent_inputs(self):
        source=history(120)
        source['bars'][-1].update(high='500',close='400')
        source['facts']=[{'dataset':'info','metric':'pe','value':'12'}]
        report=analyze(source,'daily',120,today=TODAY)
        self.assertEqual(report['technical']['breakout'],'above prior range')
        self.assertEqual(report['technical']['prior20_high'],'219')
        self.assertEqual(report['volatility']['regime'],'CONSOLIDATION')
        self.assertEqual(report['fusion']['available'],5)
        self.assertIn('above prior range with mean 5-bar volume above',report['fusion']['price_volume'])
        self.assertFalse(report['execution_eligible'])
        self.assertEqual(sum(int(b['volume'] or 0) for b in report['volume']['profile']),sum(range(10,130)))
        self.assertEqual(sum(b['count'] for b in report['time']['seasonality']),120)
        self.assertEqual(report['time']['periodicity'][0]['pairs'],118)

    def test_unknown_zero_and_window_are_distinct(self):
        source=history(61)
        source['bars'][-1]['volume']=None
        source['bars'][-2]['volume']='0'
        r=analyze(source,'daily',20,today=TODAY)
        self.assertEqual((r['volume']['missing'],r['volume']['zero']),(1,1))
        self.assertIsNone(r['volume']['volume_ratio5_50'])
        self.assertIsNone(r['technical']['prior20_high'])
        self.assertIsNone(r['volatility']['realized20_pct'])
        self.assertEqual(r['fusion']['available'],1)
        self.assertEqual(len(r['bars']),20)
        for frame,w in [('day',20),('daily',True),('weekly',999)]:
            with self.assertRaises(ValueError):analyze(source,frame,w,today=TODAY)

    def test_weekly_clock_and_partial_volume(self):
        rows=history(18)['bars']
        rows[8]['volume']=None
        # Jan 1 is Wednesday. Drop the truncated first week and the open final week.
        weeks=weekly_bars(rows,date(2025,1,18),True)
        self.assertEqual(len(weeks),1)
        self.assertEqual(weeks[0]['day'],'2025-01-12')
        self.assertEqual(weeks[0]['open'],rows[5]['open'])
        self.assertEqual(weeks[0]['close'],rows[11]['close'])
        self.assertEqual(weeks[0]['source_bars'],7)
        self.assertIsNone(weeks[0]['volume'])

    def test_flat_history_and_intraday_boundaries(self):
        source=history(30)
        for r in source['bars']:r.update(open='4',high='4',low='4',close='4',volume='0')
        report=analyze(source,'daily',60,today=TODAY)
        self.assertEqual(len(report['volume']['profile']),1)
        self.assertEqual(report['volume']['profile'][0]['volume'],'0')
        self.assertIsNone(report['time']['periodicity'][0]['correlation'])
        buckets=intraday_cycles([dict(minute=m, open=Decimal(10),close=Decimal(p))
                                 for m,p in [(555,11),(584,9),(585,12)]])
        self.assertEqual([(b['start'],b['count'],b['mean_pct']) for b in buckets],
                         [('09:15',2,'0.0000'),('09:45',1,'20.0000')])


    def test_engine_projection_keeps_source_and_unknown_evidence(self):
        from gb_backend.ai.research_engine_views import project,engine_scope
        from gb_backend.ai.research_evidence import canonical
        source=history(60)
        source["bars"][-1]["volume"]=None
        source["facts"]=[dict(dataset="info",metric="pe",value="12",unit=None,period="2025-03-01",published_day=None,observed_at="2025-03-01T18:00:00+05:30",source="yahoo")]
        r=analyze(source,"daily",60,today=TODAY)
        r["evidence_sha256"]=canonical(r)[1]
        view=project(r)
        self.assertEqual(view["source_evidence_sha256"],r["evidence_sha256"])
        self.assertEqual(view["financial"]["groups"]["info"],source["facts"])
        self.assertEqual(view["volume"]["known_observations"],59)
        self.assertIsNone(view["volume"]["latest_relative_volume20"])
        self.assertIsNone(view["volume"]["order_flow"])
        self.assertFalse(view["execution_eligible"])
        self.assertEqual(view["evidence_sha256"],canonical({k:v for k,v in view.items() if k!="evidence_sha256"})[1])
        self.assertEqual(engine_scope(dict(timeframe="weekly",window=20)),dict(timeframe="weekly",window=20))
        with self.assertRaises(ValueError):engine_scope(dict(timeframe="daily",window=999))
