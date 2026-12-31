"""Retained historical cutoff navigation, ordinary renderer and no network."""
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(shutil.which("node"), "Node required")
class ScanCutoffTimelineTests(TestCase):
    def test_same_identity_retained_rows_stale_owner_and_exact_condition_drilldown(self):
        src=(Path(__file__).parent/"gb_backend/web/desk/research.py").read_text()
        actual=src[src.index("function scanRowCurrent("):src.index("function renderScanResults(")]
        state=src[src.index("let scanTimelineOpen=null;"):src.index("const SCAN_HISTORY_PREVIOUS_LIMIT")]
        fixture=r"""
const assert=require('node:assert/strict');
const fields=new Map(),tables=[];
function node(tag,text=''){return {tag,textContent:text,children:[],append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},setAttribute(){},open:false,showModal(){this.open=true},close(){this.open=false}};}
const $=id=>{if(!fields.has(id))fields.set(id,node(id));return fields.get(id)};
const scanButton=(label,onclick)=>({...node('button',label),onclick});
const labTable=(host,columns,rows)=>{const t={columns,rows};tables.push(t);host.append(t)};
const scanOperandText=o=>o?.field??o?.number??'Unavailable';
const SCAN_RECEIPT_HASH=/^[a-f0-9]{64}$/;
const hash=n=>String(n).repeat(64),id='00000000-0000-0000-0000-000000000001';
const day=(cutoff,state,price,digest)=>{const row={instrument_id:id,exchange:'NSE',symbol:'EXACT',state,observations:state==='unknown'?0:2,
 day:state==='unknown'?null:cutoff,fetched_at:state==='unknown'?null:cutoff+'T10:00:00+05:30',close:price,volume:'8',change_pct:null,observation_sha256:hash(digest),
 conditions:state==='unknown'?[]:[{path:[0],left:price,right:'100',left_operand:{field:'close'},right_operand:{number:'100'},op:'gt',matched:state==='match'}],
 transition:{state:state==='match'?'new_observation_match':state,prior_state:'no_match',prior_conditions:[]}};
 return {cutoff_day:cutoff,evidence_sha256:hash(digest+3),items:[row,{...row,instrument_id:'00000000-0000-0000-0000-000000000002',symbol:'OTHER'}]};};
const d1=day('2026-12-01','no_match','99',1),d2=day('2026-12-02','match','101',2),d3=day('2026-12-03','unknown',null,3);
const history={window_start:d1.cutoff_day,window_end:d3.cutoff_day,evidence_sha256:hash(9),days:[d1,d2,d3]};
let epoch=1,scanPageEpoch=1,scanHistoryEpoch=1,scanHistoryRev=1,scanHistoryRequest={},scanHistory=history,scanPage=d2;
function showScanHistoryDay(){scanTimelineReset();scanPage=scanHistory.days.find(d=>d.cutoff_day===$('scanHistoryDay').value);}
"""
        checks=r"""
const row=d2.items[0];
assert.equal(renderScanTimeline(d2,row,1),true);assert.equal($('labDetail').open,true);
assert.match($('labDetailTitle').textContent,/NSE EXACT.*retained cutoff history/);
const table=tables.at(-1);assert.deepEqual(table.rows.map(r=>[r[0],r[1],r[5]]),[
 ['2026-12-01','no match','99'],['2026-12-02','match','101'],['2026-12-03','unknown',null]]);
assert.deepEqual(table.rows.map(r=>r[10]),[d1.evidence_sha256,d2.evidence_sha256,d3.evidence_sha256]);
const witness=scanTimelineOpen;
assert.equal(scanTimelineSelect(witness,{...witness.entries[0]}),false);
const buttons=$('labDetailBody').children.at(-1).children;
assert.equal(buttons[0].onclick(),true);assert.equal(scanPage,d1);assert.equal(scanTimelineOpen,null);
assert.match($('labDetailTitle').textContent,/no_match.*retained cutoff 2026-12-01/);
assert.equal(tables.at(-2).rows[0][2],'99');
assert.equal(buttons[1].onclick(),false);assert.equal(scanPage,d1);
scanPage=d2;assert.equal(renderScanTimeline(d2,row,1),true);
const stale=scanTimelineOpen;epoch=2;assert.equal(scanTimelineSelect(stale,stale.entries[0]),false);
scanTimelineReset();assert.equal($('labDetail').open,false);assert.equal(renderScanTimeline(d2,row,1),false);
epoch=1;assert.equal(renderScanTimeline(d2,row,1),true);
const replaced=scanTimelineOpen;scanHistory={...history};
assert.equal(scanTimelineSelect(replaced,replaced.entries[0]),false);
scanTimelineReset();scanHistory=history;assert.equal(renderScanTimeline(d2,{...row},1),false);
assert.equal(scanTimelineFor({...history,days:[d1,d2,{...d3,items:[d3.items[1]]}]},d2,row),null);
assert.equal(scanTimelineFor({...history,days:[d1,d2,{...d3,items:[{...d3.items[0],symbol:'FOREIGN'}]}]},d2,row),null);
assert.equal(scanTimelineFor({...history,days:[d1,d2,{...d3,items:[d3.items[0],d3.items[0]]}]},d2,row),null);
"""
        result=subprocess.run(["node","-"],input=fixture+state+actual+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("Instrument (current)",src)
        self.assertIn("Research (latest)",src)
        self.assertIn("Instrument cutoff history",src)
