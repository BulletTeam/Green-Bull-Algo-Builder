"""Actual configured alert UI must lock freshly rendered toggles during pending Paper list."""
import pathlib
import subprocess
import unittest

class RetainedAlertToggleBusyTest(unittest.TestCase):
    def test_fresh_weekly_toggle_locked_until_actual_pending_load_finishes(self):
        path = pathlib.Path(__file__).resolve().parent / "gb_backend/web/desk/configured_alerts.py"
        source = path.read_text(encoding="utf-8").split('JS=r"""', 1)[1].split('"""', 1)[0]
        harness = r"""
(async()=>{
 const assert=(value,message)=>{if(!value)throw Error(message)};
 function element(tag='div'){
  return {tag,disabled:false,textContent:'',style:{},value:'',children:[],open:true,
   append(...nodes){this.children.push(...nodes)},replaceChildren(...nodes){this.children=nodes},
   querySelectorAll(tag){return this.children.flatMap(n=>[...(n.tag===tag?[n]:[]),...n.querySelectorAll(tag)])},
   addEventListener(){},reset(){}};
 }
 const ids={quantConfiguredAlerts:element(),quantConfiguredAlertRows:element(),quantConfiguredAlertStatus:element(),quantConfiguredAlertRefresh:element('button'),quantAlertOperands:element()};
 const form=element(),paper=element(),fieldset=element(),paperFieldset=element();
 form.querySelector=()=>fieldset;paper.querySelector=()=>paperFieldset;
 form.elements={timeframe:{value:'weekly'},field:{value:'close',options:[{value:'close'}],selectedOptions:[{disabled:false}]}};
 let option=element('option');option.value='';const runSelect=element('select');runSelect.children=[option];Object.defineProperty(runSelect,'options',{get(){return this.children}});paper.elements={run_id:runSelect};
 ids.quantConfiguredAlertForm=form;ids.quantPaperAlertForm=paper;
 globalThis.document={getElementById(id){return ids[id]},createElement:element};
 globalThis.Option=function(label,val){const a=element('option');a.textContent=label;a.value=val;return a};
 globalThis.AbortController=class {constructor(){this.signal={}}abort(){}};
 const rule={scan_id:'12345678-1234-1234-1234-123456789abc',digest:'a'.repeat(64),name:'Weekly threshold',enabled:true,revision:1,criteria:{timeframe:'weekly',exchange:'NSE',symbols:['TEST'],filters:[]},latest:null,positive_receipt:null};
 const calls=[];let runResolve;
 globalThis.quantSession={account:()=> 'owner',request:async(path,body)=>{
  calls.push({path,body});
  if(path==='/api/workspace/alerts/rules')return {live:false,execution_eligible:false,items:[{...rule}]};
  if(path==='/api/workspace/trading/runs')return new Promise(resolve=>{runResolve=resolve});
  if(path==='/api/workspace/scans/alerts/set'){rule.enabled=body.enabled;return {...body}}
  throw Error('unknown route')
 }};
 const flush=async()=>{for(let n=0;n<8;n++)await Promise.resolve()};
 const app=new Function(source+';return quantConfiguredAlerts;')();app.show('alerts');await flush();
 const rows=ids.quantConfiguredAlertRows,button=rows.querySelectorAll('button')[0];
 assert(button&&button.textContent==='Disable rule','weekly rule rendered before Paper list response '+ids.quantConfiguredAlertStatus.textContent+JSON.stringify(calls));
 assert(button.disabled===true,'fresh toggle must be visibly disabled while Paper list is pending');
 assert(fieldset.disabled&&ids.quantConfiguredAlertRefresh.disabled,'busy form and refresh locked');
 button.onclick();await flush();assert(!calls.some(r=>r.path.endsWith('/alerts/set')),'no mutation while busy');
 runResolve({live_orders_enabled:false,items:[]});await flush();assert(button.disabled===false,'toggle unlocked after actual fetch finishes');
 const mutation=button.onclick();await flush();const writes=calls.filter(r=>r.path.endsWith('/alerts/set'));
 assert(writes.length===1&&writes[0].body.scan_id===rule.scan_id&&writes[0].body.digest===rule.digest&&writes[0].body.enabled===false,'exact disable mutation once');
 const refreshed=rows.querySelectorAll('button')[0];assert(refreshed&&refreshed.textContent==='Enable rule'&&refreshed.disabled,'fresh post-mutation toggle also locked');
 runResolve({live_orders_enabled:false,items:[]});await mutation;assert(!refreshed.disabled,'post-mutation unlock');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(["node", "-e", "const source="+__import__("json").dumps(source)+";"+harness], check=True, capture_output=True, text=True)
