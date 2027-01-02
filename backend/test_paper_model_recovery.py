"""Paper model-version recovery fence is scoped, explicit and pre-claim."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace
from uuid import uuid4

from desk_auth import Denied
from gb_backend.strategy import pg_paper_checkpoints as checkpoints
from gb_backend.strategy.setup_scan import engine_module


class PaperModelRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.gb=engine_module()
        self.fixed=dict(general=dict(size_mode="fixed"),cases=[dict(on=True,legs=[{}])])
        self.single_risk=dict(general=dict(size_mode="risk"),cases=[dict(on=True,legs=[{}])])
        self.multi=dict(general=dict(size_mode="fixed",day_loss=100),cases=[dict(on=True,legs=[{},{}])])

    def test_scope_and_preclaim_engine(self):
        engine=self.gb
        fixed_single_limit=dict(general=dict(size_mode="fixed",day_loss=100),cases=[dict(on=True,legs=[{}])])
        fixed_basket_no_limit=dict(general=dict(size_mode="fixed"),cases=[dict(on=True,legs=[{},{}])])
        disabled_basket=dict(general=dict(size_mode="fixed",day_loss=100),cases=[dict(on=False,legs=[{},{}])])
        for settings in (self.fixed,fixed_single_limit,fixed_basket_no_limit,disabled_basket):
            self.assertTrue(engine.paper_model_revision_matches(dict(settings=settings)))
        for settings in (self.single_risk,self.multi):
            with self.subTest(settings=settings):
                self.assertFalse(engine.paper_model_revision_matches(dict(settings=settings)))
                self.assertFalse(engine.paper_model_revision_matches(dict(settings=settings,paper_model_revision="old")))
                self.assertTrue(engine.paper_model_revision_matches(dict(settings=settings,paper_model_revision=engine.PAPER_MODEL_REVISION)))
                store=Mock()
                with self.assertRaisesRegex(ValueError,"model revision incompatible"):
                    engine.recover_bound_paper_run("fixture",{},None,store,None,dict(settings=settings),3)
                store.claim_recovery.assert_not_called()

    def test_backend_candidate_denied_before_bind_but_owner_interrupt_and_fixed_pass(self):
        owner,run=uuid4(),uuid4()
        row=dict(version=3,status="running",expired=True,execution_mode="paper",stop_requested=False,
                 snapshot=dict(settings=self.multi))
        result=SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:row))
        with patch.object(checkpoints,"q",return_value=result) as q:
            with self.assertRaisesRegex(Denied,"paper_model_revision_incompatible"):
                checkpoints.recovery_candidate(None,owner,run,3)
            self.assertEqual(q.call_count,1)
            self.assertIn("SELECT",q.call_args.args[1])
            self.assertEqual(checkpoints.recovery_candidate(None,owner,run,3,allow_owner_interrupt=True),row)
            row["snapshot"]["paper_model_revision"]=self.gb.PAPER_MODEL_REVISION
            self.assertEqual(checkpoints.recovery_candidate(None,owner,run,3),row)
            row["snapshot"]=dict(settings=self.fixed)
            self.assertEqual(checkpoints.recovery_candidate(None,owner,run,3),row)

    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_normal_paper_run_list_shows_incompatible_review_reason(self):
        path=Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py"
        source=next(ast.literal_eval(n.value) for n in ast.parse(path.read_text()).body if isinstance(n,ast.Assign)
                    and any(isinstance(t,ast.Name) and t.id=="PAPER_REVIEW_JS" for t in n.targets))
        fixture=r"""
const assert=require('node:assert/strict');const nodes=new Map();
function node(text=''){return {textContent:text,value:'',hidden:false,disabled:false,children:[],
 append(...children){this.children.push(...children);},replaceChildren(...children){this.children=children;this.textContent='';},
 setAttribute(){}};}
const document={getElementById:id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);}};
const h=(t,a,text)=>node(text),Option=class{constructor(text,value){this.text=text;this.value=value;}};
const item={run_id:'00000000-0000-0000-0000-000000000001',strategy_id:'00000000-0000-0000-0000-000000000002',
 instrument:'N50',execution_mode:'paper',status:'running',version:3,name:'Old affected model',updated_at:'2026-12-03T09:20:00+05:30',
 recovery_candidate:true,recovery_blocker:'paper_model_revision_incompatible',stop_requested:false};
let calls=[];
const quantSession={account:()=> 'owner',async request(path){calls.push(path);
 if(path.endsWith('/runs'))return {items:[item],live_orders_enabled:false};
 if(path.endsWith('/templates'))return {items:[],warmup_configured:false,live_orders_enabled:false};
 throw Error('unexpected operation '+path);}};
const text=n=>String(n?.textContent??'')+' '+(n?.children??[]).map(text).join(' ');
"""
        check=r"""
(async()=>{
 quantPaper.bind('owner');document.getElementById('quantRunMode').value='paper';quantPaper.show('paper');
 await new Promise(resolve=>setImmediate(resolve));
 assert.match(text(document.getElementById('quantRunList')),/Saved Paper model revision incompatible.*checkpoint remains available for review/);
 assert.ok(calls.every(p=>p.endsWith('/runs')||p.endsWith('/templates')));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        p=subprocess.run(["node"],input=fixture+"\n"+source+"\n"+check,text=True,capture_output=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)


    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_expired_paper_release_requires_owner_confirmation_and_exact_version(self):
        path=Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py"
        source=next(ast.literal_eval(n.value) for n in ast.parse(path.read_text()).body if isinstance(n,ast.Assign)
                    and any(isinstance(t,ast.Name) and t.id=="PAPER_REVIEW_JS" for t in n.targets))
        fixture=r"""
const assert=require('node:assert/strict');const nodes=new Map();
function node(tag='',text=''){return {tag,textContent:text,value:'',hidden:false,disabled:false,children:[],
 append(...children){this.children.push(...children);},replaceChildren(...children){this.children=children;this.textContent='';},
 setAttribute(){}};}
const document={getElementById:id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);}};
const h=(t,a,text)=>node(t,text),Option=class{constructor(text,value){this.text=text;this.value=value;}};
const uuid=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const stale={run_id:uuid(1),strategy_id:uuid(2),instrument:'N50',execution_mode:'paper',status:'running',
 version:7,name:'Expired with stop requested',updated_at:'2026-12-03T09:20:00+05:30',recovery_candidate:true,stop_requested:true};
const fresh={...stale,run_id:uuid(3),name:'Fresh',recovery_candidate:false,stop_requested:false};
const invalid={...stale,run_id:uuid(4),name:'Invalid version',version:Number.MAX_SAFE_INTEGER};
const live={...stale,run_id:uuid(5),name:'Live',execution_mode:'live'};
let items=[stale,fresh,invalid,live],principal='owner',calls=[],asks=[],approve=false,resolveRelease,bad=false;
globalThis.confirm=message=>{asks.push(message);return approve;};
const quantSession={account:()=>principal,async request(path,body){
 calls.push([path,body]);
 if(path.endsWith('/runs'))return {items,paper_capacity:{active:3,limit:4,available:1},live_orders_enabled:false};
 if(path.endsWith('/templates'))return {items:[],warmup_configured:true,live_orders_enabled:false};
 if(path.endsWith('/interrupt')){
  assert.deepEqual(body,{run_id:stale.run_id,version:7});
  if(bad)return {run_id:stale.run_id,checkpoint_status:'interrupted',version:8,live_orders_enabled:true};
  return await new Promise(resolve=>{resolveRelease=()=>{
    items=[{...stale,status:'interrupted',version:8,recovery_candidate:false},fresh,invalid,live];
    resolve({run_id:stale.run_id,checkpoint_status:'interrupted',version:8,live_orders_enabled:false});
  };});
 }
 throw Error('unexpected operation '+path);
}};
const text=n=>String(n?.textContent??'')+' '+(n?.children??[]).map(text).join(' ');
const buttons=(n,label)=>[...(n?.tag==='button'&&n.textContent===label?[n]:[]),
 ...(n?.children??[]).flatMap(child=>buttons(child,label))];
const release=()=>buttons(document.getElementById('quantRunList'),'Release expired Paper slot');
const posts=()=>calls.filter(([path])=>path.endsWith('/interrupt'));
const settle=()=>new Promise(resolve=>setImmediate(resolve));
"""
        check=r"""
(async()=>{
 quantPaper.bind('owner');quantPaper.show('paper');await settle();
 assert.equal(release().length,1,'only an exact expired running Paper record is releasable');
 const old=release()[0];assert.equal(old.disabled,false);
 assert.equal(posts().length,0,'rendering never releases');
 old.onclick();await settle();
 assert.equal(posts().length,0,'declining confirmation never mutates');
 assert.match(asks[0],/Saved model positions and fills are kept.*not simulate an exit or send a real order/);
 approve=true;old.onclick();old.onclick();await settle();
 assert.equal(posts().length,1,'one owner-confirmed versioned request');
 assert.equal(old.disabled,true);
 resolveRelease();await settle();await settle();
 assert.equal(release().length,0);
 assert.match(text(document.getElementById('quantPaperStatus')),/Expired Paper slot released.*retained for review/);
 old.onclick();await settle();assert.equal(posts().length,1,'stale rendered control cannot repeat');
 document.getElementById('quantRunMode').value='live';quantPaper.show('paper');await settle();
 assert.equal(release().length,0,'no Live control');
 items=[stale,fresh,invalid,live];document.getElementById('quantRunMode').value='paper';quantPaper.show('paper');await settle();
 const current=release()[0];principal='different-owner';current.onclick();await settle();
 assert.equal(posts().length,1,'changed authenticated owner cannot release');
 principal='owner';bad=true;current.onclick();await settle();await settle();
 assert.equal(posts().length,2);
 assert.match(text(document.getElementById('quantPaperStatus')),/Release was not confirmed/);
 assert.doesNotMatch(text(document.getElementById('quantPaperStatus')),/Expired Paper slot released/);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        p=subprocess.run(["node"],input=fixture+"\n"+source+"\n"+check,text=True,capture_output=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)
