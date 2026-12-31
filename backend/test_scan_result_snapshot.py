from unittest import TestCase
from copy import deepcopy
from uuid import uuid4
from gb_backend.ai.scan_result_snapshot import prepare,mapping
from gb_backend.ai.scan_receipts import seal_page
from gb_backend.ai.research_evidence import canonical


class ScanResultSnapshotTests(TestCase):
    def setUp(self):
        criteria=dict(exchange="NSE",as_of=None,filters=dict(left=dict(field="close",offset=0),op="gt",right=dict(number="100")))
        self.ids=[str(uuid4()) for _ in range(3)]
        items=[dict(instrument_id=i,exchange="NSE",symbol=s,state=state,close=close,change_pct="2.5000" if close else None,
            volume=volume,day="2025-01-01" if close else None,fetched_at="2025-01-02T00:00:00Z" if close else None,
            observation_sha256=canonical([s])[1],conditions=[],observations=1 if close else 0)
            for i,s,state,close,volume in zip(self.ids,("ABC","XYZ","MISSING"),("match","no_match","unknown"),("123.00000000","80",None),("9007199254740993",None,None))]
        self.page=seal_page(dict(criteria=criteria,criteria_sha256=canonical(criteria)[1],method="observed_scan_v6",
            items=items,source="stored_yahoo_daily",scanned=3,as_of_cutoff_exclusive="2025-01-03",
            live=False,execution_eligible=False))
        self.members=[dict(exchange="NSE",symbol=s,weight="1") for s in ("ABC","XYZ","MISSING")]

    def receipt(self,ids):
        report=prepare(self.page,ids,None)
        return dict(private=True,report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report)

    def test_only_selected_rows_exact_receipt_and_literal_mapping(self):
        r=self.receipt([self.ids[1],self.ids[0]])
        self.assertEqual([x["symbol"] for x in r["report"]["bars"]],["XYZ","ABC"])
        mapped=mapping(r,self.members,r["evidence_sha256"])
        self.assertEqual(mapped["cells"]["A1"],"NSE:XYZ")
        self.assertEqual(mapped["cells"]["E1"],"Unavailable")
        self.assertEqual(mapped["cells"]["E2"],"9007199254740993")
        self.assertEqual(mapped["cells"]["C2"],"123.00000000")
        ref=mapped["lineage"]["C2"][0]
        self.assertEqual(ref["scan_page_sha256"],self.page["evidence_sha256"])
        self.assertEqual(ref["scan_row_sha256"],canonical(self.page["items"][0])[1])
        self.assertEqual(ref["observation_sha256"],self.page["items"][0]["observation_sha256"])
        self.assertEqual(ref["evidence_sha256"],r["evidence_sha256"])

    def test_unknown_and_wrong_scope_rejected(self):
        r=self.receipt([self.ids[2]])
        mapped=mapping(r,self.members)
        self.assertEqual(mapped["cells"]["C1"],"Unavailable")
        for ids in ([],[str(uuid4())],[self.ids[0]]*2,[self.ids[0]]*13):
            with self.assertRaises(ValueError):prepare(self.page,ids,None)
        tampered=deepcopy(self.page);tampered["items"][0]["close"]="999"
        with self.assertRaises(ValueError):prepare(tampered,[self.ids[0]],None)
        with self.assertRaises(ValueError):mapping(r,self.members[:1])
        with self.assertRaises(ValueError):mapping(dict(r,private=False),self.members)
        with self.assertRaises(ValueError):mapping(r,self.members,"0"*64)

    def test_literal_cells_and_transitive_formula_lineage_only_unchanged(self):
        from gb_backend.ai.scan_result_snapshot import unchanged_literal_lineage
        from gb_backend.ai.research_sheet import evaluate_sheet
        receipt=self.receipt([self.ids[0],self.ids[1]])
        mapped=mapping(receipt,self.members)
        cells=dict(mapped["cells"],F3="=C1+C2")
        result=evaluate_sheet(cells,[],literal_lineage=unchanged_literal_lineage(mapped,cells))
        self.assertEqual(result["cells"]["F3"]["value"],"203.00000000")
        self.assertEqual({x["symbol"] for x in result["lineage"]["F3"]},{"ABC","XYZ"})
        cells["C1"]="1" # edited literal: no claim it came from original scan
        edited=evaluate_sheet(cells,[],literal_lineage=unchanged_literal_lineage(mapped,cells))
        self.assertNotIn("C1",edited["lineage"])
        self.assertEqual({x["symbol"] for x in edited["lineage"]["F3"]},{"XYZ"})
        self.assertEqual(edited["cells"]["F3"]["value"],"81")
        self.assertEqual(edited["cells"]["E2"]["value"],"Unavailable")

    def test_screener_ui_uses_exact_cursor_page_and_selected_ids(self):
        import json,shutil,subprocess
        if not shutil.which("node"):self.skipTest("Node required")
        from gb_backend.web.desk.research import SCAN_JS
        state=SCAN_JS[SCAN_JS.index("let scanDatasetSelected="):SCAN_JS.index("function clearScanHistory(")]
        handler=SCAN_JS[SCAN_JS.index("$('scanDatasetSave').onclick="):SCAN_JS.index("$('scanRun').onclick=")]
        receipt=self.receipt([self.ids[0]])
        fixture=dict(page=self.page,selected=self.ids[0],cursor=str(uuid4()),receipt=dict(report_id=receipt["report_id"],evidence_sha256=receipt["evidence_sha256"],scan_page_sha256=self.page["evidence_sha256"],selected_rows=1,live=False,execution_eligible=False))
        setup=r"""
const assert=require('node:assert/strict'),nodes=new Map(),calls=[];
const $=id=>{if(!nodes.has(id))nodes.set(id,{});return nodes.get(id);};
let epoch=1,scanRevision=1,scanPage=fixture.page,scanPageRequest={criteria:null,scan_id:'saved-scan-fixture'};
const api=async(path,body)=>{calls.push([path,body]);return fixture.receipt;};
const renderScanResults=()=>{};
"""
        checks=r"""
(async()=>{
 scanDatasetSelected.add(fixture.selected);scanDatasetCursor=fixture.cursor;scanDatasetRefresh();
 await $('scanDatasetSave').onclick();
 assert.deepEqual(calls[0],['/api/workspace/scans/snapshot',{criteria:null,scan_id:'saved-scan-fixture',
   after:fixture.cursor,expected_page_sha256:fixture.page.evidence_sha256,selected_ids:[fixture.selected]}]);
 assert.match($('scanDatasetStatus').textContent,/Private selected scan dataset saved/);
 assert.equal(scanDatasetSelected.size,0);
 scanDatasetReset();scanPage={...fixture.page,cutoff_day:'2025-01-03'};scanDatasetSelected.add(fixture.selected);
 assert.equal(scanDatasetReady(),false);
 await $('scanDatasetSave').onclick();assert.equal(calls.length,1);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run=subprocess.run(["node","-"],input="const fixture="+json.dumps(fixture)+";"+setup+state+handler+checks,text=True,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)

    def test_workbench_ui_requires_checked_lineage_for_every_literal(self):
        import json,shutil,subprocess
        if not shutil.which("node"):self.skipTest("Node required")
        from gb_backend.web.desk.lab_scan_dataset import JS
        from gb_backend.web.desk.lab_linked_highlights import JS as HIGHLIGHTS
        from gb_backend.ai.research_sheet import evaluate_sheet
        from gb_backend.ai.scan_result_snapshot import unchanged_literal_lineage
        receipt=self.receipt([self.ids[0]])
        mapped=mapping(receipt,self.members)
        checked=dict(evaluate_sheet(mapped["cells"],[],literal_lineage=unchanged_literal_lineage(mapped,mapped["cells"])),snapshot_mode=True,report_ids=[mapped["report_id"]])
        fixture=dict(members=self.members,items=[dict(report_id=receipt["report_id"],digest=receipt["evidence_sha256"],exchange="NSE",timeframe="scan_result",as_of="2025-01-03")],mapped=mapped,checked=checked)
        setup=r"""
const assert=require('node:assert/strict'),fields={},buttons={},calls=[];let epoch=1,changed=0;
function Option(text,value){return {text,value};}
const node=(tag,text='')=>({tag,textContent:text,value:'',children:[],isConnected:true,append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},setAttribute(k,v){if(k==='aria-label')fields[v]=this;}});
const dockButton=(name,fn)=>{const b={name,fn};buttons[name]=b;return b;};
const labTable=()=>{};const confirm=()=>true;const dockChange=()=>changed++;const dockPanelContext=(p,l)=>({members:l.members});
const api=async(path,body)=>{calls.push([path,body]);if(path.endsWith('/library'))return {private:true,items:fixture.items};
 if(path.endsWith('/dataset/scan'))return fixture.mapped;if(path.endsWith('/sheet/snapshot'))return fixture.checked;throw Error(path);};
"""
        checks=r"""
(async()=>{
 const host=node('div'),sheet={id:'sheet',tool:'sheet',cells:{},sheet_pins:[]};
 dockScanDatasetTransfer(host,{kind:'portfolio',members:fixture.members,panels:[sheet]});
 await buttons['Load selected scan datasets'].fn();
 fields['Saved selected scan dataset'].value=fixture.mapped.report_id;
 fields['Destination scan sheet'].value='sheet';
 await buttons['Preview exact scan mapping'].fn();
 await buttons['Map pinned scan rows to sheet'].fn();
 assert.deepEqual(sheet.cells,fixture.mapped.cells);assert.deepEqual(sheet.sheet_pins,[fixture.mapped.report_id]);assert.equal(changed,1);
 assert.equal(dockLinkedHighlightMatches(fixture.mapped,sheet,0,'scan',fixture.checked),true);
 // Missing verified provenance on any one mapped cell must not overwrite a sheet.
 await buttons['Preview exact scan mapping'].fn();
 delete fixture.checked.lineage.C1;
 assert.equal(dockLinkedHighlightMatches(fixture.mapped,sheet,0,'scan',fixture.checked),false);
 sheet.cells={A1:'KEEP'};
 assert.equal(dockLinkedHighlightMatches(fixture.mapped,sheet,0,'scan',fixture.checked),false);
 await buttons['Map pinned scan rows to sheet'].fn();
 assert.deepEqual(sheet.cells,{A1:'KEEP'});assert.equal(changed,1);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run=subprocess.run(["node","-"],input="const fixture="+json.dumps(fixture)+";"+setup+HIGHLIGHTS+JS+checks,text=True,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)
