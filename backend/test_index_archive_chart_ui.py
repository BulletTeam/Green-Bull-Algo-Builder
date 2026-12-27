"""Chart Terminal retains index archive navigation without claiming live data."""
from pathlib import Path
import shutil
import subprocess
import unittest


class IndexArchiveChartUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact chart routing test")
    def test_all_index_archive_views_stay_in_chart_and_fence_stale_receipts(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/quant_lab_shell.py").read_text()
        src = src[src.index("async function openQuantProviderIndexChart("):src.index("function openQuantAnalysis(")]
        fixture = r"""
const assert=require('node:assert/strict');
let quantChartRequest=0,gbQuantPage='stock',quantSelectedInstrument={exchange:'INDEX',symbol:'SEN'};
let quantInstrumentReport=null,quantInstrumentChart=null;
const host={children:[],append(...x){this.children.push(...x);}},status={};
const $=id=>id==='#quantChartPlot'?host:status,h=(tag,attrs,text)=>({tag,attrs,text});
const GB_HOME_INDEX_NAMES={N50:'NIFTY 50',BN:'BANK NIFTY',SEN:'SENSEX',FIN:'FIN NIFTY'};
const rendered=[],pending=[],research=[];
const showQuantPage=page=>gbQuantPage=page;
const clearQuantChart=()=>{quantChartRequest++;host.children=[];quantInstrumentChart=null;};
const openQuantAnalysis=(item,frame)=>{research.push([item,frame]);gbQuantPage='quant-analysis';};
const quantSession={request(path,payload){return new Promise(resolve=>pending.push({path,payload,resolve}));}};
const quantPopup={viewport(){}};
class DeskCandleChart{
 constructor(host,options){assert.equal(options.displayStyles,true);assert.equal(options.liveRunTimeframes,undefined);}
 updateStored(r,frame){this.receipt=r;this.frame=frame;ActualDeskCandleChart.prototype.updateStored.call(this,r,frame);}
 update(r){this.bars=deskStoredPeriodRows(r.chart.closed,r.stored_period)||[];
  if(this.bars.length)rendered.push({r:this.receipt,frame:this.frame});}
 clearData(){this.bars=[];}
}
const row={day:'2026-12-21',period_start:'2026-12-21',period_end:'2026-12-22',
 coverage_state:'complete_reviewed_minutes',expected_minutes:375,source_bars:375,price_basis:'stored_index_spot',
 calendar_evidence_sha256:'a'.repeat(64),open:'10',high:'12',low:'9',close:'11',volume:null};
const receipt=(symbol,extras={})=>({exchange:'INDEX',symbol,instrument_key:symbol,source:'legacy_gb_spot',timeframe:'daily',
 window:120,chart_periods:[row],bars:[row],period_quality:{completed:1,current_period_excluded:true},
 status:'stored_history',live:false,execution_eligible:false,provider_verified:false,calendar_scope:'regular_reviewed_sessions_only',
 evidence_sha256:'b'.repeat(64),...extras});
const select=symbol=>{quantSelectedInstrument={exchange:'INDEX',symbol};return openQuantChart();};
const next=()=>{const p=pending.shift();assert.ok(p);return p;};
"""
        test = r"""
(async()=>{
 let action=select('SEN');assert.equal(gbQuantPage,'mchart');let p=next();
 assert.equal(p.path,'/api/workspace/research');assert.deepEqual(p.payload,{exchange:'INDEX',symbol:'SEN',timeframe:'daily',window:120});
 p.resolve(receipt('SEN'));await action;assert.equal(rendered.length,1);assert.equal(rendered[0].r.symbol,'SEN');
 assert.match(status.textContent,/archive.*Not live/i);assert.equal(research.length,0);
 action=select('FIN');p=next();const old=p;
 const current=select('SEN');p=next();old.resolve(receipt('FIN'));await action;
 assert.equal(rendered.length,1);p.resolve(receipt('SEN'));await current;assert.equal(rendered.length,2);
 for(const bad of [receipt('SEN',{instrument_key:'BN'}),receipt('SEN',{source:'wrong'}),receipt('SEN',{live:true}),
  receipt('SEN',{chart_periods:[{...row,source_bars:374}]}),
  receipt('SEN',{chart_periods:[{...row,period_end:'2026-12-23'}]})]){
  action=select('SEN');p=next();p.resolve(bad);await action;
  assert.equal(rendered.length,2);assert.match(status.textContent,/unavailable/i);
 }
 action=select('FIN');p=next();p.resolve(receipt('FIN',{chart_periods:[],bars:[],status:'no_proven_period'}));await action;
 assert.match(status.textContent,/No verified completed daily archive/);assert.equal(rendered.length,2);
 const researchButton=host.children.find(x=>x.text==='Open research analysis');assert.ok(researchButton);
 researchButton.attrs.on.click();assert.equal(gbQuantPage,'quant-analysis');assert.equal(research[0][0].symbol,'FIN');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        from gb_backend.web.desk_chart_view import CHART_JS
        actual_chart = CHART_JS.replace("class DeskCandleChart {", "class ActualDeskCandleChart {", 1)
        result = subprocess.run(["node"], input=actual_chart+"\n"+fixture+"\n"+src+"\n"+test,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
