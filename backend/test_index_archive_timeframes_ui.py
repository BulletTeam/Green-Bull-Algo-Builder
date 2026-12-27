"""Index archive timeframe selector uses exact completed-period server evidence."""
from pathlib import Path
import shutil
import subprocess
import unittest


class IndexArchiveTimeframeUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact period navigation")
    def test_archive_daily_weekly_monthly_use_exact_existing_renderer(self):
        from gb_backend.web.desk_chart_view import CHART_JS
        chart_js=CHART_JS.replace("class DeskCandleChart {","class ActualDeskCandleChart {",1)
        s=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        src=s[s.index("async function openQuantProviderIndexChart("):s.index("function openQuantAnalysis(")]
        fixture=r"""
const assert=require('node:assert/strict');
let quantChartRequest=0,gbQuantPage='home',quantSelectedInstrument={exchange:'INDEX',symbol:'FIN'},quantInstrumentChart=null;
let quantInstrumentReport=null;
const nodes=new Map(),pending=[],rendered=[],research=[];
function h(tag,attrs,...children){return {tag,attrs,children,value:attrs?.value,append(...x){this.children.push(...x);}};}
const $=id=>{if(id==='#quantChartStrategyItems')return null;if(!nodes.has(id))nodes.set(id,h('host',{}));return nodes.get(id);};
const showQuantPage=page=>gbQuantPage=page,clearQuantChart=()=>{quantChartRequest++;$('#quantChartPlot').children=[];quantInstrumentChart=null;};
const quantSession={request(path,body){return new Promise(resolve=>pending.push({path,body,resolve}));}};
const quantPopup={viewport(){}},openQuantAnalysis=(item,frame)=>research.push([item,frame]);
class DeskCandleChart{
 updateStored(r,frame){this.receipt=r;this.frame=frame;ActualDeskCandleChart.prototype.updateStored.call(this,r,frame);}
 update(r){this.bars=deskStoredPeriodRows(r.chart.closed,r.stored_period)||[];if(this.bars.length)rendered.push(this.frame);}
 clearData(){this.bars=[];}
}
const common={open:'10',high:'12',low:'9',close:'11',volume:null,price_basis:'stored_index_spot',calendar_evidence_sha256:'a'.repeat(64)};
const daily={...common,day:'2026-12-21',period_start:'2026-12-21',period_end:'2026-12-22',coverage_state:'complete_reviewed_minutes',
 expected_minutes:375,source_bars:375};
const weekly={...common,day:'2026-12-18',period_start:'2026-12-14',period_end:'2026-12-21',coverage_state:'complete_reviewed_sessions',
 expected_sessions:5,source_bars:5,observation_evidence_sha256:'b'.repeat(64)};
const monthly={...weekly,day:'2026-11-30',period_start:'2026-11-01',period_end:'2026-12-01',expected_sessions:20,source_bars:20};
const receipt=(frame,rows)=>({exchange:'INDEX',symbol:'FIN',instrument_key:'FIN',source:'legacy_gb_spot',timeframe:frame,window:120,
 chart_periods:rows,period_quality:{current_period_excluded:true},status:rows.length?'stored_history':'no_proven_period',live:false,
 execution_eligible:false,provider_verified:false,calendar_scope:'regular_reviewed_sessions_only',evidence_sha256:'c'.repeat(64)});
function find(n,tag){if(n?.tag===tag)return n;for(const c of n?.children??[]){const x=find(c,tag);if(x)return x;}return null;}
const selector=()=>find($('#quantChartPlot'),'select');
const next=frame=>{const p=pending.shift();assert.ok(p);assert.equal(p.path,'/api/workspace/research');assert.equal(p.body.timeframe,frame);return p;};
"""
        test=r"""
(async()=>{
 let action=openQuantChart(),p=next('daily');p.resolve(receipt('daily',[daily]));await action;
 const first=selector();assert.ok(first,'archive timeframe selector missing');
 assert.deepEqual(first.children.map(o=>o.attrs.value),['daily','weekly','monthly']);
 assert.deepEqual(rendered,['daily']);
 first.value='weekly';action=first.onchange();p=next('weekly');p.resolve(receipt('weekly',[weekly]));await action;
 assert.deepEqual(rendered,['daily','weekly']);assert.equal(selector().value,'weekly');
 assert.match($('#quantChartStatus').textContent,/weekly archive periods.*Not live/);
 const second=selector();second.value='monthly';action=second.onchange();p=next('monthly');
 first.value='daily';first.onchange();assert.equal(pending.length,0);
 p.resolve(receipt('monthly',[monthly]));await action;assert.deepEqual(rendered,['daily','weekly','monthly']);
 const researchButton=$('#quantChartPlot').children.find(x=>x.children?.[0]==='Open research analysis');researchButton.attrs.on.click();
 assert.equal(research[0][1],'monthly');
 action=openQuantChart();p=next('monthly');p.resolve(receipt('monthly',[{...monthly,source_bars:19}]));await action;
 assert.equal(rendered.length,3);assert.match($('#quantChartStatus').textContent,/unavailable/i);
 selector().value='weekly';action=selector().onchange();p=next('weekly');
 p.resolve(receipt('weekly',[{...weekly,observation_evidence_sha256:'invalid'}]));await action;
 assert.equal(rendered.length,3);assert.match($('#quantChartStatus').textContent,/unavailable/i);
 selector().value='daily';action=selector().onchange();p=next('daily');p.resolve(receipt('daily',[]));await action;
 assert.match($('#quantChartStatus').textContent,/No verified completed daily archive/);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(["node"],input=chart_js+"\n"+fixture+"\n"+src+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
