"""Workspace-only command palette uses real registry and stale-scope fences."""
import subprocess
import unittest

from gb_backend.web.desk import lab_commands,lab_dock


class LabCommandsTests(unittest.TestCase):
    def test_mounted_commands_keyboard_touch_stale_owner_and_compatibility(self):
        fixture=r"""
const assert=require('node:assert/strict');
const ids=new Map(),listeners={},actions=[];
class E{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.attrs={};this.handlers={};this.value='';this.hidden=false;this.visible=true;this.isConnected=true;this.disabled=false;}
 setAttribute(k,v){this.attrs[k]=v;}
 append(...children){this.children.push(...children);for(const x of children)x.isConnected=true;}
 replaceChildren(...children){for(const x of this.children)x.isConnected=false;this.children=children;}
 querySelectorAll(tag){return this.children.filter(x=>x.tag===tag);}
 getClientRects(){return this.visible?[{}]:[];}
 focus(){document.activeElement=this;}
 click(){if(!this.disabled)this.onclick?.();}
 addEventListener(k,fn){this.handlers[k]=fn;}
 closest(q){if(q==='#labDock')return this.id==='labDock'?this:null;return ['input','textarea','select'].includes(this.tag)?this:null;}
}
const $=id=>{if(!ids.has(id))ids.set(id,Object.assign(new E('div'),{id}));return ids.get(id)};
const node=(tag,t)=>new E(tag,t);
const dockButton=(text,onclick)=>Object.assign(new E('button',text),{onclick});
const document={activeElement:null,body:new E('body'),addEventListener:(k,fn)=>listeners[k]=fn};
class MutationObserver{constructor(fn){this.fn=fn;}observe(){}disconnect(){}}
let epoch=1,dockMutation=0,dockFocus=null;
const lab={id:'stock-1',kind:'stock',panels:[]},dockState={labs:[lab],active:'stock-1'};
const dockCurrent=()=>lab,DOCK_REGISTRY={notes:{title:'Research Notepad',category:'Project',freshness:'local',kinds:['stock','options']},
 chart:{title:'Chart',category:'Chart',freshness:'observed',kinds:['stock']},payoff:{title:'Option Payoff',category:'Options',freshness:'model',kinds:['options']}};
const DOCK_TOOLS=Object.fromEntries(Object.entries(DOCK_REGISTRY).map(([k,v])=>[k,[v.title,v.kinds]]));
const renderDock=()=>{actions.push('render');dockMutation++};
const dockAdd=tool=>{actions.push(tool);lab.panels.push({id:'p'+lab.panels.length,tool});dockMutation++};
for(const id of ['dockNew','dockTemplate','dockUndo','dockRedo','dockRefresh'])$(id).onclick=()=>actions.push(id);
$('dockKind').value='stock';
$('dockCommandSearch').tag='input';
const ev=(key,target=$('labDock'),more={})=>({key,target,defaultPrevented:false,preventDefault(){this.defaultPrevented=true},...more});
"""
        checks=r"""
$('dockCommandOpen').click();
assert.equal($('dockCommandPalette').hidden,false);
assert.equal($('dockCommandOpen').attrs['aria-expanded'],'true');
assert.equal(document.activeElement,$('dockCommandSearch'));
assert(!$('dockCommandResults').children.some(x=>x.textContent.includes('Option Payoff')));
$('dockCommandSearch').value='Research Notepad';$('dockCommandSearch').oninput();
const key=$('dockCommandPalette').handlers.keydown;
key(ev('ArrowDown',$('dockCommandSearch')));
assert.equal(document.activeElement.textContent,'Add Research Notepad');
document.activeElement.click();
assert.deepEqual(actions,['notes']);
assert.equal($('dockCommandPalette').hidden,true);
assert.equal(document.activeElement,$('dockCommandOpen'));
listeners.keydown(ev('k',$('labDock'),{altKey:true}));
$('dockCommandSearch').value='Chart';$('dockCommandSearch').oninput();
const stale=$('dockCommandResults').children[0];
epoch++;stale.onclick();assert.deepEqual(actions,['notes']);
assert.equal($('dockCommandPalette').hidden,true);
$('labDock').visible=false;listeners.keydown(ev('k',$('labDock'),{altKey:true}));
assert.equal($('dockCommandPalette').hidden,true);
$('labDock').visible=true;
listeners.keydown(ev('z',$('dockCommandSearch'),{ctrlKey:true}));
assert.deepEqual(actions,['notes']); // native editor undo is not captured
listeners.keydown(ev('z',new E('button'),{ctrlKey:true}));
assert.deepEqual(actions,['notes']); // unrelated focused controls/modal not captured
listeners.keydown(ev('z',$('labDock'),{ctrlKey:true}));
assert.deepEqual(actions,['notes','dockUndo']);
$('dockCommandOpen').click();key(ev('Escape',$('dockCommandSearch')));
assert.equal($('dockCommandPalette').hidden,true);
assert.equal(document.activeElement,$('dockCommandOpen'));
"""
        subprocess.run(['node','-e',fixture+lab_commands.JS+checks],check=True,timeout=15)

    def test_normal_lab_composition_only_existing_tool_registry(self):
        self.assertIn('id="dockCommandOpen"',lab_dock.HTML)
        self.assertIn('id="dockCommandPalette"',lab_dock.HTML)
        self.assertIn('dockCommandsClose(false);linkedReplayReset()',lab_dock.JS)
        self.assertIn('dockCommandsClose(false);dockRequest++',lab_dock.JS)
        self.assertIn(lab_commands.JS,lab_dock.JS)
        self.assertNotIn('/api/',lab_commands.JS)
