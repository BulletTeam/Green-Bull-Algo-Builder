"""Canonical five-engine projection scope, provenance and copy isolation."""
from copy import deepcopy
from unittest import TestCase
from gb_backend.ai.research_engine_views import project
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.workspace_research import analyze
from test_workspace_research import history,TODAY


def seal(report):
    return dict(report,evidence_sha256=canonical({k:v for k,v in report.items() if k!="evidence_sha256"})[1])


class ResearchProjectionTests(TestCase):
    def setUp(self):
        source=history(25)
        source["bars"][-1]["volume"]=None
        source["facts"]=[dict(dataset="info",metric="pe",value="12",unit=None,period="2025-01-01",
                             published_day=None,observed_at="2025-01-01T18:00:00+05:30",source="yahoo")]
        self.report=seal(analyze(source,"daily",20,today=TODAY))

    def test_projection_cannot_mutate_canonical_report(self):
        original=deepcopy(self.report)
        view=project(self.report)
        self.assertEqual(view["volume"]["missing_observations"],1)
        self.assertEqual(view["volume"]["volume_coverage_pct"],"95.0000")
        view["financial"]["groups"]["info"][0]["value"]="tampered"
        view["fusion"]["engine_states"]["financial"]="tampered"
        view["trend"]["genesis"]["quality"]["unknown_volume"]=999
        self.assertEqual(self.report,original)
        self.assertEqual(project(self.report),project(original))

    def test_valid_digest_does_not_certify_unsupported_report_scope(self):
        for changes in (dict(live=True),dict(execution_eligible=True),dict(as_of="2026-12-08"),
                        dict(window=999),dict(timeframe="intraday")):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                project(seal(dict(self.report,**changes)))

    def test_missing_source_history_not_claimed_present(self):
        old=deepcopy(self.report)
        old["trend_genesis"].pop("source_history")
        self.assertFalse(project(seal(old))["trend"]["genesis"]["source_history_in_canonical_report"])


class DeskEngineEvidenceTests(TestCase):
    def test_frontend_requires_same_context_and_marks_old_monitor_receipts(self):
        import shutil,subprocess
        from pathlib import Path
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        source=Path(__file__).parent/"gb_backend"/"web"/"desk"/"lab_engine_views.py"
        script=r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const raw=fs.readFileSync(process.argv[1],'utf8'),s=raw.indexOf('function monitorEvidenceState('),e=raw.indexOf('function renderResearchMonitor(',s);
assert.ok(s>=0&&e>s,'scope and freshness validators are required');
const c=vm.createContext({});vm.runInContext(raw.slice(s,e),c);
const check=vm.runInContext('engineReceiptMatchesContext',c),state=vm.runInContext('monitorEvidenceState',c);
const scope={timeframe:'daily',window:20},selected={kind:'stock',members:[{exchange:'NSE',symbol:'ABC'}],engine_scope:scope};
const item={...scope,exchange:'NSE',symbol:'ABC',observations:1,as_of:'2025-01-01',live:false,execution_eligible:false,source_evidence_sha256:'a'.repeat(64)};
const receipt={kind:'stock',scope,items:[item],live:false,execution_eligible:false};
assert.equal(check(receipt,selected),true);
assert.equal(check({...receipt,items:[{...item,symbol:'FOREIGN'}]},selected),false);
assert.equal(check({...receipt,items:[item,item]},selected),false);
assert.equal(check({...receipt,scope:{...scope,timeframe:'weekly'}},selected),false);
assert.equal(check({...receipt,items:[{...item,as_of:null}]},selected),false);
assert.equal(state({state:'running',current_day:'2025-01-02'},{checked_day:'2025-01-01',result:{}}),'stale');
assert.equal(state({state:'stopped',current_day:'2025-01-02'},{checked_day:'2025-01-02',result:{}}),'historical_monitor_not_running');
"""
        result=subprocess.run([node,"-e",script,str(source)],capture_output=True,text=True,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
