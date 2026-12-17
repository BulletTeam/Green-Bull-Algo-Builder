"""Private fixture checks for the authentic shell's canonical Home composition."""
from hashlib import sha256
import base64
import re
import shutil
import subprocess
import unittest

from gb_backend.web.desk.quant_lab_shell import HOME_JS,quant_lab_preview_document
from gb_backend.web.desk.research import INSTRUMENT_ANALYSIS_HTML, SCAN_HTML, SCAN_JS, WORKSPACE_HTML


class QuantLabHomeShellTests(unittest.TestCase):
    def test_market_wall_is_fixed_decorative_and_covers_every_page(self):
        from gb_backend.web.desk.quant_market_backdrop import _PAGE_SCENES, backdrop_html
        from gb_backend.web.desk.quant_lab_shell import _QUANT_NAV_GROUPS
        d, _ = quant_lab_preview_document()
        ids = {row[0] for _, rows in _QUANT_NAV_GROUPS for row in rows}
        self.assertEqual(set(_PAGE_SCENES), ids | {"stock"})
        wall = backdrop_html()
        self.assertIn(wall + "<main>", d)
        self.assertIn('aria-hidden="true"',wall)
        self.assertNotIn('<video',wall)
        self.assertNotIn('href="http',wall)
        self.assertEqual(wall.count('class="wall-belt"'),4)
        self.assertEqual(wall.count('<use href="#gb-wall-tile-'),12)
        self.assertEqual(wall.count('clip-path="url(#gb-wall-clip)"'),4)
        self.assertLess(len(wall),70_000)
        self.assertIn('animation:gb-wall-flow var(--gb-wall-speed,34s) linear infinite',d)
        self.assertIn('.gb-market-wall :is(.wall-belt,.wall-pulse) {animation:none}',d)
        self.assertIn('position:fixed;inset:0 0 auto;width:auto;height:100vh;height:100lvh;z-index:-1;pointer-events:none',d)
        self.assertIn('to{transform:translateX(-720px)}',d)

    def test_intro_writes_advice_without_blocking_startup(self):
        doc, _ = quant_lab_preview_document()
        self.assertTrue('<div id="splash" class="quant-intro"><i aria-hidden="true"></i>' in doc)
        self.assertTrue('<p class="quant-intro-advice" lang="bn">আগে যাচাই, তারপর ট্রেড।</p>' in doc)
        self.assertTrue('from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}' in doc)
        self.assertTrue('pointer-events:none;animation:quant-intro-exit' in doc)
        self.assertTrue('#splash.quant-intro{display:none;animation:none}' in doc)
        self.assertNotIn("finally{$('#splash')?.remove();}",HOME_JS)

    def test_signin_footer_and_explicit_remember_consent(self):
        doc, _ = quant_lab_preview_document()
        self.assertTrue('type="checkbox" name="remember_me" value="yes"' in doc)
        self.assertTrue("body.remember_me=fields.has('remember_me')" in doc)
        self.assertTrue("querySelector('button[type=submit]').disabled=busy" in doc)
        for kind in ("recovery", "about", "privacy", "terms"):
            self.assertTrue(f'data-quant-auth-info="{kind}" aria-haspopup="dialog"' in doc)
        self.assertTrue('id="quantAuthInfo" aria-labelledby="quantAuthInfoTitle"' in doc)
        self.assertTrue('This invite-only browser test does not send password-reset emails.' in doc)
        self.assertNotIn('/api/auth/reset',doc)

    def test_signed_out_header_and_login_have_separate_roles(self):
        doc, _ = quant_lab_preview_document()
        form=doc.split('<section id="auth"',1)[1].split("</section>",1)[0]
        self.assertIn('class="quant-auth-layout"',form)
        self.assertIn('body.quant-auth-visible > #quantLabBackdrop',doc)
        self.assertIn("classList.toggle('quant-auth-visible',visible)",doc)
        self.assertTrue('class="quant-auth-body"' in form)
        self.assertIn('id="quantLoginScreen"',form)
        self.assertIn('id="quantSignupScreen" hidden',form)
        self.assertIn('href="/quant-lab?access=signup"',form)
        self.assertIn('id="login"',form)
        self.assertIn('id="signup"',form)
        self.assertNotIn('id="deskRegistration"',form)
        self.assertIn("if(authBusy||id!==quantAuthView()",doc)
        self.assertIn("navigateQuantAuth('login',true)",doc)
        self.assertIn("window.addEventListener('popstate'",doc)
        self.assertTrue('id="quantAuthNotice" role="status"' in form)
        self.assertTrue('Live order placement disabled' in form)
        self.assertTrue('main:has(> #auth:not([hidden])) > :is(#t-home,#quantBuildMark)' in doc)

    def test_scroll_pauses_the_backdrop_without_moving_the_stage(self):
        doc, _ = quant_lab_preview_document()
        self.assertIn("addEventListener('touchmove',quiet,passive)",doc)
        self.assertIn("viewport?.addEventListener('resize',()=>{quiet();authKeyboardSpace();},passive)",doc)
        self.assertIn("idle=setTimeout(resume,260)",doc)
        self.assertIn('html:has(body.quant-auth-visible) {overflow:hidden;overscroll-behavior:none}',doc)
        self.assertIn('body.quant-auth-visible > main:has(> #auth:not([hidden]))',doc)
        self.assertIn('padding-block-end:var(--gb-auth-keyboard-inset,0px)',doc)
        self.assertIn("field.scrollIntoView({block:'nearest',behavior:'instant'})",doc)
        self.assertIn("delete stage.dataset.motionPaused",doc)
        self.assertIn("#quantLabBackdrop[data-motion-paused] :is(.wall-belt,.wall-pulse){animation-play-state:paused}",doc)

    def test_auth_uses_only_fixed_art_behind_a_floating_card(self):
        doc, _ = quant_lab_preview_document()
        self.assertNotIn('class="quant-auth-plot"', doc)
        self.assertNotIn('class="quant-auth-story"', doc)
        self.assertIn('position:fixed;inset:0 0 auto;width:auto;height:100vh;height:100lvh;', doc)
        self.assertIn('z-index:-1;pointer-events:none;overflow:hidden;contain:strict', doc)
        self.assertIn('justify-items:center;align-content:start', doc)
        self.assertIn('color-mix(in srgb,#101821 88%,transparent)', doc)
        self.assertIn('@media(pointer:coarse) and (orientation:portrait) and (min-width:800px)', doc)
        self.assertIn('class="quant-auth-footer"',doc)
        self.assertEqual(doc.count('id="login"'),1)

    def test_approved_brand_assets_are_bound_to_their_own_surfaces(self):
        doc, policy = quant_lab_preview_document()
        for scope,role in (('class="brand quant-wordmark"','bull'),
                           ('id="t-sai"','robot'),
                           ('id="gbChatHeader"','robot'),('id="quantAboutBrand"','about')):
            fragment=doc.split(scope,1)[1].split("</form>" if role=="welcome" else "</div>" if role in ("bull","robot") else "</details>",1)[0]
            asset=re.search(fr'<img class="quant-brand-{role}"[^>]+src="data:image/webp;base64,([^"]+)"',fragment)
            self.assertIsNotNone(asset, role)
            data=base64.b64decode(asset.group(1),validate=True)
            self.assertEqual(data[:4],b"RIFF")
            self.assertEqual(data[8:12],b"WEBP")
        self.assertEqual(doc.count('class="quant-brand-about"'),1)
        self.assertIn("img-src 'self' data: blob:",policy)
        self.assertIn('id="quantCommandToggle"',doc)

    def test_touch_scroll_is_owned_by_the_workspace_not_the_document(self):
        doc, _ = quant_lab_preview_document()
        self.assertTrue("@media (pointer:coarse), (max-width:799px) {\n html:has(body.quant-signed-in) {overflow:hidden;scrollbar-gutter:auto}" in doc)
        self.assertTrue("grid-row:2;min-height:0;max-width:none;overflow:auto;overscroll-behavior-y:contain" in doc)
        self.assertTrue("$('main').scrollTo({top:0,behavior:'instant'})" in doc)
        self.assertTrue("window.scrollTo({top:0,behavior:'instant'})" in doc)

    def test_work_modes_keep_search_and_navigation_available(self):
        doc, _ = quant_lab_preview_document()
        self.assertIn('<select id="quantWorkMode" aria-describedby="quantWorkModeHint">',doc)
        self.assertIn('<option value="space">More Space</option><option value="quick">Quick Work</option>',doc)
        self.assertIn('root.dataset.workMode=value.workMode',doc)
        self.assertIn(':root[data-work-mode=space] header.top.quant-command-header #gbQuickBar {display:none!important}',doc)
        self.assertIn('id="quantCommandToggle"',doc)
        self.assertIn('id="quantCommandJumpList"',doc)
        self.assertIn('slot.hidden=!enabled||(inSpace()&&!commandOpen())',doc)
        self.assertIn('quantSearch.closeCommand(true);go(target)',doc)
        self.assertEqual(doc.count('id="gs"'),1)
        self.assertEqual(doc.count('id="quantBuilderBacktest"'),1)

    def test_command_header_keeps_profile_at_edge_and_search_keyboard_accessible(self):
        doc, _ = quant_lab_preview_document()
        self.assertIn('grid-template-areas:"menu brand search profile" "shortcuts shortcuts shortcuts shortcuts"',doc)
        self.assertIn('grid-template-areas:"menu brand profile" "search search search" "shortcuts shortcuts shortcuts"',doc)
        self.assertIn('grid-area:profile;justify-self:end',doc)
        self.assertIn("global.setAttribute('aria-keyshortcuts','/')",doc)
        self.assertIn("event.preventDefault();openSearch()",doc)
        self.assertIn("icon(quantPages[target][2]),h('span',{class:'quant-quick-label'},name)",doc)
        self.assertEqual(doc.count('id="quantHeaderProfile"'),1)

    def test_mobile_drawer_does_not_reserve_sidebar_width(self):
        doc, _ = quant_lab_preview_document()
        self.assertIn("body.quant-signed-in #side:not([data-expanded]) {display:none}", doc)
        self.assertIn("body.quant-signed-in main {margin-inline-start:0}", doc)
        self.assertIn("#t-quant-builder .quant-builder-runbar {inset-inline-start:8px}", doc)
        self.assertIn("const on=enabled&&(desktop.matches?desktopNames:mobileMenu)", doc)
        self.assertIn("aria-controls=\"side\" aria-expanded=\"false\"", doc)
        self.assertIn("aria-label=\"Profile\" aria-controls=\"t-profile\"", doc)

    def test_header_profile_and_account_rail_footer(self):
        doc, _ = quant_lab_preview_document()
        header = doc.split('<header class="top quant-command-header">',1)[1].split('</header>',1)[0]
        self.assertIn('id="quantHeaderProfile"',header)
        self.assertIn('aria-controls="t-profile"',header)
        self.assertIn('class="brand quant-wordmark"',header)
        self.assertNotIn('id="quantSignOut"',header)
        profile = doc.split('<section id="t-profile"',1)[1].split('<section id="t-settings"',1)[0]
        self.assertEqual(profile.count('id="quantSignOut"'),1)
        nav = doc.split('<nav id="quantNav"',1)[1].split('</nav>',1)[0]
        primary, personal = nav.split('class="quant-nav-personal"',1)
        self.assertNotIn('id="quantNavSettings"',primary)
        for key in ('Alerts','Data','Profile','Settings'):
            self.assertIn(f'id="quantNav{key}"',personal)
        self.assertIn("id:'quantRetrySignOut'",doc)
        self.assertIn("profile.onclick=()=>go('profile')",doc)

    def test_studio_wallpaper_stays_fixed_and_page_does_not_animate_controls(self):
        from gb_backend.web.desk.quant_terminal_theme import _studio_photo
        doc, _ = quant_lab_preview_document()
        uri = _studio_photo()
        payload = base64.b64decode(uri.removeprefix('url("data:image/webp;base64,').removesuffix('")'))
        self.assertEqual(payload[:4], b"RIFF")
        self.assertEqual(payload[8:12], b"WEBP")
        self.assertLess(len(payload), 240_000)
        self.assertIn("position:fixed;inset:0 0 auto;width:auto;height:100vh;height:100lvh;z-index:-1;pointer-events:none", doc)
        self.assertIn("body.quant-signed-in main>section[id^=\"t-\"]:not([hidden]) {animation:none;transform:none}", doc)
        self.assertIn("backdrop-filter:none;-webkit-backdrop-filter:none;background:var(--qt-surface)", doc)
        self.assertIn("if(px===headerPx)return", doc)
        self.assertEqual(doc.count('id="quantBuilderBacktest"'), 1)

    def test_quant_workbench_uses_layered_surfaces_and_separate_action_colours(self):
        doc, _ = quant_lab_preview_document()
        self.assertIn("--qt-workbench-glass:color-mix(in srgb,var(--qt-surface) 72%,transparent)", doc)
        self.assertIn("background-repeat:no-repeat;background-position:top 1rem right", doc)
        self.assertIn("background:var(--qt-fill);color:var(--qt-ink)", doc)
        self.assertIn("border:1px solid var(--qt-workbench-edge);border-radius:12px", doc)
        self.assertIn("header.top #menubtn[aria-expanded=true]", doc)
        self.assertIn("--qt-sky-light:#122436", doc)
        self.assertIn("opacity:calc(16% + var(--qt-pattern-mix))", doc)
        self.assertIn("body.quant-signed-in main::before {background-repeat:no-repeat}", doc)
        self.assertIn("background:var(--qt-active)", doc)
        self.assertIn("color:var(--qt-down);border-color:color-mix", doc)
        self.assertEqual(doc.count('id="quantBuilderBacktest"'), 1)

    def test_related_shortcuts_and_global_ai_follow_theme_tokens(self):
        doc, _ = quant_lab_preview_document()
        self.assertIn("header.top #gbQuickContext {color:var(--qt-focus)}", doc)
        self.assertIn("header.top #gbQuickTabs button:is(:hover,:focus-visible,[aria-current=page])", doc)
        self.assertRegex(doc, r"#quantCopilot #gbLauncher,#quantCopilot #gbPopupAlert \{\s*background:var\(--qt-active\);color:var\(--qt-focus\)")
        self.assertRegex(doc, r"#quantCopilot #gbPanel \{\s*background:var\(--qt-surface\);color:var\(--qt-text\)")
        self.assertIn("#quantCopilot #gbPopupAlert[data-urgent=true] {border-color:var(--qt-risk)}", doc)
        self.assertEqual(doc.count('id="gbLauncher"'), 1)

    def test_builder_appearance_retains_existing_workspace(self):
        doc, policy = quant_lab_preview_document()
        self.assertIn("font-src data:", policy)
        self.assertIn("background:var(--qt-card-glass);border-color:var(--qt-green-edge)", doc)
        self.assertIn(':root:is([data-quant-page=quant-builder],[data-quant-page=pre]) body.quant-signed-in > #quantLabBackdrop', doc)
        self.assertIn("document.documentElement.dataset.quantPage=page", doc)
        self.assertIn('id="quantTheme"', doc)
        self.assertEqual(doc.count('id="quantBuilderBacktest"'), 1)
        self.assertEqual(len(set(x for x in ('GB Display', 'GB Identity', 'GB Body', 'GB Label', 'GB Numeric')
                                 if f'@font-face{{font-family:"{x}"' in doc)), 5)
        if not shutil.which("node"):
            return
        appearance = doc.split("const quantAppearance=", 1)[1].split("const quantNavigation=", 1)[0]
        fixture = r"""
const assert = require('node:assert/strict');
const values = {theme:'cyan',lang:'bn',density:'compact',colourIntensity:75,existing:'keep',workMode:'space'};
const nodes = new Map(), radios = ['amber','emerald','cyan'].map(value=>({value}));
const vars = new Map(), events = [];
const document = {
 documentElement:{dataset:{},style:{setProperty:(k,v)=>vars.set(k,v)}},
 dispatchEvent:e=>events.push(e.type)
};
const localStorage={getItem:()=>JSON.stringify(values),setItem:(_,v)=>Object.assign(values,JSON.parse(v))};
const $=id=>{if(!nodes.has(id))nodes.set(id,{options:[{},{}],querySelectorAll:()=>radios});return nodes.get(id);};
"""
        check = r"""
assert.equal(document.documentElement.dataset.theme,'cyan');
assert.equal(document.documentElement.dataset.density,'compact');
assert.equal(document.documentElement.dataset.workMode,'space');
assert.equal(quantAppearance.lang(),'bn');
assert.equal($('#quantColourValue').value,'75%');
$('#quantTheme').onchange({target:{checked:true,value:'emerald'}});
assert.equal(values.theme,'emerald');
assert.equal(values.existing,'keep');
assert.equal(values.workMode,'space');
$('#quantColourDensity').value='20';
$('#quantColourDensity').onchange();
assert.equal(values.colourIntensity,20);
assert.equal(vars.get('--qt-fill-mix'),'45.6%');
assert.deepEqual(events,['gb-appearance-changed','gb-appearance-changed']);
$('#quantAppearanceReset').onclick();
assert.equal(values.theme,'amber');
assert.equal(quantAppearance.lang(),'en');
assert.equal(document.documentElement.dataset.workMode,'quick');
"""
        subprocess.run(["node", "-"], input=fixture+"\nconst quantAppearance="+appearance+check,
                       text=True, check=True, capture_output=True)

    def test_builder_backtest_reads_normal_dates_and_does_not_open_a_form(self):
        doc,_=quant_lab_preview_document()
        self.assertIn('id="quantBuilderBacktest" aria-controls="builderSavedActions"><svg aria-hidden="true"',doc)
        self.assertIn('if(!managedBuilder){actions.append(savedBacktestPanel(r,actions));actions.hidden=false;}',doc)
        self.assertIn('const me=managedBuilder?managedViewer:await identity()',doc)
        if not shutil.which("node"):
            return
        handler=doc.split("const quickBacktest=",1)[1].split("let resultRevision",1)[0]
        draft_key=doc[doc.index('function backtestDraftKey(){'):doc.index('function clearBuilderBacktestOutput(){')]
        fixture=r'''
const assert=require('node:assert/strict');
const button={},editor={hidden:false},label={value:'Saved',focus(){}},instrument={value:'BN'};
let user={uid:'owner'},builderScope='owner',gbChatPage='quant-builder',busy=false,epoch=1,scopeRevision=0;
let S={general:{from:'',to:'',lots:1},cases:[{}]},savedRevision=null,savedBacktestDraft=null,notice='',builderBacktestPending=null;
const document={getElementById:()=>button,querySelectorAll:()=>[]};
const toastMsg=x=>notice=x,payoffDay=x=>/^\d{4}-\d{2}-\d{2}$/.test(x);
const actions={children:[],replaceChildren(...rows){this.children=rows},contains(x){return this.children.includes(x)}};
const node=(tag,text)=>({tag,textContent:text,setAttribute(){},focus(){},scrollIntoView(){}});
const requests=[],pending=[],painted=[];
const setBuilderBusy=value=>busy=value;
const resetBuilderBacktestPending=()=>{builderBacktestPending=null;setBuilderBusy(false);};
const api=(path,body)=>{requests.push({path,body});return new Promise(resolve=>pending.push(resolve));};
const paintSavedBacktest=(r,s,o,i,p)=>painted.push([r,s,o,i,p]);
function receipt(i){
 const b=requests[i].body;
 return {...savedRevision,archive_source:'existing_archive',dataset:{},
  normal_dates:{first:b.normal_from,last:b.normal_to},execution_eligible:false,live_orders_enabled:false};
}
'''
        checks=r'''
(async()=>{
 await quickBacktest.onclick();assert.match(notice,/সেভ/);assert.equal(requests.length,0);
 savedRevision={strategy_id:'x',snapshot_hash:'hash',instrument:'BN'};
 savedBacktestDraft=backtestDraftKey();
 const all=quickBacktest.onclick();
 assert.deepEqual(requests[0],{path:'/api/workspace/backtest/saved',body:{
  strategy_id:'x',snapshot_hash:'hash',normal_from:'',normal_to:''}});
 assert.equal(actions.children[0].tag,'div');
 await quickBacktest.onclick();assert.equal(requests.length,1);
 pending[0](receipt(0));await all;assert.equal(painted.length,1);
 S.general.from='2026-11-23';S.general.to='2026-11-23';
 const dates=quickBacktest.onclick();assert.equal(requests[1].body.normal_from,'2026-11-23');
 assert.equal(requests[1].body.normal_to,'2026-11-23');
 S.general.to='2026-11-24';pending[1](receipt(1));await dates;
 assert.equal(painted.length,1);
 S.general.lots=2;await quickBacktest.onclick();assert.equal(requests.length,2);
})().catch(e=>{console.error(e);process.exitCode=1;})
'''
        script=fixture+draft_key+'const quickBacktest='+handler+checks
        checked=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(checked.returncode,0,checked.stderr)

    def test_uses_original_product_template_and_one_authenticated_data_path(self):
        doc,csp=quant_lab_preview_document()
        self.assertIn("The Quant Analysis Lab",doc)
        self.assertIn('id="t-home"',doc)
        self.assertIn('/api/workspace/quant-lab/startup',doc)
        self.assertNotIn('/api/mkt/global',doc)
        self.assertIn("['login','signup','logout'].includes(action)",doc)
        self.assertIn("fetch('/api/auth/'+action",doc)
        self.assertNotIn('/api/auth/logout-all',doc)
        self.assertIn('id="auth" class="card" hidden',doc)
        self.assertIn('id="quantSignOut"',doc)
        self.assertIn("bootQuantShell(data.uid)",doc)
        self.assertNotIn('@@CSS@@',doc)
        self.assertNotIn('@@JS@@',doc)
        script=doc.split('<script>',1)[1].split('</script>',1)[0]
        digest=base64.b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-"+digest+"'",csp)
        self.assertIn("connect-src 'self'",csp)
        self.assertIn("form-action 'none'",csp)
        self.assertIn("frame-ancestors 'none'",csp)

    def test_sidebar_reuses_termux_chrome_not_a_grid_inside_main(self):
        doc,_=quant_lab_preview_document()
        self.assertIn('<aside id="side" hidden><nav id="quantNav"',doc)
        self.assertNotIn('id="drawer"',doc)
        self.assertNotIn('id="bnav"',doc)
        self.assertIn('aria-controls="side" aria-expanded="false" hidden',doc)
        self.assertIn("side.hidden=nav.hidden=bar.hidden=menu.hidden=profile.hidden=!value",doc)
        self.assertIn("#side:not([data-expanded]) #quantNav :is(.ngrp,.ni>span:last-child) {display:none}",doc)
        self.assertIn("menu.onclick=()=>showNames(!expanded())",doc)
        self.assertIn("button.setAttribute('aria-label',label)",doc)
        self.assertEqual(doc.count('id="quantBuilderBacktest"'),1)
        self.assertIn('id="gbQuickBar" class="gb-quick-bar" hidden',doc)
        self.assertNotIn('id="quantNav"',doc.split('<main>',1)[1].split('</main>',1)[0])
        self.assertIn("res:['quant-builder','pre','mchart','paper','data']",doc)
        self.assertIn('quantNavigation.enable(false)',doc)

    def test_stock_universe_search_and_context_page_use_existing_scoped_routes(self):
        doc,_=quant_lab_preview_document()
        self.assertIn('aria-label="Search Stock Universe"',doc)
        self.assertIn("quantSession.request('/api/workspace/labs/catalog'",doc)
        self.assertIn('id="quantInstrumentTitle"',doc)
        self.assertNotIn('id="quantNavInstrument"',doc)
        self.assertNotIn('id="quantInstrumentForm"',doc)
        self.assertIn("matches.values()",doc)

    def test_scanner_reuses_canonical_component_without_legacy_api(self):
        doc,csp=quant_lab_preview_document()
        self.assertEqual(doc.count('id="advancedScreener"'),1)
        self.assertIn(SCAN_HTML,doc)
        self.assertIn("function renderScanResults()",doc)
        self.assertIn("if(k==='symbol')td.append(quantInstrumentLink(r))",doc)
        self.assertIn('id="quantNav" aria-label="Quant Lab pages" hidden',doc)
        self.assertIn("'X-GB-Principal':owner",doc)
        self.assertNotIn('/api/mkt/scan',doc)
        self.assertNotIn('/api/workspace/orders/',doc)
        self.assertNotIn("/api/admin/",SCAN_JS)
        if shutil.which("node"):
            script=doc.split('<script>',1)[1].split('</script>',1)[0]
            checked=subprocess.run(["node","--check"],input=script,text=True,capture_output=True,timeout=15)
            self.assertEqual(checked.returncode,0,checked.stderr)

    def test_reuses_distinct_existing_research_views_without_provider_fetch(self):
        doc,_=quant_lab_preview_document()
        slot="<!-- Quant Lab AI evidence slot -->"
        self.assertEqual(INSTRUMENT_ANALYSIS_HTML.count(slot),1)
        before,after=INSTRUMENT_ANALYSIS_HTML.split(slot)
        self.assertNotIn(slot,doc)
        self.assertIn(before,doc)
        self.assertIn(after,doc)
        bridge=doc.split(before,1)[1].split(after,1)[0]
        for key in ("quantResearchAskAi","quantPopupEvidence"):
            self.assertEqual(bridge.count(f'id="{key}"'),1,key)
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn(WORKSPACE_HTML,doc)
        for key in ("t-quant-labs","t-quant-analysis","labDetail","labForm","dockCanvas"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("researchChart=renderResearchCloseChart",doc)
        self.assertIn("quantSelectedInstrument,'daily'",doc)
        self.assertIn("quantSelectedInstrument,'weekly'",doc)
        allowlist=doc.split("const postOperations=new Set([",1)[1].split("]);",1)[0]
        self.assertIn("'labs/engines'",allowlist)
        self.assertNotIn("options/depth",allowlist)
        self.assertNotIn("options/history",allowlist)
        self.assertNotIn("orders",allowlist)

    def test_fundamentals_uses_existing_native_view_and_atomic_archive(self):
        doc,_=quant_lab_preview_document()
        for key in ("t-fund","quantFundForm","quantFundEvidence","quantNavFundamentals","quantFundOpen"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("api('/api/workspace/labs/financial-history'",doc)
        self.assertIn("data.snapshot_atomic!==true||data.live!==false||data.execution_eligible!==false",doc)
        self.assertIn("resetFund(true);if($('labDetail').open)",doc)
        self.assertIn("No stored financial or shareholding facts for this instrument and date.",doc)
        self.assertNotIn("/api/mkt/financial",doc)

    def test_data_manager_checks_canonical_archive_without_download_actions(self):
        doc,_=quant_lab_preview_document()
        for key in ("t-data","quantNavData","quantDataOverview","quantArchiveRevision","quantArchiveForm"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        view=doc.split("const quantData=(()=>{",1)[1].split("function notificationSummary(",1)[0]
        self.assertIn("api('/api/workspace/backtest/coverage'",view)
        self.assertIn("api('/api/workspace/quant-lab/startup'",view)
        self.assertNotIn("/api/workspace/backtest/saved",view)
        self.assertNotIn("/api/admin/",view)
        self.assertIn("quantData.show(null)",doc)

    def test_native_alerts_reuses_inbox_and_links_read_only_run(self):
        doc,_=quant_lab_preview_document()
        for key in ("t-alerts","quantNavAlerts","quantNoticeRows","quantNoticeRefresh","quantNoticeOlder"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        view=doc.split("const quantAlerts=(()=>{",1)[1].split("const quantPaper=",1)[0]
        self.assertIn("api('/api/workspace/notifications/list'",view)
        self.assertIn("api('/api/workspace/notifications/mark'",view)
        self.assertIn("quantPaper.fromAlert(item)",view)
        self.assertNotIn("/api/admin/",view)
        self.assertNotIn("delivery/claim",view)

    def test_embeds_existing_native_editor_and_exact_results_ui(self):
        from gb_backend.web.desk.routes import BUILDER_CHAT_HTML, BUILDER_CONTENT
        doc,_=quant_lab_preview_document()
        self.assertIn(BUILDER_CONTENT.replace(BUILDER_CHAT_HTML,'',1),doc)
        for key in ("status","t-build","t-quant-builder","t-res","quantResultsChoice"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("const managedBuilder=true",doc)
        self.assertIn("function savedBacktestPanel",doc)
        self.assertIn("quantBuilder.bind(snapshot)",doc)
        self.assertNotIn('<a href="/strategy-builder"',doc)

    def test_native_gb_ai_reuses_only_one_floating_chat_and_authorized_context(self):
        from gb_backend.web.desk.routes import BUILDER_CHAT_HTML
        doc,_=quant_lab_preview_document()
        from gb_backend.web.desk_gb_ai import GB_POPUP_PREVIEW_HTML
        chat_without_brand = re.sub(r'<img class="quant-brand-robot"[^>]*>', "", doc)
        self.assertIn('<div id="quantCopilot" hidden>'+GB_POPUP_PREVIEW_HTML+BUILDER_CHAT_HTML,chat_without_brand)
        for key in ("gbPopupAlert","gbAlertSee","gbAlertChat","gbAlertIgnore","quantPopupEvidence"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("quantPopup.viewport(quantInstrumentChart?.replaySource?null:bits)",doc)
        self.assertIn("gbStoredChartRsiDivergence(report,context,view,now)",doc)
        self.assertIn("!hush&&prefs.screen_context&&prefs.analysis",doc)
        self.assertIn("quantPopup.stop(true)",doc)
        for key in ("t-sai","quantNavAI","gbPanel","gbLauncher","gbForm"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("gbChatHints?.screen_context===true?quantCopilotContext():null",doc)
        self.assertIn("['stock','mchart'].includes(gbQuantPage)",doc)
        self.assertIn("scope.instrument===context?context:null",doc)
        self.assertIn("gbWireChatMovement()",doc)

    @unittest.skipUnless(shutil.which("node"),"Node required for Advisor draft handoff")
    def test_advisor_draft_handoff_is_exact_private_and_opt_in(self):
        doc,_=quant_lab_preview_document()
        helper="// Private handoff"+doc.split("// Private handoff",1)[1].split("const quickBacktest",1)[0]
        self.assertEqual(doc.count("gbStageAdvisorDraft("),1,"server adapter is not wired yet")
        test=r"""
const assert=require('node:assert/strict');
const {webcrypto,createHash}=require('node:crypto');
globalThis.crypto=webcrypto;
let managedBuilder=true,busy=false,dirty=true,epoch=2,scopeRevision=4,user={uid:'owner-a'};
let label={value:'Dirty draft'},instrument={value:'N50'};
let picks=0,clears=0,renders=0,forgets=0,nav=[],notices=[],ask=false,apiCalls=[];
let savedRevision={strategy_id:'prior'},gbBacktestEvidence;
const source={general:{from:'2024-10-01',to:'2026-11-23',capital:90000},ind:{rsi:{len:14}},
 cases:[{on:true,entry:[{num:2}],exit:[]},{on:true,entry:[{num:6}],exit:[]}]};
const initial={general:{capital:1234}};
let S=structuredClone(initial);
const row={strategy_id:'first',snapshot_hash:'e'.repeat(64),instrument:'BN',name:'Original immutable name'};
let resultRow=row;
const evidence={uid:'owner-a',identity:{strategy_id:row.strategy_id,snapshot_hash:row.snapshot_hash},datasetSha:'a'.repeat(64),panel:{}};
gbBacktestEvidence=evidence;
const gbReportVisible=()=>Boolean(gbBacktestEvidence&&resultRow===row);
const instrumentState=()=>{};
const clearSavedActions=()=>{clears++;savedRevision=null;};
const renderBuild=()=>{renders++;};
const gbForgetVisibleBacktest=()=>{forgets++;gbBacktestEvidence=null;};
const showQuantPage=page=>{nav.push(page);};
const toastMsg=msg=>{notices.push(msg);};
const setBuilderBusy=flag=>{busy=flag;};
const discard=()=>{picks++;return !dirty||ask;};
const fixSettings=settings=>structuredClone(settings);
const conditionGroupSummary=()=>({error:false});
const exported={...row,settings:source};
let exportResponse=()=>exported;
const api=async(path,data)=>{apiCalls.push([path,data]);return exportResponse();};
const changed=structuredClone(source);changed.cases[0].entry[0].num=3;changed.ind.rsi.len=18;
const seal=settings=>{const settings_json=JSON.stringify(settings);return {settings_json,settings_sha256:createHash('sha256').update(settings_json).digest('hex')};};
const receipt={owner_id:'owner-a',strategy_id:row.strategy_id,snapshot_hash:row.snapshot_hash,instrument:'BN',
 dataset_sha256:evidence.datasetSha,candidate_validated:true,historical_only:true,execution_eligible:false,live_orders_enabled:false,
 builder_draft:{profile:'bal',case_index:0,scope:'selected_case_only',historical_only:true,execution_eligible:false,...seal(changed)}};
(async()=>{
 for(const bad of [{...receipt,dataset_sha256:'b'.repeat(64)},{...receipt,owner_id:'owner-b'},
   {...receipt,snapshot_hash:'1'.repeat(64)},{...receipt,candidate_validated:false},{...receipt,live_orders_enabled:true},
   {...receipt,builder_draft:{...receipt.builder_draft,profile:'agg'}}])
  assert.equal(await gbStageAdvisorDraft(evidence,bad,'bal'),false);
 assert.deepEqual(apiCalls,[]);
 assert.equal(await gbStageAdvisorDraft({...evidence},receipt,'bal'),false,'a new result instance cannot reuse an old response');
 assert.equal(apiCalls.length,0);
 const rawTampered={...receipt,builder_draft:{...receipt.builder_draft,settings_json:receipt.builder_draft.settings_json+' '}};
 assert.equal(await gbStageAdvisorDraft(evidence,rawTampered,'bal'),false);
 assert.equal(picks,0);
 for(const change of [d=>d.general.capital=123,d=>d.cases[1].entry[0].num=55]){
  const bad=structuredClone(changed);change(bad);
  assert.equal(await gbStageAdvisorDraft(evidence,{...receipt,builder_draft:{...receipt.builder_draft,...seal(bad)}},'bal'),false);
 }
 assert.equal(picks,0,'server digest alone does not permit rewriting another case or capital');
 exportResponse=()=>{gbBacktestEvidence={...evidence};return exported;};
 assert.equal(await gbStageAdvisorDraft(evidence,receipt,'bal'),false,'changing results during export invalidates response');
 exportResponse=()=>exported;gbBacktestEvidence=evidence;
 assert.equal(await gbStageAdvisorDraft(evidence,receipt,'bal'),false,'dirty draft declined');
 assert.equal(picks,1);assert.deepEqual(S,initial);assert.equal(renders,0);
 ask=true;
 assert.equal(await gbStageAdvisorDraft(evidence,receipt,'bal'),true);
 assert.equal(picks,2);assert.deepEqual(S,changed);assert.equal(dirty,true);
 assert.equal(clears,1);assert.equal(renders,1);assert.equal(forgets,1);
 assert.equal(savedRevision,null);assert.deepEqual(nav,['quant-builder']);
 assert.deepEqual(source.cases[0].entry,[{num:2}]);assert.equal(source.ind.rsi.len,14);
 assert.ok(apiCalls.every(([p,d])=>p==='/api/workspace/strategies/export'&&d.strategy_id==='first'));
 assert.match(notices[0],/unsaved Builder draft/);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        out=subprocess.run(["node"],input=helper+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(out.returncode,0,out.stderr)

    @unittest.skipUnless(shutil.which("node"),"Node required for visible report context contract")
    def test_copilot_reads_the_current_result_without_requiring_the_same_draft(self):
        doc,_=quant_lab_preview_document()
        self.assertIn("resultsReport.contains(r.panel)",doc)
        self.assertIn('id="quantAdvisorOpen" aria-controls="quantAdvisorDetail" disabled',doc)
        self.assertIn('id="quantAdvisorDetail" aria-labelledby="quantAdvisorDetailTitle" hidden',doc)
        self.assertLess(doc.index('id="quantAdvisorTitle"'),doc.index('id="quantResultsChoice"'))
        self.assertEqual(doc.count('id="gbLauncher"'),1)
        self.assertIn("resultRow.snapshot_hash===r.identity.snapshot_hash",doc)
        self.assertIn("const attached=()=>row.isConnected&&panel.isConnected&&row.contains(panel);",doc)
        accept=doc.split("function gbAcceptVisibleBacktest(identity,r,panel){",1)[1].split("function gbForgetVisibleBacktest",1)[0]
        prior=accept.split("const draftAtReceipt",1)[0]
        self.assertNotIn("savedRevision",prior)
        self.assertIn("draftAtReceipt",accept)
        self.assertIn("!panel.isConnected",accept)
        self.assertIn("followPage('res');return showResults(row)",doc)
        self.assertIn("বর্তমান Builder ড্রাফটের নয়।",doc)
        self.assertIn("কোনো সেটিং, সেভ করা স্ট্র্যাটেজি বা অর্ডার বদলানো হয়নি।",doc)
        visible="const gbReportVisible="+doc.split("const gbReportVisible=",1)[1].split("const gbChartContext",1)[0]
        actions="function gbAcceptVisibleBacktest"+doc.split("function gbAcceptVisibleBacktest",1)[1].split("gbWireChatMovement();",1)[0]
        test=r"""
const assert=require('node:assert/strict');
let managedBuilder=true,gbChatPage='res',user={uid:'owner-A'},epoch=1,S=null,savedRevision=null,dirty=false;
let gbBacktestEvidence=null;
const gbChatPanel={hidden:true};
let refreshes=0;
const gbAdvisorRefresh=()=>{refreshes++;};
const gbChatEl=()=>({replaceChildren(){}});
const gbChatSession=()=>{};
const gbChatContextLabel=()=>{};
const result={strategy_id:'a',snapshot_hash:'1',backtest_performed:true,execution_eligible:false,live_orders_enabled:false,
 dataset:{},result:{stats:{all:{n:1,net:40,dd:5,win:100}},meta:{days:1},
 equity:[40],trades:[{date:'2026-11-26',net:40}]}};
const identity={strategy_id:'a',snapshot_hash:'1'};
let resultRow=identity;
const panel={isConnected:true,open:true};
const resultsReport={contains:p=>p===panel};
assert.equal(gbAcceptVisibleBacktest(identity,{...result,backtest_performed:false},panel),undefined);
assert.equal(gbAcceptVisibleBacktest(identity,{...result,snapshot_hash:'stale'},panel),undefined);
assert.equal(refreshes,0);
gbAcceptVisibleBacktest(identity,result,panel);
assert.deepEqual(gbBacktestEvidence.equity,[40]);
assert.deepEqual(gbBacktestEvidence.tradeNet,[40]);
assert.ok(gbReportVisible(), 'real receipt is readable without a draft');
assert.match(gbTuneVisibleBacktest().summary,/₹40/);
assert.match(gbTuneVisibleBacktest().notes[0],/বর্তমান Builder ড্রাফটের নয়/);
assert.equal(S,null);
const last=gbBacktestEvidence;
resultRow={strategy_id:'b',snapshot_hash:'2'};
gbAcceptVisibleBacktest(identity,result,panel);
assert.equal(gbBacktestEvidence,last,'late response not allowed to replace scope');
assert.equal(gbReportVisible(),false,'new selection must not reuse prior report');
resultRow=identity;
gbForgetVisibleBacktest(panel);
gbAcceptVisibleBacktest(identity,{...result,result:{stats:{all:{n:1,net:-91,dd:91,win:0}},
 meta:{days:1},equity:[-91],trades:[{date:'2026-11-26',net:-91}]}},panel);
assert.notEqual(gbBacktestEvidence,last,'later result of same saved revision owns its own series');
assert.deepEqual(gbBacktestEvidence.equity,[-91]);
assert.match(gbTuneVisibleBacktest().summary,/₹-91/);
assert.doesNotMatch(gbTuneVisibleBacktest().summary,/₹40/);
panel.isConnected=false;
assert.equal(gbReportVisible(),false);
panel.isConnected=true;
user={uid:'owner-B'};epoch++;
assert.equal(gbReportVisible(),false);
gbForgetVisibleBacktest(panel);
assert.equal(gbBacktestEvidence,null);
"""
        out=subprocess.run(["node"],input=visible+actions+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(out.returncode,0,out.stderr)

    @unittest.skipUnless(shutil.which("node"),"Node required for Builder copy contract")
    def test_add_library_legs_only_to_selected_case(self):
        import json
        from gb_backend.web.desk.routes import builder_rule_metadata,builder_javascript
        original=builder_javascript(managed=True)
        plan=original.split("function planLibraryLegCopy",1)[1].split("async function importLibraryLegs",1)[0]
        adapter=original.split("const JJ =",1)[1].split("function applyTemplate",1)[0]
        script="const META="+json.dumps(builder_rule_metadata())+";\nconst JJ ="+adapter+"\nfunction planLibraryLegCopy"+plan+r"""
const assert=require('node:assert/strict');
const current=structuredClone(META.defaults), incoming=structuredClone(META.defaults);
current.cases.push(structuredClone(META.case));
current.cases[1].name='Selected';
current.cases[1].trigger='time';current.cases[1].basket.mtm_sl=900;
current.cases[1].opt='CE';current.general.capital=75000;
incoming.general.capital=620000;incoming.general.lots=3;incoming.ind.rsi.len=70;
incoming.cases[0].entry[0].op='below';incoming.cases[0].basket.mtm_sl=3600;
incoming.cases[0].opt='PE';incoming.cases[0].action='SELL';incoming.cases[0].tp.val=55;
const extra=structuredClone(META.case);
extra.legs=[legFromCaseJS(extra), {...legFromCaseJS(extra),role:'hedge',lots:2,exp:'next'}];
incoming.cases.push(extra);
const before=JSON.stringify(current),src=JSON.stringify(incoming);
const result=planLibraryLegCopy(current,incoming,1), merged=result.next;
assert.equal(result.count,3);assert.equal(merged.cases.length,2);
assert.deepEqual(merged.general,current.general);assert.deepEqual(merged.ind,current.ind);
assert.deepEqual(merged.cases[0],current.cases[0]);
assert.deepEqual({...merged.cases[1],legs:null},current.cases[1]);
assert.deepEqual(merged.cases[1].legs[0],legFromCaseJS(current.cases[1]));
assert.equal(merged.cases[1].legs[1].opt,'PE');
assert.equal(merged.cases[1].legs[1].tp.val,55);
assert.equal(merged.cases[1].legs[3].lots,2);
assert.equal(merged.cases[1].legs[3].exp,'next');
merged.cases[1].legs[3].strike.off=7;
assert.equal(JSON.stringify(current),before);assert.equal(JSON.stringify(incoming),src);
assert.throws(()=>planLibraryLegCopy(current,incoming,5),/Case/);
const large=structuredClone(incoming);large.cases[0].legs=Array(128).fill(legFromCaseJS(META.case));
assert.throws(()=>planLibraryLegCopy(current,large,1),/১২৮/);
incoming.general.mapped_series={};
assert.throws(()=>planLibraryLegCopy(current,incoming,1),/Mapped/);
"""
        out=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(out.returncode,0,out.stderr)
        self.assertIn("copyTarget===into.cases[destination]",original)
        self.assertIn("r.instrument!==selected.instrument",original)
        self.assertIn("gbChatPage==='quant-builder'",original)

    def test_same_shell_library_routes_exact_revision_without_a_separate_page(self):
        from gb_backend.web.desk.markup import STRATEGY_LIBRARY_HTML
        doc,_=quant_lab_preview_document()
        self.assertIn(STRATEGY_LIBRARY_HTML,doc)
        for key in ("t-pre","libraryItems","librarySave"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("quantBuilder.openSavedInResults(row)",doc)
        self.assertIn("quantBuilder.openSavedInBuilder(row)",doc)

    def test_paper_live_share_one_protected_review_page_without_order_routes(self):
        doc,_=quant_lab_preview_document()
        self.assertEqual(doc.count('id="t-paper"'),1)
        self.assertIn("quantPaper.fromLibrary(row)",doc)
        allowlist=doc.split("const postOperations=new Set([",1)[1].split("]);",1)[0]
        self.assertIn("'trading/chart'",allowlist)
        self.assertIn("'strategies/review'",allowlist)
        for operation in ("trading/paper/preflight","trading/start","trading/paper/stop"):
            self.assertIn("'"+operation+"'",allowlist)
        for operation in ("trading/live-start","trading/stop","trading/reconcile","trading/history"):
            self.assertNotIn("'"+operation+"'",allowlist)
        self.assertIn("item.execution_mode!=='paper'",doc)

    def test_account_pages_use_saved_preferences_and_one_owner_admin_get(self):
        from gb_backend.web.desk.markup import GB_POPUP_SETTINGS_FIELDS
        doc,_=quant_lab_preview_document()
        self.assertIn(GB_POPUP_SETTINGS_FIELDS,doc)
        for key in ("t-profile","t-settings","quantAdmin","gbPopupSettings"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("const ownerAdmin=role==='owner'",doc)
        self.assertEqual(set(__import__("re").findall(r'/api/admin/[a-z-/]+',doc)),{
            "/api/admin/guardian","/api/admin/users","/api/admin/invites","/api/admin/data-center",
            "/api/admin/data-center/archive-dates","/api/admin/data-center/private-upstox-dates",
            "/api/admin/data-center/scheduler","/api/admin/quant-lab/preload"})
        for key in ("quantAdmin-health","quantAdmin-users","quantAdmin-data","quantInviteForm","quantSchedulerPause"):
            self.assertEqual(doc.count(f'id="{key}"'),1)
        self.assertNotIn("/api/admin/brokers",doc)
        self.assertIn("api('/api/workspace/brokers/connect',{id:account.id}",doc)
        self.assertIn("api('/api/workspace/routing',{...body,data_mode:'own',revision:rev}",doc)
        self.assertNotIn("/api/workspace/brokers/profile",doc)

    @unittest.skipUnless(shutil.which("node"), "Node required for archive console receipts")
    def test_archive_console_keeps_sources_and_missing_states_separate(self):
        from gb_backend.web.desk.quant_lab_shell import ACCOUNT_JS
        fragment=ACCOUNT_JS.split(" const indexNames=",1)[1].split(" for(const key of Object.keys(archiveGroups))$('quantData-'+key).onclick",1)[0]
        script=r"""
const assert=require('node:assert/strict');
const h=(tag,attrs,...children)=>({tag,attrs,children});
const grid={replaceChildren(value){this.table=value;}}, dateNote={};
const intakeStatus={append(child){this.last=child;}};
"""+"const indexNames="+fragment+r"""
const base={first_day:'2026-11-15',last_checked_day:'2026-12-15',live:false,coverage_verified:false};
const absent={last_day:null,state:'not_observed_in_window'};
const stored=last_day=>({last_day,state:'observed'});
const shared={...base,execution_eligible:false,items:[...archiveKeys[0]].map(key=>({key,
 ...(key==='spot_bn'?stored('2026-12-10'):key==='options'?stored('2026-12-08'):
    key==='stock_minute'?{last_day:null,state:'timeout'}:absent)}))};
const own={...base,source:'owner_private_upstox',state:'observations',items:[...archiveKeys[1]].map(k=>{
 const [instrument,kind]=k.split(':');
 return {instrument:instrument==='null'?null:instrument,kind,
  ...(k==='BN:spot'?stored('2026-12-14'):absent)};
})};
archiveSources=[readArchiveDates(shared,false),readArchiveDates(own,true)];
assert.equal(archiveCell(0,'spot_bn').children[0].attrs.datetime,'2026-12-10');
assert.equal(archiveCell(1,'BN:spot').children[0].attrs.datetime,'2026-12-14');
assert.equal(archiveCell(0,'stock_minute').attrs['data-date-state'],'timeout');
assert.equal(archiveCell(1,'BN:expired_option').attrs['data-date-state'],'not_observed_in_window');
assert.equal(archiveCell(0,null).attrs['data-date-state'],'not_reported');
archiveGroup='options';drawArchiveConsole();
assert.equal(grid.table.attrs['aria-label'],'Expired option premium');
assert.match(dateNote.textContent,/2026-11-15 to 2026-12-15/);
assert.equal(readArchiveDates({...own,state:'account_unselected',items:[]},true).state,'account_unselected');
assert.throws(()=>readArchiveDates({...own,coverage_verified:true},true));
assert.throws(()=>readArchiveDates({...own,items:[own.items[0],...own.items.slice(0,-1)]},true));
assert.throws(()=>readArchiveDates({...own,items:own.items.map((x,i)=>i===0?{...x,...stored('2026-11-14')}:x)},true));
assert.throws(()=>readArchiveDates({...own,items:own.items.map((x,i)=>i===0?{...x,...stored('2026-11-31')}:x)},true));
showIntake({state:'upstox_token_expired',last_success_at:'2026-12-15T09:00:00+00:00'});
assert.equal(intakeStatus.textContent,'Token expired');
assert.equal(intakeStatus.last.children[1].children[0].includes('14:30 IST'),true);
assert.throws(()=>showIntake({state:'stored',last_success_at:'2026-12-15T09:00:00'}));
"""
        out=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(out.returncode,0,out.stderr)

    def test_instrument_research_terminal_preserves_chart_first_and_single_gb_ai(self):
        doc,_=quant_lab_preview_document()
        section=doc.split('id="t-quant-analysis"',1)[1].split('id="labCompareForm"',1)[0]
        for part in ("labChart","quantResearchAskAi","quantPopupEvidence","labPanels"):
            self.assertEqual(section.count('id="'+part+'"'),1)
        self.assertLess(section.index('id="labChart"'),section.index('id="quantResearchAskAi"'))
        self.assertLess(section.index('id="quantResearchAskAi"'),section.index('id="labPanels"'))
        self.assertIn("minmax(0, 2.35fr) minmax(18rem, 1fr)",doc)
        self.assertIn("labStoredRenderer.updateStored(r,r.timeframe)",doc)
        self.assertIn("$('quantResearchAskAi').onclick=()=>$('gbLauncher').click()",doc)

    def test_health_uses_own_saved_outcomes_without_claiming_prediction_accuracy(self):
        doc,_=quant_lab_preview_document()
        self.assertEqual(doc.count('id="quantAdminScore"'),1)
        self.assertIn("api('/api/workspace/gb-ai/scorecard',undefined,q.signal)",doc)
        self.assertIn("c.pending+c.completed!==c.saved",doc)
        self.assertIn("data.point_in_time_verified!==false",doc)
        self.assertIn("These outcomes are not AI prediction accuracy.",doc)
        self.assertIn("This account’s saved outcome summary is unavailable.",doc)
        self.assertIn("'quantAdminReports','quantAdminScore','quantAdminUsers'",doc)

    def test_portfolio_uses_existing_manual_records_and_watchlist(self):
        from gb_backend.web.desk.markup import PORTFOLIO_HEADER, PORTFOLIO_MANUAL
        doc,_=quant_lab_preview_document()
        self.assertIn(PORTFOLIO_HEADER,doc)
        self.assertIn(PORTFOLIO_MANUAL,doc)
        for key in ("t-pf","holding","watch","watchlist","portfolioValuation"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("afterPortfolioChange=()=>{quantHomeDirty=true;}",doc)
        self.assertNotIn("/api/workspace/brokers/portfolio",doc)

    def test_market_intelligence_reads_the_server_on_navigation(self):
        doc,_=quant_lab_preview_document()
        for key in ("t-intel","quantNavMarket","quantMarketOutput","quantMarketRefresh"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        view=doc.split("const quantMarket=(()=>{",1)[1].split("const quantData=",1)[0]
        self.assertIn("api('/api/workspace/quant-lab/market-intelligence',undefined",view)
        self.assertIn("advancing+declining+unchanged!==matched",view)
        self.assertIn("No symbols had a matching Yahoo close on both exact dates.",view)
        self.assertNotIn("api('/api/mkt",view)
        self.assertIn("quantMarket.show(null)",doc)

    def test_portfolio_analytics_reuses_private_holding_book_and_stored_prices(self):
        doc,_=quant_lab_preview_document()
        for key in ("t-pfa","quantNavPortfolioAnalytics","quantPfaHoldings","quantPfaRun","quantPfaResult"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        view=doc.split("const quantPortfolioAnalytics=(()=>{",1)[1].split("const quantData=",1)[0]
        self.assertIn("api('/api/workspace/labs/portfolio/import'",view)
        self.assertIn("api('/api/workspace/labs/data'",view)
        self.assertIn("row.revision!==entry.revision",view)
        self.assertIn("quantResearch.portfolioAnalysis(result,r)",view)
        self.assertIn("quantPortfolioAnalytics.show(null)",doc)
        self.assertNotIn("holdings/save",view)
        self.assertNotIn("brokers/",view)

    @unittest.skipUnless(shutil.which("node"),"Node required for Dashboard contract")
    def test_requires_current_session_and_real_archived_receipts(self):
        script=HOME_JS+r"""
const assert=require('node:assert/strict');
const fixture={product:'Green Bull The Quant Analysis Lab',execution_eligible:false,
 session:{uid:'fixture',username:'Alice',role:'researcher'},
 home:{market_session:'unverified',watchlist:{state:'available',items:[{exchange:'NSE',symbol:'RELIANCE'}]}},
 spot:['BN','FIN','N50','SEN'].map(instrument=>({instrument,source:'upstox_spot',live:false,
  coverage_verified:false,state:'stored',last_observation:{at:'2026-12-10T15:39:00+05:30',close:'26010.25'}}))};
assert.equal(quantHomeSnapshot(fixture).watch.items[0].symbol,'RELIANCE');
assert.equal(quantHomeSnapshot(fixture).rows.get('BN').close,'26010.25');
for(const sample of [
 {...fixture,session:null},
 {...fixture,execution_eligible:true},
 {...fixture,home:{...fixture.home,market_session:'open'}},
 {...fixture,spot:fixture.spot.map(b=>({...b,live:true}))},
 {...fixture,spot:fixture.spot.map(b=>({...b,state:'unavailable'}))}
])assert.throws(()=>quantHomeSnapshot(sample));
"""
        run=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)

    @unittest.skipUnless(shutil.which("node"),"Node required for Market Overview contract")
    def test_market_overview_draws_only_contiguous_archived_closes_and_real_breadth(self):
        script=HOME_JS+r"""
const assert=require('node:assert/strict');
const at=(m,close='120')=>({at:'2026-12-14T09:'+m+':00+05:30',close});
const spot=Object.keys(GB_HOME_INDEX_NAMES).map(instrument=>({instrument,source:'upstox_spot',
 live:false,coverage_verified:false,state:'stored',last_observation:at('19'),
 recent_observations:[at('15'),at('18'),at('19','120')]}));
const breadth={state:'observed_sample',day:'2026-12-14',prior:'2026-12-11',
 catalog_count:4,matched:3,missing:1,advancing:2,declining:1,unchanged:0};
const r={live:false,execution_eligible:false,snapshot_atomic:false,spot,breadth};
assert.deepEqual(quantHomeMarketReceipt(r,'N50').trace,[at('18'),at('19')]);
assert.equal(quantHomeMarketReceipt(r,'BN').breadth.missing,1);
for(const bad of [{...r,live:true},{...r,breadth:{...breadth,unchanged:2}},
 {...r,spot:spot.map(x=>({...x,last_observation:at('20')}))}])
 assert.throws(()=>quantHomeMarketReceipt(bad,'N50'));
"""
        run=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
