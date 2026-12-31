"""Exact Chart source navigation persists explicit choice for the same session."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ChartSourcePersistenceUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for actual chart route handlers")
    def test_archive_mode_survives_reopen_but_not_owner_reset(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/quant_lab_shell.py").read_text()
        clear = src[src.index("function clearQuantChart("):src.index("function showQuantPage(")]
        selection = src[src.index("function selectQuantIndexInstrument("):src.index("async function loadQuantInstrument(")]
        body = src[src.index("async function openQuantProviderIndexChart("):src.index("function openQuantAnalysis(")]
        fixture = r"""
const assert=require('node:assert/strict');
let quantChartRequest=0,quantInstrumentRev=0,gbQuantPage='stock',quantSelectedInstrument={exchange:'INDEX',symbol:'BN'};
let quantInstrumentReport=null,quantInstrumentChart=null;
const quantIndexSnapshot=null,GB_HOME_INDEX_NAMES={N50:'NIFTY 50',BN:'BANK NIFTY',FIN:'FIN NIFTY',SEN:'SENSEX'};
const nodes=new Map(),pending=[];
function el(){return {children:[],value:'',replaceChildren(...x){this.children=x;},append(...x){this.children.push(...x);}};}
const $=id=>{if(id==='#quantChartStrategyItems')return null;if(!nodes.has(id))nodes.set(id,el());return nodes.get(id);};
const h=(tag,attrs,text)=>({tag,attrs,text});
const quantMathDrawings={clear(){},bind(){throw Error('Index scope must not bind equity drawings');}};
const quantPopup={viewport(){}},showQuantPage=page=>{gbQuantPage=page;};
let visionRefreshes=0;const quantBuilder={refreshChartContext(){assert.equal(quantInstrumentReport,null);visionRefreshes++;}};
const quantSession={request(path,payload){return new Promise(resolve=>pending.push({path,payload,resolve}));}};
const provider=symbol=>({symbol,exchange:'INDEX',source:'stored_upstox_provider_final',state:'provider_minutes_unavailable',
 chart_minutes:[],live:false,execution_eligible:false});
const daily=symbol=>({symbol,exchange:'INDEX',instrument_key:symbol,source:'legacy_gb_spot',timeframe:'daily',window:120,
 chart_periods:[],period_quality:{current_period_excluded:true},status:'no_proven_period',live:false,execution_eligible:false,
 provider_verified:false,calendar_scope:'regular_reviewed_sessions_only',evidence_sha256:'a'.repeat(64)});
const next=(path,symbol)=>{const p=pending.shift();assert.ok(p);assert.equal(p.path,path);assert.equal(p.payload.symbol,symbol);return p;};
const button=label=>$('#quantChartPlot').children.find(x=>x.text===label);
const minutePath='/api/workspace/charts/index-provider-minutes',archivePath='/api/workspace/research';
"""
        test = r"""
(async()=>{
 let action=openQuantChart(),p=next(minutePath,'BN');p.resolve(provider('BN'));await action;
 action=button('Open stored archive chart').attrs.on.click();p=next(archivePath,'BN');p.resolve(daily('BN'));await action;
 // Equivalent chart disposal/reopen on navigation or same-owner app resume.
 clearQuantChart();gbQuantPage='home';action=openQuantChart();p=next(archivePath,'BN');p.resolve(daily('BN'));await action;
 selectQuantIndexInstrument('N50');action=openQuantChart();p=next(minutePath,'N50');p.resolve(provider('N50'));await action;
 selectQuantIndexInstrument('BN');action=openQuantChart();p=next(archivePath,'BN');p.resolve(daily('BN'));await action;
 action=button('Open stored provider minutes').attrs.on.click();p=next(minutePath,'BN');p.resolve(provider('BN'));await action;
 clearQuantChart();action=openQuantChart();p=next(minutePath,'BN');p.resolve(provider('BN'));await action;
 action=button('Open stored archive chart').attrs.on.click();p=next(archivePath,'BN');p.resolve(daily('BN'));await action;
 // Real owner-clear helper invalidates both prior selection and source choice.
 const priorRefreshes=visionRefreshes;clearQuantInstrument(true);assert.equal(quantSelectedInstrument,null);
 assert.equal(visionRefreshes,priorRefreshes+1);
 action=openQuantChart();p=next(minutePath,'BN');p.resolve(provider('BN'));await action;
 assert.equal(pending.length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(["node"], input=fixture+"\n"+clear+"\n"+selection+"\n"+body+"\n"+test,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
