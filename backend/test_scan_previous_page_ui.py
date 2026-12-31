"""Real Scanner page controls: retained exact previous page, no new data."""
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(shutil.which("node"), "Node required")
class ScanPreviousPageUI(TestCase):
    def test_retained_page_scope_history_limit_and_stale_response(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/research.py").read_text()
        start = src.find("function scanDateKey(")
        if start == -1:
            start = src.index("async function runScan(after=null)")
        actual = (
            src[src.index("let scanRevision="):src.index("const scanCondition=")]
            + src[src.index("function invalidateScan()"):src.index("function editScan()")]
            + src[start:src.index("$('scanDatasetSave').onclick=")]
        )
        fixture = r"""
const assert=require('node:assert/strict');
const controls=new Map();const $=id=>{if(!controls.has(id))controls.set(id,{disabled:false,hidden:false,textContent:'',replaceChildren(){}});return controls.get(id)};
let epoch=1,nonce=0,requestCount=0,nextResult=null,renderCount=0;
const scanRequest=()=>({criteria:{exchange:'NSE',as_of:null,timeframe:'daily',symbols:[],filters:{group:'all',children:[]}}});
const api=async(path,request)=>{requestCount++;if(path!=='/api/workspace/scans/run')throw Error('unexpected endpoint');if(typeof nextResult==='function')return nextResult(request);if(nextResult instanceof Error)throw nextResult;return nextResult;};
const renderScanResults=()=>{renderCount++;$('scanCSV').disabled=false;$('scanXLSX').disabled=false;$('scanEvidence').disabled=false};
const uid=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0'),cursor=n=>uid(n*50);
const page=(index,next,criteria='a'.repeat(64))=>({items:Array.from({length:50},(_,i)=>({symbol:'FIX'+index+(i?'_'+i:''),instrument_id:uid((index-1)*50+i+1),exchange:'NSE',state:'match',observation_sha256:'e'.repeat(64),conditions:[],observations:1,day:'2025-12-31',fetched_at:'2025-12-31T14:00:00+05:30'})),
 next:next?cursor(index):null,criteria:{exchange:'NSE',as_of:null,timeframe:'daily',symbols:[],filters:{group:'all',children:[]}},source:'stored_yahoo_daily',missing_catalog_symbols:[],criteria_sha256:criteria,evidence_sha256:String(index%10).repeat(64),scanned:50,counts:{match:50,no_match:0,unknown:0},as_of_cutoff_exclusive:'2026-01-01',live:false,execution_eligible:false,timeframe:'daily'});

"""
        checks = r"""
async function check(){
 const exact=page(1,cursor(1));assert.equal(scanPageReceiptMatches(exact,exact.criteria,null),true);
 for(const alter of [r=>r.scanned=49,r=>r.counts.match=49,r=>r.items.pop(),r=>r.items[1]=r.items[0],
   r=>r.items[0].state='other',r=>r.next=cursor(2),r=>r.criteria.exchange='BSE',
   r=>r.items[0].day='2026-01-01',r=>r.evidence_sha256='not sealed']){
   const broken=structuredClone(exact);alter(broken);assert.equal(scanPageReceiptMatches(broken,exact.criteria,null),false);
 }
 const p1=page(1,cursor(1)),p2=page(2,cursor(2)),p3=page(3,cursor(3));
 nextResult=p1;await runScan();const ownerRequest=scanPageRequest;
 assert.equal(scanPage,p1);assert.equal(scanDatasetCursor,null);assert.equal($('scanPrevious').disabled,true);assert.equal($('scanNext').disabled,false);
 scanDatasetSelected.add('old-row');nextResult=p2;await runScan(cursor(1));
 assert.equal(scanPage,p2);assert.equal(scanDatasetCursor,cursor(1));assert.equal(scanPageRequest,ownerRequest);
 assert.equal(scanDatasetSelected.size,0);assert.equal($('scanPrevious').disabled,false);
 scanDatasetSelected.add('page2-row');const calls=requestCount,rev=scanRevision;previousScanPage();
 assert.equal(requestCount,calls);assert.equal(scanRevision,rev+1);assert.equal(scanPage,p1);assert.equal(scanPageRequest,ownerRequest);
 assert.equal(scanDatasetCursor,null);assert.equal(scanDatasetSelected.size,0);assert.equal($('scanPrevious').disabled,true);
 assert.match($('scanStatus').textContent,/Retained previous page/);
 nextResult=new Error('offline');await runScan(cursor(1));
 assert.equal(scanPage,p1);assert.equal($('scanNext').disabled,false);assert.match($('scanStatus').textContent,/Next page unavailable: offline/);
 nextResult=page(4,null,'b'.repeat(64));await runScan(cursor(1));
 assert.equal(scanPage,p1);assert.match($('scanStatus').textContent,/Scan criteria changed/);
 nextResult=p2;await runScan(cursor(1));nextResult=p3;await runScan(cursor(2));
 previousScanPage();assert.equal(scanPage,p2);assert.equal(scanDatasetCursor,cursor(1));previousScanPage();assert.equal(scanPage,p1);
 nextResult=p2;await runScan(cursor(1));epoch++;const ownerCalls=requestCount;previousScanPage();assert.equal(requestCount,ownerCalls);assert.equal(scanPage,p2);assert.equal(scanPreviousPages.length,0);
 invalidateScan();assert.equal(scanPage,null);assert.equal($('scanPrevious').disabled,true);
 nextResult=p1;await runScan();for(let i=2;i<=36;i++){nextResult=page(i,'c'+i);await runScan(scanPage.next);}
 assert.equal(scanPreviousPages.length,32);assert.equal(scanPreviousPages[0].page.items[0].symbol,'FIX4');
 invalidateScan();assert.equal(scanPreviousPages.length,0);
 nextResult=p1;await runScan();let release;nextResult=()=>new Promise(resolve=>release=resolve);
 const pending=runScan(cursor(1));invalidateScan();release(p2);await pending;assert.equal(scanPage,null);assert.equal(scanPreviousPages.length,0);
}

check().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(["node","-"], input=fixture+actual+checks, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('id="scanPrevious"', src)
        self.assertIn("scanDatasetReset();scanResetPreviousPages();scanHistoryBusy=true", src)
