"""Owner Desk domain diagnostics: no worker cycles or provider access."""
import unittest
from datetime import datetime,timezone,timedelta
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock,patch
from uuid import uuid4
from gb_backend.reliability.domain_health import collect_desk_domain_health
from gb_backend.market_data.chart_sessions import ChartSessions
from dedicated_feed_worker import FeedKey


class DomainHealthTests(unittest.TestCase):
    def test_existing_snapshots_only_fixed_redacted_fields(self):
        now=datetime(2026,12,31,6,tzinfo=timezone.utc)
        worker=SimpleNamespace(thread=Mock(is_alive=lambda:True),health=Mock(return_value=dict(
            state="processing",phase="paper",cycle_age_seconds=1.3,failures=2,last_outcome="idle",raw="fixture-secret")))
        research=SimpleNamespace(snapshot=Mock(return_value=dict(state="running",source="canonical_stored_market",live=False,
            execution_eligible=False,last_cycle=(now-timedelta(seconds=5)).isoformat(),completed_sweeps=2,retained=10,deferred=3,
            counters=dict(checked=11,failed=1),items=["fixture-secret"])))
        stress=SimpleNamespace(health=Mock(return_value=dict(state="idle",phase="between_cycles",cycle_age_seconds=None,
            last_cycle_age_seconds=2.1,last_outcome="completed",failures=0,execution_eligible=False,
            live_orders_enabled=False,private="fixture-secret")))
        charts=SimpleNamespace(health_counts=Mock(return_value=dict(state="observed",sessions=1,worker_alive=1,connecting=0,
            receiving=1,stopping=0,stopped=0,failed=0,inactive=0,revoked=0,unavailable=0,
            receiving_receipt_fresh=1,receiving_receipt_stale=0,receiving_receipt_unavailable=0,account="fixture-secret")))
        auth=SimpleNamespace(reconciliation_monitor=worker,research_monitor=research,stress_observer=stress,
                             chart_sessions=charts,paper_warmup=lambda *_:self.fail("warmup invoked"))
        health=collect_desk_domain_health(auth,now=now)
        self.assertEqual(health["scope"],"desk_process_only")
        self.assertFalse(health["execution_eligible"])
        self.assertEqual(health["reconciliation"]["cycle_age_seconds"],1.3)
        self.assertEqual(health["stored_research"]["last_cycle_age_seconds"],5)
        self.assertEqual(health["stress_observer"]["state"],"idle")
        self.assertEqual(health["stress_observer"]["last_cycle_age_seconds"],2.1)
        self.assertEqual(health["chart_workers"]["receiving"],1)
        self.assertEqual(health["chart_workers"]["receiving_receipt_fresh"],1)
        self.assertEqual(health["paper_warmup"]["state"],"configured")
        self.assertNotIn("fixture-secret",str(health))
        worker.health.assert_called_once_with();research.snapshot.assert_called_once_with([]);charts.health_counts.assert_called_once_with();stress.health.assert_called_once_with()

    def test_missing_and_malformed_fail_closed_independently(self):
        worker=SimpleNamespace(thread=None,health=lambda:dict(state="fixture-secret"))
        auth=SimpleNamespace(reconciliation_monitor=worker,research_monitor=SimpleNamespace(snapshot=Mock(side_effect=RuntimeError("fixture-secret"))))
        health=collect_desk_domain_health(auth)
        self.assertEqual(health["reconciliation"],{"state":"unavailable"})
        self.assertEqual(health["stored_research"],{"state":"unavailable"})
        self.assertEqual(health["stress_observer"],{"state":"not_configured"})
        self.assertNotIn("fixture-secret",str(health))

    def test_chart_aggregate_uses_status_only_and_drops_identifiers(self):
        keys=[FeedKey(uuid4(),uuid4(),"groww") for _ in range(4)]
        engine=Mock()
        engine.status.side_effect=lambda k,r:{"state":"receiving","worker_alive":True} if k==keys[0] else {"state":"receiving","worker_alive":False} if k==keys[1] else {"state":"failed","worker_alive":False}
        charts=ChartSessions(engine)
        for k in keys:charts.sessions[k]=("a"*64,("NSE","CASH","123"),60,"bounded_diagnostic")
        charts.revoked.add(keys[3])
        health=charts.health_counts()
        self.assertEqual((health["sessions"],health["receiving"],health["unavailable"],health["failed"],health["revoked"]),(4,1,1,1,1))
        self.assertEqual(health["worker_alive"],1)
        self.assertEqual(health["receiving_receipt_unavailable"],1)
        self.assertNotIn(str(keys[0].owner),str(health))
        engine.candles.assert_not_called();engine.start_groww.assert_not_called();engine.stop.assert_not_called()


    def test_chart_receipt_quality_uses_only_bounded_local_status_and_redacts_scope(self):
        ages=[0,2000,2000.001,None,-1,float("nan"),float("inf"),True,"10",10**30]
        keys=[FeedKey(uuid4(),uuid4(),"groww") for _ in ages]
        status={k:dict(state="receiving",worker_alive=True,local_receipt_age_ms=age,
                       secret="chart-private-fixture") for k,age in zip(keys,ages)}
        engine=Mock()
        engine.status.side_effect=lambda key,revision:status[key]
        charts=ChartSessions(engine)
        for key in keys:charts.sessions[key]=("a"*64,("NSE","CASH","123"),60,"bounded_diagnostic")
        result=collect_desk_domain_health(SimpleNamespace(chart_sessions=charts))["chart_workers"]
        self.assertEqual(result["receiving"],10)
        self.assertEqual((result["receiving_receipt_fresh"],result["receiving_receipt_stale"],
                          result["receiving_receipt_unavailable"]),(2,1,7))
        self.assertNotIn("chart-private-fixture",str(result))
        self.assertNotIn(str(keys[0].owner),str(result))
        self.assertEqual(engine.status.call_count,10)
        for call in (engine.start_groww,engine.stop,engine.chart_snapshot,engine.candles):
            call.assert_not_called()

    def test_unavailable_or_inconsistent_receipt_aggregates_fail_closed(self):
        raw=dict(state="observed",sessions=1,worker_alive=1,connecting=0,receiving=1,
            stopping=0,stopped=0,failed=0,inactive=0,revoked=0,unavailable=0,
            receiving_receipt_fresh=1,receiving_receipt_stale=0,receiving_receipt_unavailable=0)
        for change in ({"receiving_receipt_fresh":2},{"receiving_receipt_stale":True},
                       {"receiving_receipt_unavailable":None},{"worker_alive":0}):
            charts=SimpleNamespace(health_counts=lambda:dict(raw,**change))
            self.assertEqual(collect_desk_domain_health(SimpleNamespace(chart_sessions=charts))["chart_workers"],
                             {"state":"unavailable"})
        del raw["receiving_receipt_fresh"]
        charts=SimpleNamespace(health_counts=lambda:raw)
        self.assertEqual(collect_desk_domain_health(SimpleNamespace(chart_sessions=charts))["chart_workers"],
                         {"state":"unavailable"})

    def test_alive_stress_thread_needs_monotonic_progress_and_stall_evidence(self):
        from gb_backend.reliability.stress import StressObserver
        from gb_backend.reliability.stress_health import StressHeartbeat
        clock=[100]
        observer=StressObserver(SimpleNamespace())
        observer._heartbeat=StressHeartbeat(observer.interval,clock=lambda:clock[0])
        auth=SimpleNamespace(stress_observer=observer)
        def health():return collect_desk_domain_health(auth)["stress_observer"]
        self.assertEqual(health()["state"],"not_started")
        observer._heartbeat.launched()
        observer.thread=Mock();observer.thread.is_alive.return_value=True
        self.assertEqual(health()["state"],"starting")
        clock[0]+=observer._heartbeat.stall_after
        self.assertEqual((health()["state"],health()["phase"]),("stalled","startup"))
        self.assertTrue(observer._heartbeat.begin())
        self.assertFalse(observer._heartbeat.begin()) # no overlapping heartbeat
        clock[0]+=2
        self.assertEqual((health()["state"],health()["cycle_age_seconds"]),("processing",2))
        clock[0]+=observer._heartbeat.stall_after
        self.assertEqual((health()["state"],health()["phase"]),("stalled","observation"))
        observer.stop.set()
        self.assertEqual(health()["state"],"stalled") # stop request does not prove completion
        observer.stop.clear();observer._heartbeat.finish("completed")
        self.assertEqual((health()["state"],health()["last_cycle_age_seconds"]),("idle",0))
        self.assertEqual(health()["last_outcome"],"completed")
        clock[0]+=observer._heartbeat.stall_after
        self.assertEqual((health()["state"],health()["phase"]),("stalled","between_cycles"))
        observer.thread.is_alive.return_value=False
        self.assertEqual(health()["state"],"thread_unavailable")
        observer.stop.set();self.assertEqual(health()["state"],"stopped")
        clock[0]=float("nan");self.assertEqual(health(),{"state":"unavailable"})

    def test_actual_supervised_observer_cycle_redacts_failure_and_reports_partial(self):
        from threading import RLock
        from gb_backend.reliability.stress import StressObserver
        from gb_backend.reliability.stress_health import StressHeartbeat
        clock=[10]
        auth=SimpleNamespace(chart_sessions=SimpleNamespace(lock=RLock(),sessions={},revoked=set(),closed=False))
        observer=StressObserver(auth)
        observer._heartbeat=StressHeartbeat(observer.interval,clock=lambda:clock[0])
        observer._heartbeat.launched();observer.thread=Mock(is_alive=lambda:True)
        observer.retained_index_alerts=SimpleNamespace(cycle=Mock(side_effect=RuntimeError("fixture-private-retained")))
        with self.assertLogs("gb_backend.reliability.stress",level="WARNING") as out:
            observer._supervised_cycle()
        state=observer.health()
        self.assertEqual((state["state"],state["last_outcome"],state["failures"]),("idle","partial",1))
        self.assertNotIn("fixture-private",str(state)+str(out.output))
        with patch.object(observer,"cycle",side_effect=RuntimeError("fixture-private-chart")):
            with self.assertLogs("gb_backend.reliability.stress",level="WARNING") as out:
                observer._supervised_cycle()
        self.assertEqual((observer.health()["last_outcome"],observer.health()["failures"]),("unavailable",2))
        self.assertNotIn("fixture-private",str(observer.health())+str(out.output))
        observer.retained_index_alerts=None
        observer._supervised_cycle()
        self.assertEqual((observer.health()["last_outcome"],observer.health()["failures"]),("completed",2))

    def test_malformed_stress_progress_or_scope_fails_closed(self):
        valid=dict(state="processing",phase="observation",cycle_age_seconds=1,
                   last_cycle_age_seconds=None,last_outcome=None,failures=0,
                   execution_eligible=False,live_orders_enabled=False)
        for changed in ({"execution_eligible":True},{"state":"idle"},{"cycle_age_seconds":None},
                        {"last_outcome":"fixture-secret"},{"failures":True}):
            monitor=SimpleNamespace(health=Mock(return_value=dict(valid,**changed)))
            result=collect_desk_domain_health(SimpleNamespace(stress_observer=monitor))["stress_observer"]
            self.assertEqual(result,{"state":"unavailable"},changed)

    def test_actual_normal_ui_domain_cards_label_process_scope(self):
        import shutil,subprocess
        from gb_backend.web.desk.client import JS
        node=shutil.which('node')
        if not node:self.skipTest('Node required for actual status UI helper')
        code=JS[JS.index('function renderGuardianDomains('):JS.index('async function refreshGuardian(')]
        script="""const a=require('node:assert/strict');
const node=(tag,text)=>({tag,textContent:text,children:[],append(...rows){this.children.push(...rows);},replaceChildren(){this.children=[];}});
const host=node('div','');const $=id=>host;
"""+code+"""
renderGuardianDomains({reconciliation:{state:'stalled',cycle_age_seconds:300,secret:'fixture-secret'},stored_research:{state:'degraded',failed:5},stress_observer:{state:'stalled',phase:'observation',cycle_age_seconds:64,last_outcome:'partial',failures:1,secret:'fixture-secret'},chart_workers:{state:'observed',receiving:3,receiving_receipt_fresh:1,receiving_receipt_stale:1,receiving_receipt_unavailable:1,secret:'fixture-secret'}});
a.equal(host.children.length,5);a.match(JSON.stringify(host.children[0]),/state: stalled/);a.match(JSON.stringify(host.children[0]),/Desk process only/);a.match(JSON.stringify(host.children[2]),/state: stalled/);a.match(JSON.stringify(host.children[2]),/cycle age seconds: 64/);a.match(JSON.stringify(host.children[2]),/last outcome: partial/);a.match(JSON.stringify(host.children[3]),/receiving receipt fresh: 1/);a.match(JSON.stringify(host.children[3]),/receiving receipt stale: 1/);a.match(JSON.stringify(host.children[3]),/receiving receipt unavailable: 1/);a.match(JSON.stringify(host.children[3]),/not an exchange tick/);a.doesNotMatch(JSON.stringify(host.children),/fixture-secret/);
"""
        done=subprocess.run([node],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertIn('renderGuardianDomains(r.domain_workers)',JS)
