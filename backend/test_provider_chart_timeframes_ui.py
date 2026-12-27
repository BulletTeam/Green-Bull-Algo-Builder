"""Stored minute Chart timeframe switch uses exact local reviewed-grid aggregation."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ProviderChartTimeframeUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for chart timeframe controls")
    def test_stored_minute_timeframe_uses_existing_exact_aggregator(self):
        from gb_backend.web.desk_chart_view import CHART_JS
        chart_js=CHART_JS.replace("class DeskCandleChart {","class ActualDeskCandleChart {",1)
        src=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        src=src[src.index("async function openQuantProviderIndexChart("):src.index("function openQuantAnalysis(")]
        fixture=r"""
const assert=require('node:assert/strict');
let quantChartRequest=0,gbQuantPage='home',quantSelectedInstrument={exchange:'INDEX',symbol:'BN'},quantInstrumentChart=null;
let quantInstrumentReport=null;
const nodes=new Map(),pending=[];
function h(tag,attrs,...children){return {tag,attrs,children,value:attrs?.value,append(...x){this.children.push(...x);}};}
const $=id=>{if(id==='#quantChartStrategyItems')return null;if(!nodes.has(id))nodes.set(id,h('host',{}));return nodes.get(id);};
const showQuantPage=page=>gbQuantPage=page,clearQuantChart=()=>{quantChartRequest++;$('#quantChartPlot').children=[];quantInstrumentChart=null;};
const quantSession={request(path,payload){return new Promise(resolve=>pending.push({path,payload,resolve}));}};
const quantPopup={viewport(){}};
class DeskCandleChart{
 constructor(host){this.toolbar=h('toolbar',{});host.append(this.toolbar);}
 enableMinuteTimeframes(tf){ActualDeskCandleChart.prototype.enableMinuteTimeframes.call(this,tf);}
 update(r){this.masterMinutes=deskDecodeBars(r.chart.closed,60000);this.projectMinutes();}
 projectMinutes(){this.bars=aggregateDeskMinutes(this.masterMinutes,this.displayInterval||60);}
 setTimeframe(tf){return ActualDeskCandleChart.prototype.setTimeframe.call(this,tf);}
 stopLiveMotion(){} refreshIndicators(){} refreshResearch(){}
}
const start=Date.parse('2026-12-14T09:15:00+05:30');
const bar=t=>({start_ms:t,calendar_known:true,calendar_digest:'a'.repeat(64),session_start_ms:start,session_end_ms:start+375*60000,
 open:'10',high:'12',low:'9',close:'11',volume:'4'});
const receipt={symbol:'BN',exchange:'INDEX',source:'stored_upstox_provider_final',state:'stored_with_gaps',
 chart_minutes:[bar(start),bar(start+120000)],closed_minutes_expected:3,latest_ist:'2026-12-14T09:17:00+05:30',trade_day:'2026-12-14',
 live:false,execution_eligible:false};
function find(node,tag){if(node?.tag===tag)return node;for(const c of node?.children??[]){const x=find(c,tag);if(x)return x;}return null;}
"""
        test=r"""
(async()=>{
 let run=openQuantChart(),p=pending.shift();assert.ok(p);p.resolve(receipt);await run;
 const control=find($('#quantChartPlot'),'select');assert.ok(control,'missing stored-minute timeframe dropdown');
 assert.deepEqual(control.children.map(o=>Number(o.attrs.value)),[60,180,300,900,1800,3600]);
 assert.equal(quantInstrumentChart.bars.length,2);assert.equal(quantInstrumentChart.displayInterval,60);
 control.value='180';control.onchange();assert.equal(pending.length,0,'timeframe switch must remain local');
 assert.equal(quantInstrumentChart.bars.length,1);
 assert.equal(quantInstrumentChart.bars[0].observed,2);assert.equal(quantInstrumentChart.bars[0].expected,3);
 assert.equal(quantInstrumentChart.bars[0].coverageComplete,false);
 assert.match($('#quantChartStatus').textContent,/2\/3 closed Upstox minutes/);
 run=openQuantChart();p=pending.shift();p.resolve(receipt);await run;
 const newControl=find($('#quantChartPlot'),'select');assert.equal(newControl.value,'180');
 assert.equal(quantInstrumentChart.bars.length,1);assert.equal(quantInstrumentChart.masterMinutes.length,2);
 control.value='300';control.onchange();assert.equal(quantInstrumentChart.displayInterval,180,'detached control must not affect new chart');
 newControl.value='60';newControl.onchange();assert.equal(quantInstrumentChart.bars.length,2);
 assert.equal(pending.length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(["node"],input=chart_js+"\n"+fixture+"\n"+src+"\n"+test,
                              text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
