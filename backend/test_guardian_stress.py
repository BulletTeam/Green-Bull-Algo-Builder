from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from gb_backend.reliability.guardian import memory_probe,tcp_probe,load_probe
from gb_backend.reliability.stress import evaluate,evaluate_snapshot,replay,policy

BASE=int(datetime(2026,12,4,9,15,tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()*1000)

def bar(i,opening=100,closing=100):
    return dict(start_ms=BASE+i*60000,open=str(opening),close=str(closing),
                high=str(max(opening,closing)),low=str(min(opening,closing)),
                source="fixture",segment="nse_cm",token="1")

class StressTests(TestCase):
    def test_directions_threshold_and_gap(self):
        self.assertEqual(evaluate([bar(0,100,98)])["state"],"critical")
        self.assertEqual(evaluate([bar(0,100,98)])["direction"],"down")
        self.assertEqual(evaluate([bar(0,100,101)])["state"],"warning")
        self.assertEqual(evaluate([bar(0,100,101)])["direction"],"up")
        self.assertEqual(evaluate([bar(0)])["state"],"normal")
        r=evaluate([bar(0),bar(1),bar(3),bar(4),bar(5)])
        self.assertEqual(r["windows"][1]["state"],"unavailable")
        self.assertFalse(r["coverage_verified"])
        self.assertFalse(r["execution_eligible"])
    def test_five_minute_and_invalid_data(self):
        rows=[bar(i,100-i*.4,100-(i+1)*.4) for i in range(5)]
        self.assertEqual(evaluate(rows)["minutes"],5)
        self.assertEqual(evaluate(rows)["state"],"critical")
        self.assertEqual(evaluate([bar(0,0,0)])["state"],"unavailable")
        self.assertEqual(evaluate([bar(-1)])["state"],"unavailable")
        with self.assertRaises(ValueError):policy("1.5","0.75")
        with self.assertRaises(ValueError):policy("NaN","2")
    def test_scope_freshness_and_replay(self):
        s=dict(state="receiving",interval_seconds=60,chart=dict(current=bar(0,100,98),
            closed=[],generation=1,execution_eligible=False))
        self.assertEqual(evaluate_snapshot(s)["state"],"critical")
        self.assertEqual(evaluate_snapshot({**s,"state":"connecting"})["state"],"unavailable")
        self.assertEqual(evaluate_snapshot({**s,"chart":None})["state"],"unavailable")
        s["chart"]["closed"]=[{**bar(-1),"token":"2"}]
        self.assertEqual(evaluate_snapshot(s)["reason"],"observation_identity_changed")
        result=replay([bar(0,100,98),bar(1,98,99)])
        self.assertEqual(result["counts"]["critical"],1)
        self.assertFalse(result["live"])
        self.assertFalse(result["execution_eligible"])

class HostProbeTests(TestCase):
    def test_memory_read_and_missing(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"meminfo"
            path.write_text("MemTotal: 1000000 kB\nMemAvailable: 20000 kB\n")
            self.assertEqual(memory_probe(path)["state"],"critical")
            path.write_text("MemTotal: 1000000 kB\nMemAvailable: 500000 kB\n")
            self.assertEqual(memory_probe(path)["state"],"healthy")
            self.assertEqual(memory_probe(path.with_name("missing"))["state"],"unavailable")
    def test_listener_failure_redaction_and_load(self):
        with patch("socket.create_connection",side_effect=OSError("private detail")):
            self.assertEqual(tcp_probe(8000)["evidence"]["reason"],"unreachable")
        with patch("os.getloadavg",return_value=(20,0,0)),patch("os.cpu_count",return_value=2):
            self.assertEqual(load_probe()["state"],"warning")

class HeartbeatWatchdogTests(TestCase):
    def test_private_heartbeat_and_staleness(self):
        import json
        import os
        from gb_backend.reliability.heartbeat import NAME,write_heartbeat,inspect_heartbeat
        with TemporaryDirectory() as d:
            write_heartbeat(d,interval=30,phase="journal_unavailable")
            self.assertEqual(inspect_heartbeat(d)["state"],"degraded")
            self.assertEqual(inspect_heartbeat(d,expected_pid=os.getpid()+1)["reason"],"different_process")
            p=Path(d)/NAME
            data=json.loads(p.read_text())
            self.assertEqual(inspect_heartbeat(d,now=data["stamp"]+400,monotonic_now=data["monotonic"]+400)["state"],"stale")
            p.unlink();p.symlink_to("/etc/passwd")
            self.assertEqual(inspect_heartbeat(d)["state"],"unavailable")
    def test_bounded_restart_of_only_owned_guardian(self):
        from unittest.mock import Mock
        from gb_backend.reliability.watchdog import supervise
        failed=Mock();failed.poll.return_value=3;failed.returncode=3
        clean=Mock();clean.poll.return_value=0;clean.returncode=0
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
        with patch("subprocess.Popen",side_effect=[failed,clean]) as launch:
            self.assertEqual(supervise(["guardian"],restart_budget=1,stop=stop),0)
            self.assertEqual(launch.call_count,2)
            failed.wait.assert_called_once();clean.wait.assert_called_once()
            failed.terminate.assert_not_called();clean.terminate.assert_not_called()
        with patch("subprocess.Popen",return_value=failed) as launch:
            self.assertEqual(supervise(["guardian"],restart_budget=0,stop=stop),1)
            launch.assert_called_once()
    def test_market_http_liveness_requires_expected_response(self):
        from gb_backend.reliability.guardian import market_http_probe
        with patch("http.client.HTTPConnection") as conn:
            response=conn.return_value.getresponse.return_value
            response.status=200;response.read.return_value=b'{"ok":true}'
            self.assertIn(market_http_probe()["state"],("healthy","warning"))
            response.read.return_value=b'{"unrelated":true}'
            self.assertEqual(market_http_probe()["state"],"critical")
            conn.return_value.request.assert_called_with("GET","/health",headers={"Connection":"close"})


class StressExtremaTests(TestCase):
    def test_recovered_crash_and_spike(self):
        for low,high,direction in [(97,100,"down"),(100,103,"up")]:
            with self.subTest(direction=direction):
                r=evaluate([{**bar(0),"high":str(high),"low":str(low)}])
                self.assertEqual(r["state"],"critical")
                self.assertEqual(r["direction"],direction)
                self.assertEqual(r["close_return_pct"],"0.0000")
                self.assertEqual(r["return_pct"],"-3.0000" if direction=="down" else "3.0000")
                self.assertEqual(r["trigger_kind"],"observed_excursion")
                self.assertFalse(r["execution_eligible"])

    def test_both_directions_and_coverage(self):
        r=evaluate([{**bar(0),"high":"104","low":"97"}])
        self.assertEqual(r["windows"][0]["up_state"],"critical")
        self.assertEqual(r["windows"][0]["down_state"],"critical")
        self.assertFalse(r["coverage_verified"])

    def test_gapped_window_not_inferred(self):
        r=evaluate([{**bar(0),"low":"97"},bar(4)])
        self.assertEqual(r["state"],"normal")
        self.assertEqual(r["windows"][1]["state"],"unavailable")

    def test_close_return_unchanged(self):
        r=evaluate([bar(0,100,98)])
        self.assertEqual(r["return_pct"],"-2.0000")
        self.assertEqual(r["trigger_kind"],"close_return")


class StressSnapshotScopeTests(TestCase):
    def snapshot(self):
        return dict(state="receiving",interval_seconds=60,instrument=["NSE","CASH","1"],
                    chart=dict(current=bar(0,100,97),closed=[],generation=1,execution_eligible=False))

    def test_matching_identity(self):
        r=evaluate_snapshot(self.snapshot(),expected_instrument=("NSE","CASH","1"),now_ms=BASE+1000)
        self.assertEqual(r["state"],"critical")
        self.assertEqual(r["scope"],"instrument_observation")
        self.assertFalse(r["execution_eligible"])

    def test_mismatching_identity(self):
        s=self.snapshot()
        s["chart"]["current"]["token"]="2"
        self.assertEqual(evaluate_snapshot(s,expected_instrument=("NSE","CASH","1"))["reason"],
                         "observation_instrument_mismatch")

    def test_stale_future(self):
        for stamp in (BASE-3000,BASE+62000):
            self.assertEqual(evaluate_snapshot(self.snapshot(),now_ms=stamp)["reason"],
                             "stale_or_future_bucket")

    def test_malformed_history(self):
        s=self.snapshot()
        s["chart"]["closed"]=[None]
        self.assertEqual(evaluate_snapshot(s)["reason"],"invalid_observations")


class StressObservedGapTests(TestCase):
    def test_gap_up_down(self):
        for price,direction,expected in [(97,"down","-3.0000"),(103,"up","3.0000")]:
            r=evaluate([bar(0),bar(1,price,price)])
            g=r["observed_gap"]
            self.assertEqual((g["state"],g["direction"],g["return_pct"]),("critical",direction,expected))
            self.assertFalse(g["execution_eligible"])
            self.assertEqual(g["policy"],"diagnostic_only")
            self.assertEqual(r["state"],"normal")

    def test_missing_and_session_boundary(self):
        for rows in ([bar(0)],[bar(0),bar(2,97,97)],[bar(-1),bar(0,97,97)]):
            self.assertEqual(evaluate(rows)["observed_gap"]["state"],"unavailable")

    def test_previous_close(self):
        g=evaluate([bar(0,100,95),bar(1,95,95)])["observed_gap"]
        self.assertEqual(g["return_pct"],"0.0000")
        self.assertEqual(g["state"],"normal")


class StressAdditionalAlertTests(TestCase):
    def test_both_directions_preserved(self):
        from gb_backend.reliability.stress import additional_alerts
        evidence=evaluate([{**bar(0),"high":"104","low":"97"}])
        alerts=additional_alerts(evidence)
        self.assertEqual([(a["direction"],a["state"]) for a in alerts],[("down","critical")])
        self.assertEqual(evidence["coverage"]["account_exposure"],"unavailable")
        self.assertFalse(evidence["execution_eligible"])

    def test_gap_replay_separate_from_primary(self):
        result=replay([bar(0),bar(1,97,97)])
        self.assertEqual(result["counts"]["normal"],2)
        self.assertEqual(result["diagnostic_events"][0]["kind"],"observed_opening_gap")
        self.assertFalse(result["execution_eligible"])

    def test_invalid_collection_not_an_event(self):
        from gb_backend.reliability.stress import additional_alerts
        for rows in ({},None,42):
            evidence=evaluate(rows)
            self.assertEqual(evidence["reason"],"invalid_observations")
            self.assertEqual(additional_alerts(evidence),[])


class GuardianDeliveryContractTests(TestCase):
    def test_critical_notice_retry_uses_identical_scoped_event(self):
        from contextlib import nullcontext
        from datetime import datetime,timezone
        from unittest.mock import Mock
        from uuid import uuid4
        from gb_backend.reliability.guardian import deliver_notices
        owner,incident=uuid4(),uuid4()
        event_id="guardian:"+str(incident)+":critical"
        record=dict(incident_id=incident,check_id="market_db",severity="critical",
                    last_seen=datetime(2026,12,10,tzinfo=timezone.utc),
                    resolved_at=None,opened_delivery=True,resolved_delivery=False,
                    critical_seen=True,critical_delivery=False)
        c=Mock();w=Mock()
        def identity_result(statement,bindings=None):
            sql=str(statement)
            result=Mock()
            if "LIMIT 16" in sql:
                self.assertIn("(critical_seen AND NOT critical_delivery) DESC",sql)
                result.mappings.return_value.all.return_value=[record]
            elif "FOR UPDATE" in sql:
                self.assertEqual(bindings,{"i":incident})
                result.mappings.return_value.first.return_value=record
            elif "guardian_playbook_policy" in sql:
                result.scalar.return_value=None
            elif "SET critical_delivery=true" in sql:
                self.assertEqual(bindings,{"i":incident,"v":record["last_seen"]})
                result.scalar.return_value=incident
            else:
                result.scalar.return_value=owner
                result.scalar_one_or_none.return_value=owner
            return result
        c.execute.side_effect=identity_result
        identity=Mock(transaction=lambda:nullcontext(c))
        workspace=Mock();workspace.workspace.return_value=nullcontext(w)
        w.execute.side_effect=RuntimeError("fixture delivery failure")
        with self.assertRaisesRegex(RuntimeError,"fixture delivery failure"):deliver_notices(identity,workspace)
        attempted=w.execute.call_args.args[1]
        self.assertFalse(any("SET critical_delivery=true" in str(x.args[0]) for x in c.execute.call_args_list))
        w.execute.reset_mock()
        w.execute.side_effect=None
        w.execute.return_value.scalar.return_value=event_id
        deliver_notices(identity,workspace)
        inserted,verified=w.execute.call_args_list
        self.assertEqual(inserted.args[1],attempted)
        self.assertEqual(verified.args[1],attempted)
        self.assertEqual(attempted["u"],owner)
        self.assertEqual(attempted["id"],event_id)
        self.assertEqual(attempted["severity"],"critical")
        self.assertIn("ON CONFLICT DO NOTHING",str(inserted.args[0]))
        self.assertTrue(any("SET critical_delivery=true" in str(x.args[0]) for x in c.execute.call_args_list))
        self.assertNotIn("fixture delivery failure",str(attempted))

    def _two_pending_critical_notices(self, failure):
        from contextlib import nullcontext
        from datetime import datetime,timezone
        from unittest.mock import Mock
        from uuid import uuid4
        owner,first,second=uuid4(),uuid4(),uuid4()
        records={incident:dict(incident_id=incident,check_id=check,
                    last_seen=datetime(2026,12,10,tzinfo=timezone.utc),
                    resolved_at=None,opened_delivery=True,resolved_delivery=False,
                    critical_seen=True,critical_delivery=False)
                 for incident,check in ((first,"market_db"),(second,"identity_db"))}
        event_ids={incident:"guardian:"+str(incident)+":critical" for incident in records}
        c,w=Mock(),Mock()
        attempted=[]
        def identity_result(statement,bindings=None):
            sql=str(statement);result=Mock()
            if "LIMIT 16" in sql:
                result.mappings.return_value.all.return_value=list(records.values())
            elif "FOR UPDATE" in sql:
                result.mappings.return_value.first.return_value=records[bindings["i"]]
            elif "guardian_playbook_policy" in sql:
                if failure=="retry_policy_outage":
                    raise RuntimeError("private fixture policy failure")
                result.scalar.return_value=(datetime(2026,12,10,tzinfo=timezone.utc)
                                            if failure.startswith("retry_") else None)
            elif "INSERT INTO gb_identity.guardian_notice_recovery_result" in sql:
                if failure=="retry_finish_outage":
                    raise RuntimeError("private fixture audit failure")
            elif "INSERT INTO gb_identity.guardian_notice_recovery" in sql:
                result.scalar.return_value=bindings["r"]
            elif "SET critical_delivery=true" in sql:
                incident=bindings["i"]
                if incident==first and failure=="version":
                    result.scalar.return_value=None
                else:
                    result.scalar.return_value=incident
                    records[incident]["critical_delivery"]=True
            else:
                result.scalar_one_or_none.return_value=owner
                result.scalar.return_value=owner
            return result
        def workspace_result(statement,bindings=None):
            sql=str(statement);result=Mock()
            self.assertEqual(bindings["u"],owner)
            if "INSERT INTO" in sql:
                attempted.append(bindings["id"])
            if bindings["id"]==event_ids[first]:
                if failure=="outage":
                    raise RuntimeError("fixture workspace unavailable")
                if failure=="retry_write_outage" and attempted.count(event_ids[first])>1:
                    raise RuntimeError("private fixture retry service failure")
            if "SELECT event_id" in sql:
                result.scalar.return_value=(None if bindings["id"]==event_ids[first]
                                            and (failure=="conflict" or failure.startswith("retry_"))
                                            else bindings["id"])
            return result
        c.execute.side_effect=identity_result
        w.execute.side_effect=workspace_result
        identity=Mock(transaction=lambda:nullcontext(c))
        workspace=Mock();workspace.workspace.return_value=nullcontext(w)
        return identity,workspace,records,event_ids,w,first,second

    def test_local_notice_conflict_does_not_starve_later_critical_receipt(self):
        from gb_backend.reliability.guardian import deliver_notices
        for failure,message in (("conflict","notice_reconciliation_failed"),
                                ("version","notice_version_changed")):
            with self.subTest(failure=failure):
                identity,workspace,records,ids,w,first,second=self._two_pending_critical_notices(failure)
                with self.assertRaisesRegex(RuntimeError,message):
                    deliver_notices(identity,workspace)
                self.assertFalse(records[first]["critical_delivery"])
                self.assertTrue(records[second]["critical_delivery"])
                calls=[x.args[1]["id"] for x in w.execute.call_args_list
                       if "INSERT INTO" in str(x.args[0])]
                self.assertEqual(calls,[ids[first],ids[second]])

    def test_global_sink_outage_fails_closed_without_fanning_out(self):
        from gb_backend.reliability.guardian import deliver_notices
        identity,workspace,records,ids,w,first,second=self._two_pending_critical_notices("outage")
        with self.assertRaisesRegex(RuntimeError,"fixture workspace unavailable"):
            deliver_notices(identity,workspace)
        self.assertFalse(records[first]["critical_delivery"])
        self.assertFalse(records[second]["critical_delivery"])
        self.assertEqual([x.args[1]["id"] for x in w.execute.call_args_list],[ids[first]])

    def test_local_conflict_retry_service_failure_stops_before_later_incident(self):
        from gb_backend.reliability.guardian import deliver_notices
        for failure,message in (("retry_policy_outage","notice_retry_unavailable"),
                                ("retry_write_outage","notice_retry_unavailable"),
                                ("retry_finish_outage","notice_retry_finish_unavailable")):
            with self.subTest(failure=failure):
                identity,workspace,records,ids,w,first,second=self._two_pending_critical_notices(failure)
                with self.assertRaises(RuntimeError) as error:
                    deliver_notices(identity,workspace)
                self.assertFalse(records[first]["critical_delivery"])
                self.assertFalse(records[second]["critical_delivery"])
                self.assertEqual(str(error.exception),message)
                self.assertNotIn("private fixture",str(error.exception))
                self.assertTrue(error.exception.__suppress_context__)
                attempted=[x.args[1]["id"] for x in w.execute.call_args_list]
                self.assertNotIn(ids[second],attempted)

    def test_opted_in_local_retry_conflict_stays_local(self):
        from gb_backend.reliability.guardian import deliver_notices
        identity,workspace,records,ids,w,first,second=self._two_pending_critical_notices("retry_conflict")
        with self.assertRaisesRegex(RuntimeError,"notice_reconciliation_failed"):
            deliver_notices(identity,workspace)
        self.assertFalse(records[first]["critical_delivery"])
        self.assertTrue(records[second]["critical_delivery"])
        calls=[x.args[1]["id"] for x in w.execute.call_args_list
               if "INSERT INTO" in str(x.args[0])]
        self.assertEqual(calls,[ids[first],ids[first],ids[second]])

    def test_health_cycle_correlates_same_check_and_retains_critical(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        from gb_backend.reliability.guardian import CHECKS,record_cycle
        c=Mock();identity=Mock(transaction=lambda:nullcontext(c))
        samples={k:dict(state="healthy",evidence={}) for k in CHECKS}
        samples["market_db"]=dict(state="critical",evidence={"reason":"query_unavailable"})
        record_cycle(identity,samples)
        samples["market_db"]["state"]="warning"
        record_cycle(identity,samples)
        incidents=[x for x in c.execute.call_args_list if "INSERT INTO gb_identity.guardian_incidents" in str(x.args[0])]
        self.assertEqual([x.args[1]["state"] for x in incidents],["critical","warning"])
        for call in incidents:
            sql=str(call.args[0])
            self.assertIn("ON CONFLICT(check_id) WHERE resolved_at IS NULL",sql)
            self.assertIn("critical_seen OR EXCLUDED.critical_seen",sql)
            self.assertIn("occurrences+1",sql)
        self.assertEqual([x.args[1]["check"] for x in incidents],["market_db","market_db"])
        c.reset_mock()
        with self.assertRaises(ValueError):record_cycle(identity,{})
        c.execute.assert_not_called()


class GuardianRedactionTests(TestCase):
    def test_invalid_late_probe_preflight_never_writes_any_evidence(self):
        from unittest.mock import Mock
        from gb_backend.reliability.guardian import CHECKS,record_cycle
        identity=Mock()
        for evidence in ({"token":"fixture-secret"},{"reason":"fixture-secret"},
                         {"latency_ms":True},{"free_pct":101},{"load_1m":float("nan")},
                         {"kind":{"nested":"fixture-secret"}}):
            samples={name:dict(state="healthy",evidence={}) for name in CHECKS}
            samples["load"]=dict(state="critical",evidence=evidence)
            with self.assertRaisesRegex(ValueError,"invalid health evidence") as err:
                record_cycle(identity,samples)
            self.assertNotIn("fixture-secret",str(err.exception))
            identity.transaction.assert_not_called()

    def test_probe_snapshot_validation_copies_evidence(self):
        from gb_backend.reliability.guardian import CHECKS,validate_cycle
        samples={name:dict(state="healthy",evidence={"interval_seconds":30}) for name in CHECKS}
        samples["market_db"]=dict(state="critical",evidence={"kind":"select_1","reason":"query_unavailable","interval_seconds":30})
        clean=validate_cycle(samples)
        samples["market_db"]["evidence"]["reason"]="changed"
        self.assertEqual(clean["market_db"]["evidence"]["reason"],"query_unavailable")

    def test_pending_critical_incidents_are_selected_before_noncritical_backlog(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        from uuid import uuid4
        from gb_backend.reliability.guardian import deliver_notices
        c=Mock()
        c.execute.return_value.scalar_one_or_none.return_value=uuid4()
        c.execute.return_value.mappings.return_value.all.return_value=[]
        identity=Mock(transaction=lambda:nullcontext(c))
        deliver_notices(identity,Mock())
        sql=str(c.execute.call_args_list[-1].args[0])
        self.assertIn("ORDER BY (critical_seen AND NOT critical_delivery) DESC",sql)
        self.assertIn("LIMIT 16",sql)


class IdentityReadBoundariesTests(TestCase):
    def test_guardian_invalid_interval_is_explicitly_stale(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock
        from gb_backend.database.pg_identity import PgIdentity
        auth=object.__new__(PgIdentity)
        auth.identity=SimpleNamespace(transaction=lambda:nullcontext(object()))
        from uuid import uuid4
        current_owner=uuid4()
        auth.principal=lambda c,t:{"role":"owner","uid":current_owner}
        def query(c,statement,**params):
            if "FROM gb_identity.guardian_playbook_policy" in statement:
                self.assertEqual(params,{"a":current_owner})
                self.assertIn("COALESCE(updated_by=:a,false)",statement)
            r=Mock()
            data=[dict(check_id="disk",state="healthy",evidence={"interval_seconds":None},
                       age_seconds=1,sampled_at=datetime(2026,12,4))] if "FROM gb_identity.guardian_health" in statement else []
            r.mappings.return_value.all.return_value=data
            r.scalar_one.return_value=0
            return r
        with patch("gb_backend.database.pg_identity.query",side_effect=query):
            status=auth.guardian_status("fixture")
        self.assertEqual(status["supervisor_state"],"stale")
        self.assertEqual(status["checks"][0]["evidence_state"],"invalid_interval")
        self.assertFalse(status["recovery_authority"])

    def test_incident_probe_evidence_is_redacted_again_at_read_boundary(self):
        from gb_backend.database.pg_identity import _guardian_evidence_row
        from gb_backend.reliability.guardian import validate_report_evidence
        sample=dict(check_id="market_db",evidence={"kind":"select_1","reason":"query_unavailable"})
        clean=_guardian_evidence_row(sample,dict)
        self.assertEqual(clean["evidence_state"],"observed")
        self.assertEqual(clean["evidence"]["reason"],"query_unavailable")
        sample["evidence"]["raw_exception"]="fixture-secret"
        redacted=_guardian_evidence_row(sample,dict)
        self.assertEqual(redacted["evidence"],{})
        self.assertEqual(redacted["evidence_state"],"invalid_evidence")
        self.assertNotIn("fixture-secret",str(redacted))
        with self.assertRaises(ValueError):
            validate_report_evidence({"scope":"observed_5_minute_buckets_not_uptime","samples":{"fixture-secret":1}})

    def test_normal_incident_card_renders_historical_redacted_symptom(self):
        import shutil,subprocess
        from gb_backend.web.desk.client import JS
        node=shutil.which('node')
        if not node:self.skipTest('Node is required for actual incident rendering helper')
        code=JS[JS.index('const guardianProbeScope='):JS.index('function renderGuardianHistory(')]
        script="const a=require('node:assert/strict'); const node=(tag,text)=>({tag,textContent:text});\n"+code+"""
const recovered={check_id:'market_db',resolved_at:'now',evidence_state:'observed',evidence:{kind:'select_1',reason:'query_unavailable'}};
const shown=guardianIncidentEvidence(recovered).textContent;
a.match(shown,/Last incident probe evidence:.*reason: query_unavailable/);a.match(shown,/SELECT 1 probe only/);a.match(shown,/Root cause not established/);
const malformed={...recovered,evidence_state:'invalid_evidence',evidence:{raw:'fixture-secret'}};
a.doesNotMatch(guardianIncidentEvidence(malformed).textContent,/fixture-secret/);a.match(guardianIncidentEvidence(malformed).textContent,/Unavailable/);
"""
        result=subprocess.run([node],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('guardianIncidentEvidence(item)',JS[JS.index('for(const item of r.incidents)'):])

    def test_notification_body_is_exact_without_owner_overrides(self):
        from gb_backend.database.pg_identity import PgIdentity
        auth=object.__new__(PgIdentity)
        for body in (None,{},{"before":"bad\nmarker"},{"before":None,"owner_id":"synthetic"}):
            with self.subTest(body=body),self.assertRaises(ValueError):
                auth.notification_list("fixture",body)
        for body in (None,{},{"event_id":"bad\nmarker","read":True},
                     {"event_id":"ok","read":True,"owner_id":"synthetic"}):
            with self.subTest(body=body),self.assertRaises(ValueError):
                auth.notification_mark("fixture",body)

    def test_guardian_history_renderer_rejects_unqualified_rows_and_preserves_real_gaps(self):
        import shutil,subprocess
        from gb_backend.reliability.guardian import CHECKS
        from gb_backend.web.desk.client import JS
        executable=shutil.which("node")
        if not executable:self.skipTest("Node required for actual history renderer")
        self.assertIn("guardianDailyMaxSamples="+str(len(CHECKS))+"*288",JS)
        code=JS[JS.index("const guardianHistoryStates="):JS.index("function renderGuardianDomains(")]
        fixture=r"""
const a=require('node:assert/strict');
function element(tag,text=''){return {tag,textContent:text,namespaceURI:'http://www.w3.org/2000/svg',attrs:{},children:[],
 append(...x){this.children.push(...x);},replaceChildren(){this.children=[];},
 setAttribute(k,v){this.attrs[k]=String(v);}};}
const hosts={guardianHistory:element('div'),guardianReports:element('div')};
const $=id=>hosts[id],node=element,document={createElementNS:(_ns,tag)=>element(tag)};
const text=x=>String(x.textContent||'')+' '+x.children.map(text).join(' ');
const dots=x=>x.children.flatMap(c=>[c,...dots(c)]);
"""
        test=r"""const sample=(kind,bucket,evidence,state='healthy')=>({check_id:kind,bucket,evidence,state,evidence_state:'observed'});
const disk=sample('disk','2026-12-30T00:00:00+00:00',{free_pct:0});
const memory=sample('memory','2026-12-30T00:05:00+00:00',{available_pct:50});
const load=sample('load','2026-12-30T05:35:00+05:30',{load_1m:2});
const validReport={report_day:'2026-12-29',evidence_state:'observed',
 evidence:{scope:'observed_5_minute_buckets_not_uptime',samples:{healthy:20,warning:1}},delivered:true};
const render=(samples,reports=[validReport])=>renderGuardianHistory(samples,reports);
render([disk,sample('disk','2026-12-30T00:05:00Z',{free_pct:10}),memory,load,
 sample('disk','2026-12-30T00:10:00Z',{reason:'disk_probe_unavailable'},'unavailable'),
 sample('disk','2026-12-30T00:15:00Z',{free_pct:20})]);
let panel=hosts.guardianHistory.children[0],shape=dots(panel);
a.match(text(panel),/3 observed buckets.*Latest 20.*gaps not interpolated/);
a.equal(shape.filter(x=>x.tag==='circle').length,3);
a.equal(shape.filter(x=>x.tag==='polyline').length,2);
a.match(text(hosts.guardianHistory.children[1]),/1 observed buckets/);
a.match(text(hosts.guardianHistory.children[2]),/Latest 2/);
a.match(text(hosts.guardianReports),/21 observed check-buckets; not uptime.*Delivered/);
const bad=[
 [disk,{...disk}], // duplicate bucket
 [sample('disk','2026-12-30T00:05:00Z',{free_pct:20}),disk],
 [{...disk,bucket:'2026-12-30T00:00:00'}], // no timezone
 [{...disk,bucket:'2026-02-30T00:00:00Z'}], // normalized invalid date
 [{...disk,bucket:'2026-12-30T00:01:00Z'}], // not a bucket
 [{...disk,bucket:'2026-12-30T00:00:00.001Z'}],
 [{...disk,evidence:{free_pct:-1}}],[{...disk,evidence:{free_pct:101}}],
 [{...disk,evidence:{free_pct:'20'}}],[{...disk,evidence:null}],
 [{...disk,state:'unavailable'}],[{...disk,evidence_state:'invalid_evidence'}]
];
for(const samples of bad){
 render([...samples,memory,load]);
 panel=hosts.guardianHistory.children[0];
 a.match(text(panel),/Resource evidence unavailable/);
 a.equal(dots(panel).filter(x=>x.tag==='circle'||x.tag==='polyline').length,0);
 a.match(text(hosts.guardianHistory.children[1]),/Latest 50/);
 a.match(text(hosts.guardianReports),/Delivered/);
}
render([disk,memory,{...load,evidence:{load_1m:1e19}}]);
a.match(text(hosts.guardianHistory.children[2]),/Resource evidence unavailable/);
a.match(text(hosts.guardianHistory.children[0]),/Latest 0/);
render([sample('disk','2026-12-30T00:00:00Z',{reason:'disk_probe_unavailable'},'unavailable')]);
a.match(text(hosts.guardianHistory.children[0]),/No measured samples/);
const invalidReports=[
 {...validReport,report_day:'2026-02-30'},
 {...validReport,evidence:{...validReport.evidence,scope:'uptime'}},
 {...validReport,evidence:{...validReport.evidence,samples:{healthy:true}}},
 {...validReport,evidence:{...validReport.evidence,samples:{healthy:2304,warning:1}}},
 {...validReport,evidence:{...validReport.evidence,samples:{'fixture-secret':20}}},
 {...validReport,delivered:'yes'},
 {...validReport,evidence:null},
 {...validReport,evidence_state:'invalid_evidence'}
];
for(const bad of invalidReports){
 render([disk],[bad, {...validReport,report_day:'2026-12-28'}]);
 const invalid=hosts.guardianReports.children[0];
 a.match(text(invalid),/Evidence unavailable/);a.doesNotMatch(text(invalid),/fixture-secret|observed check-buckets/);
 a.match(text(hosts.guardianReports.children[1]),/21 observed check-buckets/);
 a.match(text(hosts.guardianHistory.children[0]),/Latest 0/);
}
render([disk],[validReport,{...validReport}]);
a.ok(hosts.guardianReports.children.every(x=>/Evidence unavailable/.test(text(x))));
render(null,null);
a.equal(hosts.guardianHistory.children.length,3);
a.ok(hosts.guardianHistory.children.every(x=>/Resource evidence unavailable/.test(text(x))));
a.match(text(hosts.guardianReports),/Daily report evidence unavailable/);
"""
        result=subprocess.run([executable],input=fixture+code+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
