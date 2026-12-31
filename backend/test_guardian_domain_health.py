"""Owner Desk domain diagnostics: no worker cycles or provider access."""
import unittest
from datetime import datetime,timezone,timedelta
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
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
        stress=SimpleNamespace(thread=Mock(is_alive=lambda:True),stop=Event())
        charts=SimpleNamespace(health_counts=Mock(return_value=dict(state="observed",sessions=1,worker_alive=1,connecting=0,
            receiving=1,stopping=0,stopped=0,failed=0,inactive=0,revoked=0,unavailable=0,account="fixture-secret")))
        auth=SimpleNamespace(reconciliation_monitor=worker,research_monitor=research,stress_observer=stress,
                             chart_sessions=charts,paper_warmup=lambda *_:self.fail("warmup invoked"))
        health=collect_desk_domain_health(auth,now=now)
        self.assertEqual(health["scope"],"desk_process_only")
        self.assertFalse(health["execution_eligible"])
        self.assertEqual(health["reconciliation"]["cycle_age_seconds"],1.3)
        self.assertEqual(health["stored_research"]["last_cycle_age_seconds"],5)
        self.assertEqual(health["stress_observer"]["state"],"running")
        self.assertEqual(health["chart_workers"]["receiving"],1)
        self.assertEqual(health["paper_warmup"]["state"],"configured")
        self.assertNotIn("fixture-secret",str(health))
        worker.health.assert_called_once_with();research.snapshot.assert_called_once_with([]);charts.health_counts.assert_called_once_with()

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
        self.assertNotIn(str(keys[0].owner),str(health))
        engine.candles.assert_not_called();engine.start_groww.assert_not_called();engine.stop.assert_not_called()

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
renderGuardianDomains({reconciliation:{state:'stalled',cycle_age_seconds:300,secret:'fixture-secret'},stored_research:{state:'degraded',failed:5}});
a.equal(host.children.length,5);a.match(JSON.stringify(host.children[0]),/state: stalled/);a.match(JSON.stringify(host.children[0]),/Desk process only/);a.doesNotMatch(JSON.stringify(host.children),/fixture-secret/);
"""
        done=subprocess.run([node],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertIn('renderGuardianDomains(r.domain_workers)',JS)
