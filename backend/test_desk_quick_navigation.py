import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.quick_nav import JS

class DeskQuickNavigationTests(TestCase):
    @skipUnless(shutil.which("node"),"JavaScript runtime required")
    def test_role_changes_and_context_fence_shortcuts(self):
        script=r"""
const assert=require('node:assert/strict'),vm=require('node:vm');
const elements=new Map();
function el(id){if(!elements.has(id))elements.set(id,{id,hidden:false,isConnected:true,dataset:{},children:[],classList:{contains:()=>false},
 append(b){this.children.push(b)},replaceChildren(){this.children.forEach(b=>b.isConnected=false);this.children=[]},
 setAttribute(){},getClientRects(){return this.hidden?[]:[{}]},getBoundingClientRect(){return {top:0,bottom:20}},
 addEventListener(){},scrollIntoView(){}});return elements.get(id)}
const context={epoch:1,instrumentSelection:null,$:el,node:()=>({isConnected:true,dataset:{},setAttribute(){}}),
 window:{addEventListener(){}},requestAnimationFrame:()=>1,MutationObserver:class{observe(){}},
 openGB(){},resetGB(){},showInstrumentPage(){},backToWorkspace(){}};
el('admin').hidden=true;vm.createContext(context);vm.runInContext(process.argv[1],context);
const targets=()=>el('deskQuickActions').children.map(x=>x.dataset.quickTarget);
context.deskQuickRender('deskBrokers');assert.equal(targets().length,5);assert.ok(!targets().includes('admin'));
el('admin').hidden=false;context.deskQuickRender('deskBrokers');assert.equal(targets().length,5);assert.ok(targets().includes('admin'));
const stale=el('deskQuickActions').children.find(b=>b.dataset.quickTarget==='admin');
el('admin').hidden=true;context.deskQuickRender('deskBrokers');assert.ok(!targets().includes('admin'));assert.equal(stale.isConnected,false);
context.deskQuickRender('gbPanel');assert.ok(!targets().includes('instrumentAdvanced'));
context.instrumentSelection={id:'fixture'};context.deskQuickRender('gbPanel');assert.ok(targets().includes('instrumentAdvanced'));
el('workspace').hidden=true;context.deskQuickRender('gbPanel');assert.equal(targets().length,0);assert.equal(el('deskQuick').hidden,true);
"""
        subprocess.run(["node","-e",script,JS],check=True,timeout=15)


    def test_obsolete_optimizer_absent_from_mounted_desk_and_quant_navigation(self):
        """GB-08-11: the canonical route/sidebar inventory, not installed APK proof."""
        from html.parser import HTMLParser
        from starlette.applications import Starlette
        from starlette.testclient import TestClient
        from gb_backend.web.desk.routes import panel_routes
        from gb_backend.web.desk.quant_lab_shell import _quant_menu_html

        class Nav(HTMLParser):
            def __init__(self, nav_id):
                super().__init__()
                self.nav_id=nav_id
                self.in_nav=False
                self.targets=[]
            def handle_starttag(self, tag, attrs):
                attrs=dict(attrs)
                if tag=="nav" and attrs.get("id")==self.nav_id:
                    self.in_nav=True
                if self.in_nav and tag in ("button","a"):
                    self.targets.append(attrs.get("id") or attrs.get("href",""))
            def handle_endtag(self, tag):
                if tag=="nav":
                    self.in_nav=False

        routes=panel_routes("https://desk.example")
        self.assertIn("/strategy-builder",{r.path for r in routes})
        self.assertFalse(any("optim" in r.path.lower() for r in routes))
        with TestClient(Starlette(routes=routes),base_url="https://desk.example") as client:
            doc=client.get("/")
            self.assertEqual(doc.status_code,200)
            nav=Nav("deskNavigation")
            nav.feed(doc.text)
            self.assertIn("#deskLibrary",nav.targets)
            self.assertIn("#deskPaper",nav.targets)
            self.assertFalse(any("optim" in target.lower() for target in nav.targets))
            for route in ("/strategy-optimizer","/quant-optimizer","/optimizer"):
                self.assertEqual(client.get(route).status_code,404)
        quant=Nav("quantNav")
        quant.feed(_quant_menu_html())
        self.assertEqual(len(quant.targets),18)
        self.assertEqual(len(set(quant.targets)),18)
        self.assertTrue({"quantNavBuilder","quantNavResults","quantNavLibrary","quantNavPaper"} <= set(quant.targets))
        self.assertFalse(any("optim" in target.lower() for target in quant.targets))
