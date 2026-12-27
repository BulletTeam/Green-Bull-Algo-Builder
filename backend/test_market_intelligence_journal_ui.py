"""Market Intelligence is recorded engine evidence, not duplicated Dashboard quotes."""
from datetime import date,timedelta
import json
from pathlib import Path
import shutil
import subprocess
import unittest


class MarketIntelligenceJournalUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact Market Intelligence handler")
    def test_market_intelligence_reads_only_saved_rule_observations(self):
        source=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        src=source[source.index("const quantMarket=(()=>{"):source.index("const quantData=(()=>{")]
        fixture=r"""
const assert=require('node:assert/strict');
const nodes=new Map(),pending=[],opened=[];
function h(tag,attrs,...children){return {tag,attrs,children,textContent:children.filter(x=>typeof x==='string').join(' '),isConnected:true,
 append(...x){this.children.push(...x);},replaceChildren(...x){for(const c of this.children)if(c&&typeof c==='object')c.isConnected=false;this.children=x;}};}
const document={getElementById(id){if(!nodes.has(id))nodes.set(id,h('host',{}));return nodes.get(id);}};
let owner='owner',gbQuantPage='intel';
const quantSession={account:()=>owner,request(path,body,signal){return new Promise(resolve=>pending.push({path,body,signal,resolve}));}};
const openQuantAnalysis=(...args)=>opened.push(args),openQuantInstrument=()=>{throw Error('Dashboard duplicate');};
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const row=(n,signal='long')=>({entry_id:id(n),instrument_id:id(n+10),symbol:n===1?'TCS':'INFY',exchange:'NSE',
 recorded_day:'2026-12-24',created_at:'2026-12-24T10:00:00+00:00',evidence_digest:'a'.repeat(64),source:'stored_yahoo_daily',
 evidence_count:50,horizon_observations:5,execution_eligible:false,
 rule:{rule:'v5_sma20_50_v4_kaufman14_v1',signal,as_of:'2026-12-23',efficiency_ratio14:'0.3500',
 observation_sha256:'b'.repeat(64),live:false,execution_eligible:false}});
const receipt=(items,truncated=false)=>({items,truncated,execution_eligible:false});
const next=()=>{const p=pending.shift();assert.ok(p);assert.equal(p.path,'/api/workspace/gb-ai/journal');assert.equal(p.body,undefined);return p;};
const root=document.getElementById('quantMarketOutput'),status=document.getElementById('quantMarketStatus');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const text=n=>typeof n==='string'?n:(n?.textContent??'')+' '+(n?.children??[]).map(text).join(' ');
const find=(n,tag)=>n?.tag===tag?n:(n?.children??[]).map(c=>find(c,tag)).find(Boolean);
"""
        test=r"""
(async()=>{
 quantMarket.show('intel');let p=next();p.resolve(receipt([row(1),row(2,'cash')]));await settle();
 let output=text(root);assert.match(output,/Rule condition met/);assert.match(output,/Cash abstention/);
 assert.match(output,/Confidence.*not calibrated/i);assert.match(output,/2026-12-23/);
 assert.doesNotMatch(output,/Indian indices|NSE equity breadth/);assert.match(status.textContent,/Not live/i);
 find(root,'button').attrs.on.click();assert.deepEqual(opened[0],[{exchange:'NSE',symbol:'TCS'},'daily']);
 const refresh=document.getElementById('quantMarketRefresh');
 for(const bad of [receipt([{...row(1),rule:{...row(1).rule,live:true}}]),receipt([row(1),row(1)]),
   receipt([{...row(1),recorded_day:'2026-12-22'}]),receipt([{...row(1),rule:{...row(1).rule,signal:'short'}}])]){
  const action=refresh.onclick();p=next();p.resolve(bad);await action;
  assert.match(status.textContent,/unavailable/i);assert.equal(root.children.length,0);
 }
 let action=refresh.onclick();p=next();p.resolve(receipt([{...row(1),rule:actualRule}]));await action;
 assert.match(text(root),/Rule condition met/);assert.match(text(root),/2026-11-19/);
 action=refresh.onclick();p=next();p.resolve(receipt([]));await action;assert.match(text(root),/No recorded/);
 action=refresh.onclick();p=next();gbQuantPage='home';quantMarket.show('home');p.resolve(receipt([row(1)]));await action;
 assert.equal(root.children.length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        from gb_backend.ai.gb_ai_validation import current_rule
        rows=[{"day":(date(2026,10,1)+timedelta(days=i)).isoformat(),"open":str(100+i),
               "high":str(102+i),"low":str(99+i),"close":str(101+i),"volume":"1000"} for i in range(50)]
        actual="const actualRule="+json.dumps(current_rule(rows))+";"
        result=subprocess.run(["node"],input=fixture+"\n"+actual+"\n"+src+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
