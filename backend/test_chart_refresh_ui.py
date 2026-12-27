"""Refresh the exact stored index source without leaving Advanced Charts."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ChartRefreshUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node required')
    def test_retry_preserves_selected_source_frame_range_and_fences_old_controls(self):
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        body=src[src.index('async function openQuantProviderIndexChart('):src.index('function openQuantAnalysis(')]
        js=r"""
const assert=require('node:assert/strict');
let quantChartRequest=0,gbQuantPage='mchart',quantSelectedInstrument={exchange:'INDEX',symbol:'FIN'},quantInstrumentChart=null,quantInstrumentReport=null;
const nodes=new Map(),pending=[];
function h(tag,attrs,...children){return {tag,attrs,children,value:attrs?.value,disabled:!!attrs?.disabled,
 append(...x){this.children.push(...x);}};}
const $=id=>{if(id==='#quantChartStrategyItems')return null;if(!nodes.has(id))nodes.set(id,h('host',{}));return nodes.get(id);};
const showQuantPage=p=>gbQuantPage=p,clearQuantChart=()=>{quantChartRequest++;$('#quantChartPlot').children=[];quantInstrumentChart=null;};
const quantSession={request(path,payload){return new Promise(resolve=>pending.push({path,payload,resolve}));}};
const next=(path,payload)=>{const p=pending.shift();assert.ok(p);assert.equal(p.path,path);assert.deepEqual(p.payload,payload);return p;};
const refresh=()=>$('#quantChartPlot').children.find(x=>x.tag==='button'&&x.children[0]==='Refresh stored chart');
const provider='/api/workspace/charts/index-provider-minutes',archive='/api/workspace/research';
const emptyArchive=()=>({symbol:'FIN',exchange:'INDEX',instrument_key:'FIN',source:'legacy_gb_spot',timeframe:'weekly',window:60,
 live:false,execution_eligible:false,provider_verified:false,calendar_scope:'regular_reviewed_sessions_only',
 period_quality:{current_period_excluded:true},evidence_sha256:'a'.repeat(64),chart_periods:[],status:'no_proven_period'});
const emptyMinute=()=>({symbol:'BN',exchange:'INDEX',source:'stored_upstox_provider_final',
 live:false,execution_eligible:false,state:'provider_minutes_unavailable',chart_minutes:[]});
"""
        scenario=r"""
(async()=>{
 const payload={exchange:'INDEX',symbol:'FIN',timeframe:'weekly',window:60};
 let run=openQuantIndexArchiveChart('FIN','weekly',60),p=next(archive,payload);
 let button=refresh();assert.ok(button,'missing refresh control');assert.equal(button.disabled,true);
 button.attrs.on.click();assert.equal(pending.length,0);
 p.resolve(emptyArchive());await run;assert.equal(button.disabled,false);
 run=button.attrs.on.click();p=next(archive,payload);
 let newButton=refresh();assert.equal(newButton.disabled,true);
 button.attrs.on.click();assert.equal(pending.length,0);
 p.resolve(null);await run;assert.equal(newButton.disabled,false);
 assert.match($('#quantChartStatus').textContent,/unavailable/i);
 quantSelectedInstrument={exchange:'INDEX',symbol:'BN'};
 run=openQuantChart();p=next(provider,{symbol:'BN'});
 newButton.attrs.on.click();assert.equal(pending.length,0);
 p.resolve(emptyMinute());await run;
 const minuteButton=refresh();assert.equal(minuteButton.disabled,false);
 run=minuteButton.attrs.on.click();p=next(provider,{symbol:'BN'});
 const staleRefresh=refresh();gbQuantPage='home';clearQuantChart();
 p.resolve(emptyMinute());await run;assert.equal(staleRefresh.disabled,true);
 assert.equal(pending.length,0);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        run=subprocess.run(['node'],input=js+'\n'+body+'\n'+scenario,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
