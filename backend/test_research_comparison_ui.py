"""Research comparison binds actual two-instrument stored evidence."""
from datetime import date, timedelta
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class ResearchComparisonUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact comparison UI")
    def test_comparison_rejects_mismatched_and_impossible_evidence(self):
        source = (Path(__file__).parent / "gb_backend/web/desk/research.py").read_text()
        source = source[source.index("$('labCompareForm').oninput="):source.index('""" + """\nfunction labWindowControls')]
        fixture = r"""
const assert=require('node:assert/strict');
const nodes=new Map(),pending=[],rendered=[];
const button={disabled:false};
const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',textContent:'',children:[],replaceChildren(){this.children=[];},querySelector(){return button;}});return nodes.get(id);};
const api=(path,payload)=>new Promise(resolve=>pending.push({path,payload,resolve}));
let epoch=1,labComparison=0,visible=true;
const researchViewActive=()=>visible,renderRelationship=(host,r)=>rendered.push(r);
$('labLeft').value='tcs';$('labLeftExchange').value='NSE';$('labRight').value='INFY';$('labRightExchange').value='BSE';
const start=()=> $('labCompareForm').onsubmit({preventDefault(){}});
const left={symbol:'TCS',exchange:'NSE'},right={symbol:'INFY',exchange:'BSE'};
const obs={start:'2026-12-21',end:'2026-12-22',left_pct:'1.0000',right_pct:'2.0000'};
const receipt={left,right,source:'stored_yahoo_daily',snapshot_atomic:false,corporate_actions_verified:false,calendar_verified:false,
 live:false,execution_eligible:false,pairs:1,left_returns:1,right_returns:1,correlation:null,method:'Observed',
 observations:[obs],lags:[-5,-2,-1,0,1,2,5].map(lag=>({lag,pairs:lag===0?1:0,correlation:null})),
 relative_strength:[1,5,20,60].map(observations=>({observations,start:null,end:null,left_pct:null,right_pct:null,relative_pct:null}))};
const next=()=>{const p=pending.shift();assert.ok(p);assert.equal(p.path,'/api/workspace/research/compare');return p;};
"""
        test = r"""
(async()=>{
 for(const bad of [{...receipt,left:right,right:left},{...receipt,left:{...left,exchange:'BSE'}},
  {...receipt,source:'unverified'},{...receipt,live:true},{...receipt,pairs:2},{...receipt,correlation:'1.0000'},
  {...receipt,observations:[{...obs,end:'2026-02-30'}]},
  {...receipt,lags:[...receipt.lags,{lag:1,pairs:1,correlation:null}]}
 ]){
  const action=start(),p=next();assert.deepEqual(p.payload,{left,right});p.resolve(bad);await action;
  assert.equal(rendered.length,0);assert.match($('labCompareStatus').textContent,/Invalid/);
 }
 let action=start(),p=next();p.resolve(receipt);await action;
 assert.equal(rendered.length,1);assert.match($('labCompareStatus').textContent,/1 matched pairs/);
 action=start();p=next();p.resolve(actualReceipt);await action;
 assert.equal(rendered.length,2);assert.match($('labCompareStatus').textContent,/24 matched pairs/);
 action=start();p=next();$('labRight').value='WIPRO';$('labCompareForm').oninput();p.resolve(receipt);await action;
 assert.equal(rendered.length,2);assert.equal(button.disabled,false);
 $('labRight').value='INFY';action=start();p=next();visible=false;p.resolve(receipt);await action;
 assert.equal(rendered.length,2);assert.equal(button.disabled,false);visible=true;
 $('labRight').value='TCS';$('labRightExchange').value='NSE';await start();
 assert.equal(pending.length,0);assert.match($('labCompareStatus').textContent,/distinct/i);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        # Exercise the unmodified pure backend calculation as an actual contract fixture,
        # rather than relying only on hand-shaped receipt examples.
        from gb_backend.ai.research_evidence import relationships
        days = [(date(2026, 11, 1) + timedelta(days=i)).isoformat() for i in range(25)]
        actual = relationships(
            [{"day": day, "close": str(100+i+i%3)} for i, day in enumerate(days)],
            [{"day": day, "close": str(200+2*i+i%5)} for i, day in enumerate(days)],
        )
        actual_fixture = "const actualReceipt={...receipt,..." + json.dumps(actual) + "};"
        result = subprocess.run(["node"], input=fixture+"\n"+actual_fixture+"\n"+source+"\n"+test,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
