"""Keyboard search shortcut works on Desk without stealing editable/modal focus."""
from pathlib import Path
import shutil
import subprocess
import unittest


class HeaderKeyboardShortcutUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for exact keyboard handler")
    def test_slash_focus_and_exact_keyboard_selection_fence(self):
        s=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        src=s[s.index("const quantSearch=(()=>{"):s.index("function quantInstrumentLink(")]
        fixture=r"""
const assert=require('node:assert/strict');
function el(tagName='DIV',attrs={}){return {tagName,id:attrs.id,children:[],attrs:{...attrs},hidden:false,isConnected:true,value:'',handlers:{},
 setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},append(...xs){this.children.push(...xs);},
 replaceChildren(){this.children=[];},closest(){return null;},addEventListener(type,fn){this.handlers[type]=fn;},
 querySelector(){return icon;},contains(){return false;},scrollIntoView(){},focus(){document.activeElement=this;this.handlers.focus?.();},
 blur(){document.activeElement=body;}};}
const icon=el(),input=el('INPUT'),heading=el('H2'),slot=el(),box=el(),body=el('BODY'),editor=el('INPUT'),select=el('SELECT');
const editable=el();editable.isContentEditable=true;
let dialog=false,owner='owner',gbQuantPage='home';
const events={},document={hidden:false,activeElement:body,addEventListener:(type,fn)=>events[type]=fn,querySelector:()=>dialog?{}:null};
const $=s=>({'#gs':input,'.gsearch':slot,'#gsr':box,'#quantInstrumentTitle':heading})[s]??null;
const h=(tag,attrs,...children)=>{const e=el(tag.toUpperCase(),attrs);e.append(...children.filter(Boolean));return e;};
const ic=()=>'',GB_HOME_INDEX_NAMES={N50:'NIFTY 50',BN:'BANK NIFTY',SEN:'SENSEX',FIN:'FIN NIFTY'};
const quantValidInstrument=r=>!!r&&['NSE','BSE'].includes(r.exchange);
const opened=[];
const quantSession={account:()=>owner,async request(path,payload){return {items:payload.exchange==='NSE'?[{symbol:'TCS',name:'Tata Consultancy',exchange:'NSE'}]:[]};}};
const openQuantInstrument=item=>{opened.push(item);gbQuantPage='stock';};
const timeout=setTimeout;global.setTimeout=(fn,ms)=>timeout(fn,0);
const settle=()=>new Promise(resolve=>timeout(resolve,10));
function slash(options={}){let prevented=false;events.keydown?.({key:'/',preventDefault(){prevented=true;},...options});return prevented;}
"""
        test=r"""
(async()=>{
 quantSearch.enable(true);
 assert.equal(slash(),true,'signed-in shortcut should focus search');
 assert.equal(document.activeElement,input);assert.equal(input.attrs['aria-keyshortcuts'],'/');
 for(const target of [editor,select,editable]){
  document.activeElement=target;assert.equal(slash(),false);assert.equal(document.activeElement,target);
 }
 document.activeElement=body;
 for(const options of [{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{isComposing:true},{defaultPrevented:true},{repeat:true}]){
  assert.equal(slash(options),false);assert.equal(document.activeElement,body);
 }
 dialog=true;assert.equal(slash(),false);dialog=false;
 document.hidden=true;assert.equal(slash(),false);document.hidden=false;
 quantSearch.enable(false);assert.equal(slash(),false);quantSearch.enable(true);
 owner=null;assert.equal(slash(),false);owner='owner';
 assert.equal(slash(),true);input.value='TCS';input.handlers.input();await settle();
 input.handlers.keydown({key:'Enter',preventDefault(){}});
 assert.equal(opened.length,1);assert.equal(opened[0].symbol,'TCS');assert.equal(document.activeElement,heading);
 // A pointer selection does not force keyboard heading focus.
 document.activeElement=input;input.value='TCS';input.handlers.input();await settle();
 const option=box.children[1].children[0];option.onclick();
 assert.equal(opened.length,2);assert.equal(document.activeElement,body);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(["node"],input=fixture+"\n"+src+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
        rendered,_=quant_lab_preview_document()
        self.assertIn('id="quantInstrumentTitle" tabindex="-1"',rendered)
