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
    def test_joint_observation_fusion_matches_and_excludes_missing_volume(self):
        source=history(60)
        for i,row in enumerate(source['bars']):
            up=i%2==0
            row.update(open='100',close='102' if up else '99',
                       high='104' if up else '101',low='98',
                       volume='30' if up else '10')
        source['bars'][25]['volume']=None
        result=analyze(source,'daily',60,today=TODAY)['fusion']['joint_observations']
        self.assertEqual(result['version'],'joint_observations_v1')
        self.assertEqual(result['observations'],60)
        self.assertEqual(result['relative_volume_observations'],19)
        pairs={(r['left'],r['right']):r for r in result['relationships']}
        self.assertEqual(pairs['return_pct','relative_volume']['pairs'],19)
        self.assertEqual(pairs['return_pct','relative_volume']['correlation'],'1.0000')
        self.assertEqual(pairs['return_pct','range_pct']['pairs'],60)
        self.assertEqual(sum(r['count'] for r in result['conditions']),19)
        self.assertEqual(result['financial_relationship_state'],
                         'not_aligned_to_bar_level_publication_evidence')
        short=analyze(source,'daily',20,today=TODAY)['fusion']['joint_observations']
        self.assertEqual(short['relative_volume_observations'],0)
        self.assertEqual(short['conditions'],[])
        self.assertIsNone(short['relationships'][0]['correlation'])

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

    def test_calendar_periods_are_elapsed_exact_and_basis_checked(self):
        from gb_backend.ai.workspace_research import completed_periods,contiguous_period_suffix
        source=history(125)
        for row in source['bars']:row['price_basis']='auto_adjust_false'
        calendar={row['day']:dict(status='open',source_review=dict(date=row['day'])) for row in source['bars']}
        source['reviewed_calendar']=calendar
        today=date(2025,5,2)
        for row in source['bars']:
            if row['day']=='2025-02-03':row['volume']=None
            if row['day']=='2025-04-15':row['price_basis']='mixed'
        calendar.pop('2025-03-01')
        result,meta=completed_periods(source['bars'],calendar,'monthly',today)
        self.assertEqual([(r['period_start'],r['period_end']) for r in result],
                         [('2025-01-01','2025-02-01'),('2025-02-01','2025-03-01')])
        self.assertIsNone(result[1]['volume'])
        self.assertEqual(result[1]['source_bars'],28)
        self.assertEqual([r['reason'] for r in meta['rejected']],['calendar_unknown','unverified_price_basis'])
        self.assertTrue(meta['current_period_excluded'])
        report=analyze(source,'monthly',20,today=today)
        self.assertEqual(report['bars'],result)
        self.assertFalse(report['period_quality']['latest_elapsed_period_available'])
        self.assertFalse(report['execution_eligible'])
        calendar['2025-03-01']=dict(status='closed',source_review=dict(date='2025-03-01'))
        _,meta=completed_periods(source['bars'],calendar,'monthly',today)
        self.assertEqual(meta['rejected'][0]['reason'],'session_observations_mismatch')
        different=dict(result[1],price_basis='explicit_other')
        self.assertEqual(contiguous_period_suffix([result[0],different]),[different])

    def test_cycle_intervals_expose_actual_observation_date_spacing(self):
        from gb_backend.ai.workspace_research import time_cycles
        from gb_backend.ai.research_engine_views import project
        from gb_backend.ai.research_evidence import canonical
        source=history(5)
        dates=("2025-01-01","2025-01-02","2025-01-06","2025-01-07","2025-01-15")
        for row,day in zip(source["bars"],dates):
            row.update(day=day,fetched_at=day+"T18:00:00+05:30")
        report=analyze(source,"daily",20,today=TODAY)
        expected=[dict(calendar_days=1,count=2),dict(calendar_days=4,count=1),dict(calendar_days=8,count=1)]
        self.assertEqual(report["time"]["interval_durations"],expected)
        self.assertEqual(sum(x["count"] for x in expected),report["time"]["return_observations"])
        report["evidence_sha256"]=canonical(report)[1]
        self.assertEqual(project(report)["cycle"]["interval_durations"],expected)
        self.assertEqual(time_cycles([],"weekly")["interval_durations"],[])
        self.assertEqual(time_cycles(source["bars"][:1],"daily")["interval_durations"],[])
        # Count actual ending observation dates, not synthetic period starts.
        monthly=[dict(day=d,period_start=d[:7]+"-01",open="10",close="11")
                 for d in ("2025-01-31","2025-02-28","2025-03-28")]
        self.assertEqual(time_cycles(monthly,"monthly")["interval_durations"],
                         [dict(calendar_days=28,count=2)])
        for invalid in ([{"open":"10","close":"11"}],
                        [dict(day="2025-02-30",open="10",close="11")],
                        source["bars"][:1]*2,source["bars"][::-1],
                        [dict(source["bars"][0],close=None)],
                        [dict(source["bars"][0],open="0")]):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                time_cycles(invalid,"daily")

    def test_cycle_panel_renders_exact_calendar_interval_histogram(self):
        import json,shutil,subprocess
        from pathlib import Path
        from gb_backend.ai.workspace_research import time_cycles
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        rows=[dict(day=d,open="10",close="11") for d in
              ("2025-01-01","2025-01-02","2025-01-06","2025-01-07","2025-01-15")]
        cycle=time_cycles(rows,"daily")
        source=Path(__file__).parent/"gb_backend"/"web"/"desk"/"lab_engine_views.py"
        script=r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(process.argv[1],'utf8'),start=source.indexOf('function renderCycleEvidence('),end=source.indexOf('function renderRegimeEvidence(',start);
assert.ok(start>=0&&end>start);
const tables=[],paragraphs=[],host={append:(...items)=>paragraphs.push(...items)};
const ctx=vm.createContext({labTable:(_,columns,rows)=>tables.push({columns,rows}),node:(_,text)=>text,cycle:JSON.parse(process.argv[2]),host});
vm.runInContext(source.slice(start,end)+'\nrenderCycleEvidence(host,cycle);',ctx);
const data=tables.find(x=>x.columns[0]==='Calendar days');
assert.ok(data,'canonical response must render existing interval table');
assert.deepEqual(JSON.parse(JSON.stringify(data.rows)),[[1,2],[4,1],[8,1]]);
assert.ok(paragraphs.some(x=>x.includes('not verified missing exchange sessions')));
"""
        r=subprocess.run([node,"-e",script,str(source),json.dumps(cycle)],text=True,capture_output=True,check=False)
        self.assertEqual(r.returncode,0,r.stderr)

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

    def test_financial_comparison_uses_latest_distinct_periods_and_marks_conflicts(self):
        from gb_backend.ai.workspace_research import fundamental_evidence

        def fact(period,stamp,value,version='a'):
            return dict(dataset='quarterly_income_stmt',metric='Net Income',period=period,value=value,
                        observed_at=stamp,published_day=None,source='yahoo',unit='INR',version=version*64)
        current=fact('2025-09-30','2025-10-20T12:00:00+05:30','120')
        prior=fact('2025-06-30','2025-07-20T12:00:00+05:30','100')
        old=[fact(day,stamp,'88') for day,stamp in (
            ('2025-03-31','2025-12-01T12:00:00+05:30'),
            ('2024-12-31','2025-12-02T12:00:00+05:30'),
            ('2024-09-30','2025-12-03T12:00:00+05:30'),
            ('2024-06-30','2025-12-04T12:00:00+05:30'))]
        def changes(items):
            return fundamental_evidence([current],dict(facts=items,truncated=[]),[])['period_changes'][0]
        result=changes([current,prior,*old])
        self.assertEqual((result['current']['period'],result['prior']['period'],result['change_pct']),
                         ('2025-09-30','2025-06-30','20.0000'))
        conflict=dict(current,observed_at='2025-10-20T06:30:00+00:00',value='145',version='b'*64)
        result=changes([current,conflict,prior,*old])
        self.assertIsNone(result['change_pct'])
        self.assertEqual(result['reason'],'ambiguous_period_revision_or_source')
        self.assertEqual(result['current_candidates'],2)

    def test_financial_revision_selection_compares_actual_acquisition_instants(self):
        from gb_backend.ai.workspace_research import fundamental_evidence
        from gb_backend.ai.research_evidence import canonical

        def fact(period,stamp,value,version):
            return dict(dataset="quarterly_income_stmt",metric="Net Income",period=period,value=value,
                        observed_at=stamp,published_day=None,source="yahoo",unit="INR",version=version*64)
        prior=fact("2025-06-30","2025-07-20T06:30:00Z","100","a")
        superseded=fact("2025-09-30","2025-10-20T12:00:00+05:30","120","b")
        newest=fact("2025-09-30","2025-10-20T08:00:00+00:00","150","c")
        facts=[newest,prior,superseded]
        def report(items):
            return fundamental_evidence([newest],dict(facts=items,truncated=[]),[])
        out=report(facts)
        change,=out["period_changes"]
        self.assertEqual((change["current"],change["prior"],change["change_pct"]),(newest,prior,"50.0000"))
        self.assertEqual((change["current_candidates"],change["prior_candidates"]),(1,1))
        self.assertEqual(canonical(out),canonical(report(list(reversed(facts)))))
        self.assertTrue(all(x["kind"]=="acquisition" for x in out["recent_events"]))


class ExactChartResearchTests(unittest.TestCase):
    START=1796874300000 # one minute-aligned timestamp; resolved to an IST session below

    def rows(self,n=72,*,reviewed=True):
        start=self.START
        start=((start+19800000)//86400000)*86400000-19800000+555*60000
        return [dict(start_ms=start+i*60000,open=str(100+i),high=str(102+i),low=str(99+i),
                     close=str(101+i),volume=str(i) if i%11 else None,calendar_known=reviewed,
                     session_start_ms=start if reviewed else None,session_end_ms=start+375*60000 if reviewed else None)
                for i in range(n)]

    def scope(self,rows,*,seconds=180,window=20,source='index_archive'):
        return dict(source=source,instrument={'symbol':'N50','days':5},timeframe_seconds=seconds,
                    window=window,anchor_ms=rows[-1]['start_ms'],generation=None)

    def test_same_minutes_different_timeframe_exact_ohlc_and_independent_engines(self):
        from gb_backend.ai.workspace_research import chart_research
        from gb_backend.ai.research_evidence import canonical
        rows=self.rows()
        stamp=rows[-1]['start_ms']+60000
        a=chart_research(self.scope(rows),rows,now_ms=stamp+30*86400000,source_time_ms=stamp)
        b=chart_research(self.scope(rows,seconds=60),rows,now_ms=stamp+30*86400000,source_time_ms=stamp)
        self.assertEqual((a['state'],b['state']),('observed','observed'))
        self.assertNotEqual(a['engines']['technical']['metrics']['sma20'],b['engines']['technical']['metrics']['sma20'])
        self.assertEqual(a['bars'][-1]['open'],rows[-3]['open'])
        self.assertEqual(a['bars'][-1]['high'],rows[-1]['high'])
        self.assertEqual(a['bars'][-1]['close'],rows[-1]['close'])
        self.assertEqual(a['bars'][-1]['observed_minutes'],3)
        self.assertEqual(a['signal']['candle_ms'],rows[-3]['start_ms'])
        self.assertEqual(a['signal']['authority'],'read_only')
        self.assertTrue(a['quality']['historical'])
        self.assertEqual(a['engines']['volume']['state'],'partial')
        self.assertEqual(a['engines']['fundamentals']['state'],'unsupported')
        self.assertEqual(a['engines']['cycles']['state'],'insufficient')
        self.assertEqual(a['engines']['volatility']['state'],'insufficient')
        self.assertEqual(a['engines']['structure']['state'],'observed')
        for result in (a,b):
            receipt=dict(result)
            self.assertEqual(receipt.pop('evidence_sha256'),canonical(receipt)[1])
            self.assertFalse(result['execution_eligible'] or result['live_orders_enabled'] or result['live'])

    def test_gap_open_bucket_and_unknown_volume_are_not_repaired(self):
        from gb_backend.ai.workspace_research import chart_research
        rows=[dict(r,volume=None) for r in self.rows(74)]
        scope=self.scope(rows)
        result=chart_research(scope,rows[:58]+rows[59:],now_ms=scope['anchor_ms']+60000)
        self.assertEqual(result['state'],'partial')
        self.assertEqual(result['quality']['bars_used'],4)
        self.assertEqual(result['quality']['excluded_buckets'],2)
        self.assertEqual(result['bars'][-1]['start_ms'],rows[69]['start_ms'])
        self.assertEqual(result['engines']['volume']['state'],'unavailable')
        self.assertIsNone(result['signal']['condition'])
        self.assertTrue(all(r['volume'] is None for r in result['bars']))
        closed_missing=chart_research(scope,rows[:70]+rows[71:],now_ms=scope['anchor_ms']+60000)
        self.assertFalse(closed_missing['quality']['latest_closed_bucket_complete'])
        self.assertIsNone(closed_missing['signal']['condition'])

    def test_stale_and_future_live_evidence_never_returns_engine_values(self):
        from gb_backend.ai.workspace_research import chart_research
        rows=self.rows(reviewed=False)
        scope=self.scope(rows,source='groww_chart')
        stamp=scope['anchor_ms']+60000
        for bad in (None,stamp-2001,stamp+1):
            result=chart_research(scope,rows,now_ms=stamp,source_time_ms=bad)
            self.assertEqual(result['state'],'stale')
            self.assertEqual(result['bars'],[])
            self.assertIsNone(result['signal']['condition'])
        result=chart_research(scope,rows,now_ms=stamp,source_time_ms=stamp)
        self.assertEqual(result['state'],'partial')
        self.assertFalse(result['quality']['calendar_verified'])
        self.assertTrue(result['quality']['latest_closed_bucket_complete'])


    def test_one_minute_pivots_cpr_and_long_sma_warm_from_same_reviewed_chain(self):
        from datetime import datetime
        from gb_backend.ai.workspace_research import chart_research
        t=int(datetime.fromisoformat("2026-11-30T09:15:00+05:30").timestamp()*1000)
        unit=60000
        def session(start,count,o,h,l,c):
            return [dict(start_ms=start+i*unit,open=o,high=h,low=l,close=c,volume=2,
                         calendar_known=True,session_start_ms=start,session_end_ms=start+375*unit)
                    for i in range(count)]
        prior=session(t,375,100,120,90,108)
        today=session(t+1440*unit,100,129,132,127,130)
        rows=prior+today
        selected=[dict(id="pivots",params={}),dict(id="cpr",params={}),
                  dict(id="sma",params={"period":200,"source":"close"})]
        days={"2026-11-30":"grid_observed","2026-12-01":"grid_observed"}
        scope=self.scope(rows,seconds=60,window=120)
        anchor=scope["anchor_ms"]
        result=chart_research(scope,rows,now_ms=anchor+unit,reviewed_days=days,studies=selected)
        stamps=result["studies"]["timestamps_ms"]
        self.assertEqual(stamps,[b["start_ms"] for b in result["bars"]])
        self.assertEqual(len(stamps),120)
        pivots,cpr,ma=result["studies"]["indicators"]
        self.assertEqual([pivots["series"][s][-1] for s in ("pivot","r1","s1")],[106,122,92])
        self.assertEqual([cpr["series"][s][-1] for s in ("top","pivot","bottom")],[107,106,105])
        self.assertEqual(ma["series"]["value"][-1],119)
        self.assertTrue(all(len(v)==len(stamps) for item in (pivots,cpr,ma) for v in item["series"].values()))
        self.assertTrue(all(item["state"]=="observed" for item in (pivots,cpr,ma)))
        self.assertFalse(result["live"] or result["execution_eligible"] or result["live_orders_enabled"])
        without=chart_research(scope,today,now_ms=anchor+unit,reviewed_days=days,studies=selected)
        live=chart_research(dict(scope,source="groww_chart"),today,
                            now_ms=anchor+unit,source_time_ms=anchor+unit,studies=selected)
        for missing in (without,live):
            missing_p,missing_c,missing_ma=missing["studies"]["indicators"]
            self.assertEqual([missing_p["reason"],missing_c["reason"]],["previous_complete_session_required"]*2)
            self.assertTrue(all(item["state"]=="unavailable" for item in (missing_p,missing_c,missing_ma)))
            self.assertTrue(all(v is None for item in (missing_p,missing_c,missing_ma)
                                for series in item["series"].values() for v in series))
        gap=chart_research(scope,prior[:47]+prior[48:]+today,now_ms=anchor+unit,reviewed_days=days,studies=selected)
        self.assertTrue(all(item["state"]=="unavailable" for item in gap["studies"]["indicators"][:2]))

    def test_no_daily_substitution_and_strict_selection(self):
        from gb_backend.ai.workspace_research import chart_research
        rows=self.rows()
        scope=self.scope(rows)
        for wrong in (dict(scope,timeframe_seconds=86400),dict(scope,anchor_ms=True),
                      dict(scope,timeframe_seconds=180.0),dict(scope,window=5)):
            with self.assertRaises(ValueError):
                chart_research(wrong,rows,now_ms=scope['anchor_ms'])
        result=chart_research(scope,now_ms=scope['anchor_ms'],reason='archive_empty')
        self.assertEqual(result['state'],'unavailable')
        self.assertEqual(result['timeframe_seconds'],180)
        self.assertEqual(result['bars'],[])

    def test_live_backend_requires_exact_identity_generation_and_existing_lease(self):
        from contextlib import nullcontext
        from datetime import datetime,timezone
        from types import SimpleNamespace
        from unittest.mock import Mock
        from uuid import uuid4
        from desk_auth import Denied
        from gb_backend.database.pg_market import MarketMixin
        rows=self.rows(reviewed=False)
        chart_scope=dict(source='groww_chart',instrument=dict(account_id=str(uuid4()),
                     exchange='NSE',segment='FNO',exchange_token='2885'),timeframe_seconds=180,
                     anchor_ms=rows[-1]['start_ms'],generation=4,window=20)
        owner=uuid4()
        anchor=chart_scope['anchor_ms']
        stamp=anchor+61000
        rows=[dict(row,source='groww_sdk_snapshot',segment='nse_fo',token='2885',interval_ms=60000,
                   execution_eligible=False,volume=None) for row in rows]
        snapshot=dict(state='receiving',mode='market_window_observation',
                      instrument=['NSE','FNO','2885'],interval_seconds=60,
                      chart=dict(generation=4,closed=rows,
                                 current=dict(rows[-1],start_ms=anchor+60000),
                                 last_observed_second=dict(rows[-1],last_observed_ms=stamp)))
        mock=Mock(return_value=snapshot)
        host=SimpleNamespace(
            workspace=lambda token:nullcontext(("fixture transaction",owner)),
            _chart_account=Mock(return_value=dict(groww_session=b'lease',envelope=b'fixture')),
            groww_sessions=SimpleNamespace(clock=lambda:datetime.fromtimestamp((stamp+150)/1000,timezone.utc),
                                           revision=Mock(return_value='lease-revision')),
            chart_sessions=SimpleNamespace(snapshot=mock),
            instrument_research=Mock(side_effect=AssertionError('unexpected daily fallback')))
        def run(body):return MarketMixin.workspace_chart_research(host,'session',body)
        out=run(chart_scope)
        self.assertEqual(out['source_detail'],'groww_sdk_snapshot')
        self.assertEqual(out['signal']['state'],'observed_condition')
        self.assertEqual(out['engines']['volume']['state'],'unavailable')
        self.assertEqual(out['quality']['source_age_ms'],150)
        self.assertFalse(out['quality']['historical'])
        key,revision=mock.call_args.args
        self.assertEqual((key.owner,str(key.account),key.provider,revision),
                         (owner,chart_scope['instrument']['account_id'],'groww','lease-revision'))
        self.assertEqual(run(dict(chart_scope,generation=3))['quality']['reason'],'chart_generation_changed')
        self.assertEqual(run(dict(chart_scope,anchor_ms=anchor-60000))['quality']['reason'],'chart_anchor_changed')
        self.assertEqual(run(dict(chart_scope,instrument=dict(chart_scope['instrument'],exchange_token='2886')))['quality']['reason'],'different_chart_scope')
        with self.assertRaises(ValueError):
            run(dict(chart_scope,instrument=dict(chart_scope['instrument'],exchange='nse')))
        snapshot['chart']['closed'][-1]['token']='8888'
        self.assertEqual(run(chart_scope)['quality']['reason'],'unverified_chart_observation')
        host._chart_account.return_value=None
        mock.reset_mock()
        with self.assertRaises(Denied):
            run(chart_scope)
        mock.assert_not_called()
        host.instrument_research.assert_not_called()

    def test_pinned_run_research_never_uses_ordinary_account_lease(self):
        from contextlib import nullcontext
        from datetime import datetime,timezone
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from uuid import uuid4
        from desk_auth import Denied
        from gb_backend.database.pg_market import MarketMixin
        from gb_backend.market_data.dedicated_feed_worker import FeedKey
        owner,run,account=uuid4(),uuid4(),uuid4()
        rows=self.rows(reviewed=False)
        anchor=rows[-1]['start_ms'];stamp=anchor+61000
        rows=[dict(r,source='groww_sdk_snapshot',segment='nse_cm',token='2885',interval_ms=60000,
                   execution_eligible=False,volume=None) for r in rows]
        chart=dict(generation=7,closed=rows,current=dict(rows[-1],start_ms=anchor+60000),
                   last_observed_second=dict(rows[-1],last_observed_ms=stamp))
        scoped=Mock(return_value=(FeedKey(owner,account,'groww'),'run-lease',('NSE','CASH','2885'),None,None,None))
        snapshot=Mock(return_value=dict(state='receiving',mode='strategy_run_observation',
                      instrument=['NSE','CASH','2885'],interval_seconds=60,chart=chart))
        host=SimpleNamespace(workspace=lambda token:nullcontext(('real scope',owner)),
                 _run_observation_scope=scoped,_chart_account=Mock(side_effect=AssertionError('wrong lease lookup')),
                 groww_sessions=SimpleNamespace(clock=lambda:datetime.fromtimestamp((stamp+100)/1000,timezone.utc)),
                 chart_sessions=SimpleNamespace(snapshot=snapshot))
        scope=dict(source='strategy_run_chart',instrument=dict(run_id=str(run),exchange='NSE',
                    segment='CASH',exchange_token='2885'),generation=7,anchor_ms=anchor,window=20,timeframe_seconds=180)
        with patch('gb_backend.database.pg_market.q') as query:
            query.return_value.scalar.return_value=1
            out=MarketMixin.workspace_chart_research(host,'signed',scope)
            self.assertEqual(out['signal']['state'],'observed_condition')
            self.assertEqual(out['source'],'strategy_run_chart')
            self.assertEqual(query.call_args.kwargs,dict(u=owner,r=run))
            scoped.assert_called_once_with('real scope',owner,run)
            snapshot.assert_called_once_with(FeedKey(owner,account,'groww'),'run-lease')
            snapshot.reset_mock()
            wrong=dict(scope,instrument=dict(scope['instrument'],exchange_token='8'))
            self.assertEqual(MarketMixin.workspace_chart_research(host,'signed',wrong)['quality']['reason'],'different_chart_scope')
            snapshot.assert_not_called()
            scoped.reset_mock()
            query.return_value.scalar.return_value=None
            with self.assertRaises(Denied):MarketMixin.workspace_chart_research(host,'signed',scope)
            scoped.assert_not_called()
            snapshot.assert_not_called()
        host._chart_account.assert_not_called()


class CalendarChartStudyTests(unittest.TestCase):
    @staticmethod
    def row(a,b,c):
        return dict(day=a,period_start=a,period_end=b,coverage_state='complete_reviewed_sessions',
                    price_basis='raw',open=c,high=c+2,low=c-2,close=c,volume=5)

    def test_month_exact_gaps_warmup_and_session_studies_unavailable(self):
        from gb_backend.ai.workspace_research import calendar_chart_studies
        rows=[self.row('2024-01-01','2024-02-01',10),self.row('2024-02-01','2024-03-01',20),
              self.row('2024-04-01','2024-05-01',50)]
        studies=[dict(id='sma',params=dict(period=2)),dict(id='volume'),dict(id='vwap'),dict(id='cpr')]
        result=calendar_chart_studies(rows,'monthly',studies,today=date(2024,5,4))
        self.assertEqual(result['timestamps_ms'][2]-result['timestamps_ms'][1],60*86400000)
        sma,volume,vwap,cpr=result['indicators']
        self.assertEqual(sma['series']['value'],[None,15,None])
        self.assertEqual(sma['state'],'partial')
        self.assertEqual(volume['series']['value'],[5,5,5])
        for session in (vwap,cpr):
            self.assertEqual(session['reason'],'requires_reviewed_intraday_sessions')
            self.assertTrue(all(all(v is None for v in line) for line in session['series'].values()))
        with self.assertRaises(ValueError):
            calendar_chart_studies(rows,'monthly',studies,today=date(2024,4,30))

    def test_daily_equity_crosses_only_reviewed_nontrading_gap_and_weekly_uses_exact_boundary(self):
        from gb_backend.ai.workspace_research import calendar_chart_studies
        daily=[self.row('2024-02-02','2024-02-03',10),self.row('2024-02-05','2024-02-06',20)]
        studies=[dict(id='sma',params=dict(period=2))]
        known={f'2024-02-0{i}':dict(status='open' if i in (2,5) else 'closed',source_review=True)
               for i in range(2,6)}
        params=dict(today=date(2024,3,1))
        calc=lambda calendar:calendar_chart_studies(daily,'daily',studies,calendar=calendar,**params)['indicators'][0]
        self.assertEqual(calc(known)['series']['value'],[None,15])
        self.assertEqual(calc({})['series']['value'],[None,None])
        weekly=[self.row('2024-02-05','2024-02-12',10),self.row('2024-02-12','2024-02-19',20)]
        exact=calendar_chart_studies(weekly,'weekly',studies,**params)
        self.assertEqual(exact['indicators'][0]['series']['value'],[None,15])
        weekly[0]['period_end']='2024-02-11'
        with self.assertRaises(ValueError):
            calendar_chart_studies(weekly,'weekly',studies,**params)
