"""Isolated monitor lifecycle tests; synthetic callback receipts, no market or broker I/O."""
from datetime import date, datetime, timedelta
from unittest import TestCase
from uuid import UUID

from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_monitor import ResearchMonitor


class MonitorLifecycleTests(TestCase):
    def setUp(self):
        self.day=date(2026,12,8)
        self.rows=[dict(id=str(UUID(int=i)),symbol="FIXTURE"+str(i),exchange="NSE") for i in (1,2,3)]
        self.pages=[];self.prepared=[];self.modify=None;self.reenter=False

        def page(after,limit,today):
            self.pages.append((after,today))
            return [r for r in self.rows if after is None or r["id"]>after][:limit]

        def load(item,today):
            return dict(instrument=dict(id=item["id"]),symbol=item["symbol"],exchange=item["exchange"])

        def prepare(data,today):
            self.prepared.append(data["instrument"]["id"])
            if self.reenter:
                self.reenter=False
                self.monitor.cycle()
            report=dict(data,timeframe="daily",window=120,live=False,execution_eligible=False,
                as_of="2026-12-07",status="stored_history",
                trend_genesis=dict(matches=[],history_count=1,source_history_sha256="a"*64,
                    status="insufficient_comparable_history",candidate_count=0,event_counts={}),
                fundamental_evidence=dict(status="unavailable",history_fact_count=0),
                volume=dict(volume_ratio5_50=None),fusion=dict(seasonal_samples=0,engine_states={}),
                volatility=dict(regime=None))
            report["evidence_sha256"]=canonical(report)[1]
            if self.modify:self.modify(report)
            return report

        self.monitor=ResearchMonitor(page,load,prepare,batch=2,clock=lambda:self.day)
        self.addCleanup(self.monitor.close)

    def snapshot(self):
        return self.monitor.snapshot([r["id"] for r in self.rows])

    def test_rollover_restarts_incomplete_sweep_and_marks_old_receipts(self):
        self.monitor.cycle()
        self.assertEqual(self.snapshot()["completed_sweeps"],0)
        self.day+=timedelta(days=1)
        self.assertEqual([i["state"] for i in self.snapshot()["items"]],["stale","stale"])
        self.monitor.cycle()
        self.assertIsNone(self.pages[-1][0])
        self.assertEqual(self.snapshot()["completed_sweeps"],0)
        self.assertEqual(self.snapshot()["sweep_day"],self.day.isoformat())
        self.monitor.cycle()
        result=self.snapshot()
        self.assertEqual(result["completed_sweeps"],1)
        self.assertEqual(result["last_sweep_day"],self.day.isoformat())
        self.assertEqual([i["checked_day"] for i in result["items"]],[self.day.isoformat()]*3)
        self.assertEqual([i["state"] for i in result["items"]],["checked"]*3)
        self.assertEqual(self.prepared,[r["id"] for r in self.rows[:2]]+[r["id"] for r in self.rows])

    def test_invalid_clock_degrades_without_page_io_then_recovers(self):
        self.monitor.cycle()
        n=len(self.pages)
        self.day=datetime(2026,12,8)
        self.monitor.cycle()
        result=self.snapshot()
        self.assertEqual(len(self.pages),n)
        self.assertEqual(result["state"],"degraded")
        self.assertTrue(all(i["state"]=="stale" for i in result["items"]))
        self.day=date(2026,12,8)
        self.monitor.cycle()
        self.assertEqual(self.snapshot()["completed_sweeps"],1)

    def test_report_scope_and_digest_mismatch_are_not_checked(self):
        self.modify=lambda r:r.update(symbol="OTHER")
        self.monitor.cycle()
        self.assertTrue(all(i["state"]=="unavailable" for i in self.snapshot()["items"]))
        self.modify=lambda r:r.update(evidence_sha256="invalid")
        self.monitor.cycle()
        result=self.snapshot()
        self.assertEqual(result["counters"]["failed"],3)
        self.assertTrue(all(i["result"] is None for i in result["items"]))

    def test_reentrant_cycle_does_not_publish_same_page_twice(self):
        self.reenter=True
        self.monitor.cycle()
        self.assertEqual(len(self.pages),1)
        self.assertEqual(len(self.prepared),2)
        self.assertEqual(self.snapshot()["counters"]["checked"],2)
        self.monitor.close()
        self.monitor.cycle()
        self.assertEqual(len(self.pages),1)
