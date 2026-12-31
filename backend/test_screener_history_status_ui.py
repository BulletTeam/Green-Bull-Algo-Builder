"""The screener must not show a previous result's counts while history is pending or failed."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ScreenerHistoryStatusUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact Screener UI")
    def test_history_replaces_the_result_and_its_status_together(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/research.py").read_text()
        state = src[src.index("let scanRevision=0"):src.index("const scanCondition=")]
        request = src[src.index("function scanRequest()"):src.index("function duplicateScanName(")]
        current = src[src.index("function scanDateKey("):src.index("$('scanReset').onclick")]
        history = src[src.index("function showScanHistoryDay()"):src.index("for(const id of ['scanSearch','scanState','scanSort'])")]
        fixture = r"""
const assert=require('node:assert/strict');
const nodes=new Map(),pending=[];
function node(tag,text=''){
 return {tag,textContent:text,value:'',disabled:false,hidden:false,children:[],
  replaceChildren(...xs){this.children=xs;this.value='';this.textContent='';},
  append(...xs){for(const x of xs){if(!this.children.length&&x.tag==='option')this.value=x.value;this.children.push(x);}},
  prepend(...xs){this.children.unshift(...xs);},setAttribute(){}};
}
const $=id=>{if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id);};
const Option=function(text,value){return {...node('option',text),value};};
const scanButton=(label,onclick)=>({...node('button',label),onclick});
const scanCriteria=()=>({exchange:'NSE',as_of:null,timeframe:'daily',symbols:[],filters:{group:'all',children:[]}});
const api=(path,payload)=>new Promise((resolve,reject)=>pending.push({path,payload,resolve,reject}));
const labTable=(host,h,rows)=>host.append({rows});
let epoch=1;
function renderScanResults(){
 $('scanResults').replaceChildren(...scanPage.items);
 $('scanCSV').disabled=false;$('scanXLSX').disabled=false;$('scanEvidence').disabled=false;
}
const next=path=>{const p=pending.shift();assert.ok(p);assert.equal(p.path,path);return p;};
const hex='a'.repeat(64),uid=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const dateAt=(start,i)=>new Date(Date.parse(start+'T00:00:00Z')+i*86400000).toISOString().slice(0,10);
const row=(n,symbol,state,day)=>({symbol,exchange:'NSE',instrument_id:uid(n),state,observation_sha256:hex,
 conditions:[],observations:day?1:0,day,fetched_at:day?day+'T14:00:00+05:30':null});
const ordinary={live:false,execution_eligible:false,items:Array.from({length:7},(_,i)=>row(i+1,'TCS'+i,i<3?'match':i<5?'no_match':'unknown',i<5?'2026-12-21':null)),
 scanned:7,counts:{match:3,no_match:2,unknown:2},criteria:scanCriteria(),source:'stored_yahoo_daily',missing_catalog_symbols:[],as_of_cutoff_exclusive:'2026-12-23',timeframe:'daily',criteria_sha256:hex,evidence_sha256:hex,next:null};
const day=date=>({...ordinary,criteria:{...scanCriteria(),as_of:date},cutoff_day:date,as_of_cutoff_exclusive:dateAt(date,1),items:Array.from({length:4},(_,i)=>{
 const x=row(i+1,'INFY'+i,i===0?'match':i===1?'no_match':'unknown',i<2?date:null);
 return {...x,transition:{state:i===0?'continuing_match':x.state,prior_conditions:[]}};
 }),scanned:4,counts:{match:1,no_match:1,unknown:2},
 coverage:{observed_on_cutoff:2,older_observation:0,matched_on_cutoff:1,matched_older:0,unavailable:2},
 transition_counts:{new_observation_match:0,continuing_match:1,prior_unknown_match:0,older_match:0,no_match:1,unknown:2}});
const hist={live:false,execution_eligible:false,days:Array.from({length:7},(_,i)=>day(dateAt('2026-12-21',i))),criteria:scanCriteria(),criteria_sha256:hex,evidence_sha256:hex,window_start:'2026-12-21',window_end:'2026-12-27',range_end:'2026-12-28',method:'Stored daily',next:null,next_start:'2026-12-28'};
"""
        test = r"""
(async()=>{
 $('scanHistoryStart').value='2026-12-21';$('scanHistoryEnd').value='2026-12-28';
 let action=$('scanRun').onclick(),p=next('/api/workspace/scans/run');
 p.resolve(ordinary);await action;
 assert.match($('scanStatus').textContent,/7 scanned · 3 matched/);
 assert.deepEqual($('scanResults').children,ordinary.items);
 // Merely editing the historical date fields should not discard a current scan.
 $('scanHistoryEnd').onchange();assert.match($('scanStatus').textContent,/7 scanned/);
 action=$('scanHistoryRun').onclick();p=next('/api/workspace/scans/history');
 assert.equal($('scanResults').children.length,0);
 assert.equal($('scanEvidence').disabled,true);
 assert.equal($('scanStatus').textContent,'','old regular counts must disappear while history loads');
 assert.match($('scanHistoryStatus').textContent,/Evaluating/);
 p.reject(new Error('History unavailable'));await action;
 assert.equal($('scanStatus').textContent,'','failed history must not show old regular counts');
 assert.match($('scanHistoryStatus').textContent,/History unavailable/);
 assert.equal($('scanHistoryRun').disabled,false);
 // Successful history replaces the page summary and can be advanced.
 action=$('scanHistoryRun').onclick();p=next('/api/workspace/scans/history');
 p.resolve(hist);await action;
 assert.match($('scanStatus').textContent,/Historical cutoff 2026-12-21 · 1 matched/);
 assert.deepEqual($('scanResults').children,hist.days[0].items);
 assert.equal($('scanEvidence').disabled,false);
 action=$('scanHistoryNextDates').onclick();p=next('/api/workspace/scans/history');
 assert.equal(p.payload.start,'2026-12-28');
 assert.equal($('scanStatus').textContent,'','old historical cutoff counts must disappear during pagination');
 assert.equal($('scanResults').children.length,0);
 p.reject(new Error('Next window unavailable'));await action;
 assert.equal($('scanStatus').textContent,'');
 assert.match($('scanHistoryStatus').textContent,/Next window unavailable/);
 // A changed range invalidates a pending history response, including its summary.
 action=$('scanHistoryRun').onclick();p=next('/api/workspace/scans/history');
 $('scanHistoryStart').value='2026-12-22';$('scanHistoryStart').onchange();
 p.resolve(hist);await action;
 assert.equal($('scanStatus').textContent,'');
 assert.equal($('scanResults').children.length,0);
 assert.equal($('scanHistoryEvidence').disabled,true);
 assert.equal($('scanHistoryRun').disabled,false);
 assert.equal(pending.length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(
            ["node"], input=fixture+"\n"+state+"\n"+request+"\n"+current+"\n"+history+"\n"+test,
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
