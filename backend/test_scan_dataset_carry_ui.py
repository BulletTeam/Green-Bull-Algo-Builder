"""Explicit Scanner-to-Workbench carried receipt, synthetic Node only."""
from pathlib import Path
from shutil import which
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(which("node"), "Node required")
class ScanDatasetCarryTests(TestCase):
    def test_saved_receipt_requires_explicit_carry_load_preview_and_exact_identity(self):
        root=Path(__file__).parent/"gb_backend/web/desk"
        scan=(root/"research.py").read_text()
        workbench=(root/"lab_scan_dataset.py").read_text().split('JS=r"""',1)[1].split('""" + SCAN_CROSS_JS',1)[0]
        state=scan[scan.index("let scanRevision=0"):scan.index("const scanCondition=")]
        helpers=scan[scan.index("function scanDatasetCarryCurrent("):scan.index("$('scanRun').onclick=")]
        shapes=scan[scan.index("const SCAN_RECEIPT_HASH"):scan.index("function scanPageReceiptMatches(")]
        fixture=r"""
const assert=require('node:assert/strict'),nodes=new Map(),fields=new Map(),buttons=new Map(),calls=[];
function node(tag,text=''){return {tag,textContent:text,value:'',children:[],isConnected:true,disabled:false,
 append(...xs){this.children.push(...xs)},replaceChildren(...xs){this.children=xs;this.value='';},
 setAttribute(k,v){if(k==='aria-label')fields.set(v,this)}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id)};
const scanButton=(label,onclick)=>({...node('button',label),onclick});
const dockButton=(label,onclick)=>{const b=scanButton(label,onclick);buttons.set(label,b);return b;};
const Option=function(text,value){return {text,value}};
const labTable=()=>{},dockClearLinkedHighlight=()=>{},dockLinkedRowActions=()=>{};
let epoch=1,cross=0;
const dockScanCrossView=()=>cross++;
const renderScanResults=()=>scanDatasetRefresh();
const h=n=>String(n).repeat(64),uid=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const page={evidence_sha256:h(1)},saved={report_id:uid(20),evidence_sha256:h(2),scan_page_sha256:h(1),selected_rows:1,live:false,execution_eligible:false};
const exact={report_id:saved.report_id,digest:saved.evidence_sha256,timeframe:'scan_result',exchange:'NSE',as_of:'2025-01-01'};
const other={...exact,report_id:uid(21),digest:h(2).slice(0,63)+'3'};
const mapped={report_id:saved.report_id,evidence_sha256:saved.evidence_sha256,scan_page_sha256:saved.scan_page_sha256,rows:[{}],
 cells:{A1:'NSE:FIX',B1:'match',C1:'100',D1:'5',E1:'10',F1:'2025-01-01'},live:false,execution_eligible:false};
let libraryReply=[other,exact],mappingReply=mapped;
const api=async(path,body)=>{calls.push([path,body]);if(path.endsWith('/scans/snapshot'))return saved;
 if(path.endsWith('/research/library'))return {private:true,items:libraryReply};
 if(path.endsWith('/dataset/scan'))return mappingReply;
 throw Error('Unexpected automatic request '+path);};
"""
        checks=r"""
(async()=>{
 scanPage=page;scanPageRequest={criteria:null,scan_id:uid(99)};scanPageEpoch=epoch;scanDatasetCursor=null;scanDatasetSelected.add(uid(1));
 await $('scanDatasetSave').onclick();assert.equal(calls.length,1);assert.equal(scanDatasetCarryCurrent(),null);
 const offer=$('scanDatasetStatus').children.at(-1);assert.equal(offer.textContent,'Carry exact saved dataset to Workbench');
 assert.equal(offer.onclick(),true);assert.equal(calls.length,1);
 const carried=scanDatasetCarryCurrent();assert.deepEqual([carried.report_id,carried.digest,carried.page_sha256,carried.selected_rows],[saved.report_id,saved.evidence_sha256,saved.scan_page_sha256,1]);
 const sheet={id:'sheet',tool:'sheet',cells:{},sheet_pins:[]},lab={kind:'stock',members:[{exchange:'NSE',symbol:'FIX',weight:'1'}],panels:[sheet]};
 function mount(){const host=node('div');dockScanDatasetTransfer(host,lab);return host;}
 const host=mount();assert.equal(calls.length,1);
 assert.match(host.children[0].children[2].textContent,/Exact carried dataset/);
 await buttons.get('Load selected scan datasets').onclick();assert.equal(calls.length,2);
 assert.equal(fields.get('Saved selected scan dataset').value,saved.report_id);assert.equal(cross,0);
 mappingReply={...mapped,scan_page_sha256:h(9)};
 await buttons.get('Preview exact scan mapping').onclick();assert.equal(calls.length,3);assert.equal(cross,0);assert.equal(scanDatasetCarryCurrent(),carried);
 mappingReply={...mapped,rows:[{},{}],cells:{...mapped.cells,A2:'X',B2:'X',C2:'X',D2:'X',E2:'X',F2:'X'}};
 await buttons.get('Preview exact scan mapping').onclick();assert.equal(cross,0);
 mappingReply=mapped;await buttons.get('Preview exact scan mapping').onclick();assert.equal(cross,1);assert.equal(scanDatasetCarryCurrent(),null);
 assert.deepEqual(sheet.cells,{});assert.deepEqual(sheet.sheet_pins,[]); // no auto Map
 assert.deepEqual(calls.at(-1),['/api/workspace/labs/dataset/scan',{kind:lab.kind,members:lab.members,report_id:saved.report_id,report_sha256:saved.evidence_sha256}]);

 // Exact ID+digest, no prefix/foreign/duplicate fallback.
 function stage(){assert.equal(scanDatasetCarryOffer(saved,epoch,scanRevision,page,scanPageRequest,scanDatasetOfferSerial),true);}
 stage();libraryReply=[{...exact,digest:h(3)},other];mount();await buttons.get('Load selected scan datasets').onclick();
 assert.equal(fields.get('Saved selected scan dataset').value,'');assert.equal(scanDatasetCarryCurrent(),null);
 stage();libraryReply=[other,exact,{...exact}];mount();await buttons.get('Load selected scan datasets').onclick();
 assert.equal(fields.get('Saved selected scan dataset').value,'');assert.equal(scanDatasetCarryCurrent(),null);
 stage();libraryReply=[other];mount();await buttons.get('Load selected scan datasets').onclick();
 assert.equal(fields.get('Saved selected scan dataset').value,'');assert.equal(scanDatasetCarryCurrent(),null);

 // Explicit clear and stale owner/revision cannot carry or query on their own.
 stage();mount();const before=calls.length;buttons.get('Clear carried scan dataset').onclick();
 assert.equal(scanDatasetCarryCurrent(),null);assert.equal(calls.length,before);
 stage();epoch++;assert.equal(scanDatasetCarryCurrent(),null);
 assert.equal(offer.onclick(),false);assert.equal(calls.length,before);
 epoch=1;scanDatasetSelected.add(uid(3));await $('scanDatasetSave').onclick();assert.equal(offer.onclick(),false);assert.equal(scanDatasetCarryCurrent(),null);
 const freshOffer=$('scanDatasetStatus').children.at(-1);scanRevision++;assert.equal(freshOffer.onclick(),false);assert.equal(calls.length,before+1);
})();
"""
        result=subprocess.run(["node","-"],input=fixture+state+shapes+helpers+workbench+checks,text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
