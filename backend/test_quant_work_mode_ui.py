"""Explicit Work Mode reclaims workspace without losing Desk navigation."""
from pathlib import Path
import shutil
import subprocess
import unittest


class QuantWorkModeUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for genuine navigation handler")
    def test_work_mode_is_opt_in_and_preserves_full_menu(self):
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
        doc,_=quant_lab_preview_document()
        header=doc.split('<header',1)[1].split('</header>',1)[0]
        self.assertIn('id="quantWorkMode"',header)
        self.assertIn('aria-pressed="false"',header)
        self.assertIn('Work Mode',header)
        source=(Path(__file__).parent/"gb_backend/web/desk/quant_lab_shell.py").read_text()
        source=source[source.index("const quantNavigation=(()=>{"):source.index("const quantLibrary=(()=>{")]
        fixture=r"""
const assert=require('node:assert/strict');
const keys=['home','scan','stock','mchart','intel','fund','quant-labs','quant-analysis','sai','quant-builder','res','pre','paper','pf','pfa','alerts','data','profile','settings'];
const quantPages=Object.fromEntries(keys.map(page=>[page,[page,page,'icon']]));
const nodes=new Map(),classes=new Set(),events={};
function node(){return {children:[],attrs:{},classList:{toggle(name,value){if(value)classes.add(name);else classes.delete(name);}},isConnected:true,dataset:{},
 hidden:false,open:false,append(...items){for(const item of items){item.parent=this;this.children.push(item);}},prepend(){},
 setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},replaceChildren(...items){this.children=items;},querySelector(){return null;},
 querySelectorAll(){return [];},addEventListener(){},focus(){},close(){this.open=false;},showModal(){this.open=true;},getBoundingClientRect(){return {left:0,right:20,top:0,bottom:20};}};}
const $=s=>{if(!nodes.has(s))nodes.set(s,node());return nodes.get(s);},h=(tag,attrs,...children)=>Object.assign(node(),{attrs,children});
const ic=()=>'',document={body:node()};
const desktop={matches:true,addEventListener(type,fn){events[type]=fn;}};
const window={matchMedia:()=>desktop,addEventListener(type,fn){events[type]=fn;},history:{state:null,replaceState(){},pushState(){}}};
let gbQuantPage='home',quantSelectedInstrument=null,quantHomeDirty=false;
const quantSearch={enable(){}},bootQuantShell=()=>{};
const showQuantPage=page=>{gbQuantPage=page;quantNavigation.show(page);};
const openQuantChart=()=>showQuantPage('mchart'),openQuantInstrument=()=>showQuantPage('stock');
"""
        test=r"""
const work=$('#quantWorkMode'),side=$('#side'),nav=$('#quantNav'),menu=$('#menubtn'),drawer=$('#drawer'),bottom=$('#bnav');
quantNavigation.enable(true);showQuantPage('home');
assert.equal(work.hidden,false);assert.equal(work.attrs['aria-pressed'],'false');assert.equal(side.hidden,false);
assert.equal(nav.parent,side);assert.equal(menu.hidden,true);
work.onclick();assert.equal(work.attrs['aria-pressed'],'true');assert.ok(classes.has('quant-work-mode'));
assert.equal(side.hidden,true);assert.equal(nav.parent,$('#quantDrawerScroll'));assert.equal(menu.hidden,false);
assert.equal($('#gbQuickBar').hidden,false);assert.equal($('#gbQuickTabs').children.length,5);
menu.onclick();assert.equal(drawer.open,true);$('#quantNavscan').onclick();assert.equal(gbQuantPage,'scan');assert.equal(drawer.open,false);
quantNavigation.enable(false);assert.equal(work.hidden,true);assert.ok(!classes.has('quant-work-mode'));
quantNavigation.enable(true);quantNavigation.show('scan');assert.ok(classes.has('quant-work-mode'),'same session resume');
work.onclick();assert.equal(side.hidden,false);assert.equal(work.attrs['aria-pressed'],'false');
desktop.matches=false;events.change();assert.equal(bottom.hidden,false);assert.equal(menu.hidden,false);
work.onclick();assert.equal(bottom.hidden,true);assert.equal(menu.hidden,false);menu.onclick();assert.equal(drawer.open,true);
quantNavigation.resetWorkMode();assert.equal(work.attrs['aria-pressed'],'false');assert.equal(bottom.hidden,false);assert.equal(drawer.open,false);
"""
        run=subprocess.run(["node"],input=fixture+"\n"+source+"\n"+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
