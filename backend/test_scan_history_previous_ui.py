"""Historical scanner previous navigation retains exact earlier cutoff evidence."""
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(shutil.which("node"), "Node required")
class HistoricalScanPreviousUITests(TestCase):
    def test_exact_retained_window_catalog_cutoff_failure_and_invalidation(self):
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
const ordinary={live:false,execution_eligible:false,items:[{symbol:'TCS'}],scanned:7,counts:{match:3,no_match:2,unknown:2},as_of_cutoff_exclusive:'2026-12-23T00:00:00Z',timeframe:'daily',criteria_sha256:'a',next:null};
const day={...ordinary,cutoff_day:'2026-12-21',items:[{symbol:'INFY'}],scanned:4,counts:{match:1,no_match:1,unknown:2},coverage:{matched_on_cutoff:1,matched_older:0,unavailable:2},missing_catalog_symbols:[]};
const hist={live:false,execution_eligible:false,days:[day],criteria_sha256:'a',window_start:'2026-12-21',window_end:'2026-12-21',range_end:'2026-12-22',method:'Stored daily',next:null,next_start:'2026-12-22'};

"""
        checks = r"""
const hex='a'.repeat(64),uid=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0'),cursor=uid(50);
const rangeStart='2026-12-01',rangeEnd='2026-12-12';
const dateAt=(start,i)=>new Date(Date.parse(start+'T00:00:00Z')+i*86400000).toISOString().slice(0,10);
const dayRow=(date,symbol,num,next)=>({...day,cutoff_day:date,evidence_sha256:'b'.repeat(64),criteria_sha256:hex,criteria:{...scanCriteria(),as_of:date},
 source:'stored_yahoo_daily',as_of_cutoff_exclusive:dateAt(date,1),next,scanned:50,counts:{match:50,no_match:0,unknown:0},coverage:{observed_on_cutoff:50,older_observation:0,unavailable:0,matched_on_cutoff:50,matched_older:0},
 transition_counts:{new_observation_match:0,continuing_match:50,prior_unknown_match:0,older_match:0,no_match:0,unknown:0},
 items:Array.from({length:50},(_,i)=>({symbol:symbol+i,instrument_id:uid(num+i+1),exchange:'NSE',state:'match',observation_sha256:hex,conditions:[],observations:1,day:date,fetched_at:date+'T14:00:00+05:30',transition:{state:'continuing_match',prior_conditions:[]}}))});
const window=(start,count,next,nextStart,symbol,num=0)=>({live:false,execution_eligible:false,criteria:scanCriteria(),criteria_sha256:hex,evidence_sha256:'c'.repeat(64),window_start:start,
 window_end:dateAt(start,count-1),range_end:rangeEnd,method:'Exact stored daily',next,next_start:nextStart,
 days:Array.from({length:count},(_,i)=>dayRow(dateAt(start,i),symbol,num,next))});
const first=window(rangeStart,7,cursor,'2026-12-08','FIRST'),second=window(rangeStart,7,null,'2026-12-08','SECOND',50),later=window('2026-12-08',5,null,null,'LATER');
async function check(){
 assert.equal(scanHistoryReceiptMatches(first,scanCriteria(),null,rangeStart,rangeEnd),true);
 for(const alter of [r=>r.days.pop(),r=>r.days[1].cutoff_day=r.days[0].cutoff_day,r=>r.window_end='2026-12-06',
   r=>r.days[1].items[0].symbol='OTHER',r=>r.days[0].coverage.unavailable=1,r=>r.days[0].transition_counts.continuing_match=49,
   r=>r.days[0].items[0].fetched_at='2026-12-02T00:00:00+05:30',r=>r.next_start='2026-12-09']){
   const broken=structuredClone(first);alter(broken);assert.equal(scanHistoryReceiptMatches(broken,scanCriteria(),null,rangeStart,rangeEnd),false);
 }
 $('scanHistoryStart').value=rangeStart;$('scanHistoryEnd').value=rangeEnd;
 let action=$('scanHistoryRun').onclick(),p=next('/api/workspace/scans/history');p.resolve(first);await action;
 assert.equal(scanHistory,first);assert.equal($('scanHistoryPrevious').disabled,true);const req=scanHistoryRequest;
 $('scanHistoryDay').value='2026-12-03';$('scanHistoryDay').onchange();assert.equal(scanPage,first.days[2]);
 action=$('scanHistoryNext').onclick();p=next('/api/workspace/scans/history');assert.equal(p.payload.after,cursor);assert.equal(p.payload.start,rangeStart);p.resolve(second);await action;
 assert.equal(scanHistory,second);assert.equal($('scanHistoryPrevious').disabled,false);assert.equal(scanHistoryRequest,req);
 $('scanHistoryPrevious').onclick();assert.equal(pending.length,0);assert.equal(scanHistory,first);assert.equal(scanHistoryRequest,req);assert.equal(scanPage,first.days[2]);assert.equal($('scanHistoryDay').value,'2026-12-03');
 assert.match($('scanHistoryStatus').textContent,/Retained historical window/);assert.equal($('scanHistoryPrevious').disabled,true);assert.equal($('scanDatasetSave').disabled,true);
 action=$('scanHistoryNextDates').onclick();p=next('/api/workspace/scans/history');assert.equal(p.payload.start,'2026-12-08');p.resolve(later);await action;
 assert.equal(scanHistory,later);$('scanHistoryPrevious').onclick();assert.equal(scanPage,first.days[2]);
 action=$('scanHistoryNextDates').onclick();p=next('/api/workspace/scans/history');assert.equal($('scanStatus').textContent,'');p.reject(new Error('History unavailable'));await action;
 assert.equal(scanHistory,null);assert.equal($('scanResults').children.length,0);assert.equal($('scanStatus').textContent,'');assert.equal($('scanHistoryPrevious').disabled,false);
 $('scanHistoryPrevious').onclick();assert.equal(scanPage,first.days[2]);assert.equal(pending.length,0);
 action=$('scanHistoryNext').onclick();p=next('/api/workspace/scans/history');p.resolve(second);await action;
 $('scanHistoryEnd').value='2026-12-11';$('scanHistoryPrevious').onclick();assert.equal(scanHistory,second);assert.equal(scanHistoryPrevious.length,0);
 $('scanHistoryEnd').value=rangeEnd;action=$('scanHistoryRun').onclick();p=next('/api/workspace/scans/history');p.resolve(first);await action;
 action=$('scanHistoryNext').onclick();p=next('/api/workspace/scans/history');p.resolve(second);await action;epoch++;$('scanHistoryPrevious').onclick();assert.equal(scanHistory,second);assert.equal(scanHistoryPrevious.length,0);
 clearScanHistory();assert.equal(scanHistory,null);assert.equal($('scanHistoryPrevious').disabled,true);
 action=$('scanHistoryRun').onclick();p=next('/api/workspace/scans/history');p.resolve({...first,evidence_sha256:'invalid'});await action;
 assert.equal(scanHistory,null);assert.equal($('scanHistoryNext').disabled,true);assert.equal($('scanHistoryPrevious').disabled,true);
 action=$('scanHistoryRun').onclick();p=next('/api/workspace/scans/history');p.resolve(first);await action;
 for(let i=0;i<10;i++){action=$('scanHistoryNext').onclick();p=next('/api/workspace/scans/history');p.resolve(window(rangeStart,7,uid((i+2)*50),'2026-12-08','PAGE'+i,(i+1)*50));await action;}
 assert.equal(scanHistoryPrevious.length,8);
 action=$('scanHistoryNext').onclick();p=next('/api/workspace/scans/history');$('scanHistoryStart').value='2026-12-02';$('scanHistoryStart').onchange();p.resolve(second);await action;
 assert.equal(scanHistory,null);assert.equal(scanHistoryPrevious.length,0);assert.equal($('scanHistoryPrevious').disabled,true);
}

check().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(["node","-"], input=fixture+state+request+current+history+checks,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('id="scanHistoryPrevious"', src)
