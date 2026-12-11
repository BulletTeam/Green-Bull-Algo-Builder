"""Private fixture checks for the authentic shell's canonical Home composition."""
from hashlib import sha256
import base64
import shutil
import subprocess
import unittest

from gb_backend.web.desk.quant_lab_shell import HOME_JS,quant_lab_preview_document
from gb_backend.web.desk.research import INSTRUMENT_ANALYSIS_HTML, SCAN_HTML, SCAN_JS, WORKSPACE_HTML


class QuantLabHomeShellTests(unittest.TestCase):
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

    @unittest.skipUnless(shutil.which("node"),"Node required for Screener bridge")
    def test_scan_research_preserves_timeframe_and_labels_latest_research(self):
        doc,_=quant_lab_preview_document()
        actions="const scanRowActions="+doc.split("const scanRowActions=",1)[1].split(";",1)[0]+";"
        script=actions+r"""
const assert=require('node:assert/strict');
let scanPage;
let args;
const openQuantAnalysis=(...value)=>{args=value;};
const instrument={exchange:'NSE',symbol:'FIXTURE'};
for(const timeframe of ['daily','weekly']){
 scanPage={timeframe};
 scanRowActions[0][1](instrument);
 assert.deepEqual(args,[instrument,timeframe]);
}
"""
        run=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertIn("(scanPage.cutoff_day||scanPage.criteria?.as_of)?'Latest Research':label",doc)

    def test_reuses_distinct_existing_research_views_without_provider_fetch(self):
        doc,_=quant_lab_preview_document()
        self.assertIn(INSTRUMENT_ANALYSIS_HTML,doc)
        self.assertIn(WORKSPACE_HTML,doc)
        for key in ("t-quant-labs","t-quant-analysis","labDetail","labForm","dockCanvas"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("researchChart=renderResearchCloseChart",doc)
        self.assertIn("quantSelectedInstrument,'daily'",doc)
        self.assertIn("quantSelectedInstrument,'weekly'",doc)
        allowlist=doc.split("const postOperations=new Set([",1)[1].split("]);",1)[0]
        self.assertIn("'labs/engines'",allowlist)
        self.assertNotIn("options/depth",allowlist)
        self.assertIn("options/history/read",allowlist)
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

    def test_archive_coverage_is_a_backtest_tool_not_a_primary_admin_menu(self):
        doc,_=quant_lab_preview_document()
        for key in ("t-data","quantDataOverview","quantArchiveRevision","quantArchiveForm"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertNotIn('id="quantNavData"',doc)
        self.assertIn('["Data", "Archive coverage", "data"]',doc)
        self.assertIn("res:['quant-builder','pre','mchart','paper','data']",doc)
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
        self.assertIn("quantBuilder.bind(snapshot.uid)",doc)
        self.assertNotIn('<a href="/strategy-builder"',doc)

    def test_chart_terminal_mounts_one_chart_with_archive_bound_controls(self):
        doc,_=quant_lab_preview_document()
        for key in ("ctFrames","ctTimeframe","ctDraw","ctIntel","ctEvidence","quantChartPlot",
                    "ctCompanion","ctAiTab","ctAiPanel","ctStrategyTab","ctStrategyPanel",
                    "ctInspection","ctInspectStamp","ctInspectFacts","ctInspectStudies","ctInspectClear"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("new DeskCandleChart(plot,{terminal:true})",doc)
        self.assertIn("'volume','ema','rsi','macd','dmi','bb_width'",doc)
        self.assertIn("chart.updateStoredMinutes(data)",doc)
        self.assertIn('<select id="ctTimeframe" aria-label="Chart timeframe" disabled>',doc)
        self.assertIn("chart.updateStored(data,next)",doc)
        self.assertIn("item?.instrument===instrument.symbol",doc)
        self.assertIn("document.body.classList.toggle('quant-chart-focus',chartMode)",doc)
        self.assertIn("gbQuantPage==='mchart'?selectQuantChartInstrument(item)",doc)
        self.assertIn("window:bucket==='intraday'?5:120,view:'terminal'",doc)
        self.assertIn("research.append(chart.researchToggle,chart.layers)",doc)

    def test_native_gb_ai_reuses_only_one_floating_chat_and_authorized_context(self):
        from gb_backend.web.desk.routes import BUILDER_CHAT_HTML
        doc,_=quant_lab_preview_document()
        from gb_backend.web.desk_gb_ai import GB_POPUP_PREVIEW_HTML
        self.assertIn('<div id="quantCopilot" hidden>'+GB_POPUP_PREVIEW_HTML+BUILDER_CHAT_HTML,doc)
        for key in ("gbPopupAlert","gbAlertSee","gbAlertChat","gbAlertIgnore","quantPopupEvidence"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("quantPopup.viewport(!chart.replaySource&&report?.exchange===selection?.exchange&&report?.symbol===selection?.symbol?bits:null)",doc)
        self.assertIn("gbStoredChartRsiDivergence(report,context,view,now)",doc)
        self.assertIn("!hush&&prefs.screen_context&&prefs.analysis",doc)
        self.assertIn("quantPopup.stop(true)",doc)
        for key in ("gbPanel","gbLauncher","gbForm"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertNotIn('id="quantNavAI"',doc)
        self.assertNotIn('id="t-sai"',doc)
        self.assertNotIn("['sai','GB AI']",doc)
        self.assertIn("gbChatHints?.screen_context===true?quantCopilotContext():null",doc)
        self.assertIn("if(gbQuantPage==='mchart')return quantChartTerminal.context();",doc)
        self.assertIn("if(gbQuantPage!=='stock'||!quantInstrumentReport?.instrument?.id)return null;",doc)
        self.assertIn("scope.instrument===context?context:null",doc)
        self.assertIn("gbWireChatMovement()",doc)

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
            "/api/admin/data-center/scheduler","/api/admin/quant-lab/preload"})
        for key in ("quantAdmin-health","quantAdmin-users","quantAdmin-data","quantInviteForm","quantSchedulerPause"):
            self.assertEqual(doc.count(f'id="{key}"'),1)
        self.assertNotIn("/api/admin/brokers",doc)
        self.assertIn("api('/api/workspace/brokers/connect',{id:account.id}",doc)
        self.assertIn("api('/api/workspace/routing',{...body,data_mode:'own',revision:rev}",doc)
        self.assertNotIn("/api/workspace/brokers/profile",doc)

    def test_health_uses_own_saved_outcomes_without_claiming_prediction_accuracy(self):
        doc,_=quant_lab_preview_document()
        self.assertEqual(doc.count('id="quantAdminScore"'),1)
        self.assertIn("api('/api/workspace/gb-ai/scorecard',undefined,q.signal)",doc)
        self.assertIn("c.pending+c.completed!==c.saved",doc)
        self.assertIn("data.point_in_time_verified!==false",doc)
        self.assertIn("These outcomes are not AI prediction accuracy.",doc)
        self.assertIn("This account’s saved outcome summary is unavailable.",doc)
        self.assertIn("'quantAdminReports','quantAdminScore','quantAdminUsers'",doc)

    def test_execution_read_lifecycle_is_abortable_without_aborting_mutations(self):
        doc,_=quant_lab_preview_document()
        paper=doc.split("const quantPaper=(()=>{",1)[1].split("const quantAccount",1)[0]
        for read in ("listRead?.abort()", "checkpointRead?.controller.abort()",
                     "checkpointRead?.runId===item.run_id",
                     "trading/runs',undefined,controller.signal",
                     "trading/templates',undefined,controller.signal",
                     "trading/chart',{run_id:item.run_id},controller.signal"):
            self.assertIn(read,paper)
        self.assertIn("request('/api/workspace/trading/start',{...scope(staged.item),route:staged.route})",paper)
        self.assertIn("request('/api/workspace/trading/paper/stop',{run_id:item.run_id})",paper)

    def test_portfolio_uses_existing_manual_records_and_watchlist(self):
        from gb_backend.web.desk.markup import PORTFOLIO_HEADER, PORTFOLIO_MANUAL
        doc,_=quant_lab_preview_document()
        self.assertIn(PORTFOLIO_HEADER,doc)
        self.assertIn(PORTFOLIO_MANUAL,doc)
        for key in ("t-pf","holding","watch","watchlist","portfolioValuation"):
            self.assertEqual(doc.count(f'id="{key}"'),1,key)
        self.assertIn("afterPortfolioChange=()=>{quantHomeDirty=true;}",doc)
        broker=doc.split("const quantBrokerPortfolio=(()=>{",1)[1].split("const quantPortfolio=(()=>{",1)[0]
        manual=doc.split("const quantPortfolio=(()=>{",1)[1].split("const quantPortfolioAnalytics",1)[0]
        self.assertIn('id="quantBrokerPortfolio"',doc)
        self.assertIn("fetchButton.onclick=()=>void fetchReports(true)",broker)
        self.assertNotIn("void fetchReports()",broker)
        self.assertIn("if(!force||!canRead",broker)
        self.assertIn("quantWarm.take('portfolio')",broker)
        self.assertIn("'/api/workspace/quant-lab/portfolio-preview'",broker)
        self.assertIn('id="quantManualPortfolio" hidden',doc)
        self.assertIn("bookView.get(entry.account_id)??'holdings'",broker)
        self.assertIn("quantBrokerAnalytics.project(account,entry)",broker)
        self.assertIn("'qbpAnalysisLink').onclick=()=>showQuantPage('pfa')",broker)
        self.assertIn("'/api/workspace/brokers/portfolio',{account_ids:ids}",broker)
        self.assertIn("x.account_id!==ids[i]",broker)
        self.assertIn("quantBrokerAnalytics.observe(owner,account,entry)",broker)
        self.assertNotIn("/api/workspace/brokers/portfolio",manual)

    @unittest.skipUnless(shutil.which("node"),"Node required for the Workspace connection contract")
    def test_workspace_option_reads_cross_canonical_shell_with_principal(self):
        doc,_=quant_lab_preview_document()
        session=doc.split("const quantSession=",1)[1].split("const quantWarm=",1)[0]
        script="const quantSession="+session+r"""
const assert=require('node:assert/strict');
const prefix='/api/workspace/',calls=[];
const uid='bf1d00f2-1b1b-4b0c-b5e9-9dd73c487fa9';
const ops=[
 ['labs/options/history/expiries',{account_id:null,underlying:'NIFTY',year:2026,month:12}],
 ['labs/options/history/contracts',{account_id:null,underlying:'NIFTY',expiry:'2026-12-08',prefix:'24000',after:0}],
 ['labs/options/history/read',{account_id:null,underlying:'NIFTY',expiry:'2026-12-08',contracts:['fixture-option'],
   day:'2026-12-07',assumptions:{iv_pct:'18',rate_pct:'6'}}],
];
globalThis.fetch=async(path,init)=>{
 calls.push({path,init});const [op,body]=ops[calls.length-1];
 assert.equal(path,prefix+op);
 assert.equal(init.method,'POST');assert.equal(init.credentials,'same-origin');
 assert.equal(init.mode,'same-origin');assert.equal(init.cache,'no-store');
 assert.equal(init.headers['X-GB-Principal'],uid);
 assert.deepEqual(JSON.parse(init.body),body);
 return {ok:true,json:async()=>({fixture:true,execution_eligible:false})};
};
(async()=>{
 await assert.rejects(quantSession.request(prefix+ops[0][0],ops[0][1]),/unavailable/);
 quantSession.enable(uid,'trader');
 await assert.rejects(quantSession.request(prefix+ops[0][0],ops[0][1]),/central option archive/);
 quantSession.enable(uid,'owner');
 for(const [op,body] of ops)await assert.rejects(quantSession.request(prefix+op,{...body,account_id:uid}),/central option archive/);
 await assert.rejects(quantSession.request(prefix+'labs/options/depth',{account_id:uid}),/unavailable/);
 for(const [op,body] of ops)assert.equal((await quantSession.request(prefix+op,body)).fixture,true);
 await assert.rejects(quantSession.request(prefix+ops[0][0]),/unavailable/);
 await assert.rejects(quantSession.request(prefix+'trading/live-start',{}),/unavailable/);
 await assert.rejects(quantSession.request(prefix+'labs/options/history/invalid',{}),/unavailable/);
 quantSession.suspend();
 await assert.rejects(quantSession.request(prefix+ops[0][0],ops[0][1]),/unavailable/);
 assert.equal(calls.length,3);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)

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

    def test_home_builds_chart_and_movers_from_auth_bound_archives(self):
        doc,_=quant_lab_preview_document()
        self.assertIn("quantSession.request('/api/workspace/quant-lab/market-intelligence',undefined,request.signal)",doc)
        self.assertIn("if(page==='home')void loadQuantDashboard();",doc)
        self.assertIn("resetQuantDashboard();quantNavigation.enable(false)",doc)
        self.assertIn("Archive · not live",doc)
        self.assertIn("document.createElementNS",HOME_JS)
        self.assertNotIn("Math.random()",HOME_JS)
        self.assertIn("openQuantAnalysis({exchange:'INDEX',symbol:selected.value},'daily');",HOME_JS)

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
const bars=[
 {at:'2026-12-10T15:35:00+05:30',close:'26005.25'},
 {at:'2026-12-10T15:38:00+05:30',close:'26009.25'},
 {at:'2026-12-10T15:39:00+05:30',close:'26010.25'}];
const chartReceipt=fixture.spot.map(p=>({...p,recent_observations:p.instrument==='N50'?bars:[p.last_observation]}));
assert.deepEqual(quantDashboardTrace(chartReceipt).get('N50'),bars.slice(1));
assert.equal(quantDashboardTrace(chartReceipt).get('BN').length,1);
assert.throws(()=>quantDashboardTrace(chartReceipt.map(p=>({...p,live:true}))));
assert.throws(()=>quantDashboardTrace(chartReceipt.map(p=>({...p,recent_observations:bars.slice(0,2)}))));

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
