"""Private fixture checks for the authentic shell's canonical Home composition."""
from hashlib import sha256
import base64
import shutil
import subprocess
import unittest

from gb_backend.web.desk.quant_lab_shell import HOME_JS,quant_lab_preview_document
from gb_backend.web.desk.research import INSTRUMENT_ANALYSIS_HTML, SCAN_HTML, SCAN_JS, WORKSPACE_HTML


class QuantLabHomeShellTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required for warm input lifecycle")
    def test_quant_warm_input_lifecycle(self):
        doc,_=quant_lab_preview_document()
        start=doc.index("const quantWarm=(()=>{")
        end=doc.index("\nconst quantResearch=",start)
        fixture=r"""
const assert=require('node:assert/strict');
let uid='owner-a',actual='owner-a',role='trader',actualRole='trader',gbQuantPage='home',cleared=0,now=100,queued=null;
const document={hidden:false},navigator={onLine:true};
const performance={now:()=>now};
const setTimeout=(f,ms)=>{if(ms===1000)queued=f;return 1;},clearTimeout=()=>{};
let duringAuth=null;
const data={holdings:{source:'manual_unverified',items:[{symbol:'OWN'}]},watchlist:{items:[]}};
const quantSession={account:()=>uid,request:async(path,{surface})=>({surface,outcome:'ready',data:surface==='builder'?{items:[]}:data})};
const fetch=async()=>{if(duringAuth)duringAuth();return {ok:true,status:200,json:async()=>({uid:actual,role:actualRole})};};
const clearQuantSession=()=>{cleared++;};
async function warm(){quantWarm.start({uid,role,watch:{state:'unavailable'}});await queued();}
"""
        checks=r"""
(async()=>{
 await warm();assert.deepEqual(await quantWarm.take('portfolio'),data);
 assert.equal(await quantWarm.take('portfolio'),null);
 await warm();quantWarm.invalidate('portfolio');assert.equal(await quantWarm.take('portfolio'),null);
 await warm();duringAuth=()=>quantWarm.invalidate('portfolio');assert.equal(await quantWarm.take('portfolio'),null);duringAuth=null;
 await warm();now+=12001;assert.equal(await quantWarm.take('portfolio'),null);
 await warm();actual='owner-b';assert.equal(await quantWarm.take('portfolio'),null);assert.equal(cleared,1);actual=uid;
 await warm();actualRole='researcher';assert.equal(await quantWarm.take('portfolio'),null);assert.equal(cleared,2);actualRole=role;
 await warm();actualRole=undefined;assert.equal(await quantWarm.take('portfolio'),null);assert.equal(cleared,3);actualRole=role;
 await warm();quantWarm.stop();assert.equal(await quantWarm.take('portfolio'),null);
 await warm();document.hidden=true;assert.equal(await quantWarm.take('portfolio'),null);
 document.hidden=false;queued=null;quantWarm.start({uid,role:'unknown',watch:{state:'unavailable'}});assert.equal(queued,null);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        out=subprocess.run(["node"],input=fixture+doc[start:end]+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(out.returncode,0,out.stderr)

    def test_classic_builder_backtest_saves_exact_private_copy_before_opening_saved_form(self):
        doc,_=quant_lab_preview_document()
        self.assertIn('id="quantBuilderBacktest">▶ Backtest',doc)
        self.assertIn('const me=managedBuilder?managedViewer:await identity()',doc)
        self.assertIn('managedViewer=null;++scopeRevision',doc)
        start=doc.index("function nextBacktestCopyName(")
        end=doc.index("let resultRevision",start)
        handler=doc[start:end]
        busy_start=doc.index("function setBuilderBusy(next){")
        busy_end=doc.index("const INAME=",busy_start)
        busy_state=doc[busy_start:busy_end]
        guard_start=doc.index("function draftBacktestWindow(){")
        guard_end=doc.index("async function sendToSecureLibrary()",guard_start)
        guard=doc[guard_start:guard_end]
        actions_start=doc.index("function showSavedActions(r){")
        actions_end=doc.index("function evidencePayoffChart(",actions_start)
        saved_actions=doc[actions_start:actions_end]
        self.assertIn("'/api/workspace/strategies/save'",handler)
        self.assertNotIn("'/api/workspace/backtest/saved'",handler)
        self.assertNotIn("/trading/",handler)
        if shutil.which("node"):
            fixture="""
const assert=require('node:assert/strict');
const managedBuilder=true,quickBacktest={disabled:false},editor={hidden:false};
const label={value:'Example',focus(){focused++}},instrument={value:'N50'},names={N50:'Nifty 50'};
const library={value:''},copyLegs={disabled:true},actions={querySelector:()=>mounted?panel:null,append(){mounted=true;}};
let GB_LONG_BACKTEST_UI_ENABLED=false,requestedWindows=[],explicitStarts=[];
const user={uid:'owner-a'};let builderScope='owner-a',scopeRevision=0,epoch=0;
let S={general:{lots:1},ind:{},cases:[{on:true,entry:[],exit:[]}]};
let focused=0,scrolled=0,busy=false,dirty=true,savedRevision=null,gbChatPage='quant-builder',notice='';
let invalid=false,mounted=false,records=[{strategy_id:'original-id',name:'Example'},{strategy_id:'old-copy-id',name:'Example Copy 1'}];
let calls=[],truncated=false,onSave=null,saveError=false;
const invalidField={focus(){focused++}};
const document={querySelector:()=>invalid?invalidField:null,querySelectorAll:()=>[],getElementById:id=>id==='quantBuilderBacktest'?quickBacktest:null};
const toastMsg=x=>notice=x;
const GB_DRAFT_RUN_INVALID='Finish the invalid numeric input before running a backtest.';
const conditionGroupSummary=()=>({});
const panel={open:false,querySelector:()=>label,scrollIntoView:()=>scrolled++,gbStartExactDraftBacktest:async window=>{assert.equal(panel.open,true);explicitStarts.push(window);}};
const check=async()=>{};
const refreshLibrary=async()=>({items:records,truncated});
const clearSavedActions=()=>{savedRevision=null;mounted=false;panel.open=false;};
const node=()=>({});
const savedBacktestPanel=(r,host,cross,requested)=>{assert.equal(host,actions);assert.equal(cross,null);requestedWindows.push(requested);return panel;};
const api=async(path,body)=>{
 calls.push({path,body});if(onSave)onSave();if(saveError)throw Error('Unconfirmed connection');
 const saved={strategy_id:'new-'+calls.length,snapshot_hash:'a'.repeat(64),instrument:body.instrument,name:body.name,is_public:false};
 records=[...records,saved];return saved;
};
"""
            checks="""
(async()=>{
 invalid=true;await quickBacktest.onclick();
 assert.equal(calls.length,0);assert.equal(panel.open,false);assert.equal(focused,1);assert.match(notice,/numeric/);
 invalid=false;
 S.general.from='2024-10-01';S.general.to='2026-12-31';
 await quickBacktest.onclick();assert.equal(calls.length,0);assert.equal(panel.open,false);assert.match(notice,/No shortened run/);
 S.general.from='2026-02-30';await quickBacktest.onclick();assert.equal(calls.length,0);assert.match(notice,/valid Backtest/);
 S.general.from='2027-01-01';await quickBacktest.onclick();assert.equal(calls.length,0);assert.match(notice,/chronological/);
 delete S.general.from;delete S.general.to;
 truncated=true;await quickBacktest.onclick();assert.equal(calls.length,0);assert.match(notice,/incomplete/);
 truncated=false;setBuilderBusy(true);assert.equal(quickBacktest.disabled,true);await quickBacktest.onclick();assert.equal(calls.length,0);
 setBuilderBusy(false);assert.equal(quickBacktest.disabled,false);
 await quickBacktest.onclick();
 assert.equal(calls.length,1);assert.equal(calls[0].path,'/api/workspace/strategies/save');
 assert.deepEqual(calls[0].body,{name:'Example Copy 2',instrument:'N50',settings:S,principal_uid:'owner-a'});
 assert.notEqual(calls[0].body.settings,S);assert.equal(savedRevision.strategy_id,'new-1');
 assert.equal(label.value,'Example');assert.equal(dirty,false);assert.equal(panel.open,true);assert.equal(scrolled,1);
 await quickBacktest.onclick();assert.equal(calls.length,1);assert.equal(scrolled,2);
 invalid=true;await quickBacktest.onclick();assert.equal(scrolled,2);assert.equal(calls.length,1);invalid=false;
 gbChatPage='res';await quickBacktest.onclick();assert.equal(scrolled,2);
 gbChatPage='quant-builder';dirty=true;savedRevision=null;mounted=false;panel.open=false;
 onSave=()=>{S.general.lots=2;};await quickBacktest.onclick();
 assert.equal(calls.length,2);assert.equal(calls[1].body.settings.general.lots,1);assert.equal(S.general.lots,2);
 assert.equal(panel.open,false);assert.equal(savedRevision,null);onSave=null;
 saveError=true;await quickBacktest.onclick();await quickBacktest.onclick();
 assert.equal(calls.length,3);assert.match(notice,/not confirmed/);assert.equal(panel.open,false);assert.equal(busy,false);
 assert.equal(Array.from(nextBacktestCopyName('😀'.repeat(100),[])).length,100);
 assert.deepEqual(requestedWindows,[null]);
 saveError=false;GB_LONG_BACKTEST_UI_ENABLED=true;
 S.general.from='2024-10-01';S.general.to='2026-12-31';
 await quickBacktest.onclick();
 assert.equal(calls.length,4);assert.equal(panel.open,true);
 assert.deepEqual(requestedWindows.at(-1),{first:'2024-10-01',last:'2026-12-31'});
 assert.equal(calls.at(-1).body.settings.general.from,'2024-10-01');
 assert.equal(calls.at(-1).body.settings.general.to,'2026-12-31');
 assert.deepEqual(explicitStarts,[{first:'2024-10-01',last:'2026-12-31'}]);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
            checked=subprocess.run(["node"],input=fixture+busy_state+guard+saved_actions+handler+checks,text=True,capture_output=True,timeout=15)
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
        self.assertIn('<dialog id="drawer" aria-labelledby="quantDrawerTitle">',doc)
        self.assertIn('<nav id="bnav" aria-label="Main shortcuts" hidden>',doc)
        self.assertIn('aria-controls="drawer" aria-expanded="false" hidden',doc)
        self.assertIn('id="gbQuickBar" class="gb-quick-bar" hidden',doc)
        self.assertNotIn('id="quantNav"',doc.split('<main>',1)[1].split('</main>',1)[0])
        self.assertIn("res:['quant-builder','pre','mchart','paper','data']",doc)
        self.assertIn('quantNavigation.enable(false)',doc)

    def test_advanced_chart_mounts_existing_research_without_automatic_request(self):
        from gb_backend.web.desk_instrument_view import INSTRUMENT_HTML
        from gb_backend.web.desk.advanced_chart_research import JS
        doc,_=quant_lab_preview_document()
        self.assertIn('id="quantAdvancedResearchCard"',doc)
        self.assertIn('id="deskAdvancedResearchCard"',INSTRUMENT_HTML)
        self.assertIn('dockEquation(panel,',JS)
        self.assertIn('dockHistoricalResearch(panel,',JS)
        self.assertNotIn('/api/workspace/labs/options/history/read',JS)
        self.assertNotIn('/api/workspace/labs/equation',JS)
        self.assertNotIn('api(',JS[JS.index('function bindAdvancedResearchCard'):JS.index('function mountAdvancedResearch')])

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
        self.assertIn("else td.textContent=scanDisplayedValue(r,k)??'Unavailable'",doc)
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
        for op in ("labs/options/history/expiries","labs/options/history/contracts","labs/options/history/read",
                   "labs/options/history/snapshot","labs/replay/prepare","labs/replay/reopen"):
            self.assertIn("'"+op+"'",allowlist)
        self.assertIn("body?.account_id!==null",doc)
        if shutil.which("node"):
            session=doc[doc.index("const quantSession=(()=>{"):doc.index("return {request,account:()=>principal",doc.index("const quantSession=(()=>{"))]
            end=doc.index("})();",doc.index("return {request,account:()=>principal",doc.index("const quantSession=(()=>{")))+len("})();")
            session=doc[doc.index("const quantSession=(()=>{"):end]
            fixture=r"""
const assert=require('node:assert/strict'),calls=[];
const fetch=async(path,args)=>{calls.push({path,args});return {status:200,ok:true,json:async()=>({live:false})};};
const clearQuantSession=()=>{};
"""
            check=r"""
(async()=>{
 quantSession.enable('fixture-owner');
 for(const path of ['expiries','contracts','read']) {
   await quantSession.request('/api/workspace/labs/options/history/'+path,{account_id:null});
   await assert.rejects(()=>quantSession.request('/api/workspace/labs/options/history/'+path,{account_id:'real-account'}),/central archive history only/);
   await assert.rejects(()=>quantSession.request('/api/workspace/labs/options/history/'+path,{}),/central archive history only/);
 }
 await quantSession.request('/api/workspace/labs/options/history/snapshot',{expected_sha256:null});
 await quantSession.request('/api/workspace/labs/replay/prepare',{});
 await quantSession.request('/api/workspace/labs/replay/reopen',{});
 assert.equal(calls.length,6);assert.ok(calls.every(x=>x.args.headers['X-GB-Principal']==='fixture-owner'));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
            run=subprocess.run(["node","-"],input=fixture+session+check,text=True,capture_output=True,timeout=15)
            self.assertEqual(run.returncode,0,run.stderr)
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
        self.assertIn('<div id="quantCopilot" hidden>'+GB_POPUP_PREVIEW_HTML+BUILDER_CHAT_HTML,doc)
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

    @unittest.skipUnless(shutil.which("node"),"Node required for bounded model citation display")
    def test_quant_optional_model_review_displays_only_exact_existing_evidence(self):
        doc,_=quant_lab_preview_document()
        self.assertIn("...(explain?{explain:true}:{})",doc)
        a=doc.index("function gbRenderQuantModelReview(")
        b=doc.index("function gbRenderHistoricalResearch(",a)
        harness=r"""
const assert=require('node:assert/strict'),rows=[];
const node=(tag,value)=>String(value),host={append:(...v)=>rows.push(...v)};
"""
        checks=r"""
const base={evidence:[{label:'Stored close',value:105},{label:'ATR 14',value:null}]};
gbRenderQuantModelReview(host,{...base,model_review:{state:'selected_evidence',items:[{label:'Stored close',value:'105'}]}});
assert(rows.includes('Evidence selected by the local model')&&rows.includes('Stored close: 105'));
rows.length=0;gbRenderQuantModelReview(host,{...base,model_review:{state:'selected_evidence',items:[{label:'Invented target',value:'999'}]}});
assert(!rows.some(x=>x.includes('999'))&&rows.some(x=>x.includes('not verified')));
rows.length=0;gbRenderQuantModelReview(host,{...base,model_review:{state:'selected_evidence',items:[{label:'ATR 14',value:'null'}]}});assert(rows.some(x=>x.includes('not verified')));
rows.length=0;gbRenderQuantModelReview(host,{...base,model_review:{state:'not_configured',items:[]}});
assert(rows.includes('Local model not configured.'));
"""
        result=subprocess.run(["node"],input=harness+doc[a:b]+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    @unittest.skipUnless(shutil.which("node"),"Node required for unread badge privacy")
    def test_quant_global_unread_badge_has_owner_and_request_fence(self):
        doc,_=quant_lab_preview_document()
        self.assertEqual(doc.count('id="quantNoticeBell"'),1)
        a=doc.index("const quantUnread=(()=>{")
        b=doc.index("\nconst quantWarm=",a)
        harness=r"""
const assert=require('node:assert/strict');
const make=()=>({hidden:false,dataset:{},setAttribute(k,v){this[k]=v},append(){},prepend(){},textContent:''});
const bell=make(),nav=make(),badge=make(),document={hidden:false};
const $=id=>({'#quantNoticeBell':bell,'#quantNavAlerts':nav,'#quantUnreadBadge':badge}[id]);
const h=()=>make(),ic=()=>'',showQuantPage=()=>{},quantSession={account:()=>uid};
let uid='owner-a';
"""
        checks=r"""
quantUnread.bind(uid);assert.equal(bell.hidden,false);assert.equal(badge.textContent,'?');
const old=quantUnread.begin(),fresh=quantUnread.begin();quantUnread.finish(old,100);assert.equal(badge.textContent,'?');
quantUnread.finish(fresh,7);assert.equal(badge.textContent,'7');assert.match(bell['aria-label'],/7 unread/);
const reset=quantUnread.begin(true);assert.equal(badge.textContent,'?');quantUnread.finish(reset,0);assert.equal(badge.textContent,'0');
const stale=quantUnread.begin();quantUnread.clear();uid='owner-b';quantUnread.bind(uid);quantUnread.finish(stale,7);assert.equal(badge.textContent,'?');
const latest=quantUnread.begin();quantUnread.finish(latest,null);assert.equal(badge.dataset.state,'unknown');
quantUnread.clear();assert.equal(bell.hidden,true);assert.equal(badge.textContent,'?');
"""
        result=subprocess.run(["node"],input=harness+doc[a:b]+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    @unittest.skipUnless(shutil.which("node"),"Node required for historical command rendering")
    def test_mobile_historical_research_rendering_does_not_claim_builder_run(self):
        doc,_=quant_lab_preview_document()
        self.assertIn("['research','risk','regime','structure','backtest','walkforward','levels','gaps']",doc)
        self.assertIn("['levels','gaps'].includes(scope.task)?'/api/workspace/gb-ai/query'",doc)
        start=doc.index("function gbRenderHistoricalResearch(host,r){")
        end=doc.index("gbChatEl('gbForm').onsubmit",start)
        check=r"""
const assert=require('node:assert/strict'),rows=[];
const node=(tag,text)=>String(text),host={append:(...items)=>rows.push(...items)};
"""
        assertions=r"""
const safe={live:false,execution_eligible:false,point_in_time_verified:false,status:'insufficient_history'};
gbRenderHistoricalResearch(host,{task:'backtest',validation:safe});
assert(rows.some(x=>x.includes('Fixed-rule historical replay')));
assert(rows.some(x=>x.includes('Not the saved Builder strategy')));
assert(rows.some(x=>x.includes('No performance estimated')));
assert.throws(()=>gbRenderHistoricalResearch(host,{task:'backtest',validation:{...safe,live:true}}),/Invalid historical/);
rows.length=0;gbRenderHistoricalResearch(host,{task:'walkforward',walkforward:safe});
assert(rows.includes('Chronological walk-forward'));
rows.length=0;gbRenderHistoricalResearch(host,{task:'levels',levels_analysis:{state:'ok',levels:[{kind:'support',price:100,touches:2}]}});
assert(rows.some(x=>x.includes('100')&&x.includes('2 observed')));
rows.length=0;gbRenderHistoricalResearch(host,{task:'gaps',gap_analysis:{state:'ok',up:{n:8,state:'ok',fill_rate_pct:50,fill_rate_wilson_low_pct:21},down:{n:0,state:'insufficient'}}});
assert(rows.includes('up filled %: 50'));assert(rows.some(x=>x.includes('Insufficient down')));
"""
        result=subprocess.run(["node"],input=check+doc[start:end]+assertions,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    @unittest.skipUnless(shutil.which("node"),"Node required for visible report context contract")
    def test_copilot_reads_the_current_result_without_requiring_the_same_draft(self):
        doc,_=quant_lab_preview_document()
        self.assertIn("resultsReport.contains(r.panel)",doc)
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
const gbChatEl=()=>({replaceChildren(){}});
const gbChatSession=()=>{};
const result={strategy_id:'a',snapshot_hash:'1',backtest_performed:true,execution_eligible:false,live_orders_enabled:false,
 dataset:{},result:{stats:{all:{n:1,net:40,dd:5,win:100}},meta:{days:1},trades:[{date:'2026-11-26'}]}};
const identity={strategy_id:'a',snapshot_hash:'1'};
let resultRow=identity;
const panel={isConnected:true,open:true};
const resultsReport={contains:p=>p===panel};
gbAcceptVisibleBacktest(identity,result,panel);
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
    def test_add_library_legs_keeps_independent_rules_and_draft_scope(self):
        import json
        from gb_backend.web.desk.routes import builder_rule_metadata,builder_javascript
        original=builder_javascript(managed=True)
        plan=original.split("function planLibraryLegCopy",1)[1].split("async function importLibraryLegs",1)[0]
        script="const META="+json.dumps(builder_rule_metadata())+";\nfunction planLibraryLegCopy"+plan+r"""
const assert=require('node:assert/strict');
const conditionGroupSummary=()=>({error:null});
const current=structuredClone(META.defaults), incoming=structuredClone(META.defaults);
current.general.capital=75000; current.general.from='2026-01-02'; current.cases[0].opt='CE';
incoming.general.capital=620000; incoming.general.from='2026-02-02';
incoming.cases[0].opt='PE'; incoming.cases[0].action='SELL';
incoming.cases[0].entry[0].op='below'; incoming.cases[0].tp.val=55;
const before=JSON.stringify(current), src=JSON.stringify(incoming);
const groups=planLibraryLegCopy(current,incoming);
assert.equal(groups.length,1);
assert.equal(groups[0].opt,'PE'); assert.equal(groups[0].action,'SELL');
assert.equal(groups[0].entry[0].op,'below'); assert.equal(groups[0].tp.val,55);
groups[0].entry[0].op='above';
assert.equal(JSON.stringify(current),before); assert.equal(JSON.stringify(incoming),src);
const bad=structuredClone(incoming); bad.ind.rsi.len=70;
assert.throws(()=>planLibraryLegCopy(current,bad),/Indicator/);
bad.ind=structuredClone(incoming.ind); bad.cases[0].basket.mtm_sl=3600;
assert.throws(()=>planLibraryLegCopy(current,bad),/basket/);
bad.cases[0].basket=structuredClone(META.case.basket); bad.general.lots=2;
assert.throws(()=>planLibraryLegCopy(current,bad),/quantity/);
"""
        out=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(out.returncode,0,out.stderr)
        self.assertIn("cases:[...into.cases,...groups]",original)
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
            "/api/admin/data-center/scheduler","/api/admin/quant-lab/preload",
            "/api/admin/announcements/create","/api/admin/announcements/withdraw",
            "/api/admin/gb-ai/blind-research"})
        # The existing read-only blind evidence endpoint uses an explicit POST
        # cursor under the owner gate. Preserve the full prior owner GET scope.
        from gb_backend.web.desk.quant_lab_shell import SCAN_BRIDGE_JS
        gate=SCAN_BRIDGE_JS.split("const ownerAdmin=role==='owner'&&(method==='GET'",1)[1].split("const announcementRead=",1)[0]
        get_gate,post_gate=gate.split(": [",1)
        paths=lambda value:set(__import__("re").findall(r"'(/api/[a-z/-]+)'",value))
        self.assertEqual(paths(get_gate),{
            "/api/admin/guardian","/api/admin/users","/api/admin/data-center",
            "/api/admin/data-center/archive-dates","/api/admin/data-center/private-upstox-dates",
            "/api/admin/data-center/scheduler","/api/admin/quant-lab/preload",
            "/api/workspace/brokers/upstox-intake-status"})
        self.assertEqual(paths(post_gate),{
            "/api/admin/invites","/api/admin/data-center/scheduler",
            "/api/admin/announcements/create","/api/admin/announcements/withdraw",
            "/api/admin/gb-ai/blind-research"})
        self.assertIn(".includes(target)",get_gate)
        self.assertIn(".includes(path)",post_gate)
        for key in ("quantAdmin-health","quantAdmin-users","quantAdmin-data","quantInviteForm","quantSchedulerPause","quantBlindAudit"):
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
        self.assertIn("api('/api/workspace/gb-ai/journal',undefined",view)
        self.assertNotIn("api('/api/workspace/quant-lab/market-intelligence'",view)
        self.assertIn("Confidence: not calibrated",view)
        self.assertIn("fetch('/api/workspace/quant-lab/market-intelligence'",HOME_JS)
        self.assertIn("quantHomeMoverRows(b)",HOME_JS)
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
 catalog_count:4,matched:3,missing:1,advancing:2,declining:1,unchanged:0,
 leaders:[{symbol:'TCS',change_pct:'1.0000'}],laggards:[{symbol:'INFY',change_pct:'-0.0000'}]};
const r={live:false,execution_eligible:false,snapshot_atomic:false,spot,breadth};
assert.deepEqual(quantHomeMarketReceipt(r,'N50').trace,[at('18'),at('19')]);
assert.equal(quantHomeMarketReceipt(r,'BN').breadth.missing,1);
assert.deepEqual(quantHomeMoverRows(breadth),{leaders:breadth.leaders,laggards:breadth.laggards});
assert.equal(quantHomeMoverRows({...breadth,laggards:[{symbol:'TCS',change_pct:'-1.0000'}]}),null);
for(const bad of [{...r,live:true},{...r,breadth:{...breadth,unchanged:2}},
 {...r,spot:spot.map(x=>({...x,last_observation:at('20')}))}])
 assert.throws(()=>quantHomeMarketReceipt(bad,'N50'));
"""
        run=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
