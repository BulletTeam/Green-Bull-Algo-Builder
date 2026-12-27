"""Fixed Desk navigation participates in browser Back/Forward without private IDs."""
from pathlib import Path
import shutil
import subprocess
import unittest


class QuantPageHistoryUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for real navigation handler")
    def test_history_restores_pages_without_duplicate_entries_or_private_context(self):
        s=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        src=s[s.index("const quantNavigation=(()=>{"):s.index("const quantLibrary=(()=>{")]
        fixture=r"""
const assert=require('node:assert/strict');
const keys=['home','scan','stock','mchart','intel','fund','quant-labs','quant-analysis','sai','quant-builder','res','pre','paper','pf','pfa','alerts','data','profile','settings'];
const quantPages=Object.fromEntries(keys.map((page,i)=>[page,[page,page,'icon']]));
const nodes=new Map(),events={};
function node(){return {children:[],attrs:{},classList:{toggle(){}},isConnected:true,dataset:{},hidden:false,open:false,
 setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},prepend(){},append(...x){this.children.push(...x);},
 replaceChildren(...x){this.children=x;},querySelector(){return null;},querySelectorAll(){return [];},addEventListener(){},
 focus(){},close(){this.open=false;},showModal(){this.open=true;},getBoundingClientRect(){return {left:0,right:20,top:0,bottom:20};}};}
const $=s=>{if(!nodes.has(s))nodes.set(s,node());return nodes.get(s);};
const h=(tag,attrs,...children)=>Object.assign(node(),{attrs,children}),ic=()=>'',document={body:node()};
const stack=[null];let position=0,pushes=0,replaces=0;
const history={get state(){return stack[position];},pushState(state){stack.splice(position+1);stack.push(structuredClone(state));position++;pushes++;},
 replaceState(state){stack[position]=structuredClone(state);replaces++;},
 back(){if(position>0){position--;events.popstate?.({state:stack[position]});}},
 forward(){if(position+1<stack.length){position++;events.popstate?.({state:stack[position]});}}};
const window={history,addEventListener:(type,fn)=>events[type]=fn,matchMedia:()=>({matches:true,addEventListener(){}})};
let gbQuantPage='home',quantSelectedInstrument=null,quantHomeDirty=false;
const quantSearch={enable(){}},bootQuantShell=()=>{};
const showQuantPage=page=>{gbQuantPage=page;quantNavigation.show(page);};
const openQuantChart=()=>showQuantPage('mchart'),openQuantInstrument=()=>showQuantPage('stock');
"""
        test=r"""
quantNavigation.enable(true);showQuantPage('home');
assert.equal(replaces,1,'first visible page must seed same-document history');
$('#quantNavscan').onclick();$('#quantNavmchart').onclick();
assert.equal(gbQuantPage,'mchart');assert.equal(pushes,2);
showQuantPage('mchart');assert.equal(pushes,2,'same page must not duplicate entry');
history.back();assert.equal(gbQuantPage,'scan');assert.equal(pushes,2);
history.forward();assert.equal(gbQuantPage,'mchart');assert.equal(pushes,2);
quantNavigation.enable(false);quantNavigation.enable(true);showQuantPage('mchart');
assert.equal(pushes,2,'same-owner resume must not create a history entry');
quantSelectedInstrument={exchange:'NSE',symbol:'TCS'};showQuantPage('stock');showQuantPage('pre');
assert.equal(pushes,4);
assert.ok(!JSON.stringify(stack).includes('TCS'),'private selection must not be put in history state');
quantSelectedInstrument=null;history.back();assert.equal(gbQuantPage,'home','missing contextual selection falls back safely');
assert.equal(pushes,4,'restore must not push');
quantNavigation.resetHistory();showQuantPage('home');
const before=pushes;history.back();assert.equal(gbQuantPage,'home','previous owner scope must not restore old page');
assert.equal(pushes,before);
quantNavigation.enable(false);history.forward();assert.equal(gbQuantPage,'home','signed-out page must ignore popstate');
"""
        result=subprocess.run(["node"],input=fixture+"\n"+src+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
