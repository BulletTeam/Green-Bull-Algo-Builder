"""Index archive range chooses only server-supported completed observation windows."""
from pathlib import Path
import shutil
import subprocess
import unittest


class IndexArchiveRangeUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact range controls")
    def test_archive_range_is_bound_to_returned_window_and_research_link(self):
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
const quantPopup={viewport(){}},openQuantAnalysis=(...args)=>research.push(args);
class DeskCandleChart{updateStored(r,frame){this.bars=r.chart_periods;rendered.push([frame,r.window]);}}
const common={open:'10',high:'12',low:'9',close:'11',volume:null,price_basis:'stored_index_spot',calendar_evidence_sha256:'a'.repeat(64)};
const daily={...common,day:'2026-12-21',period_start:'2026-12-21',period_end:'2026-12-22',coverage_state:'complete_reviewed_minutes',expected_minutes:375,source_bars:375};
const weekly={...common,day:'2026-12-18',period_start:'2026-12-14',period_end:'2026-12-21',coverage_state:'complete_reviewed_sessions',
 expected_sessions:5,source_bars:5,observation_evidence_sha256:'b'.repeat(64)};
const receipt=(frame,window,rows)=>({exchange:'INDEX',symbol:'FIN',instrument_key:'FIN',source:'legacy_gb_spot',timeframe:frame,window,
 chart_periods:rows,period_quality:{current_period_excluded:true},status:'stored_history',live:false,execution_eligible:false,provider_verified:false,
 calendar_scope:'regular_reviewed_sessions_only',evidence_sha256:'c'.repeat(64)});
function find(n,label){if(n?.attrs?.['aria-label']===label)return n;for(const c of n?.children??[]){const x=find(c,label);if(x)return x;}return null;}
const range=()=>find($('#quantChartPlot'),'Stored archive chart range');
const frame=()=>find($('#quantChartPlot'),'Stored archive chart timeframe');
const next=(f,w)=>{const p=pending.shift();assert.ok(p);assert.equal(p.path,'/api/workspace/research');assert.equal(p.body.timeframe,f);assert.equal(p.body.window,w);return p;};
"""
        test=r"""
(async()=>{
 let action=openQuantChart(),p=next('daily',120);p.resolve(receipt('daily',120,[daily]));await action;
 const first=range();assert.ok(first,'Archive range selector missing');
 assert.deepEqual(first.children.map(o=>String(o.attrs.value)),['20','60','120']);
 first.value='20';action=first.onchange();p=next('daily',20);p.resolve(receipt('daily',20,[daily]));await action;
 assert.equal(range().value,'20');assert.deepEqual(rendered.at(-1),['daily',20]);
 first.value='60';first.onchange();assert.equal(pending.length,0);
 frame().value='weekly';action=frame().onchange();p=next('weekly',120);p.resolve(receipt('weekly',120,[weekly]));await action;
 range().value='60';action=range().onchange();p=next('weekly',60);p.resolve(receipt('weekly',60,[weekly]));await action;
 frame().value='daily';action=frame().onchange();p=next('daily',20);p.resolve(receipt('daily',20,[daily]));await action;
 assert.equal(range().value,'20');
 const researchButton=$('#quantChartPlot').children.find(x=>x.children?.[0]==='Open research analysis');researchButton.attrs.on.click();
 assert.deepEqual(research[0],[{exchange:'INDEX',symbol:'FIN'},'daily',20]);
 const previous=rendered.length;
 action=openQuantChart();p=next('daily',20);p.resolve(receipt('daily',60,[daily]));await action;
 assert.equal(rendered.length,previous);assert.match($('#quantChartStatus').textContent,/unavailable/i);
 action=openQuantChart();p=next('daily',20);p.resolve(receipt('daily',20,Array.from({length:21},()=>daily)));await action;
 assert.equal(rendered.length,previous);assert.match($('#quantChartStatus').textContent,/unavailable/i);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(["node"],input=fixture+"\n"+src+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node required for actual Research selection forwarding")
    def test_actual_research_handler_preserves_selected_archive_window(self):
        s=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        analyze=s[s.index("  analyze({symbol,exchange},frame,periodWindow){"):s.index("  fundamentals(item){")]
        route=s[s.index("function openQuantAnalysis("):s.index("$('#quantChartOpen').onclick=")]
        fixture=r"""
const assert=require('node:assert/strict'),nodes=new Map(),submitted=[];
const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',requestSubmit(){submitted.push([$ ('labExchange').value,$('labSymbol').value,$('labTimeframe').value,$('labWindow').value]);}});return nodes.get(id);};
const labSourceControls=()=>{},labWindowControls=()=>$('labWindow').value='120';
const quantValidInstrument=item=>!!item,showQuantPage=()=>{};
""".replace("$ ('labExchange')","$('labExchange')")
        test=r"""
openQuantAnalysis({exchange:'INDEX',symbol:'SEN'},'monthly',20);
openQuantAnalysis({exchange:'INDEX',symbol:'SEN'},'daily');
openQuantAnalysis({exchange:'INDEX',symbol:'SEN'},'weekly',999);
assert.deepEqual(submitted,[['INDEX','SEN','monthly','20'],['INDEX','SEN','daily','120'],['INDEX','SEN','weekly','120']]);
"""
        result=subprocess.run(["node"],input=fixture+"\nconst quantResearch={"+analyze+"};\n"+route+test,
                              text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
