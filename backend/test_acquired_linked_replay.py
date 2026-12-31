from unittest import TestCase
from copy import deepcopy
import json
from gb_backend.ai.acquired_linked_replay import prepare,reopen
from gb_backend.ai.research_evidence import canonical
from test_linked_replay import fixtures,PROJECT,LAB,GROUP,PANEL_A,PANEL_B,REPORT_A,REPORT_B
from desk_auth import Denied


class AcquiredReplayTests(TestCase):
    def setUp(self):
        self.project,self.reports=fixtures()
        a,b=(self.reports[r]["report"]["bars"] for r in (REPORT_A,REPORT_B))
        # Older bar arrives after a newer observed-date bar, another acquisition
        # timestamp is unknown, and source timestamps have different offsets.
        a[0]["fetched_at"]="2025-01-05T10:00:00+05:30"
        a[1]["fetched_at"]="2025-01-04T04:30:00Z"
        a[2]["fetched_at"]=None
        b[0]["fetched_at"]="2025-01-03T04:30:00Z"
        b[1]["fetched_at"]="2025-01-06T04:30:00Z"
        self.reseal()
        self.spec=dict(project_id=PROJECT,project_revision=3,project_sha256=self.project["evidence_sha256"],lab_id=LAB,group_id=GROUP,
            panels=[dict(panel_id=pid,report_id=rid,report_sha256=self.reports[rid]["evidence_sha256"]) for pid,rid in ((PANEL_A,REPORT_A),(PANEL_B,REPORT_B))])

    def reseal(self):
        for r in self.reports.values():r["canonical_json"],r["evidence_sha256"]=canonical(r["report"])

    def read_project(self,p,r):
        if p!=PROJECT or r!=3:raise Denied("not_found")
        return deepcopy(self.project)
    def read_report(self,r):
        if r not in self.reports:raise Denied("not_found")
        return deepcopy(self.reports[r])

    def test_exact_acquisition_clock_late_arrival_unknown_excluded(self):
        r=prepare(self.spec,self.read_project,self.read_report)
        self.assertEqual(r["timeline"],[f"2025-01-0{d}T04:30:00.000000+00:00" for d in (3,4,5,6)])
        self.assertEqual(r["prefix_counts"],[[0,1],[1,1],[2,1],[2,2]])
        self.assertEqual([x["day"] for x in r["panels"][0]["rows"]],["2025-01-03","2025-01-01"])
        self.assertEqual(r["panels"][0]["unknown_acquisition_observations"],1)
        self.assertEqual(r["panels"][0]["known_acquisition_rows_sha256"],canonical(r["panels"][0]["rows"])[1])
        self.assertFalse(r["point_in_time_verified"])
        # Unknown acquisition raw value remains only in the original owned
        # saved report, not this replay's visible rows.
        self.assertNotIn("2025-01-08",[x["day"] for x in r["panels"][0]["rows"]])

    def test_reopen_binds_exact_sources_and_cursor(self):
        r=prepare(self.spec,self.read_project,self.read_report)
        c=dict(r["checkpoint"],cursor_at=r["timeline"][1],pins=[r["timeline"][-1]])
        envelope=lambda c:json.dumps(dict(checkpoint=c,checkpoint_sha256=canonical(c)[1]))
        restored=reopen(envelope(c),self.read_project,self.read_report)
        self.assertEqual(restored["checkpoint"],c);self.assertEqual(restored["panels"],r["panels"])
        with self.assertRaises(ValueError):reopen(envelope(dict(c,cursor_at="2025-01-02T04:30:00.000000+00:00")),self.read_project,self.read_report)
        wrong=deepcopy(c);wrong["panels"][0]["known_acquisition_rows_sha256"]="0"*64
        with self.assertRaises(ValueError):reopen(envelope(wrong),self.read_project,self.read_report)
        with self.assertRaises(Denied):reopen(envelope(c),self.read_project,lambda _:(_ for _ in ()).throw(Denied("not_found")))

    def test_invalid_chronology_or_all_unknown_fail_closed(self):
        for value in ("2024-12-31T04:00:00Z","2027-01-01T04:00:00Z","2025-01-05"):
            original=deepcopy(self.reports)
            self.reports[REPORT_A]["report"]["bars"][0]["fetched_at"]=value;self.reseal()
            spec=deepcopy(self.spec);spec["panels"][0]["report_sha256"]=self.reports[REPORT_A]["evidence_sha256"]
            with self.subTest(value=value),self.assertRaises(ValueError):prepare(spec,self.read_project,self.read_report)
            self.reports=original
        for receipt in self.reports.values():
            for row in receipt["report"]["bars"]:row["fetched_at"]=None
        self.reseal()
        spec=deepcopy(self.spec)
        for p in spec["panels"]:p["report_sha256"]=self.reports[p["report_id"]]["evidence_sha256"]
        with self.assertRaisesRegex(ValueError,"no known retained acquisition"):prepare(spec,self.read_project,self.read_report)

    def test_exact_ui_resorts_observed_dates_and_hides_future_pins(self):
        import shutil,subprocess
        if not shutil.which("node"):self.skipTest("Node required")
        from gb_backend.web.desk.lab_acquired_replay import JS
        r=prepare(self.spec,self.read_project,self.read_report)
        render=JS[JS.index("function acquiredReplayRows("):JS.index("function acquiredReplayStep(")]
        setup=r"""
const assert=require('node:assert/strict'),nodes=new Map(),chartRows=[];
function node(){return {children:[],replaceChildren(){this.children=[]},append(...x){this.children.push(...x)},setAttribute(){}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
const labTable=(host,h,rows)=>host.append({rows});const dockButton=()=>node();
const acquiredReplayViews=[{info:node(),body:node(),chart:{updateStored(x){chartRows.push(x.bars.map(r=>r.day));},clearData(){chartRows.push([]);}}},{info:node(),body:node()}];
"""
        checks=r"""
acquiredReplayRender();assert.deepEqual(chartRows.at(-1),[]);
acquiredReplayState.cursor=1;acquiredReplayRender();assert.deepEqual(chartRows.at(-1),['2025-01-03']);
acquiredReplayState.cursor=2;acquiredReplayRender();assert.deepEqual(chartRows.at(-1),['2025-01-01','2025-01-03']);
assert.match(JSON.stringify($('acquiredReplayPins').children),/Later than cursor; hidden/);
acquiredReplayState.cursor=0;acquiredReplayRender();assert.deepEqual(chartRows.at(-1),[]);
"""
        run=subprocess.run(["node","-"],input=setup+"let acquiredReplayState="+json.dumps(dict(receipt=r,cursor=0,pins=[r["timeline"][-1]]))+";"+render+checks,text=True,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)
