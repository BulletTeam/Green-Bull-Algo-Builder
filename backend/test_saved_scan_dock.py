from copy import deepcopy
from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.lab_layout import validate,tool_registry
from test_lab_layout import lab


class SavedScanDockTests(TestCase):
    def test_explicit_typed_persisted_reference(self):
        a=lab('stock');ref=dict(scan_id=str(uuid4()),digest='a'*64)
        panel=dict(id=str(uuid4()),tool='saved_scan',wide=False,note='',saved_scan_ref=ref);a['panels'].append(panel)
        layout=dict(active=a['id'],labs=[a]);self.assertEqual(validate(layout),layout)
        spec=tool_registry()['saved_scan'];self.assertEqual(spec['context_binding'],'explicit_reference')
        self.assertEqual(spec['required_inputs'],['explicit_authorized_saved_scan_revision']);self.assertFalse(spec['execution_eligible'])
        for override in (dict(saved_scan_ref=dict(ref,digest='no')),dict(saved_scan_ref=dict(ref,criteria={})),dict(tool='metrics'),
                         dict(context=dict(members=a['members'],strategy=None)),dict(group_id=str(uuid4()))):
            bad=deepcopy(layout);bad['labs'][0]['panels'][-1].update(override)
            with self.subTest(override=override),self.assertRaises(ValueError):validate(bad)

    def test_options_scope_rejected(self):
        a=lab('options');a['panels'].append(dict(id=str(uuid4()),tool='saved_scan',wide=False,note=''))
        with self.assertRaises(ValueError):validate(dict(active=a['id'],labs=[a]))

    def test_browser_adapter_no_auto_run_and_exact_next_page(self):
        import shutil,subprocess
        from gb_backend.web.desk.lab_saved_scan import JS
        from gb_backend.web.desk.lab_tools import JS as LAB_JS
        if not shutil.which('node'):self.skipTest('Node required')
        canonical=LAB_JS[LAB_JS.index('function replayCanonicalJSON('):LAB_JS.index('async function replayCheckpoint(')]
        fixture=r"""
const assert=require('node:assert/strict'),{createHash,webcrypto}=require('node:crypto');globalThis.crypto=webcrypto;
const hash=x=>createHash('sha256').update(replayCanonicalJSON(x)).digest('hex');
const all=[];
function node(tag,text=''){const n={tag,textContent:text,children:[],value:'',disabled:false,isConnected:true,
 append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x;this.textContent=''},setAttribute(k,v){this[k]=v}};
 all.push(n);return n}
globalThis.Option=function(t,v){this.textContent=t;this.value=v;};
const dockButton=(label,fn)=>Object.assign(node('button',label),{onclick:fn});
const dockChoice=(label,choices,value)=>{const l=node('label',label),x=node('select');x.value=value;l.append(x);return [l,x]};
const labTable=(h,headers,rows)=>h.append({headers,rows});
let epoch=1,touches=0;const dockTouch=()=>touches++;
const calls=[],sid='11111111-1111-4111-8111-111111111111',cursor='22222222-2222-4222-8222-222222222222';
const criteria={exchange:'NSE',as_of:'2026-01-01',timeframe:'daily',filters:{left:{field:'close',offset:0},op:'gt',right:{number:'1'}}};
const saved={scan_id:sid,name:'Pinned scan',criteria};saved.digest=hash({name:saved.name,criteria});
let wrong=false;
function page(next){
 const c=wrong?{...criteria,as_of:null}:criteria;
 const payload={criteria:c,criteria_sha256:hash(c),items:[{instrument_id:cursor,exchange:'NSE',symbol:'FIXTURE',state:'match',day:'2026-01-01',close:'2',volume:'3',fetched_at:'2026-01-01T12:00:00Z',observation_sha256:'a'.repeat(64),conditions:[]}],counts:{match:1,no_match:0,unknown:0},scanned:1,next,timeframe:'daily',as_of_cutoff_exclusive:'2026-01-02',source:'stored_yahoo_daily',live:false,execution_eligible:false};
 return {...payload,evidence_sha256:hash(payload)}
}
async function api(path,body){calls.push({path,body});if(path.endsWith('/library'))return {items:[saved]};return page(body.after?null:cursor)}
"""
        checks=r"""
(async()=>{
 const host=node('div'),p={};dockSavedScan(host,p);
 const button=t=>all.find(n=>n.tag==='button'&&n.textContent===t),status=()=>all.find(n=>n.role==='status'),select=all.find(n=>n['aria-label']==='Docked saved scan revision');
 assert.equal(button('Run pinned saved scan').disabled,true);assert.equal(calls.length,0);
 await button('Load my saved scan revisions').onclick();select.value=sid;await select.onchange();
 assert.deepEqual(p.saved_scan_ref,{scan_id:sid,digest:saved.digest});assert.equal(touches,1);assert.equal(calls.length,1);
 await button('Run pinned saved scan').onclick();assert.equal(button('Next pinned scan page').disabled,false);
 assert.deepEqual(calls.at(-1).body,{scan_id:sid,criteria:null,after:null});
 wrong=true;await button('Next pinned scan page').onclick();assert.deepEqual(calls.at(-1).body,{scan_id:sid,criteria:null,after:cursor});
 assert.match(status().textContent,/criteria or evidence scope mismatch/);assert.equal(button('Next pinned scan page').disabled,true);
 wrong=false;await button('Run pinned saved scan').onclick();await button('Next pinned scan page').onclick();
 assert.match(status().textContent,/Exact saved scan page verified/);assert.equal(button('Next pinned scan page').disabled,true);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(['node'],input=canonical+fixture+JS+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
