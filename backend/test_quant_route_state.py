from shutil import which
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.quant_route_state import JS


@skipUnless(which('node'),'Node unavailable')
class QuantRouteStateTests(TestCase):
    def test_bounded_context_and_user_interaction_fences(self):
        fixture=r"""
const assert=require('assert');let account='alice',gbQuantPage='home',room=1000;
let callbacks={},frames=new Map(),timers=new Map(),seq=0;
const window={history:{},scrollY:0,innerHeight:800,scrollTo({top}){this.scrollY=top;},addEventListener(k,f){callbacks[k]=f;}};
const document={hidden:false,documentElement:{get scrollHeight(){return room+window.innerHeight}},getElementById(){return {};}};
const quantSession={account:()=>account};const quantValidInstrument=s=>['NSE','BSE'].includes(s.exchange)&&!!s.symbol;
const requestAnimationFrame=f=>{frames.set(++seq,f);return seq};const cancelAnimationFrame=i=>frames.delete(i);
const setTimeout=f=>{timers.set(++seq,f);return seq};const clearTimeout=i=>timers.delete(i);
class ResizeObserver{constructor(f){this.f=f;}observe(){}disconnect(){}}
function tick(){for(const [id,f] of [...frames]){frames.delete(id);f();}}
"""
        check=r"""
quantRouteState.bind('alice','trader');
const go=(page,selection=null,force=false)=>{let changed=page!==gbQuantPage;const next=quantRouteState.begin(page,selection,changed,force);gbQuantPage=page;quantRouteState.complete(next);tick();};
go('profile');window.scrollY=340;go('home');assert.equal(window.scrollY,0);go('profile');assert.equal(window.scrollY,340);
const a={exchange:'NSE',symbol:'A'},b={exchange:'NSE',symbol:'B'};
go('stock',a);window.scrollY=280;go('stock',b);assert.equal(window.scrollY,0);window.scrollY=120;go('stock',a);assert.equal(window.scrollY,280);
// No room while new authorized data is loading; pointer/touch cancels late jump.
go('home');room=10;go('stock',a);assert.equal(window.scrollY,0);callbacks.pointerdown();room=1000;
for(const f of [...timers.values()])f();tick();assert.equal(window.scrollY,0);
go('profile');assert.equal(window.scrollY,340);
// Run and chart pages preserve their existing top-reset opening behavior.
go('mchart',a);window.scrollY=500;go('home');go('mchart',a);assert.equal(window.scrollY,0);
// Foreign owner/role never inherits scroll; no browser storage used.
quantRouteState.suspend();account='bob';quantRouteState.bind('bob','researcher');go('profile');assert.equal(window.scrollY,0);
window.scrollY=90;go('home');quantRouteState.bind('bob','owner');go('profile');assert.equal(window.scrollY,0);
assert.equal(window.history.scrollRestoration,'manual');
"""
        run=subprocess.run(['node','-'],input=fixture+JS+check,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
