"""The four index selector is present and switches Chart context explicitly."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ChartIndexSelectorUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for chart navigation")
    def test_default_and_explicit_index_selection_never_leave_chart(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/quant_lab_shell.py").read_text()
        selection = src[src.index("function openQuantInstrument("):src.index("async function loadQuantInstrument(")]
        # The introduced helper is deliberately kept after openQuantInstrument,
        # so this exact source slice also works unchanged against the baseline.
        body = src[src.index("function openQuantChart("):src.index("$('#quantSwingOpen').onclick=")]
        style = src[src.index("function bindQuantChartStyle("):src.index("let quantChartStrategyRevision=")] if "function bindQuantChartStyle(" in src else ""
        fixture = r"""
const assert=require('node:assert/strict');
const nodes=new Map(),pages=[],provider=[],archive=[];
const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',textContent:'',children:[],replaceChildren(...x){this.children=x;}});return nodes.get(id);};
const h=(tag,attrs,...children)=>({tag,attrs,children});
const GB_HOME_INDEX_NAMES={N50:'NIFTY 50',BN:'BANK NIFTY',FIN:'FIN NIFTY',SEN:'SENSEX'};
let quantSelectedInstrument=null,quantInstrumentReport=null,quantInstrumentChart=null,quantInstrumentRev=0,quantChartRequest=0,gbQuantPage='home';
const quantIndexSnapshot=null,quantChartSourceModes=new Map(),quantSession={account:()=> 'owner'},quantPopup={viewport(){}};
const quantValidInstrument=item=>!!item&&['INDEX','NSE','BSE'].includes(item.exchange);
const showQuantPage=page=>{gbQuantPage=page;pages.push(page);};
const drawBinds=[];const quantMathDrawings={clear(){},bind(chart,id,current){drawBinds.push({chart,id,current});}};
const clearQuantChart=()=>{quantInstrumentChart=null;quantChartRequest++;quantMathDrawings.clear();};
const clearQuantInstrument=()=>{quantInstrumentRev++;quantInstrumentReport=null;clearQuantChart();};
const loadQuantInstrument=()=>{};
const openQuantProviderIndexChart=symbol=>{showQuantPage('mchart');provider.push(symbol);};
const openQuantIndexArchiveChart=symbol=>{showQuantPage('mchart');archive.push(symbol);};
class DeskCandleChart{constructor(host,options){assert.equal(options.displayStyles,true);assert.equal(options.liveRunTimeframes,undefined);}updateStored(data){this.bars=data.bars;}}
"""
        test = r"""
openQuantChart();
assert.deepEqual(quantSelectedInstrument,{exchange:'INDEX',symbol:'BN'});
assert.deepEqual(provider,['BN']);assert.equal(gbQuantPage,'mchart');
const select=$('#quantChartIndex');assert.equal(select.value,'BN');
function switchTo(symbol){select.value=symbol;select.onchange();}
switchTo('N50');assert.deepEqual(provider,['BN','N50']);assert.equal(gbQuantPage,'mchart');
switchTo('FIN');assert.deepEqual(archive,['FIN']);assert.equal($('#quantInstrumentTitle').textContent,'FIN NIFTY');
switchTo('SEN');assert.deepEqual(archive,['FIN','SEN']);assert.equal(gbQuantPage,'mchart');
assert.equal(pages.includes('stock'),false);
const before=quantInstrumentRev;
quantSelectedInstrument={exchange:'NSE',symbol:'TCS'};quantInstrumentReport={exchange:'NSE',symbol:'TCS',instrument:{id:'00000000-0000-0000-0000-000000000001'},bars:[{}]};
openQuantChart();assert.equal(select.value,'');assert.match($('#quantChartStatus').textContent,/NSE · TCS/);
assert.equal(drawBinds.length,1);assert.equal(drawBinds[0].id,quantInstrumentReport.instrument.id);assert.equal(drawBinds[0].current(),true);
switchTo('BN');assert.ok(quantInstrumentRev>before);assert.equal(quantInstrumentReport,null);
assert.deepEqual(quantSelectedInstrument,{exchange:'INDEX',symbol:'BN'});
assert.equal(drawBinds.length,1);assert.equal(drawBinds[0].current(),false);
const calls=provider.length;switchTo('UNKNOWN');assert.equal(provider.length,calls);assert.equal(select.value,'BN');
openQuantInstrument({exchange:'INDEX',symbol:'SEN'});assert.equal(gbQuantPage,'stock');
assert.equal($('#quantInstrumentTitle').textContent,'SENSEX');
"""
        result = subprocess.run(["node"], input=fixture+"\n"+selection+"\n"+style+"\n"+body+"\n"+test,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
        rendered, _ = quant_lab_preview_document()
        chart = rendered.split('id="t-mchart"',1)[1].split('</section>',1)[0]
        self.assertIn('id="quantChartIndex"',chart)
        for value, label in [('BN','Bank Nifty'),('N50','Nifty 50'),('FIN','Fin Nifty'),('SEN','Sensex')]:
            self.assertIn(f'<option value="{value}">{label}</option>',chart)
