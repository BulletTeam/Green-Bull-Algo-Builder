"""Saved Paper review options and exact receipt binding, actual Desk script."""
import ast
from pathlib import Path
import shutil
import subprocess
import unittest


class PaperTemplateUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for Desk UI checks")
    def test_only_unambiguous_canonical_templates_and_matching_receipts(self):
        path = Path(__file__).parent / "gb_backend/web/desk/quant_lab_shell.py"
        src = next(ast.literal_eval(n.value) for n in ast.parse(path.read_text()).body
                   if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "PAPER_REVIEW_JS" for t in n.targets))
        fixture = r"""
const assert=require('node:assert/strict');
const nodes=new Map();
function makeNode(text=''){return {textContent:text,hidden:false,children:[],value:'',
 replaceChildren(...children){this.children=children;this.value=children[0]?.value??'';this.textContent='';},
 append(...children){this.children.push(...children);}};}
const document={getElementById(id){if(!nodes.has(id))nodes.set(id,makeNode());return nodes.get(id);}};
const h=(tag,attrs,text)=>makeNode(text);
const Option=class{constructor(text,value){this.text=text;this.value=value;}};
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0'),hash='a'.repeat(64);
const template=(n,instrument='BN')=>({strategy_id:id(n),source_id:id(n),snapshot_hash:hash,name:'S'+n,instrument});
let items=[template(1),template(2,'FIN'),{...template(3),source_id:id(9)},template(4),template(4),
 template(5,'N50'),{...template(6),name:' '},null];
let receiptInstrument='BN',receiptLive=false,calls=[];
const quantSession={request:async(path,payload)=>{
 calls.push([path,payload]);
 if(path.endsWith('/runs'))return {items:[],live_orders_enabled:false,paper_capacity:{available:1,active:0,limit:1}};
 if(path.endsWith('/templates'))return {items,live_orders_enabled:false,warmup_configured:true};
 if(path.endsWith('/review'))return {...payload,instrument:receiptInstrument,cases:[],execution_eligible:false,
   backtest_performed:false,live_orders_enabled:receiptLive,timeframe:1,signal_chart:'spot'};
 throw Error('Unexpected request '+path);
}};
"""
        test = r"""
(async()=>{
 const pick=document.getElementById('quantRunTemplate'),review=document.getElementById('quantRunReview');
 const prep=document.getElementById('quantPaperPrepare'),detail=document.getElementById('quantRunReviewDetail');
 const settle=()=>new Promise(resolve=>setImmediate(resolve));
 quantPaper.bind('owner');
 // Null entries should not hide valid options; malformed and ambiguous identities are excluded.
 quantPaper.fromLibrary(template(1));await settle();
 assert.deepEqual(pick.children.map(o=>o.text),['Select a saved strategy','S1 · BN','S5 · N50']);
 assert.equal(pick.value,'1');
 await review.onclick();assert.equal(prep.disabled,false);
 assert.equal(calls.filter(x=>x[0].endsWith('/review')).length,1);
 assert.deepEqual(calls.at(-1)[1],{strategy_id:id(1),snapshot_hash:hash});
 receiptInstrument='N50';await review.onclick();
 assert.equal(prep.disabled,true);assert.match(detail.textContent,/Unexpected saved revision receipt/);
 receiptInstrument='BN';receiptLive=true;await review.onclick();assert.equal(prep.disabled,true);
 receiptLive=false;await review.onclick();assert.equal(prep.disabled,false);
 quantPaper.fromLibrary(template(4));await settle();
 assert.equal(pick.value,'');assert.equal(review.disabled,true);assert.equal(prep.disabled,true);
 // Oversized response must clear old options instead of trusting a non-server-shaped list.
 items=Array.from({length:101},(_,i)=>template(i+10));quantPaper.fromLibrary(template(10));await settle();
 assert.equal(pick.children.length,1);assert.equal(prep.disabled,true);
 assert.ok(calls.every(([p])=>p.endsWith('/runs')||p.endsWith('/templates')||p.endsWith('/review')));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        completed = subprocess.run(["node"], input=fixture+"\n"+src+"\n"+test,
                                   capture_output=True, text=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)
