"""Exact retained catalog page browsing; no provider/API/DB."""
from pathlib import Path
from shutil import which
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(which("node"), "Node required")
class RetainedCatalogBrowseTests(TestCase):
    def test_exact_bounded_pages_conflict_sort_and_retained_row_drilldown(self):
        src=(Path(__file__).parent/"gb_backend/web/desk/research.py").read_text()
        state=src[src.index("let scanRevision=0"):src.index("const scanCondition=")]
        numeric=src[src.index("function scanNumericKey("):src.index("function visibleScanRows(")]
        content=src[src.index("function scanOperandText("):src.index("function renderScanResults(")]
        receipt=src[src.index("function scanDateKey("):src.index("function scanResetPreviousPages(")]
        set_page=src[src.index("function scanSetPage("):src.index("function previousScanPage(")]
        fixture=r"""
const assert=require('node:assert/strict'),fields=new Map(),tables=[];
function node(tag,text=''){return {tag,textContent:text,children:[],attrs:{},value:'',disabled:false,hidden:false,
 append(...xs){this.children.push(...xs)},replaceChildren(...xs){this.children=xs},setAttribute(k,v){this.attrs[k]=v},open:false,showModal(){this.open=true},close(){this.open=false}};}
const $=id=>{if(!fields.has(id))fields.set(id,node(id));return fields.get(id)};
const scanButton=(label,onclick)=>({...node('button',label),onclick});
const scanLabel=(label,control)=>{const n=node('label',label);n.append(control);return n};
const labTable=(host,cols,rows)=>{const t={cols,rows};tables.push(t);host.append(t)};
function renderScanResults(){scanDatasetRefresh();}
function scanPreviousControls(){}
let epoch=1;const SCAN_MATH=[],hash=n=>String(n).repeat(64),uid=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const cutoff='2026-12-21';
const criteria={exchange:'NSE',as_of:null,timeframe:'daily',symbols:[],filters:{group:'all',children:[]}};
function page(after,n=50,num=1,historical=false){
 const from=after===null?0:Number(after.slice(-12)),d=historical?cutoff:'2026-12-20';
 const items=Array.from({length:n},(_,i)=>{const k=from+i+1;return {instrument_id:uid(k),symbol:'FIX'+String(k).padStart(3,'0'),exchange:'NSE',
   state:'match',observation_sha256:hash(7),conditions:[{path:[0],left:String(k),right:'0',op:'gt',left_operand:{field:'close'},right_operand:{number:'0'},matched:true}],
   observations:1,day:d,fetched_at:d+'T14:00:00+05:30',close:String(k),change_pct:null,volume:k===1?'9007199254740993':k===51?'9007199254740992':'1'};});
 return {criteria:{...criteria,as_of:historical?cutoff:null},criteria_sha256:hash(1),live:false,execution_eligible:false,source:'stored_yahoo_daily',timeframe:'daily',
  as_of_cutoff_exclusive:'2026-12-22',evidence_sha256:hash(num),items,counts:{match:n,no_match:0,unknown:0},scanned:n,missing_catalog_symbols:[],
  next:n===50?uid(from+n):null,...(historical?{cutoff_day:cutoff}:{})};
}
"""
        checks=r"""
const p1=page(null,50,1),p2=page(uid(50),50,2),request={criteria};
scanPage=p2;scanPageEpoch=epoch;scanPageRequest=request;scanDatasetCursor=uid(50);
const cached=(p,cursor,req=request,owner=epoch)=>({page:p,cursor,request:req,epoch:owner});
scanPreviousPages=[cached(p1,null),cached(p1,null),cached(p1,null,{}),cached(p1,null,request,3)];
$('scanState').value='all';$('scanSort').value='volume';
assert.equal(renderScanCatalog(p2,epoch),true);const witness=scanCatalogOpen;
let retained=scanCatalogRows(witness);
assert.equal(retained.pages,2);assert.equal(retained.entries.length,100);assert.equal(retained.excluded,2);
assert.deepEqual(witness.displayed.slice(0,2).map(x=>x.row.symbol),['FIX001','FIX051']);
const firstRow=witness.displayed[0],out=$('labDetailBody').children.at(-1);
const next=out.children.at(-1).children[1];assert.equal(next.disabled,false);assert.equal(next.onclick(),true);
assert.equal(witness.displayed.length,50);assert.equal(scanCatalogSelect(witness,firstRow),false);
assert.equal(scanPage,p2);
const conflicting={...p1,evidence_sha256:hash(9)};
scanPreviousPages=[cached(p1,null),cached(conflicting,null)];
retained=scanCatalogRows(witness);assert.equal(retained.conflictingCursors,1);assert.equal(retained.pages,1);assert.equal(retained.entries.length,50);
const overlap=page(uid(25),50,3);scanPreviousPages=[cached(p1,null),cached(overlap,uid(25))];
retained=scanCatalogRows(witness);assert.equal(retained.pages,3);assert.equal(retained.withheldRows,100);assert.equal(retained.entries.length,50);
scanPreviousPages=[cached(p1,null),cached({...p1,source:'substituted'},null),cached(p1,uid(1))];
retained=scanCatalogRows(witness);assert.equal(retained.pages,2);assert.equal(retained.excluded,2);
assert.equal(renderScanCatalogLocal(witness,out,'FIX001','all','symbol',0),true);
const retainedAction=out.children.at(-2).children[0];assert.equal(retainedAction.onclick(),true);
assert.equal(scanPage,p2);assert.match($('labDetailTitle').textContent,/FIX001/);
assert.match($('labDetailBody').children[2].textContent,/Exact retained catalog page.*active Scanner page is unchanged/);
assert.equal(tables.at(-1).rows[0][2],'1');assert.equal(retainedAction.onclick(),false);

// Workbench selection is explicit and still page-scoped; never calls an API.
scanPreviousPages=[cached(p1,null)];assert.equal(renderScanCatalog(p2,epoch),true);
const handoff=scanCatalogOpen,localOutput=$('labDetailBody').children.at(-1);
assert.equal(renderScanCatalogLocal(handoff,localOutput,'FIX051','all','symbol',0),true);
const activeRow=handoff.displayed[0];
for(let i=52;i<64;i++)scanDatasetSelected.add(uid(i));
assert.equal(scanCatalogPrepareWorkbench(handoff,activeRow),false);
assert.equal(scanDatasetSelected.size,12);assert.match(handoff.handoffStatus.textContent,/12 selected/);
scanDatasetSelected.delete(uid(63));assert.equal(scanCatalogPrepareWorkbench(handoff,activeRow),true);
assert.equal(scanPage,p2);assert.equal(scanDatasetCursor,uid(50));assert.equal(scanDatasetSelected.size,12);assert.equal(scanDatasetSelected.has(uid(51)),true);
assert.match($('scanDatasetStatus').textContent,/No save yet/);assert.equal($('scanDatasetSave').disabled,false);
assert.equal(scanCatalogPrepareWorkbench(handoff,activeRow),false);
assert.equal(renderScanCatalog(p2,epoch),true);
const preserve=scanCatalogOpen,preserveOutput=$('labDetailBody').children.at(-1);
renderScanCatalogLocal(preserve,preserveOutput,'FIX001','all','symbol',0);
assert.equal(scanCatalogPrepareWorkbench(preserve,preserve.displayed[0]),false);
assert.equal(scanPage,p2);assert.equal(scanDatasetSelected.size,12);assert.match(preserve.handoffStatus.textContent,/Clear or save/);

// Existing previous-page stack is truncated only after an exact handoff.
scanTimelineReset();scanDatasetReset();const p3=page(uid(100),50,4);
scanPage=p3;scanDatasetCursor=uid(100);scanPreviousPages=[cached(p1,null),cached(p2,uid(50))];
assert.equal(renderScanCatalog(p3,epoch),true);const jump=scanCatalogOpen,jumpOutput=$('labDetailBody').children.at(-1);
renderScanCatalogLocal(jump,jumpOutput,'FIX051','all','symbol',0);
const earlier=jump.displayed[0];
scanPreviousPages.push(cached({...p2,evidence_sha256:hash(9)},uid(50)));
assert.equal(scanCatalogPrepareWorkbench(jump,earlier),false);assert.equal(scanPage,p3);
scanPreviousPages.pop();scanDatasetBusy=true;assert.equal(scanCatalogPrepareWorkbench(jump,earlier),false);scanDatasetBusy=false;
assert.equal(scanCatalogPrepareWorkbench(jump,earlier),true);
assert.equal(scanPage,p2);assert.equal(scanDatasetCursor,uid(50));assert.equal(scanPageRequest,request);
assert.deepEqual(scanPreviousPages.map(x=>x.page),[p1]);assert.deepEqual([...scanDatasetSelected],[uid(51)]);
assert.equal($('scanDatasetSave').disabled,false);assert.match($('scanDatasetStatus').textContent,/recheck the exact page.*No save yet/);
assert.equal(scanCatalogPrepareWorkbench(jump,earlier),false);
assert.equal(renderScanCatalog(p2,epoch),true);epoch++;
assert.equal(scanCatalogSelect(scanCatalogOpen,scanCatalogOpen.displayed[0]),false);
assert.equal(scanCatalogPrepareWorkbench(scanCatalogOpen,scanCatalogOpen.displayed[0]),false);scanTimelineReset();epoch=1;

// Historical mode only uses compatible cached pages of the same exact cutoff.
const h1=page(null,50,3,true),h2=page(uid(50),50,4,true);
const history={criteria_sha256:hash(6),range_end:cutoff,days:[h2]};
scanPage=h2;scanHistory=history;scanHistoryEpoch=epoch;scanHistoryRev=3;scanHistoryRequest=request;scanHistoryCursor=uid(50);scanHistoryRangeStart=cutoff;scanHistoryRangeEnd=cutoff;
const historyEntry=(p,cursor,req=request)=>({history:{...history,days:[p]},cursor,request:req,epoch,start:cutoff,end:cutoff});
scanHistoryPrevious=[historyEntry(h1,null),historyEntry({...h1,cutoff_day:'2026-12-20'},null),historyEntry(h1,null,{})];
assert.equal(renderScanCatalog(h2,epoch),true);
retained=scanCatalogRows(scanCatalogOpen);assert.equal(retained.entries.length,100);assert.equal(retained.excluded,2);
const local=$('labDetailBody').children.at(-1),hWitness=scanCatalogOpen;
assert.equal(renderScanCatalogLocal(hWitness,local,'FIX001','all','symbol',0),true);
const historicalAction=local.children.at(-2).children[0];assert.equal(hWitness.displayed.length,1);assert.equal(local.children.at(-2).children.length,1); // only Conditions; no historical Workbench handoff
assert.equal(scanCatalogPrepareWorkbench(hWitness,hWitness.displayed[0]),false);
assert.equal(historicalAction.onclick(),true);
assert.equal(scanPage,h2);assert.match($('labDetailTitle').textContent,/retained cutoff 2026-12-21/);
assert.equal(historicalAction.onclick(),false);
"""
        result=subprocess.run(["node","-"],input=fixture+state+numeric+content+receipt+set_page+checks,text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("Search retained catalog pages",src)
