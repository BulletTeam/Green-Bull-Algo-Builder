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


    def test_extended_genesis_scope_and_lossless_source(self):
        from gb_backend.ai.research_evidence import canonical
        from gb_backend.ai.research_engine_views import project
        source=history(300)
        source["bars"][0]["price_basis"]=None
        source["bars"][1]["price_basis"]="unknown"
        source["bars"][2]["volume"]=None
        r=analyze(source,"daily",20,today=TODAY,history_capped=True)
        self.assertEqual(len(r["bars"]),20)
        g=r["trend_genesis"]
        self.assertEqual(g["history_count"],300)
        self.assertTrue(g["history_capped"])
        compact=g["source_history"]
        restored=[{key:value for j,(key,value) in enumerate(zip(compact["columns"],row))
                   if j not in compact["absent_columns"].get(str(i),[])}
                  for i,row in enumerate(compact["rows"])]
        self.assertEqual(restored,source["bars"])
        self.assertEqual(canonical(restored)[1],g["source_history_sha256"])
        r["evidence_sha256"]=canonical(r)[1]
        view=project(r)
        self.assertEqual(view["trend"]["genesis"]["history_count"],300)
        self.assertNotIn("source_history",view["trend"]["genesis"])
        self.assertTrue(view["trend"]["genesis"]["source_history_in_canonical_report"])
        self.assertLess(len(canonical(r)[0].encode()),524288)
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            project(dict(r,window=60))

    def test_financial_period_comparison_uses_reported_units_and_dates(self):
        source=history(120)
        def fact(metric,value,period,observed,unit):
            return dict(dataset="income_stmt",metric=metric,value=value,period=period,
                        observed_at=observed+"T18:00:00+05:30",published_day=None,
                        source="yahoo",unit=unit,version="a"*64)
        rev0=fact("Total Revenue","100","2024-03-31","2025-01-01","INR")
        rev1=fact("Total Revenue","120","2025-03-31","2025-04-01","INR")
        old=fact("Total Revenue","90","2024-03-31","2024-12-01","INR")
        inc0=fact("Net Income","-5","2024-03-31","2025-01-01","INR")
        inc1=fact("Net Income","10","2025-03-31","2025-04-01","INR")
        eps0=fact("Basic EPS","2","2024-03-31","2025-01-01",None)
        eps1=fact("Basic EPS","3","2025-03-31","2025-04-01","INR")
        source["facts"]=[rev1,inc1,eps1]
        source["financial_history"]=dict(facts=[rev0,rev1,old,inc0,inc1,eps0,eps1],truncated=[])
        report=analyze(source,"daily",120,today=TODAY)
        a=report["fundamental_evidence"]
        self.assertEqual(a["status"],"historical_facts")
        self.assertEqual(a["history_fact_count"],6)
        changes={x["metric"]:x for x in a["period_changes"]}
        self.assertEqual(changes["Total Revenue"]["prior"],rev0)
        self.assertEqual(changes["Total Revenue"]["change_pct"],"20.0000")
        self.assertEqual(changes["Net Income"]["absolute_change"],"15.0000")
        self.assertIsNone(changes["Net Income"]["change_pct"])
        self.assertIsNone(changes["Basic EPS"]["absolute_change"])
        self.assertEqual(a["coverage"]["income_stmt"]["missing_publication"],3)
        self.assertTrue(all(e["kind"]=="acquisition" for e in a["recent_events"]))
        self.assertEqual(report["fusion"]["engine_states"]["financial"],"historical_facts")

    def test_participation_cycle_volatility_and_fusion_keep_independent_evidence(self):
        source=history(120)
        source["bars"][1]["volume"]=None
        source["bars"][2]["volume"]="0"
        source["bars"][3].update(open="95",high="97",low="94",close="96")
        report=analyze(source,"daily",120,today=TODAY)
        volume=report["volume"]
        groups={x["direction"]:x for x in volume["direction_groups"]}
        self.assertEqual(groups["no_prior"]["observations"],1)
        self.assertEqual(groups["down"]["observations"],1)
        self.assertEqual(sum(x["known"] for x in groups.values()),119)
        self.assertEqual(sum(x["missing"] for x in groups.values()),1)
        self.assertEqual(sum(int(x["volume"] or "0") for x in groups.values()),
                         sum(int(x["volume"] or "0") for x in source["bars"]))
        self.assertIsNone(volume["depth"])
        self.assertIsNone(volume["order_flow"])
        for b in report["time"]["seasonality"]:
            self.assertEqual(b["count"],b["positive"]+b["zero"]+b["negative"])
            self.assertLessEqual(Decimal(b["minimum_pct"]),Decimal(b["median_pct"]))
            self.assertLessEqual(Decimal(b["median_pct"]),Decimal(b["maximum_pct"]))
        self.assertEqual([x["lag"] for x in report["time"]["periodicity"]],[1,5,10,20])
        self.assertIsNotNone(report["volatility"]["risk"]["atr14"])
        self.assertIsNone(report["volatility"]["implied_volatility"])
        self.assertEqual(report["fusion"]["engine_states"]["participation"],"reported_volume")
        self.assertEqual(report["fusion"]["engine_states"]["financial"],"unavailable")
        self.assertFalse(report["execution_eligible"])

    def test_weekly_reduction_cannot_hide_invalid_daily_source(self):
        from copy import deepcopy
        source=history(30)
        for row in (dict(source["bars"][0],close="NaN"),
                    dict(source["bars"][0],volume="1.5"),
                    dict(source["bars"][0],fetched_at=None)):
            bad=deepcopy(source);bad["bars"][0]=row
            for tf in ("daily","weekly"):
                with self.subTest(tf=tf,row=row),self.assertRaises(ValueError):
                    analyze(bad,tf,20,today=TODAY,history_capped=True)
        bad=deepcopy(source);bad["bars"][0],bad["bars"][1]=bad["bars"][1],bad["bars"][0]
        with self.assertRaises(ValueError):analyze(bad,"weekly",20,today=TODAY)

    def test_completed_research_day_excludes_open_or_future_observations(self):
        source=history(21)
        for tf in ("daily","weekly"):
            with self.assertRaises(ValueError):analyze(source,tf,20,today=date(2025,1,21))
        self.assertEqual(analyze(source,"daily",20,today=date(2025,1,22))["as_of"],"2025-01-21")

    def test_late_old_revision_does_not_displace_new_reporting_periods(self):
        from gb_backend.ai.workspace_research import fundamental_evidence
        def fact(period,observed,value,source="yahoo",version="a"*64):
            return dict(dataset="income_stmt",metric="Total Revenue",value=value,
                        period=period,observed_at=observed,published_day=None,
                        source=source,unit="INR",version=version)
        latest=fact("2025-03-31","2025-04-02T00:00:00+00:00","120")
        prior=fact("2024-03-31","2024-04-02T00:00:00+00:00","100")
        old=[fact(f"{y}-03-31","2025-12-31T00:00:00+00:00","80") for y in range(2018,2024)]
        evidence=fundamental_evidence([latest],dict(facts=[*old,prior,latest],truncated=[]),[])
        change=evidence["period_changes"][0]
        self.assertEqual(change["current"],latest)
        self.assertEqual(change["prior"],prior)
        self.assertEqual(change["change_pct"],"20.0000")
        self.assertEqual(evidence["history_fact_count"],4)
        # Equal instant, different value: neither revision is certified.
        conflict=dict(latest,value="125",version="b"*64,observed_at="2025-04-02T05:30:00+05:30")
        for facts in ([latest,conflict,prior],[conflict,prior,latest]):
            change=fundamental_evidence([latest],dict(facts=facts,truncated=[]),[])["period_changes"][0]
            self.assertEqual(change["current_candidates"],2)
            self.assertEqual(change["reason"],"ambiguous_period_revision_or_source")
            self.assertIsNone(change["change_pct"])

    def test_cycle_exposes_actual_calendar_interval_lengths(self):
        from gb_backend.ai.workspace_research import time_cycles
        rows=history(5)["bars"]
        result=time_cycles([rows[0],rows[1],rows[4]],"daily")
        self.assertEqual(result["return_observations"],2)
        self.assertEqual(result["interval_durations"],
                         [dict(calendar_days=1,count=1),dict(calendar_days=3,count=1)])
        self.assertEqual(time_cycles([],"daily")["interval_durations"],[])
