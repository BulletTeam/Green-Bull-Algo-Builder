"""Builder chat keeps current-draft advice distinct from visible saved-report evidence."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class BuilderChatTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for Builder chat checks")
    def test_only_open_matching_report_can_produce_tuning_guidance(self):
        path=Path(__file__).parent/"gb_backend/web/desk/routes.py"
        module=ast.parse(path.read_text())
        src=next(ast.literal_eval(node.value) for node in module.body if isinstance(node,ast.Assign) and
                 any(getattr(target,"id",None)=="_BUILDER_GB_AI_JS" for target in node.targets))
        src=src.split("\ngbWireChatMovement();",1)[0]
        test=r"""
const assert=require('node:assert/strict');
let user={uid:'one'},epoch=1,dirty=false,S={general:{lots:1},cases:[]};
const managedBuilder=true,gbChatPanel={hidden:true},gbChatEl=()=>({replaceChildren(){}});
const gbChatSession=()=>{};
gbChatPage='res';
const identity={strategy_id:'saved',snapshot_hash:'exact'};
let savedRevision={...identity};
const panel={open:true,isConnected:true};
let resultRow={...identity};
const resultsReport={contains:p=>p===panel};
const report={...identity,dataset:{},backtest_performed:true,execution_eligible:false,live_orders_enabled:false,
 result:{stats:{all:{n:20,net:100,dd:-240,win:45}},meta:{days:5},
 trades:Array.from({length:20},(_,i)=>({date:'2026-12-0'+(1+i%5)}))}};
assert.match(gbTuneVisibleBacktest().summary,/রিপোর্ট সামনে নেই/);
gbAcceptVisibleBacktest(identity,report,panel);
assert.match(gbTuneVisibleBacktest().summary,/ড্রডাউন ₹240/);
assert.match(gbTuneVisibleBacktest().notes[0],/lot size কমানোর প্রভাব তুলনা/);
assert.equal(S.general.lots,1);
// A malformed receipt for the currently visible revision must not leave stale tuning evidence.
for(const mutate of [
 r=>r.result.stats.all.win=101,
 r=>r.result.stats.all.net=1e30,
 r=>r.result.stats.all.dd=NaN,
 r=>r.result.meta.days=1,
 r=>r.result.meta.skipped={missing:-1},
 r=>r.result.trades[0].date='2026-02-30',
 r=>delete r.result.trades[0].date,
 r=>r.result.stats.all.n=19,
]){
 gbAcceptVisibleBacktest(identity,report,panel);
 assert.equal(gbReportVisible(),true);
 const malformed=structuredClone(report);mutate(malformed);
 gbAcceptVisibleBacktest(identity,malformed,panel);
 assert.equal(gbReportVisible(),false,'invalid current receipt must invalidate prior tuning evidence');
}
// Legacy calculation emits signed drawdown and may expose fractional rupees.
const fractional=structuredClone(report);fractional.result.stats.all.net=100.125;
gbAcceptVisibleBacktest(identity,fractional,panel);
assert.equal(gbReportVisible(),true);
// A stale receipt for a different selection must not clear the valid current one.
gbAcceptVisibleBacktest({strategy_id:'old',snapshot_hash:'older'},report,panel);
assert.equal(gbReportVisible(),true);
gbAcceptVisibleBacktest(identity,report,panel);
panel.open=false;
assert.match(gbTuneVisibleBacktest().summary,/রিপোর্ট সামনে নেই/);
panel.open=true;gbForgetVisibleBacktest(panel);
gbAcceptVisibleBacktest(identity,{...report,execution_eligible:true},panel);
assert.match(gbTuneVisibleBacktest().summary,/রিপোর্ট সামনে নেই/);
gbAcceptVisibleBacktest(identity,report,panel);
S.general.lots=2;
assert.match(gbTuneVisibleBacktest().summary,/ড্রডাউন ₹240/);
assert.match(gbTuneVisibleBacktest().notes[0],/বর্তমান Builder ড্রাফটের নয়/);
assert.equal(S.general.lots,2);
resultRow={strategy_id:'other',snapshot_hash:'new'};
assert.match(gbTuneVisibleBacktest().summary,/রিপোর্ট সামনে নেই/);
resultRow={...identity};
S.general.lots=1;epoch++;
assert.match(gbTuneVisibleBacktest().summary,/রিপোর্ট সামনে নেই/);
assert.deepEqual(gbReviewCurrentDraft(S).issues,['কোনো Case চালু নেই।']);
"""
        completed=subprocess.run(["node"],input=src+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(completed.returncode,0,completed.stderr)
