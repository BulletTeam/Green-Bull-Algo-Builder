"""Continuous public research monitor, bounded cycle math and lifecycle regressions."""
from datetime import date
from unittest import TestCase
from uuid import UUID
from gb_backend.ai.research_monitor import ResearchMonitor
from gb_backend.ai.workspace_research import intraday_cycle_evidence
from test_workspace_research import history,TODAY
from gb_backend.ai.workspace_research import analyze
from gb_backend.ai.research_evidence import canonical


def fixture_report(data,today):
    report=analyze(data,"daily",120,today=today)
    report["evidence_sha256"]=canonical(report)[1]
    return report


class ResearchMonitorTests(TestCase):
    def setUp(self):
        self.ids=[str(UUID(int=i)) for i in range(1,4)]
        self.catalog=[dict(id=k,exchange="NSE",symbol="S"+str(i)) for i,k in enumerate(self.ids)]
        self.data={}
        for row in self.catalog:
            d=history(150)
            d.update(symbol=row["symbol"],exchange=row["exchange"],instrument=dict(id=row["id"],isin="fixture"))
            self.data[row["id"]]=d
        self.calls=[];self.bad=set();self.page_failure=False
        def page(after,limit,today):
            if self.page_failure:raise RuntimeError("fixture page failure")
            return [r for r in self.catalog if after is None or r["id"]>after][:limit]
        def load(row,today):
            if row["id"] in self.bad:raise RuntimeError("fixture instrument failure")
            return self.data[row["id"]]
        def prepare(data,today):
            self.calls.append(data["instrument"]["id"])
            return fixture_report(data,today)
        self.m=ResearchMonitor(page,load,prepare,batch=2,clock=lambda:TODAY)

    def sweep(self):
        self.m.cycle();self.m.cycle()

    def test_sweep_deduplicates_and_recomputes_only_changed_source(self):
        self.sweep()
        self.assertEqual(self.calls,self.ids)
        first=self.m.snapshot(self.ids)
        self.assertEqual(first["completed_sweeps"],1)
        self.assertEqual(first["counters"]["recomputed"],3)
        self.assertFalse(first["live"])
        self.assertFalse(first["execution_eligible"])
        self.assertFalse(first["durable"])
        for item in first["items"]:
            self.assertEqual(item["state"],"checked")
            self.assertEqual(item["result"]["history_count"],150)
            self.assertEqual(len(item["result"]["engine_states"]),5)
        self.sweep()
        self.assertEqual(len(self.calls),3)
        self.assertEqual(self.m.snapshot(self.ids)["counters"]["unchanged"],3)
        self.data[self.ids[1]]["bars"][-1]["volume"]="777"
        self.sweep()
        third=self.m.snapshot(self.ids)
        self.assertEqual(self.calls,self.ids+[self.ids[1]])
        self.assertNotEqual(third["items"][1]["source_sha256"],first["items"][1]["source_sha256"])
        self.assertEqual(third["items"][0]["result"]["report_sha256"],first["items"][0]["result"]["report_sha256"])
        third["items"][0]["result"]["regime"]="tampered"
        self.assertNotEqual(self.m.snapshot(self.ids)["items"][0]["result"]["regime"],"tampered")

    def test_actual_monitor_sweep_keeps_foreground_report_and_chart_warm(self):
        from unittest.mock import patch
        from gb_backend.ai import prepared_math,workspace_research
        from gb_backend.database.pg_market import MarketMixin
        cache=prepared_math.PreparedMath(max_entries=4)
        data=history(150)
        data.update(symbol="FOREGROUND",exchange="NSE",instrument=dict(id=str(UUID(int=99)),isin="fixture"))
        with patch.object(prepared_math,"PUBLIC_MATH",cache),patch.object(workspace_research,"analyze",wraps=workspace_research.analyze) as analysis:
            report=MarketMixin._prepare_workspace_report(data,"daily",120,TODAY)
            chart=prepared_math.prepared_chart_sma(data["bars"][-120:])
            self.assertEqual(analysis.call_count,1)
            self.m.prepare=lambda d,today:MarketMixin._prepare_workspace_report(d,"daily",120,today)
            # Actual ResearchMonitor background context enters the same public
            # canonical dependency graph for all three distinct instruments.
            self.sweep()
            self.assertEqual(analysis.call_count,4)
            monitor=self.m.snapshot(self.ids)
            self.assertEqual(monitor["completed_sweeps"],1)
            self.assertEqual(monitor["counters"]["recomputed"],3)
            self.assertEqual(monitor["counters"]["failed"],0)
            self.assertEqual([row["state"] for row in monitor["items"]],["checked"]*3)
            # Public foreground route reopens the exact report, not a summary.
            self.assertEqual(MarketMixin._prepare_workspace_report(data,"daily",120,TODAY),report)
            self.assertEqual(analysis.call_count,4,"background sweep evicted foreground report")
            with patch.object(prepared_math,"public_disk_key",side_effect=AssertionError("unexpected durable access")):
                before=cache.stats()["domains"]["chart-sma-v1"]["cold_leaders"]
                self.assertEqual(prepared_math.prepared_chart_sma(data["bars"][-120:]),chart)
                self.assertEqual(cache.stats()["domains"]["chart-sma-v1"]["cold_leaders"],before)
            self.assertEqual(cache.stats()["foreground_entries"],3)
            self.assertLessEqual(cache.stats()["entries"],4)
            self.assertLessEqual(cache.stats()["bytes"],cache.max_bytes)

    def test_failure_isolation_and_removed_identity(self):
        self.bad.add(self.ids[0])
        self.m.cycle()
        self.assertEqual(self.calls,[self.ids[1]])
        cursor=self.m.cursor
        self.page_failure=True
        self.m.cycle()
        self.assertEqual(self.m.cursor,cursor)
        self.assertEqual(self.m.snapshot(self.ids)["state"],"degraded")
        self.page_failure=False
        self.m.cycle()
        result=self.m.snapshot(self.ids)
        self.assertEqual(result["completed_sweeps"],1)
        self.assertEqual(result["items"][0]["state"],"unavailable")
        self.assertIsNone(result["items"][0]["result"])
        self.bad.clear()
        self.catalog=self.catalog[1:]
        self.sweep()
        self.assertEqual([r["id"] for r in self.m.snapshot(self.ids)["items"]],self.ids[1:])
        self.m.close()
        self.assertEqual(self.m.snapshot([])["state"],"stopped")
        with self.assertRaises(ValueError):self.m.start()

    def test_capacity_and_identity_mismatch(self):
        self.m.capacity=1
        self.data[self.ids[0]]["instrument"]["id"]=self.ids[1]
        self.sweep()
        r=self.m.snapshot(self.ids)
        self.assertEqual(r["retained"],1)
        self.assertEqual(r["counters"]["failed"],1)
        self.assertEqual(r["counters"]["evicted"],2)
        self.assertEqual(r["items"][0]["id"],self.ids[-1])
        with self.assertRaises(ValueError):self.m.snapshot(self.ids*3)

    def test_compute_backpressure_retries_same_identity_without_false_failure(self):
        from gb_backend.ai.prepared_math import PreparedBusy
        original=self.m.prepare
        def busy(data,today):raise PreparedBusy("fixture")
        self.m.prepare=busy
        self.m.cycle()
        state=self.m.snapshot(self.ids)
        self.assertTrue(state["backpressure"])
        self.assertEqual(state["deferred"],1)
        self.assertEqual(state["counters"]["failed"],0)
        self.assertEqual(state["items"],[])
        self.assertIsNone(self.m.cursor)
        self.m.prepare=original
        self.sweep()
        state=self.m.snapshot(self.ids)
        self.assertFalse(state["backpressure"])
        self.assertEqual(state["completed_sweeps"],1)
        self.assertEqual(self.calls,self.ids)


def reviewed_cycle_day(day,spans,*,with_source=True):
    # Use the exact existing canonical reference plan, not a fake digest.
    from gb_backend.database.reference_plans import session_row
    url="https://www.nseindia.com/fixture"
    row=session_row("NSE_EQ",day,"open" if spans else "closed",url,
        [(f"{a//60:02d}:{a%60:02d}",f"{b//60:02d}:{b%60:02d}",url) for a,b in spans])
    return dict(row,source_review=dict(fetched_at="2025-01-10T18:00:00+05:30",
        valid_from=day,valid_through=day) if with_source else None)


class IntradayCycleTests(TestCase):
    def test_reviewed_spans_missing_minutes_and_unknown_sessions(self):
        base=(date(2025,1,1)-date(1970,1,1)).days*1440
        def bar(minute,volume=None):
            return dict(minute=base+minute,open="100",high="102",low="99",close="101",volume=volume)
        rows=[bar(555,0),bar(556,10),bar(558),bar(560,20),bar(600,99),
              bar(1440+555,5),bar(1440+556,5)]
        calendar={("NSE_EQ","2025-01-01"):reviewed_cycle_day("2025-01-01",[(555,559),(560,562)]),
                  ("NSE_EQ","2025-01-03"):reviewed_cycle_day("2025-01-03",[(555,557)]),
                  ("NSE_EQ","2025-01-04"):reviewed_cycle_day("2025-01-04",[])}
        r=intraday_cycle_evidence(rows,calendar,"NSE_EQ")
        self.assertEqual(r["excluded_minutes"],1)
        self.assertEqual(r["observed_minutes"],6)
        self.assertEqual([(x["observations"],x["expected_minutes"],x["missing_minutes"]) for x in r["coverage"]],
                         [(4,6,2),(2,None,None),(0,2,2),(0,0,0)])
        horizon={(x["calendar"],x["lag_minutes"]):x["count"] for x in r["horizons"]}
        self.assertEqual(horizon[("reviewed",1)],1)
        self.assertEqual(horizon[("nominal_unverified",1)],1)
        self.assertEqual(horizon[("reviewed",5)],0)
        self.assertFalse(r["live"])
        self.assertEqual(sum(x["known_volume"] for x in r["buckets"]),5)
        self.assertEqual(sum(int(x["observed_volume"] or 0) for x in r["buckets"]),40)
        with self.assertRaises(ValueError):intraday_cycle_evidence(rows[::-1],calendar,"NSE_EQ")

    def test_retained_calendar_without_source_review_never_certifies_clock(self):
        day="2025-01-01";base=(date(2025,1,1)-date(1970,1,1)).days*1440
        rows=[dict(minute=base+m,open="100",high="102",low="99",close="101",volume=10)
              for m in (555,556)]
        for spans in ([(555,557)],[]):
            with self.subTest(spans=spans):
                calendar={("NSE_EQ",day):reviewed_cycle_day(day,spans,with_source=False)}
                r=intraday_cycle_evidence(rows,calendar,"NSE_EQ",selected_days=[day])
                self.assertEqual(r["observed_minutes"],2)
                self.assertEqual(r["coverage"],[dict(day=day,calendar="nominal_unverified",calendar_digest=None,
                    observations=2,expected_minutes=None,missing_minutes=None)])
                self.assertEqual(sum(x["count"] for x in r["buckets"] if x["calendar"]=="reviewed"),0)
                self.assertEqual(sum(x["count"] for x in r["horizons"] if x["calendar"]=="reviewed"),0)
                empty=intraday_cycle_evidence([],calendar,"NSE_EQ",selected_days=[day])
                self.assertEqual(empty["coverage"][0]["calendar"],"nominal_unverified")
                self.assertIsNone(empty["coverage"][0]["expected_minutes"])
        qualified=reviewed_cycle_day(day,[(555,557)])
        self.assertEqual(intraday_cycle_evidence(rows,{("NSE_EQ",day):qualified},"NSE_EQ")["coverage"][0]["expected_minutes"],2)
        with self.assertRaises(ValueError):
            intraday_cycle_evidence(rows,{("NSE_EQ",day):dict(qualified,evidence_digest="0"*64)},"NSE_EQ")

    def test_explicit_selected_window_never_counts_foreign_day(self):
        day="2025-01-01";other="2025-01-02";base=(date(2025,1,1)-date(1970,1,1)).days*1440
        row=dict(minute=base+555,open="100",high="102",low="99",close="101",volume=10)
        calendar={("NSE_EQ",day):reviewed_cycle_day(day,[(555,557)]),
                  ("NSE_EQ",other):reviewed_cycle_day(other,[(555,557)])}
        result=intraday_cycle_evidence([row],calendar,"NSE_EQ",selected_days=[day])
        self.assertEqual([x["day"] for x in result["coverage"]],[day])
        self.assertEqual(result["observed_minutes"],1)
        with self.assertRaises(ValueError):
            intraday_cycle_evidence([row,dict(row,minute=base+1440+555)],calendar,"NSE_EQ",selected_days=[day])
