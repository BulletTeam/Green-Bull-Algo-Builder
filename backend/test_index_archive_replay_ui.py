"""Owner Library retained-minute replay uses one frozen observed-close prefix."""
import subprocess
import unittest
from gb_backend.web.desk import index_archive_replay, research, lab_tools, option_term_compare
from gb_backend.web.desk_chart_view import CHART_JS


class IndexArchiveReplayUI(unittest.TestCase):
    def test_private_library_replay_steps_exports_reopens_and_fences_stale_reads(self):
        source=research.ANALYSIS_JS
        read=source[source.index("const labReceiptId="):source.index("$('labSave').onclick=")]
        library=source[source.index("async function refreshResearchLibrary("):source.index("$('labLibraryRefresh').onclick=")]
        clear=source[source.index("function clearLab("):source.index("function labPanel(")]
        canonical=lab_tools.JS[lab_tools.JS.index("function replayCanonicalJSON("):lab_tools.JS.index("async function replayCheckpoint(")]
        self.assertIn("indexReplayReset();",clear)
        self.assertIn('id="indexReplayImport"',research.INSTRUMENT_ANALYSIS_HTML)
        self.assertIn('id="indexArchiveReplay"',research.DETAIL_HTML)
        fixture=r"""
const assert=require('node:assert/strict'),{createHash,webcrypto}=require('node:crypto');
globalThis.crypto=webcrypto;
class Element {
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.tables=[];this.isConnected=true;this.open=false;this.value='';}
 append(...children){this.children.push(...children);}
 replaceChildren(...children){for(const c of this.children)c.isConnected=false;this.children=children;this.tables=[];}
 setAttribute(k,v){this[k]=String(v);}
 showModal(){this.open=true;}
 close(){this.open=false;this.onclose?.();}
}
const dom=new Map(),$=id=>{if(!dom.has(id))dom.set(id,new Element('div'));return dom.get(id);};
function node(tag,text){return new Element(tag,text);}
function dockButton(title,action){const b=node('button',title);b.onclick=action;return b;}
function labTable(host,headers,rows){if(rows.length)host.tables.push({headers,rows});}
const downloads=[];function dockDownload(name,data){downloads.push({name,data});}
function exportResearch(){}
function refreshResearchShares(){}
let epoch=1,labRequest=1,labLibraryRevision=0,visible=true;
const researchViewActive=()=>visible;
const calls=[],updates=[],charts=[];
class DeskCandleChart {
 constructor(host){this.host=host;charts.push(this);}
 update(payload){
  assert.equal(payload.interval_seconds,60);assert.equal(payload.stored_history,true);assert.equal(payload.chart.current,null);
  assert.ok(!Object.hasOwn(payload,'chart_research_archive'));assert.ok(!Object.hasOwn(payload,'calendar_study_input'));assert.ok(!Object.hasOwn(payload,'run_checkpoint'));
  const bars=deskDecodeBars(payload.chart.closed,60000);assert.equal(bars.length,payload.chart.closed.length);
  ActualDeskCandleChart.prototype.setResearchInput.call(this,payload,payload.chart,bars,60000);
  assert.equal(this.researchInput,null);
  updates.push({payload,bars});
 }
 dispose(){this.disposed=true;}
}
const sourceScope={exchange:'INDEX',symbol:'N50',source:'legacy_gb_spot',interval_seconds:60,
 scope_first_day:'2025-10-17',scope_last_day:'2025-10-21',window_days:5,archive_observations:2,retained_chart_observations:2,
 retained_chart_only:true,source_acquisition_available:false,observation_basis:'completed_minute_close_retrospective',
 first_observed_close_ms:1761018360000,last_observed_close_ms:1761018480000};
const base={open:'100',high:'101',low:'99',close:'100',calendar_known:true,
 calendar_digest:'7eee7e937493cfa37ee0f211b1aa9d6001eb9656423ee4c3111a8ed203d3da86',session_start_ms:1761018300000,session_end_ms:1761018480000};
const rows=[{...base,start_ms:1761018300000,close_ms:1761018360000,volume:null},
 {...base,start_ms:1761018420000,close_ms:1761018480000,volume:'0'}];
// Exact chart observations and source hash from the existing synthetic
// backend research_minutes + snapshot prepare fixture, minimal report wrapper.
const report={exchange:'INDEX',symbol:'N50',source:'legacy_gb_spot',timeframe:'intraday',window:5,
 snapshot_kind:'index_archive_snapshot_v1',snapshot_saveable:true,point_in_time_verified:false,live:false,execution_eligible:false,
 as_of:'2025-10-21T03:48:00+00:00',chart_minutes:rows,source_scope:sourceScope,
 source_snapshot_sha256:'70eada849edcedd2a661f5568ac0b48c9ed4b570b394299a22f65facfa1d0cfb',
 bars:[{day:'2025-10-21 09:15'},{day:'2025-10-21 09:17'}]};
const hash=x=>createHash('sha256').update(x).digest('hex');
const receiptOf=r=>({report_id:'11111111-2222-3333-4444-555555555555',created_at:'2026-12-31T05:30:00.123456+05:30',
 private:true,canonical_json:replayCanonicalJSON(r),evidence_sha256:hash(replayCanonicalJSON(r))});
let receipt,libraryItem,deny=false,pending=null,defer=false;
async function api(path,body){
 calls.push({path,body});
 if(path==='/api/workspace/research/library')return {private:true,items:[libraryItem]};
 assert.equal(path,'/api/workspace/research/read');assert.deepEqual(body,{report_id:receipt.report_id});
 if(deny)throw Error('not_found');
 if(defer)return new Promise(resolve=>pending=resolve);
 return structuredClone(receipt);
}
const fileOf=raw=>({size:Buffer.byteLength(raw),text:async()=>raw});
"""
        checks=r"""
(async()=>{
 receipt=receiptOf(report);libraryItem={report_id:receipt.report_id,created_at:receipt.created_at,digest:receipt.evidence_sha256,
  exchange:report.exchange,symbol:report.symbol,timeframe:report.timeframe,as_of:report.as_of};
 assert.equal(await indexReplayDigest({scope:sourceScope,rows}),report.source_snapshot_sha256);
 assert.equal(indexReplayReceiptClock('2026-12-31T00:00:00Z'),true);
 assert.equal(indexReplayReceiptClock('2026-12-31T05:30:00.123456+05:30'),true);
 assert.equal(indexReplayReceiptClock('2026-12-30T19:00:00-05:00'),true);
 assert.equal(indexReplayReceiptClock('2026-12-31T05:30:00'),false);
 assert.equal(indexReplayReceiptClock('2026-12-31T05:30:00+25:00'),false);
 assert.equal(indexReplayUTC('2026-12-31T05:30:00+05:30'),false); // source close must remain UTC

 await refreshResearchLibrary();
 const row=$('labLibrary').children[0],replay=row.children.find(x=>x.textContent==='Replay retained minutes');
 assert.ok(replay);await replay.onclick();
 assert.equal($('indexArchiveReplay').open,true);
 assert.deepEqual(calls.map(x=>x.path),['/api/workspace/research/library','/api/workspace/research/read']);
 assert.equal(indexReplayState.cursor,0);assert.equal(updates.at(-1).bars.length,1);
 assert.equal(updates.at(-1).bars[0].t,rows[0].start_ms);
 assert.equal($('indexReplayTable').tables[0].rows.length,1);
 assert.equal($('indexReplayTimeline').tables[0].rows.length,1);
 $('indexReplayPin').onclick();$('indexReplayNext').onclick();
 assert.equal(indexReplayState.cursor,1);assert.deepEqual(updates.at(-1).bars.map(b=>b.t),rows.map(x=>x.start_ms));
 assert.equal($('indexReplayTable').tables[0].rows.length,2);
 assert.equal($('indexReplayTimeline').tables[0].rows[1][1],2); // observed gap, no synthetic minute
 $('indexReplayPin').onclick();$('indexReplayPrev').onclick();
 assert.equal(updates.at(-1).bars.length,1);assert.equal($('indexReplayPins').tables[0].rows[1][1],null);
 assert.match($('indexReplayPins').tables[0].rows[1][2],/Later than cursor/);
 $('indexReplaySeek').value='1';$('indexReplaySeek').oninput();
 await $('indexReplayExport').onclick();
 assert.equal(downloads.length,1);const checkpoint=JSON.parse(downloads[0].data);
 assert.equal(checkpoint.checkpoint.cursor_close_ms,rows[1].close_ms);
 assert.deepEqual(checkpoint.checkpoint.pins,rows.map(x=>x.close_ms));
 assert.ok(!Object.hasOwn(checkpoint.checkpoint,'rows'));
 $('indexReplayClose').onclick();assert.equal(charts.at(-1).disposed,true);assert.equal(indexReplayState,null);
 $('indexReplayImport').files=[fileOf(downloads[0].data)];await $('indexReplayImport').onchange();
 assert.equal(indexReplayState.cursor,1);assert.deepEqual(indexReplayState.pins,rows.map(x=>x.close_ms));
 assert.equal(updates.at(-1).bars.length,2);
 // Tampered checkpoint, even with new digest, cannot nominate a missing minute.
 const changed={...checkpoint.checkpoint,cursor_close_ms:rows[0].close_ms+60000};
 const corrupt=replayCanonicalJSON({checkpoint:changed,checkpoint_sha256:await indexReplayDigest(changed)});
 $('indexReplayImport').files=[fileOf(corrupt)];await $('indexReplayImport').onchange();
 assert.equal(indexReplayState,null);assert.match($('labLibraryStatus').textContent,/outside retained observations/);
 // Even a recipient or foreign owner with a valid checkpoint needs owner read.
 deny=true;$('indexReplayImport').files=[fileOf(downloads[0].data)];await $('indexReplayImport').onchange();deny=false;
 assert.equal(indexReplayState,null);assert.match($('labLibraryStatus').textContent,/not_found/);
 // Full receipt and source digest mismatches never render.
 let previous=receipt;receipt={...receipt,canonical_json:replayCanonicalJSON({...report,chart_minutes:[rows[1]]})};
 await replay.onclick();assert.equal(indexReplayState,null);assert.match($('labLibraryStatus').textContent,/digest mismatch/);
 // Hash-valid outer wrapper with forged source digest still refused.
 receipt=receiptOf({...report,source_snapshot_sha256:'a'.repeat(64)});libraryItem={...libraryItem,digest:receipt.evidence_sha256};
 await refreshResearchLibrary();let button=$('labLibrary').children[0].children.find(x=>x.textContent==='Replay retained minutes');
 await button.onclick();assert.equal(indexReplayState,null);assert.match($('labLibraryStatus').textContent,/Retained source snapshot digest mismatch/);
 receipt=previous;libraryItem={...libraryItem,digest:receipt.evidence_sha256};await refreshResearchLibrary();
 button=$('labLibrary').children[0].children.find(x=>x.textContent==='Replay retained minutes');
 defer=true;const waiting=button.onclick();assert.ok(pending);labRequest++;indexReplayReset();pending(structuredClone(receipt));await waiting;defer=false;
 assert.equal(indexReplayState,null);assert.equal($('indexArchiveReplay').open,false);
 assert.ok(calls.every(x=>['/api/workspace/research/library','/api/workspace/research/read'].includes(x.path)));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        actual_chart=CHART_JS.replace("class DeskCandleChart {","class ActualDeskCandleChart {",1)
        result=subprocess.run(["node"],input=actual_chart+"\n"+fixture+canonical+read+library+index_archive_replay.JS+option_term_compare.JS+checks,
                              text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
