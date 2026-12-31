"""Reverse-search user operand to canonical evidence to pinned Workspace."""
from datetime import date, timedelta
from decimal import Decimal
import json
import shutil
import subprocess
from unittest import TestCase, skipUnless

from gb_backend.ai.advanced_scan import validate, evaluate
from gb_backend.ai.research_evidence import canonical
from gb_backend.web.desk.research import SCAN_JS
from gb_backend.web.desk.lab_saved_scan import JS as DOCK_JS
from gb_backend.web.desk.lab_tools import JS as LAB_JS


@skipUnless(shutil.which("node"), "Node required")
class ReversePatternWorkspaceEvidenceTests(TestCase):
    def test_drawn_and_uploaded_receipts_keep_candidate_windows_in_workspace(self):
        editor = SCAN_JS[SCAN_JS.index("function scanPatternEditor("):SCAN_JS.index("function renderScanFilters(")]
        editor_setup = r"""
const assert=require('node:assert/strict');let scanRevision=0;
function invalidateScan(){scanRevision++;}
function node(tag,text=''){return {tag,textContent:text,children:[],style:{},isConnected:true,
append(...x){this.children.push(...x)},setAttribute(){},getContext(){return null},
setPointerCapture(){},getBoundingClientRect(){return {left:0,top:0,width:300,height:120}}};}
const scanLabel=(text,el)=>({text,el});

"""
        editor_checks = r"""
(async()=>{const operand={pattern:[],offset:0},box=scanPatternEditor(operand),file=box.children[2].el,canvas=box.children[3];
 const e=(x,y)=>({pointerId:1,clientX:x,clientY:y});
 canvas.onpointerdown(e(10,100));canvas.onpointermove(e(100,20));canvas.onpointermove(e(200,30));canvas.onpointerup(e(290,100));
 assert.equal(operand.pattern.length,20);const drawn=structuredClone(operand);
 file.files=[{size:9,text:async()=>JSON.stringify([1,2,4,2])}];await file.onchange();assert.deepEqual(operand.pattern,['1','2','4','2']);
 console.log(JSON.stringify({drawn,uploaded:operand}));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(["node","-"], input=editor_setup+editor+editor_checks,
                                text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        operands=json.loads(result.stdout)

        def rows(closes):
            return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),fetched_at="2025-01-31T18:00:00+05:30",
                         open=str(v),high=str(v),low=str(v),close=str(v),volume=None) for i,v in enumerate(closes)]

        fixtures=[]
        for name,operand in operands.items():
            tree=validate(dict(left=operand,op="lte",right=dict(number="0.01")))
            xs=[Decimal(v) for v in operand["pattern"]]
            exact=[Decimal(100)+v*10 for v in xs]
            inverse=[Decimal(300)-v*10 for v in xs]
            inputs=[rows(exact),rows(inverse),rows(exact[:-1])]
            items=[]
            for idx,data in enumerate(inputs):
                evaluated=evaluate(data,tree)
                self.assertEqual(evaluated["state"],["match","no_match","unknown"][idx])
                c=evaluated["conditions"][0]
                self.assertEqual(c["left_operand"],tree["left"])
                w=c["pattern_windows"][0]
                self.assertFalse(w["session_coverage_verified"])
                if len(data)==len(xs):
                    self.assertEqual(w["candidate_sha256"],canonical(data)[1])
                else:
                    self.assertLess(w["available_observations"],len(xs))
                items.append(dict(evaluated,exchange="NSE",symbol=["MATCHFIX","INVERSEFIX","UNKNOWNFIX"][idx],
                                  instrument_id=f"20000000-0000-4000-8000-{idx+1:012d}",observation_sha256=canonical(data)[1]))
            criteria=dict(exchange="NSE",as_of="2025-01-31",timeframe="daily",filters=tree)
            label=name+" pattern fixture"
            saved=dict(scan_id=f"10000000-0000-4000-8000-{len(fixtures)+1:012d}",name=label,criteria=criteria,
                       digest=canonical(dict(name=label,criteria=criteria))[1])
            payload=dict(criteria=criteria,criteria_sha256=canonical(criteria)[1],items=items,scanned=len(items),
                         counts=dict(match=1,no_match=1,unknown=1),next=None,as_of_cutoff_exclusive="2025-02-01",
                         timeframe="daily",source="isolated_synthetic_fixture",live=False,execution_eligible=False)
            fixtures.append(dict(saved=saved,page=dict(payload,evidence_sha256=canonical(payload)[1])))
        canonical_js=LAB_JS[LAB_JS.index("function replayCanonicalJSON("):LAB_JS.index("async function replayCheckpoint(")]
        dock_setup=r"""
const assert=require('node:assert/strict'),{webcrypto}=require('node:crypto');globalThis.crypto=webcrypto;
const all=[];
function node(tag,text=''){const n={tag,textContent:text,children:[],value:'',disabled:false,isConnected:true,
 append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x;this.textContent=''},setAttribute(k,v){this[k]=v}};
 all.push(n);return n}
globalThis.Option=function(t,v){this.textContent=t;this.value=v;};
const dockButton=(label,fn)=>Object.assign(node('button',label),{onclick:fn});
const dockChoice=(label,choices,value)=>{const l=node('label',label),x=node('select');x.value=value;l.append(x);return [l,x]};
const labTable=(h,headers,rows)=>h.append({headers,rows});
let epoch=1,touches=0;const dockTouch=()=>touches++;
const calls=[];let tamper=false;
async function api(path,body){calls.push({path,body});if(path.endsWith('/library'))return {items:fixtures.map(f=>f.saved)};
 const f=fixtures.find(f=>f.saved.scan_id===body.scan_id);assert.ok(f);assert.equal(body.criteria,null);assert.equal(body.after,null);
 return tamper?{...f.page,evidence_sha256:'0'.repeat(64)}:f.page;
}
function descendants(n){return [n,...(n.children||[]).flatMap(descendants)]}
function findButton(host,label){return descendants(host).find(n=>n.tag==='button'&&n.textContent===label)}

"""
        dock_checks=r"""
(async()=>{
 for(const f of fixtures){
  const p={},host=node('div'),before=calls.length;dockSavedScan(host,p);assert.equal(calls.length,before);
  const load=findButton(host,'Load my saved scan revisions'),run=findButton(host,'Run pinned saved scan');
  assert.equal(run.disabled,true);await load.onclick();const select=descendants(host).find(n=>n['aria-label']==='Docked saved scan revision');
  select.value=f.saved.scan_id;await select.onchange();assert.deepEqual(p.saved_scan_ref,{scan_id:f.saved.scan_id,digest:f.saved.digest});
  assert.equal(calls.length,before+1);await run.onclick();assert.equal(calls.length,before+2);
  const status=descendants(host).find(n=>n.role==='status');assert.match(status.textContent,/Exact saved scan page verified/);
  const tables=descendants(host).filter(n=>Array.isArray(n.headers));const results=tables.find(t=>t.headers.includes('Instrument'));
  assert.deepEqual(results.rows.map(r=>r[1]),['match','no_match','unknown']);
  const windows=tables.filter(t=>t.headers.includes('Candidate input SHA-256'));
  assert.equal(windows.length,3,'each candidate evidence visible including unknown incomplete');
  for(let i=0;i<3;i++){
   const expected=f.page.items[i].conditions[0].pattern_windows[0],row=windows[i].rows[0];
   assert.equal(row[2],expected.method);assert.equal(row[3],expected.requested_observations);assert.equal(row[4],expected.available_observations);
   assert.equal(row[5],expected.first_day);assert.equal(row[6],expected.last_day);assert.equal(row[7],expected.candidate_sha256);assert.equal(row[8],'Unverified');
  }
  tamper=true;await run.onclick();assert.match(status.textContent,/digest mismatch/);tamper=false;
  assert.equal(descendants(host).filter(n=>n.headers&&n.headers.includes('Candidate input SHA-256')).length,0);
  const reopened=node('div'),n=calls.length;dockSavedScan(reopened,p);await findButton(reopened,'Load my saved scan revisions').onclick();
  assert.equal(calls.length,n+1);assert.equal(descendants(reopened).find(n=>n['aria-label']==='Docked saved scan revision').value,f.saved.scan_id);
  await findButton(reopened,'Run pinned saved scan').onclick();assert.equal(calls.length,n+2);
  assert.equal(descendants(reopened).filter(n=>n.headers&&n.headers.includes('Candidate input SHA-256')).length,3);
 }
 console.log('DRAWN AND UPLOADED REVERSE SEARCH WORKSPACE: exact Python match/inverse/unknown receipts, same saved criteria SHA, candidate window evidence and digest rejection PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        script=canonical_js+"const fixtures="+json.dumps(fixtures)+";"+dock_setup+DOCK_JS+dock_checks
        run=subprocess.run(["node","-"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
