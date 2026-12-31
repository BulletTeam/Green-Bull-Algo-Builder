from unittest import TestCase
from copy import deepcopy
from datetime import date,timedelta
from gb_backend.ai.linked_engine_replay import engine_frames,ENGINES
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.instrument_research import summarize
from test_linked_replay import fixtures, REPORT_A, REPORT_B, PROJECT, LAB, GROUP, PANEL_A, PANEL_C, ACQUIRED
from gb_backend.ai.linked_replay import prepare,reopen
import json


class LinkedEngineReplayTests(TestCase):
    def setUp(self):
        self.project,self.reports=fixtures()
        self.report=self.reports[REPORT_A]["report"]
        self.bars=self.report["bars"]
        self.fact=dict(dataset="income",metric="revenue",value="100",unit="INR",period="2024-12-31",
                       source="fixture_filing",published_day="2024-12-31",observed_at="2024-12-31T14:00:00Z")
        self.report["financial"]=[self.fact,dict(self.fact,value="200",published_day="2025-01-03",observed_at="2025-01-04T14:00:00Z"),
            dict(self.fact,value="300",published_day=None)]
        raw,digest=canonical(self.report)
        self.reports[REPORT_A].update(canonical_json=raw,evidence_sha256=digest)

    def test_every_engine_prefix_uses_only_exact_rows(self):
        baseline=deepcopy(self.bars)
        future=deepcopy(self.bars);future[-1].update(open="900",close="900",high="905",low="895")
        for tool in ENGINES:
            with self.subTest(tool=tool):
                frames=engine_frames(tool,baseline,self.report,ACQUIRED)
                amended=engine_frames(tool,future,self.report,ACQUIRED)
                self.assertEqual(frames[:-1],amended[:-1])
                self.assertEqual(frames[-1]["source_prefix_sha256"],canonical(baseline)[1])
                self.assertEqual(frames[0]["observations"],1)
                self.assertFalse(frames[0]["point_in_time_verified"])

    def test_financial_prior_day_only_excludes_unknown_and_later(self):
        frames=engine_frames("fundamental_engine",self.bars,self.report,ACQUIRED)
        self.assertEqual(frames[0]["summary"]["eligible_retained_facts"],1)
        self.assertEqual(frames[1]["summary"]["eligible_retained_facts"],1)
        self.assertEqual(frames[-1]["summary"]["eligible_retained_facts"],2)
        self.assertEqual(frames[0]["summary"]["unknown_chronology_or_units"],1)
        self.assertNotIn("200",[r[2] for r in frames[1]["tables"][0]["rows"]])
        self.assertIn("200",[r[2] for r in frames[-1]["tables"][0]["rows"]])

    def test_engine_panel_checkpoint_immutable_hash_and_reopen(self):
        self.project["layout"]["labs"][0]["panels"][2]["tool"]="trend_engine"
        self.project["evidence_sha256"]=canonical({k:v for k,v in self.project.items() if k not in ("current","evidence_sha256")})[1]
        spec=dict(project_id=PROJECT,project_revision=3,project_sha256=self.project["evidence_sha256"],lab_id=LAB,group_id=GROUP,
            panels=[dict(panel_id=pid,report_id=rid,report_sha256=self.reports[rid]["evidence_sha256"]) for pid,rid in ((PANEL_A,REPORT_B),(PANEL_C,REPORT_A))])
        read=lambda rid:self.reports[rid]
        r=prepare(spec,lambda *_:self.project,read)
        engine=r["panels"][1]
        self.assertEqual(engine["engine_frames_sha256"],canonical(engine["engine_frames"])[1])
        self.assertEqual(engine["engine_frames"][0]["summary"]["rsi14"],None)
        c=dict(r["checkpoint"],cursor_day=r["timeline"][-1],pins=[r["timeline"][0]])
        envelope=dict(checkpoint=c,checkpoint_sha256=canonical(c)[1])
        self.assertEqual(reopen(json.dumps(envelope),lambda *_:self.project,read)["panels"],r["panels"])
        c["panels"][1]["engine_frames_sha256"]="0"*64
        with self.assertRaises(ValueError):reopen(json.dumps(dict(checkpoint=c,checkpoint_sha256=canonical(c)[1])),lambda *_:self.project,read)

    def test_engine_frame_ui_renders_selected_prefix_only(self):
        import shutil, subprocess
        from gb_backend.web.desk.lab_linked_replay import JS
        if not shutil.which("node"):self.skipTest("Node required")
        self.project["layout"]["labs"][0]["panels"][2]["tool"]="fundamental_engine"
        self.project["evidence_sha256"]=canonical({k:v for k,v in self.project.items() if k not in ("current","evidence_sha256")})[1]
        spec=dict(project_id=PROJECT,project_revision=3,project_sha256=self.project["evidence_sha256"],lab_id=LAB,group_id=GROUP,
            panels=[dict(panel_id=pid,report_id=rid,report_sha256=self.reports[rid]["evidence_sha256"]) for pid,rid in ((PANEL_A,REPORT_B),(PANEL_C,REPORT_A))])
        r=prepare(spec,lambda *_:self.project,lambda rid:self.reports[rid])
        render=JS[JS.index("function linkedReplayRender()"):JS.index("function linkedReplayStep(")]
        setup=r"""
const assert=require('node:assert/strict'),nodes=new Map(),LINKED_REPLAY_ENGINES=new Set(['fundamental_engine']);
function node(tag='',text=''){return {text,children:[],replaceChildren(){this.children=[]},append(...x){this.children.push(...x)},setAttribute(){}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
const labTable=(host,h,rows)=>host.append({rows});const dockButton=()=>node();
const linkedReplayViews=[{info:node(),content:node()},{info:node(),content:node()}];
"""
        checks=r"""
linkedReplayRender();
let engine=linkedReplayViews[1].content;
assert.match(JSON.stringify(engine.children),/"100"/);
assert.doesNotMatch(JSON.stringify(engine.children),/"200"/);
linkedReplayState.cursor=linkedReplayState.receipt.timeline.length-1;linkedReplayRender();
assert.match(JSON.stringify(engine.children),/"200"/);
linkedReplayState.cursor=0;linkedReplayRender();
assert.doesNotMatch(JSON.stringify(engine.children),/"200"/);
assert.match(JSON.stringify($('linkedReplayPins').children),/Later than cursor; hidden/);
"""
        script=setup+"let linkedReplayState="+json.dumps(dict(receipt=r,cursor=0,pins=[r['timeline'][-1]]))+";"+render+checks
        run=subprocess.run(["node","-"],input=script,text=True,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)
