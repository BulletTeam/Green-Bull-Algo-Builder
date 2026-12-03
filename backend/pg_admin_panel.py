"""Small separate HTTPS identity/admin UI. No trading routes, no external scripts."""
from starlette.responses import HTMLResponse,Response
from starlette.routing import Route
from desk_chart_view import CHART_JS,CHART_CSS
from desk_instrument_view import INSTRUMENT_HTML,INSTRUMENT_JS,INSTRUMENT_CSS
from desk_gb_ai import AI_HTML,AI_JS,AI_CSS

HTML="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Green Bull Private Desk</title><link rel="stylesheet" href="/desk.css"><script src="/desk.js" defer></script>
<main><h1>Green Bull Private Desk</h1><p>Development workspace · Live order routing disabled</p><p id="message" role="status"></p>
<section id="auth"><h2>Sign in / Invite-only registration</h2><form id="login"><label>Username<input name="username" required autocomplete="username"></label><label>Password<input type="password" name="password" required autocomplete="current-password"></label><button>Sign in</button></form>
<form id="signup"><label>Username<input name="username" required></label><label>New password<input type="password" name="password" minlength="12" required autocomplete="new-password"></label><label>Invitation<input name="invite" required autocomplete="off"></label><button>Register</button></form></section>
<section id="workspace" hidden><h2 id="principal"></h2><button id="logout">Sign out</button><button id="logoutAll">Sign out all sessions</button><button id="gbLauncher" type="button">GB AI · Hey GB</button><nav id="deskNavigation" aria-label="Workspace sections"><a href="#deskPortfolio">Portfolio</a><a href="#deskBrokers">Brokers &amp; security</a><a href="#deskRouting">Data routing</a><a href="#deskPaper">Trading</a><a href="#deskExecution">Execution &amp; risk</a><a href="#deskCharts">Charts</a><a href="#deskReports">Broker reports</a><a href="#deskArchive">History</a></nav><div id="deskPanels"><div class="desk-panel" id="deskPortfolio" role="region" aria-label="Portfolio and watchlist"><header class="desk-panel-head"><span>PORTFOLIO</span><h3>Holdings &amp; watchlist</h3><p>Manual records · not broker verified</p></header><div class="portfolio-toolbar"><button id="portfolioRefresh" type="button">Refresh portfolio</button><p id="portfolioStatus" role="status">Checking manual records…</p></div><div id="portfolioValuation" class="research-grid" aria-label="Stored close illustration"></div><p id="portfolioValuationNote" class="portfolio-note">Stored close illustration only · not broker verified or live P&amp;L</p><h4>Broker portfolio snapshots</h4><p class="portfolio-note">Read-only, account-specific reports. Not streaming, not combined with manual holdings or other accounts.</p><p><a class="portfolio-report-link" href="#deskReports">Fetch or refresh broker reports ↓</a></p><div id="portfolioGroww" class="broker-portfolio" aria-live="polite"></div><div id="portfolioKotak" class="broker-portfolio" aria-live="polite"></div><h4>Manual holdings · not broker verified</h4><form id="holding"><input type="hidden" name="id"><input type="hidden" name="revision"><label>Symbol<input name="symbol" required></label><label>Exchange<select name="exchange"><option>NSE</option><option>BSE</option></select></label><label>Quantity<input name="quantity" inputmode="decimal" required></label><label>Average price (INR)<input name="average_price" inputmode="decimal" required></label><div class="portfolio-actions"><button id="holdingSave">Save holding</button><button id="holdingCancel" type="button" hidden>Cancel edit</button></div></form><div id="holdings"></div>
<h3>Watchlist</h3><form id="watch"><label>Symbol<input name="symbol" required></label><label>Exchange<select name="exchange"><option>NSE</option><option>BSE</option></select></label><button>Add symbol</button></form><div id="watchlist"></div>
</div><div class="desk-panel" id="deskBrokers" role="region" aria-label="Broker accounts and security"><header class="desk-panel-head"><span>ACCOUNT SECURITY</span><h3>Broker configuration</h3><p>Read-only connections · encrypted profiles</p></header><p>Saved automatic login profiles are encrypted. Anyone who compromises the server and its vault key could use these credentials. Save only your own authorized account; Kotak MPIN and TOTP seed together grant sensitive access. Remove token to erase the saved profile.</p><div id="brokerConnections" role="status"></div><button id="connectBrokers" hidden>Connect saved brokers</button><div id="brokers"></div><form id="brokerToken"><label>Assigned account<select name="id" id="brokerSelect" required></select></label><label>Access token<input name="access_token" type="password" autocomplete="off" required maxlength="4096"></label><button>Save encrypted token</button></form>
<form id="brokerProfile" hidden><label>Assigned supported account<select name="id" id="profileSelect" required></select></label><label>API key / consumer token<input name="access_token" type="password" autocomplete="off" required maxlength="4096"></label><label>TOTP secret (Base32 seed, not a six-digit code)<input name="totp_secret" type="password" autocomplete="off" required maxlength="256"></label><div id="kotakProfileFields" hidden><label>Kotak registered mobile<input name="mobile" type="tel" autocomplete="off" maxlength="24"></label><label>Kotak MPIN<input name="mpin" type="password" autocomplete="off" maxlength="6"></label></div><label><input type="checkbox" id="profileConsent" required> I authorize encrypted storage and automatic read-only broker login after signing in; this replaces the current saved token/profile.</label><button>Save encrypted automatic login</button></form></div><div class="desk-panel" id="deskRouting" role="region" aria-label="Independent data and execution preferences"><header class="desk-panel-head"><span>ROUTING</span><h3>Market data and order broker</h3><p>Saved preferences · inactive until integrated</p></header><p>Choose data and execution separately. Central Groww is a planned internal feed, not active. Saving does not start any feed or trading.</p><form id="routingForm" hidden><label>Data mode<select name="data_mode" id="routingMode"><option value="own">Own assigned broker</option><option value="central_groww">Central Groww (planned, inactive)</option></select></label><label id="routingPrimaryLabel">Primary data account<select name="data_account_id" id="routingPrimary"></select></label><label>Backup data account<select name="backup_account_id" id="routingBackup"></select></label><label>Order execution account<select name="execution_account_id" id="routingExecution" required></select></label><button>Save routing preferences</button></form><div id="routingStatus" role="status"></div>
</div><div class="desk-panel" id="deskPaper" role="region" aria-label="Trading"><header class="desk-panel-head"><span>TRADING</span><h3>Paper / Live strategies</h3><p>Saved strategy runs · live orders disabled</p></header><label>Execution mode<select id="tradingMode"><option value="paper">Paper · simulated</option><option value="live">Live · disabled</option></select></label><button id="tradingRefresh" type="button">Refresh runs</button><p id="tradingStatus" role="status"></p><div id="tradingRuns"></div><div id="tradingStartPanel"><label>Saved strategy template<select id="tradingTemplate"><option value="">Select strategy</option></select></label><p id="tradingStartStatus" role="status">Select your saved strategy and data route below.</p><button id="tradingStart" type="button" disabled>Start Paper strategy</button></div><div id="paperFeedCheck"><header class="desk-panel-head"><span>PAPER TRADING</span><h3>Data source check</h3><p>Read-only candle check · does not start a strategy</p></header><p>Checks completed spot and matching CE/PE candles on the selected primary or backup data account. Test a temporary route without changing saved defaults. No strategy starts and no orders are sent. Only Groww checks are implemented here; unsupported sources never fall back automatically.</p><div id="paperRouteControls" hidden><label>Route for this check<select id="paperRouteMode"><option value="saved">Saved default</option><option value="override">Temporary strategy route</option></select></label><div id="paperRouteOverride" hidden><label>Primary data account<select id="paperRoutePrimary"></select></label><label>Backup data account<select id="paperRouteBackup"></select></label><label>Execution account (not contacted)<select id="paperRouteExecution"></select></label></div><label>Data account to check<select id="paperRouteRole"><option value="primary">Primary</option><option value="backup">Backup (explicit check)</option></select></label></div><p id="paperFeedSource" role="status">Select and save your own primary data account first.</p><form id="paperFeedForm" hidden><label>Exchange<select id="paperFeedExchange"><option>NSE</option><option>BSE</option></select></label><label>Exact catalog underlying symbol<input id="paperFeedSymbol" maxlength="80" required></label><label>Exact underlying exchange token<input id="paperFeedToken" inputmode="numeric" pattern="[0-9]{1,20}" required></label><label>Minimum days to expiry<input id="paperFeedDte" type="number" min="0" max="365" step="1" value="0" required></label><button type="submit">Check selected paper data source</button></form><div id="paperFeedResult" role="status"></div></div>
</div><div class="desk-panel" id="deskExecution" role="region" aria-label="Order intent journal and risk"><header class="desk-panel-head"><span>EXECUTION &amp; RISK</span><h3>Execution safety</h3><p>Preview only · Live routing disabled</p></header><p>Configure illustrative cash order preview limits. Emergency latch is sticky; no unlock or broker cancellation is available in this build.</p><div id="safety"></div><form id="safetyForm" hidden><label>Assigned account<select name="id" id="safetySelect" required></select></label><label>Maximum quantity<input name="max_quantity" type="number" min="1" max="999999999" required></label><label>Maximum gross order value (INR)<input name="max_gross" inputmode="decimal" required></label><button>Save preview limits</button></form>
<h3>Order intent journal · Never sent to broker</h3><p>Recorded cash order previews are immutable. This is not a live order book.</p><button id="intentRefresh">Refresh journal</button><div id="intentJournal"></div>

</div><div class="desk-panel" id="deskCharts" role="region" aria-label="Observed chart diagnostic"><header class="desk-panel-head"><span>MARKET CHARTS</span><h3>Chart workspace</h3><p>Read-only observation · incomplete candles</p></header><div id="chartOriginalMount"><div id="chartDiagnostic"><h3>Groww · Observed chart diagnostic</h3><p>Use an assigned Groww account and an exact exchange instrument token. The default diagnostic is bounded to 120 seconds. The opt-in market window requires a verified saved session and stops at its expiry or nominal market close, whichever is earlier. Observed candles are incomplete and volume is unavailable. Minimum timeframe 1 minute; the chart refreshes approximately once per second while visible.</p><form id="chartForm" hidden><label>Groww data account<select id="chartAccount" required></select></label><label>Exchange<select id="chartExchange"><option>NSE</option><option>BSE</option></select></label><label>Segment<select id="chartSegment"><option>CASH</option><option>FNO</option></select></label><label>Exchange token<input id="chartToken" inputmode="numeric" pattern="[0-9]{1,20}" required></label><label>Timeframe<select id="chartInterval"><option value="60">1 minute</option><option value="300">5 minutes</option><option value="900">15 minutes</option><option value="3600">1 hour</option></select></label><label>Observation duration<select id="chartDuration"><option value="diagnostic">Diagnostic (up to 120 seconds)</option><option value="market">Nominal market window (verified saved session required)</option></select></label><button>Start read-only chart</button><button type="button" id="chartRefresh">Refresh chart</button><button type="button" id="chartStop">Stop chart</button></form><div id="chartStatus" role="status"></div><div id="chartView"></div></div></div>
</div><div class="desk-panel" id="deskReports" role="region" aria-label="Read-only broker reports"><header class="desk-panel-head"><span>BROKER REPORTS</span><h3>Account observations</h3><p>Groww and Kotak · read-only</p></header><h4>Groww · Read-only portfolio fetch</h4><p>Assign your exact Groww UCC, then save a TOTP automatic login profile or a current access token. A saved TOTP profile reuses its valid broker-issued access token when available; otherwise it requests a fresh one. No real orders.</p><form id="growwFetch" hidden><label>Groww account<select name="id" id="growwSelect" required></select></label><label>Holding price observation<select id="growwValuationExchange"><option value="">Reports only (no extra quotes)</option><option value="NSE">NSE · matching ISINs only</option><option value="BSE">BSE · matching ISINs only</option></select></label><p class="portfolio-note">Optional quote valuation: up to 20 holdings per fetch; no exchange fallback. Stale or incomplete prices suppress the total.</p><button>Fetch Groww portfolio</button></form><div id="growwResult" role="status"></div>
<h3>Kotak Neo · Read-only portfolio fetch</h3><p>Assign your Kotak UCC and save the Trade API token first. MPIN and TOTP are used for this fetch only. No real orders.</p><form id="kotakFetch" hidden><label>Kotak account<select name="id" id="kotakSelect" required></select></label><label>Registered mobile<input name="mobile" type="tel" autocomplete="off" maxlength="24" required></label><label>MPIN<input name="mpin" type="password" inputmode="numeric" autocomplete="off" maxlength="6" required></label><label>Authenticator TOTP<input name="totp" type="password" inputmode="numeric" autocomplete="off" maxlength="6" required></label><button>Fetch Kotak portfolio</button><label><input type="checkbox" id="kotakReuse"> Enable read-only refresh for up to 15 minutes</label></form><div id="kotakControls" hidden><button id="kotakRefresh">Refresh now</button><button id="kotakStop">Disconnect refresh</button><label><input id="kotakAuto" type="checkbox"> Auto refresh every 60 seconds while visible</label></div><div id="kotakResult" role="status"></div>
</div><div class="desk-panel" id="deskArchive" role="region" aria-label="Private archive and imports"><header class="desk-panel-head"><span>DATA ARCHIVE</span><h3>History &amp; imports</h3><p>Stored records only · never live</p></header><h4>Private legacy imports (read-only)</h4><div id="imports"></div><h4>Private history archive (never live)</h4><div id="history"></div></div></div></section>
""" + INSTRUMENT_HTML + AI_HTML + """
<section id="admin" hidden><h2>Super Admin · Account Management</h2><form id="invite"><label>Username<input name="username" required></label><label>Role<select name="role"><option>trader</option><option>researcher</option><option>team_lead</option></select></label><button>Create invitation</button></form><output id="inviteResult"></output><h3>Assign unverified broker account</h3><form id="assignBroker"><label>Trader username<input name="username" required></label><label>Provider<select name="provider"><option>upstox</option><option>dhan</option><option>angel</option><option>fyers</option><option>breeze</option><option>shoonya</option><option>kotak</option><option>zerodha</option><option>flattrade</option><option>groww</option></select></label><label>Canonical account ID<input name="account" required></label><button>Assign account</button></form><h3>Central Live Data Sharing · Admin only</h3><p>Choose whether to request the internal shared Groww feed for staff. Each trader keeps their independent execution broker. This saves a preference only; live sharing is inactive until the authorized feed service is integrated.</p><form id="centralSharingForm" hidden><label><select id="centralSharingRequested"><option value="off">Off · use own broker feeds</option><option value="on">Request central Groww sharing</option></select></label><button>Save sharing preference</button></form><div id="centralSharingStatus" role="status"></div><h3>Central Market Data Center · stored history only</h3><button id="marketRefresh">Refresh coverage</button><div id="marketStatus"></div><h3>Users</h3><div id="users"></div><button id="next" hidden>Next page</button></section>
</main></html>"""
CSS="""*{box-sizing:border-box}body{margin:0;background:#0a1710;color:#e7f4ea;font:16px system-ui,sans-serif}main{max-width:780px;margin:auto;padding:24px}section{background:#13271b;border:1px solid #34513d;border-radius:14px;padding:18px;margin:16px 0}label{display:block;margin:12px 0}input,select,button{font:inherit;padding:10px;border:1px solid #64816c;border-radius:8px}input,select{width:100%;background:#0a1710;color:white}button{background:#91e5a9;color:#102418;margin:6px 8px 6px 0;cursor:pointer}button:disabled{opacity:.5}output{overflow-wrap:anywhere}article{border-top:1px solid #34513d;padding:12px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}[hidden]{display:none!important}
#deskNavigation{display:flex;gap:6px;flex-wrap:wrap;padding:12px 0 16px;margin-top:8px;border-top:1px solid #34513d}
#deskNavigation a{color:#b5f2c8;background:#203a2b;border:1px solid #42614a;padding:8px 12px;border-radius:8px;text-decoration:none;font-size:14px;line-height:1.3}
#deskNavigation a:focus-visible,#deskNavigation a:hover{outline:2px solid #a5edb9;outline-offset:2px}
#deskPanels{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;align-items:start}
.desk-panel{min-width:0;background:#101f17;border:1px solid #385141;border-radius:12px;padding:16px;scroll-margin-top:12px;overflow-wrap:anywhere}
.desk-panel:target{border-color:#a5edb9}
.desk-panel-head{border-bottom:1px solid #34513d;margin-bottom:14px;padding-bottom:10px}
.desk-panel-head span{font-size:11px;letter-spacing:.09em;color:#9dc5a8;font-weight:600}
.desk-panel-head h3{margin:4px 0;font-size:20px}
.desk-panel-head p{margin:5px 0 0;color:#b4c7ba;font-size:13px;line-height:1.4}
.desk-panel p{line-height:1.5}.desk-panel h4{margin:16px 0 8px}.desk-panel input[type=checkbox]{width:auto;accent-color:#91e5a9}
#deskBrokers #brokerProfile{margin-top:16px;padding-top:12px;border-top:1px solid #34513d}
#deskPanels input,#deskPanels select{min-width:0;max-width:100%}
.portfolio-toolbar,.portfolio-actions{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
#portfolioStatus,.portfolio-note{color:#b4c7ba;font-size:13px;margin:4px 0}
#portfolioValuation{margin:8px 0}.broker-portfolio{min-width:0;margin:8px 0;padding:10px;border:1px solid #385141;border-radius:8px;overflow-wrap:anywhere}.broker-portfolio h4{margin:0 0 8px}.broker-portfolio p{font-size:13px;margin:5px 0}.portfolio-report-link{color:#b5f2c8}.broker-portfolio details{margin:8px 0}.broker-portfolio summary{cursor:pointer}.holding-value{width:100%;font-size:12px;color:#b4c7ba}
#deskPortfolio article{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
#deskPortfolio article button:not(.instrument-link){font-size:13px;padding:6px 9px}
#holdingCancel{background:#263c30;color:#e7f4ea}
#deskPortfolio [aria-busy=true]{opacity:.7}
@media(min-width:1000px){
 main:has(>#workspace:not([hidden]):not(.instrument-open)){max-width:1440px}
 #deskPanels{grid-template-columns:repeat(2,minmax(0,1fr))}
 #deskCharts,#deskReports{grid-column:1/-1}
 #deskPortfolio form,#deskRouting form,#deskExecution form,#deskPaper form,#deskCharts form,#deskReports form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 12px;align-items:end}
 #deskPanels form button{justify-self:start}
 #deskPanels form label{min-width:0}
}
@media(max-width:600px){
 main{padding:12px}#workspace:not(.instrument-open){padding:12px}
 .desk-panel{padding:12px}#deskNavigation a{font-size:13px;padding:8px 10px}
}
"""
JS="""'use strict';
const $=id=>document.getElementById(id);
let cursor=null, epoch=0, kotakId=null, kotakTimer=null, kotakBusy=false;
let routingRevision=0,centralSharingRevision=0;
let paperFeedSelection=null,paperFeedGeneration=0,paperFeedBusy=false,paperRouteAccounts=[],paperRouteDefault=null;
function invalidatePaperFeed(){
 paperFeedGeneration++;$('paperFeedResult').replaceChildren();
}
function clearPaperFeed(){
 invalidatePaperFeed();paperFeedSelection=null;updateTradingStart();paperRouteAccounts=[];paperRouteDefault=null;$('paperFeedForm').reset();
 $('paperFeedForm').hidden=true;$('paperRouteControls').hidden=true;$('paperRouteOverride').hidden=true;
 $('paperRouteMode').value='saved';$('paperRouteRole').value='primary';
 for(const id of ['paperRoutePrimary','paperRouteBackup','paperRouteExecution'])$(id).replaceChildren();
 $('paperFeedSource').textContent='Select and save your own primary data account first.';
}
function selectPaperRoute(){
 invalidatePaperFeed();paperFeedSelection=null;$('paperFeedForm').hidden=true;updateTradingStart();
 const r=paperRouteDefault;if(!r||!r.revision)return;
 const override=$('paperRouteMode').value==='override',role=$('paperRouteRole').value;
 $('paperRouteOverride').hidden=!override;
 const route=override?{data_account_id:$('paperRoutePrimary').value||null,backup_account_id:$('paperRouteBackup').value||null,
                       execution_account_id:$('paperRouteExecution').value||null}:r;
 if((!override&&r.data_mode!=='own')||!route.data_account_id||!route.execution_account_id||
    route.data_account_id===route.backup_account_id){
  $('paperFeedSource').textContent='Select independent assigned data and execution accounts; central feed is inactive.';return;
 }
 const account=paperRouteAccounts.find(a=>a.id===(role==='primary'?route.data_account_id:route.backup_account_id));
 const execution=paperRouteAccounts.find(a=>a.id===route.execution_account_id);
 if(!account||!execution){$('paperFeedSource').textContent='Selected data or execution account unavailable';return;}
 $('paperFeedSource').textContent=role+' · '+account.provider+' · '+account.account+' | Execution: '+execution.provider+' · '+execution.account+' (not contacted)';
 if(account.provider!=='groww'){$('paperFeedSource').textContent+=' · Feed check unsupported';return;}
 if(!account.configured){$('paperFeedSource').textContent+=' · Save and connect your broker profile first';return;}
 paperFeedSelection={id:account.id,routing_revision:r.revision,...(role==='backup'?{source_role:role}:{}),...(override?{route_override:route}:{})};
 $('paperFeedForm').hidden=false;updateTradingStart();
}
function renderPaperFeed(accounts,r){
 clearPaperFeed();if(!r.revision||!accounts.length)return;
 paperRouteAccounts=accounts;paperRouteDefault=r;$('paperRouteControls').hidden=false;
 for(const [id,value] of [['paperRoutePrimary',r.data_account_id],['paperRouteBackup',r.backup_account_id],['paperRouteExecution',r.execution_account_id]]){
  const sel=$(id),empty=node('option',id==='paperRouteBackup'?'None':'Select assigned account');empty.value='';sel.append(empty);
  for(const a of accounts){const o=node('option',a.provider+' · '+a.account);o.value=a.id;sel.append(o);}
  sel.value=value||'';
 }
 selectPaperRoute();
}
for(const id of ['paperRouteMode','paperRouteRole','paperRoutePrimary','paperRouteBackup','paperRouteExecution'])$(id).onchange=selectPaperRoute;
$('paperFeedForm').oninput=invalidatePaperFeed;
$('paperFeedForm').onchange=invalidatePaperFeed;
$('paperFeedForm').onsubmit=async e=>{
 e.preventDefault();
 if(!paperFeedSelection||paperFeedBusy)return;
 invalidatePaperFeed();
 const gen=epoch,rev=paperFeedGeneration,btn=$('paperFeedForm').querySelector('button');
 const body={...paperFeedSelection,exchange:$('paperFeedExchange').value,spot_symbol:$('paperFeedSymbol').value.trim(),
  spot_token:$('paperFeedToken').value.trim(),min_dte:Number($('paperFeedDte').value)};
 paperFeedBusy=true;btn.disabled=true;$('paperFeedResult').textContent='Checking completed candles…';
 try{
  const r=await api('/api/workspace/paper/feed-probe',body);
  if(gen!==epoch||rev!==paperFeedGeneration)return;
  if(r.data_account_id!==body.id||r.routing_revision!==body.routing_revision||r.paper_ready!==false||r.execution_eligible!==false||r.live_orders_enabled!==false)throw Error('Unexpected feed check response');
  const binding=r.route_binding;
  const expected=body.route_override||paperRouteDefault;
  if(!binding||binding.source_role!==(body.source_role||'primary')||binding.execution_account_id!==expected.execution_account_id||
     binding.data_account_id!==expected.data_account_id||binding.backup_account_id!==(expected.backup_account_id||null))throw Error('Unexpected route binding');
  const out=$('paperFeedResult');out.replaceChildren(
    node('p','Checked '+binding.source_role+' data · Execution account unchanged; not contacted'),
    node('p','Spot sample: '+(r.spot_ready?'Available':'Missing or incomplete')),
    node('p','Option sample: '+(r.option_ready?'Available':'Missing or incomplete')),
    node('p','Expiry: '+(r.expiry||'Unavailable')),
    node('p','Read-only sample; strategy not started. Live orders disabled.'));
  for(const o of Array.isArray(r.options)?r.options:[])out.append(node('p',o.option_type+' '+o.strike+' · '+(o.ready?'Available':'Missing or incomplete')+' · Missing minutes: '+o.missing_minutes));
 }catch(err){if(gen===epoch&&rev===paperFeedGeneration)$('paperFeedResult').textContent=err.message;}
 finally{paperFeedBusy=false;btn.disabled=false;}
};
function clearCentralSharing(){centralSharingRevision=0;$('centralSharingForm').reset();$('centralSharingForm').hidden=true;$('centralSharingStatus').textContent='';}
async function centralSharing(){const gen=epoch;try{const r=await api('/api/admin/data-sharing');if(gen!==epoch)return;centralSharingRevision=r.revision;$('centralSharingRequested').value=r.requested?'on':'off';$('centralSharingForm').hidden=false;$('centralSharingStatus').textContent=(r.requested?'Sharing requested':'Sharing off')+' · Inactive (feed not enabled)';}catch(e){if(gen===epoch){clearCentralSharing();$('centralSharingStatus').textContent=e.message;}}}
$('centralSharingForm').onsubmit=async e=>{e.preventDefault();const gen=epoch,btn=$('centralSharingForm').querySelector('button');if($('admin').hidden||!confirm('Save internal sharing preference? No live feed or orders will start.'))return;btn.disabled=true;try{await api('/api/admin/data-sharing',{requested:$('centralSharingRequested').value==='on',revision:centralSharingRevision});if(gen===epoch)await centralSharing();}catch(e){if(gen===epoch)msg(e.message);}finally{btn.disabled=false;}};
function routingMode(){const own=$('routingMode').value==='own';$('routingPrimaryLabel').hidden=!own;$('routingPrimary').required=own;$('routingPrimary').disabled=!own;}
function clearRouting(){clearPaperFeed();routingRevision=0;$('routingForm').reset();$('routingForm').hidden=true;for(const id of ['routingPrimary','routingBackup','routingExecution'])$(id).replaceChildren();$('routingStatus').textContent='';routingMode();}
function renderRouting(accounts,r){
 routingRevision=r.revision;$('routingMode').value=r.data_mode;
 for(const [id,value] of [['routingPrimary',r.data_account_id],['routingBackup',r.backup_account_id],['routingExecution',r.execution_account_id]]){
  const sel=$(id),empty=node('option',id==='routingBackup'?'None':'Select assigned account');empty.value='';sel.replaceChildren(empty);
  for(const a of accounts){const option=node('option',a.provider+' · '+a.account+(a.configured?' · Token stored':' · No token'));option.value=a.id;sel.append(option);}
  sel.value=value||'';
 }
 routingMode();renderPaperFeed(accounts,r);$('routingForm').hidden=!accounts.length;$('routingStatus').textContent=r.revision?'Preferences saved · inactive · live orders disabled':'No saved routing preferences · live orders disabled';
}
function stopKotakUI(){clearTimeout(kotakTimer);kotakTimer=null;kotakId=null;$('kotakAuto').checked=false;$('kotakControls').hidden=true;}
function scheduleKotak(){clearTimeout(kotakTimer);if(kotakId&&$('kotakAuto').checked&&!document.hidden&&!kotakBusy)kotakTimer=setTimeout(refreshKotak,60000);}
document.addEventListener('visibilitychange',scheduleKotak);
async function api(path,body){
 const r=await fetch(path,{cache:'no-store',credentials:'same-origin',...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
 const j=await r.json();if(!r.ok)throw Error(j.error||'Request failed');return j;
}
function msg(t){$('message').textContent=t;}
let growwRevision=0,kotakRevision=0,connectRevision=0,connectItems=[];
function clearBrokerPortfolio(provider){
 const host=$(provider==='groww'?'portfolioGroww':'portfolioKotak');
 host.replaceChildren(node('h4',provider==='groww'?'Groww':'Kotak Neo'),node('p','No current report. Fetch your selected account below.'));
}
function clearKotakReport(){
 kotakRevision++;$('kotakResult').replaceChildren();clearBrokerPortfolio('kotak');
}
function renderBrokerPortfolio(provider,r,id){
 const select=$(provider==='groww'?'growwSelect':'kotakSelect'),host=$(provider==='groww'?'portfolioGroww':'portfolioKotak');
 clearBrokerPortfolio(provider);
 if(!id||r.account_id!==id||select.value!==id||r.provider!==provider)return false;
 const verified=provider==='groww'&&r.account_ucc_matched===true;
 if(provider==='groww'&&!verified)return false;
 const selected=select.selectedOptions[0];
 host.replaceChildren(node('h4',(provider==='groww'?'Groww':'Kotak Neo')+' · '+(selected?selected.textContent:'Assigned account')),
  node('p',(verified?'UCC matched':'Account identity not independently verified')+' · '+(r.observed_at||'Observation time unavailable')),
  node('p',(r.complete?'Requested reports received':'Partial report')+' · Non-atomic broker snapshot · Not live or execution eligible'));
 const reports=r.reports||{};
 const funds=reports[provider==='groww'?'margin':'limits'];
 const fields=provider==='groww'?[['clear_cash','Clear cash'],['net_margin_used','Margin used'],['collateral_available','Collateral available']]:[['Net','Broker net limit'],['MarginUsed','Margin used'],['CollateralValue','Collateral value']];
 const grid=node('div','');grid.className='research-grid';
 for(const [key,label] of fields){
  const card=node('div','');card.className='research-metric';
  const value=funds?.ok?funds.data?.[key]:null;
  card.append(node('span',label),node('strong',value==null?'Unavailable':'₹'+value));grid.append(card);
 }
 const totals=r.portfolio_totals||{};
 for(const [key,label] of (provider==='groww'?[['holding_cost','Reported holding cost'],['realised_cash','Reported cash realised P&L'],['realised_fno','Reported F&O realised P&L']]:[['holding_market_value','Reported holding market value']])){
  const t=totals[key],card=node('div','');card.className='research-metric';
  card.append(node('span',label),node('strong',t?.state==='reported'&&t.value!=null?'₹'+t.value:t?.state==='not_applicable'?'Not applicable':'Unavailable'));
  if(t?.state==='reported')card.append(node('span',t.rows+' report rows'));
  grid.append(card);
 }
 host.append(grid);
 const marks=r.holdings_valuation;
 if(provider==='groww'&&marks){
  const block=node('div','');block.className='broker-portfolio';
  block.append(node('h4','Quote-based holding illustration · '+marks.exchange),
    node('p',marks.covered+' / '+(marks.total??'unknown')+' recent marks · '+marks.state.replaceAll('_',' ')),
    node('p','Observed '+(marks.observed_at||'Unavailable')+' · Non-atomic, not streaming or execution eligible'),
    node('p','Holding value: '+(marks.market_value==null?'Unavailable':'₹'+marks.market_value)),
    node('p','Illustrative unrealized difference: '+(marks.unrealized_difference==null?'Unavailable':'₹'+marks.unrealized_difference)));
  const details=node('details','');details.append(node('summary','Individual quote evidence'));
  for(const m of marks.items||[])details.append(node('p',m.symbol+' · '+m.isin+' · '+m.state.replaceAll('_',' ')+' · '+(m.ltp==null?'Price unavailable':'₹'+m.ltp)+' · '+(m.broker_time||'Timestamp unavailable')));
  block.append(details);host.append(block);
 }
 for(const [key,label,cols] of [
  ['holdings','Holdings',provider==='groww'?['symbol','isin','quantity','average_price']:['symbol','segment','quantity','average_price','market_value']],
  ...(provider==='groww'?[['positions_cash','Cash positions',['symbol','exchange','product','quantity','net_price','realised_pnl']],['positions_fno','F&O positions',['symbol','exchange','product','quantity','net_price','realised_pnl']]]:[['positions','Positions',['symbol','segment','product','quantity']]])]){
  const item=reports[key],details=node('details','');const rows=item?.ok&&Array.isArray(item.data)?item.data:null;
  details.append(node('summary',label+' · '+(rows===null?(item?.applicable===false?'Segment not active':'Unavailable'):(item.count??rows.length)+' reported'+(item.truncated||item.complete===false?' · partial':''))));
  if(rows!==null){
   if(!rows.length)details.append(node('p','No rows reported in this snapshot'));
   for(const row of rows)details.append(node('p',cols.map(k=>k.replaceAll('_',' ')+': '+(row[k]??'Unavailable')).join(' · ')));
  }else details.append(node('p',item?.error||'Report unavailable'));
  host.append(details);
 }
 host.append(node('p',provider==='groww'?'Realised P&L totals cover complete reported position rows per segment, not the full account. Account total/live P&L unavailable; optional quote illustration is separate.':'Market value sums complete reported holding rows, not a verified live valuation. Independently verified account P&L unavailable.'));
 return true;
}
function invalidateConnections(){clearGroww();clearKotakReport();stopKotakUI();connectRevision++;$('brokerConnections').replaceChildren();connectItems=[];$('connectBrokers').hidden=true;$('connectBrokers').disabled=false;}
function profileFields(){const f=$('brokerProfile'),opt=$('profileSelect').selectedOptions[0],k=opt&&opt.dataset.provider==='kotak';$('kotakProfileFields').hidden=!k;for(const name of ['mobile','mpin']){f.elements[name].required=!!k;if(!k)f.elements[name].value='';}}
$('profileSelect').onchange=profileFields;
async function connectSaved(items){
 const gen=epoch,rev=++connectRevision,box=$('brokerConnections'),btn=$('connectBrokers');
 box.replaceChildren();btn.disabled=true;
 try{
  for(const i of items){
   if(gen!==epoch||rev!==connectRevision)return;
   const line=node('article',i.provider+' · '+i.account+' · '+(!i.configured?'Setup required':!['groww','kotak'].includes(i.provider)?'Adapter unavailable':'Connecting read-only…'));box.append(line);
   if(!i.configured||!['groww','kotak'].includes(i.provider))continue;
   try{
    const r=await api('/api/workspace/brokers/connect',{id:i.id});
    if(gen!==epoch||rev!==connectRevision)return;
    line.textContent=i.provider+' · '+i.account+' · '+(r.status==='session_retained'?(i.provider==='kotak'?'Session retained · local reuse remaining '+r.remaining_seconds+'s':'Session retained · last checked '+r.last_verified_at+' · expiry '+r.expires_at):r.status==='connected_read_only'?'Connected read-only':'Partial or unavailable')+(r.account_verified?' · UCC matched':' · Identity not independently verified');
    if(i.provider==='kotak'&&r.refresh_available&&$('kotakSelect').value===i.id){kotakId=i.id;$('kotakControls').hidden=false;}
   }catch(e){
    if(gen!==epoch||rev!==connectRevision)return;
    if(e.message==='authentication_required'){clear();msg('Session expired; sign in again');return;}
    line.textContent=i.provider+' · '+i.account+' · '+(e.message==='broker_setup_required'?'Automatic login setup required':'Connection failed: '+e.message);
   }
  }
 }finally{if(gen===epoch&&rev===connectRevision)btn.disabled=false;}
}
$('connectBrokers').onclick=()=>connectSaved(connectItems);
function clearGroww(){growwRevision++;$('growwResult').replaceChildren();clearBrokerPortfolio('groww');}
function clear(){ epoch++;clearTradingRuns();portfolioGeneration++;portfolioMutation=null;clearPortfolioValuation();resetPortfolioEdit();$('holdingSave').disabled=false;$('watch').querySelector('button').disabled=false;for(const id of ['holdings','watchlist'])$(id).removeAttribute('aria-busy');$('portfolioStatus').textContent='Checking manual records…';$('portfolioRefresh').disabled=false;resetInstrumentFlow();clearChart();$('chartForm').reset();$('chartForm').hidden=true;$('chartAccount').replaceChildren();clearCentralSharing();clearRouting();invalidateConnections();$('brokerProfile').reset();$('brokerProfile').hidden=true;$('profileSelect').replaceChildren();clearGroww();$('growwSelect').replaceChildren();$('growwValuationExchange').value='';$('growwFetch').hidden=true;stopKotakUI();for(const id of ['login','signup','invite','holding','watch','brokerToken','assignBroker','kotakFetch','safetyForm'])$(id).reset();for(const id of ['holdings','watchlist','brokers','brokerSelect'])$(id).replaceChildren();$('intentJournal').replaceChildren();$('safety').replaceChildren();$('safetySelect').replaceChildren();$('safetyForm').hidden=true;$('kotakResult').replaceChildren();$('kotakSelect').replaceChildren();$('kotakFetch').hidden=true;$('auth').hidden=false;$('workspace').hidden=true;$('admin').hidden=true;$('users').replaceChildren();$('marketStatus').replaceChildren();$('imports').replaceChildren();$('history').replaceChildren();$('inviteResult').textContent='';$('principal').textContent='';$('next').hidden=true;cursor=null; }
function node(tag,text){const e=document.createElement(tag);e.textContent=text;return e;}
let tradingRevision=0,tradingTemplates=[],tradingWarmup=false,tradingStarting=false;
function updateTradingStart(){
 $('tradingStart').disabled=tradingStarting||!tradingWarmup||!paperFeedSelection||!$('tradingTemplate').value||$('tradingMode').value!=='paper';
}
function clearTradingTemplates(){
 tradingTemplates=[];tradingWarmup=false;tradingStarting=false;
 $('tradingTemplate').replaceChildren(new Option('Select strategy',''));
 $('tradingStartStatus').textContent='Select your saved strategy and data route below.';
 $('tradingStart').disabled=true;
}
$('tradingTemplate').onchange=updateTradingStart;
$('tradingStart').onclick=async()=>{
 const template=tradingTemplates[Number($('tradingTemplate').value)-1],route=paperFeedSelection;
 if(!template||!route||$('tradingStart').disabled)return;
 if(!confirm('Start a new simulated Paper run for '+template.name+'?'))return;
 const gen=epoch;tradingStarting=true;updateTradingStart();
 try{
  const r=await api('/api/workspace/trading/start',{source_id:template.source_id,strategy_id:template.strategy_id,
    snapshot_hash:template.snapshot_hash,route});
  if(gen!==epoch)return;
  if(r.execution_mode!=='paper'||r.live_orders_enabled!==false)throw Error('Unexpected run response');
  $('tradingStartStatus').textContent='Paper run created: '+r.run_id;
  await refreshTradingRuns();
 }catch(e){if(gen===epoch)$('tradingStartStatus').textContent=e.message;}
 finally{if(gen===epoch){tradingStarting=false;updateTradingStart();}}
};
function clearTradingRuns(){
 tradingRevision++;clearTradingTemplates();$('tradingStartPanel').hidden=false;$('tradingMode').value='paper';$('paperFeedCheck').hidden=false;$('tradingRuns').replaceChildren();
 $('tradingStatus').textContent='';$('tradingRefresh').disabled=false;
}
async function refreshTradingRuns(){
 const gen=epoch,rev=++tradingRevision,mode=$('tradingMode').value,btn=$('tradingRefresh');
 $('tradingRuns').replaceChildren();$('paperFeedCheck').hidden=mode==='live';$('tradingStartPanel').hidden=mode==='live';updateTradingStart();
 if(mode==='live'){$('tradingStatus').textContent='Live execution disabled. Same Trading workspace; no real runs available.';btn.disabled=false;return;}
 btn.disabled=true;$('tradingStatus').textContent='Loading saved paper runs…';
 try{
  const r=await api('/api/workspace/trading/runs');
  if(gen!==epoch||rev!==tradingRevision)return;
  const t=await api('/api/workspace/trading/templates');
  if(gen!==epoch||rev!==tradingRevision)return;
  const selected=tradingTemplates[Number($('tradingTemplate').value)-1];
  tradingTemplates=t.items;tradingWarmup=t.warmup_configured===true;
  $('tradingTemplate').replaceChildren(new Option('Select strategy',''));
  tradingTemplates.forEach((s,j)=>$('tradingTemplate').append(new Option(s.name+' · '+s.instrument,String(j+1))));
  const index=selected?tradingTemplates.findIndex(s=>s.source_id===selected.source_id&&s.strategy_id===selected.strategy_id&&s.snapshot_hash===selected.snapshot_hash):-1;
  if(index>=0)$('tradingTemplate').value=String(index+1);
  if(!tradingWarmup)$('tradingStartStatus').textContent='Host one-minute warm-up source not configured.';
  else if(!tradingTemplates.length)$('tradingStartStatus').textContent='No eligible saved strategy templates.';
  updateTradingStart();
  const rows=r.items.filter(i=>i.execution_mode===mode);
  for(const i of rows){
   const row=node('article',(i.name||i.run_id)+' · '+i.instrument+' · '+i.status+' · Checkpoint '+i.version);
   const open=node('button','Show Trades on Chart');open.type='button';
   open.onclick=()=>{if(gen===epoch&&rev===tradingRevision)openRunChart(i);};row.append(open);
   if(i.recovery_candidate===true){
    row.append(node('p','Worker heartbeat expired · checkpoint retained. Recover only if the original inputs and minute still match.'));
    for(const [action,label,disabled] of [['recover','Recover saved Paper run',!tradingWarmup||i.stop_requested],
                                           ['interrupt','Retain as interrupted',false]]){
     const btn=node('button',label);btn.type='button';btn.disabled=disabled;
     btn.onclick=async()=>{
      if(gen!==epoch||rev!==tradingRevision||!confirm(label+'? No real orders will be sent.'))return;
      btn.disabled=true;
      try{
       const result=await api('/api/workspace/trading/'+action,{run_id:i.run_id,version:i.version});
       if(gen!==epoch||rev!==tradingRevision)return;
       if(result.run_id!==i.run_id||result.live_orders_enabled!==false)throw Error('Unexpected recovery response');
       await refreshTradingRuns();
      }catch(e){if(gen===epoch&&rev===tradingRevision){btn.disabled=false;$('tradingStatus').textContent=e.message;}}
     };row.append(btn);
    }
   }else if(i.status==='running'){
    const stop=node('button',i.stop_requested?'Stop requested':'Stop strategy');stop.type='button';stop.disabled=i.stop_requested===true;
    stop.onclick=async()=>{
     if(gen!==epoch||rev!==tradingRevision||!confirm('Request stop? Saved positions will be retained.'))return;
     stop.disabled=true;
     try{
      const result=await api('/api/workspace/trading/stop',{run_id:i.run_id});
      if(gen!==epoch||rev!==tradingRevision)return;
      if(result.run_id!==i.run_id||result.live_orders_enabled!==false)throw Error('Unexpected stop response');
      await refreshTradingRuns();
     }catch(e){if(gen===epoch&&rev===tradingRevision){stop.disabled=false;$('tradingStatus').textContent=e.message;}}
    };row.append(stop);
   }
   $('tradingRuns').append(row);
  }
  $('tradingStatus').textContent=(rows.length?rows.length+' saved paper runs':'No saved paper runs')+(r.truncated?' · list limited':'')+' · Checkpoint state; expired heartbeat is not proof of process death';
 }catch(e){if(gen===epoch&&rev===tradingRevision)$('tradingStatus').textContent=e.message;}
 finally{if(gen===epoch&&rev===tradingRevision)btn.disabled=false;}
}
$('tradingMode').onchange=refreshTradingRuns;$('tradingRefresh').onclick=refreshTradingRuns;
async function users(after=''){
 const gen=epoch;const r=await api('/api/admin/users?after='+encodeURIComponent(after));if(gen!==epoch)return;$('users').replaceChildren();
 for(const u of r.items){const row=node('article',u.username+' · '+u.role+' · '+(u.active?'Active':'Inactive'));if(u.role!=='owner'){const btn=node('button',u.active?'Deactivate':'Reactivate');btn.onclick=async()=>{if(gen!==epoch||!confirm(btn.textContent+' '+u.username+'?'))return;btn.disabled=true;try{await api('/api/admin/'+(u.active?'deactivate':'reactivate'),{username:u.username});if(gen===epoch)await users(after);}catch(e){msg(e.message);}finally{btn.disabled=false;}};row.append(btn);}$('users').append(row);}
 cursor=r.next;$('next').hidden=!cursor;
}
let portfolioGeneration=0,portfolioMutation=null;
function clearPortfolioValuation(){
 $('portfolioValuation').replaceChildren();$('portfolioValuationNote').textContent='Stored close illustration only · not broker verified or live P&L';
}
function renderPortfolioValuation(v){
 clearPortfolioValuation();
 if(!v)return new Map();
 const box=$('portfolioValuation'),money=x=>x==null?'Unavailable':'₹'+x;
 for(const [label,value] of [['Manual cost',v.invested_cost],['Stored-close value',v.market_value],['Illustrative unrealized difference',v.unrealized_difference]]){
  const card=node('div','');card.className='research-metric';card.append(node('span',label),node('strong',money(value)));box.append(card);
 }
 $('portfolioValuationNote').textContent=v.covered+' / '+v.total+' priced · '+(v.as_of?'Stored close '+v.as_of:'No same-day complete valuation')+' · Not broker verified or live P&L; corporate actions and costs unverified';
 return new Map((v.items||[]).map(x=>[x.id,x]));
}
function resetPortfolioEdit(){
 const f=$('holding');f.reset();f.elements.id.value='';f.elements.revision.value='';$('holdingSave').textContent='Save holding';$('holdingCancel').hidden=true;
}
$('holdingCancel').onclick=()=>{if(!portfolioMutation)resetPortfolioEdit();};
async function portfolioRefresh(){
 const gen=epoch,rev=++portfolioGeneration,btn=$('portfolioRefresh');
 btn.disabled=true;$('portfolioStatus').textContent='Checking manual records…';clearPortfolioValuation();
 for(const id of ['holdings','watchlist'])$(id).setAttribute('aria-busy','true');
 try{
  const [h,w]=await Promise.all([api('/api/workspace/holdings'),api('/api/workspace/watchlist')]);
  if(gen!==epoch||rev!==portfolioGeneration)return;
  // Portfolio is independently refreshed; do not reset chart, broker or routing UI.
  updateInstrumentContext(h.items,instrumentAccounts,instrumentRouting);
  for(const id of ['holdings','watchlist'])$(id).replaceChildren();
  function remove(row,path,body){
   const btn=node('button','Remove');
   btn.onclick=async()=>{if(gen!==epoch||rev!==portfolioGeneration||portfolioMutation||!confirm('Remove?'))return;
    await portfolioWrite(path,body,btn,body.id===$('holding').elements.id.value?resetPortfolioEdit:()=>{},'Record removed');};
   row.append(btn);
  }
  const values=renderPortfolioValuation(h.valuation);
  for(const i of h.items){
   const row=node('article','');row.append(instrumentLink(i,gen),document.createTextNode(' · '+i.quantity+' @ ₹'+i.average_price));
   const v=values.get(i.id);
   if(v){const detail=node('p',v.state==='stored_close'?'Stored close '+v.day+' · ₹'+v.close+' · Value ₹'+v.market_value+' · Illustrative difference ₹'+v.unrealized_difference:'Stored close unavailable · '+v.state.replaceAll('_',' '));detail.className='holding-value';row.append(detail);}
   const edit=node('button','Edit');edit.onclick=()=>{if(gen!==epoch||rev!==portfolioGeneration||portfolioMutation)return;
    for(const k of ['id','revision','symbol','exchange','quantity','average_price'])$('holding').elements[k].value=i[k];
    $('holdingSave').textContent='Update holding';$('holdingCancel').hidden=false;$('holding').elements.quantity.focus();};
   row.append(edit);remove(row,'/api/workspace/holdings/delete',{id:i.id,revision:i.revision});$('holdings').append(row);
  }
  for(const i of w.items){const row=node('article','');row.append(instrumentLink(i,gen));remove(row,'/api/workspace/watchlist/delete',{id:i.id});$('watchlist').append(row);}
  if(!h.items.length)$('holdings').textContent='No manual holdings recorded';
  if(!w.items.length)$('watchlist').textContent='Watchlist is empty';
  $('portfolioStatus').textContent=h.items.length+' manual holdings · '+w.items.length+' watchlist symbols'+(h.truncated?' · Showing first 100':'')+' · Not broker verified';
 }catch(e){if(gen===epoch&&rev===portfolioGeneration){
   for(const id of ['holdings','watchlist'])$(id).replaceChildren();
   updateInstrumentContext([],instrumentAccounts,instrumentRouting);
   clearPortfolioValuation();resetPortfolioEdit();
   $('portfolioStatus').textContent='Portfolio unavailable: '+e.message+' · Retry refresh';
 }}finally{if(gen===epoch&&rev===portfolioGeneration){
   btn.disabled=false;for(const id of ['holdings','watchlist'])$(id).removeAttribute('aria-busy');
 }}
}
async function portfolioWrite(path,body,btn,done,message){
 if(portfolioMutation)return;
 const gen=epoch,mutation={};portfolioMutation=mutation;btn.disabled=true;
 try{await api(path,body);if(gen!==epoch)return;done();await portfolioRefresh();if(gen===epoch)msg(message);}
 catch(e){if(gen===epoch){$('portfolioStatus').textContent='Save/remove failed: '+e.message+' · Refresh before retrying';msg(e.message);}}
 finally{if(gen===epoch&&portfolioMutation===mutation){portfolioMutation=null;btn.disabled=false;}}
}
$('portfolioRefresh').onclick=portfolioRefresh;
async function operational(){
 clearGroww();clearKotakReport();
 const generation=epoch;
 const portfolio=portfolioRefresh();
 const [b,s,routing]=await Promise.all([api('/api/workspace/brokers'),api('/api/workspace/safety'),api('/api/workspace/routing')]);
 await portfolio;
 if(generation!==epoch)return;
 for(const id of ['brokers','brokerSelect'])$(id).replaceChildren();
 function action(row,label,path,body){const btn=node('button',label);btn.onclick=async()=>{if(generation!==epoch||!confirm(label+'?'))return;if(path==='/api/workspace/brokers/clear')invalidateConnections();btn.disabled=true;try{await api(path,body);if(generation===epoch)await operational();}catch(e){if(generation===epoch)msg(e.message);}finally{btn.disabled=false;}};row.append(btn);}
 updateInstrumentContext(instrumentHoldings,b.items,routing);
 for(const i of b.items){const row=node('article',i.provider+' · '+i.account+' · '+(i.configured?'Token stored':'No token')+' · Unverified');action(row,'Remove token','/api/workspace/brokers/clear',{id:i.id});$('brokers').append(row);const option=node('option',i.provider+' · '+i.account);option.value=i.id;$('brokerSelect').append(option);}
 renderRouting(b.items,routing);
 chartAccounts(b.items);
 if(!b.items.length)$('brokers').textContent='No assigned account';
 $('brokerToken').hidden=!b.vault_available||!b.items.length;
 const previousProfile=$('profileSelect').value;
 $('profileSelect').replaceChildren();for(const i of b.items.filter(x=>['groww','kotak'].includes(x.provider))){const opt=node('option',i.provider+' · '+i.account);opt.value=i.id;opt.dataset.provider=i.provider;$('profileSelect').append(opt);}
 if(Array.from($('profileSelect').options).some(o=>o.value===previousProfile))$('profileSelect').value=previousProfile;
 profileFields();$('brokerProfile').hidden=!b.vault_available||!$('profileSelect').options.length;
 connectItems=b.items;$('connectBrokers').hidden=!b.vault_available||!b.items.length;
 $('growwSelect').replaceChildren();for(const i of b.items.filter(x=>x.provider==='groww'&&x.configured)){const opt=node('option',i.account);opt.value=i.id;$('growwSelect').append(opt);}
 $('growwFetch').hidden=!b.vault_available||!$('growwSelect').options.length;
 $('safety').replaceChildren();$('safetySelect').replaceChildren();
 for(const i of s.items){
  const a=b.items.find(x=>x.id===i.id);if(!a)continue;
  const option=node('option',a.provider+' · '+a.account);option.value=i.id;$('safetySelect').append(option);
  const row=node('article',a.provider+' · '+a.account+' · '+(i.max_quantity===null?'Limits unset':'Max qty '+i.max_quantity+' · Gross ₹'+i.max_gross)+' · '+(i.emergency_latched?'Emergency latched':'Live disabled'));
  if(!i.emergency_latched)action(row,'Latch emergency (no unlock)','/api/workspace/safety/latch',{id:i.id});
  $('safety').append(row);
 }
 $('safetyForm').hidden=!$('safetySelect').options.length;
 $('kotakSelect').replaceChildren();for(const i of b.items.filter(x=>x.provider==='kotak'&&x.configured)){const opt=node('option',i.account);opt.value=i.id;$('kotakSelect').append(opt);}
 $('kotakFetch').hidden=!b.vault_available||!$('kotakSelect').options.length;
 if($('kotakFetch').hidden|| (kotakId&&!Array.from($('kotakSelect').options).some(o=>o.value===kotakId))){stopKotakUI();$('kotakResult').replaceChildren();}
}
async function intentJournal(){
 const gen=epoch;
 try{const r=await api('/api/workspace/orders/intents');if(gen!==epoch)return;
  $('intentJournal').replaceChildren();
  for(const i of r.items)$('intentJournal').append(node('article',i.created_at+' · '+i.side+' '+i.quantity+' '+i.symbol+' @ ₹'+i.limit_price+' · Recorded, never sent'));
  if(!r.items.length)$('intentJournal').textContent='No recorded intents';
  if(r.truncated)$('intentJournal').append(node('p','Showing latest 100'));
 }catch(e){if(gen===epoch)$('intentJournal').textContent='Journal unavailable: '+e.message;}
}
$('intentRefresh').onclick=intentJournal;
async function marketStatus(){
 const gen=epoch;$('marketStatus').textContent='Checking stored data…';
 try{const r=await api('/api/admin/data-center');if(gen!==epoch)return;
 $('marketStatus').replaceChildren(node('p','Registered instruments: '+r.registered_instruments+' · With daily history: '+r.history_instruments),
 node('p','Stored observations: '+r.observations+' · Date range: '+(r.first_day||'Unavailable')+' to '+(r.last_day||'Unavailable')),
 node('p','Instruments on last stored day: '+r.instruments_on_last_day+' · Latest fetch: '+(r.latest_fetch||'Unavailable')),
 node('p',r.note+' · Not live'));
 for(const b of r.batches)$('marketStatus').append(node('article',b.kind+' · '+b.instrument_count+' instruments · '+b.observation_count+' observations · '+b.created_at));
 }catch(e){if(gen===epoch)$('marketStatus').textContent='Data center unavailable: '+e.message;}
}
$('marketRefresh').onclick=marketStatus;
async function refresh(){
 clear();const gen=epoch;let me;try{me=await api('/api/auth/me');if(gen!==epoch)return;}catch(e){if(e.message!=='authentication_required')msg(e.message);return;}
 $('auth').hidden=true;$('workspace').hidden=false;$('principal').textContent=me.username+' · '+me.role;
 try{const r=await api('/api/workspace/imports');if(gen!==epoch)return;$('imports').replaceChildren();for(const i of r.items)$('imports').append(node('article',i.holdings+' holdings · '+i.watchlists+' watchlists · '+i.created_at));if(!r.items.length)$('imports').textContent='No imported snapshots';}catch(e){msg(e.message);}
 try{const r=await api('/api/workspace/history');if(gen!==epoch)return;$('history').replaceChildren();for(const i of r.items){const row=node('article',i.category+' · '+i.reconciliation.state+' · '+i.created_at);const btn=node('button','View archived records');const detail=node('pre','');btn.onclick=async()=>{btn.disabled=true;try{const d=await api('/api/workspace/history/snapshot?source_id='+encodeURIComponent(i.source_id)+'&category='+encodeURIComponent(i.category));if(gen===epoch)detail.textContent=JSON.stringify(d.records,null,2);}catch(e){msg(e.message);}finally{btn.disabled=false;}};row.append(btn,detail);$('history').append(row);}if(!r.items.length)$('history').textContent='No imported history';}catch(e){msg(e.message);}
 if(gen!==epoch)return;try{await operational();if(gen===epoch)connectSaved(connectItems).catch(e=>{if(gen===epoch)msg(e.message);});}catch(e){msg(e.message);}
 if(gen===epoch)await intentJournal();
 if(gen===epoch)await refreshTradingRuns();
 if(gen!==epoch)return;
 if(me.role==='owner'){$('admin').hidden=false;await centralSharing();if(gen!==epoch)return;try{await users();}catch(e){msg(e.message);}if(gen===epoch)await marketStatus();}
}
function form(id,path,done){$(id).onsubmit=async e=>{e.preventDefault();const btn=$(id).querySelector('button');btn.disabled=true;try{const gen=epoch;const r=await api(path,Object.fromEntries(new FormData($(id))));if(gen!==epoch)return;$(id).reset();await done(r);}catch(e){msg(e.message);}finally{btn.disabled=false;}};}
form('login','/api/auth/login',async()=>{msg('Signed in');await refresh();});
form('signup','/api/auth/signup',async()=>msg('Registered. Sign in with your password.'));
form('invite','/api/admin/invites',async r=>{$('inviteResult').textContent=r.invite;msg('Invitation generated. Share privately with intended trader.');});
$('holding').onsubmit=async e=>{e.preventDefault();const b=Object.fromEntries(new FormData($('holding')));if(b.id)b.revision=Number(b.revision);else{delete b.id;delete b.revision;}b.symbol=b.symbol.trim().toUpperCase();await portfolioWrite('/api/workspace/holdings/save',b,$('holdingSave'),resetPortfolioEdit,'Manual holding saved');};
$('watch').onsubmit=async e=>{e.preventDefault();const b=Object.fromEntries(new FormData($('watch')));b.symbol=b.symbol.trim().toUpperCase();await portfolioWrite('/api/workspace/watchlist/add',b,$('watch').querySelector('button'),()=>$('watch').reset(),'Watchlist saved');};
$('brokerToken').onsubmit=async e=>{e.preventDefault();invalidateConnections();clearGroww();const gen=epoch;const b=Object.fromEntries(new FormData($('brokerToken')));$('brokerToken').elements.access_token.value='';const btn=$('brokerToken').querySelector('button');btn.disabled=true;try{await api('/api/workspace/brokers/token',b);if(gen!==epoch)return;await operational();msg('Token encrypted; connection not verified');}catch(e){msg(e.message);}finally{b.access_token='';btn.disabled=false;}};
$('brokerProfile').onsubmit=async e=>{
 e.preventDefault();invalidateConnections();clearGroww();stopKotakUI();
 const gen=epoch,f=$('brokerProfile'),btn=f.querySelector('button'),b=Object.fromEntries(new FormData(f));
 b.auto_connect=$('profileConsent').checked;f.reset();profileFields();btn.disabled=true;
 try{await api('/api/workspace/brokers/profile',b);if(gen!==epoch)return;await operational();if(gen!==epoch)return;msg('Automatic login profile encrypted');await connectSaved(connectItems);}
 catch(e){if(gen===epoch)msg(e.message);}finally{b.access_token=b.totp_secret=b.mpin=b.mobile='';btn.disabled=false;}
};
function renderKotak(r){
  renderBrokerPortfolio('kotak',r,$('kotakSelect').value);
  $('kotakResult').replaceChildren(node('p',(r.complete?'All five reports received':'Partial fetch')+' · '+r.observed_at+' · Not live; account identity not independently verified.'));
  if(r.session_renewed===true)$('kotakResult').append(node('p','Saved read-only session renewed · local reuse limit unchanged.'));
  if(r.reconciliation){
   const d=r.reconciliation, section=node('article','ORDER & POSITION CONSISTENCY · '+d.state.replaceAll('_',' '));
   section.append(node('p',d.orders_checked+' orders · '+d.trade_rows+' trade rows · '+d.cash_positions_checked+' cash positions compared · '+d.unresolved_orders+' unresolved orders'));
   if(d.missing_reports.length)section.append(node('p','Missing: '+d.missing_reports.join(', ')));
   for(const [k,v] of Object.entries(d.issue_counts))section.append(node('p',k.replaceAll('_',' ')+': '+v));
   section.append(node('p','Not a full reconciliation. Live orders disabled.'));
   $('kotakResult').append(section);
  }
  if(r.market_quotes){
   const q=r.market_quotes, section=node('article','KOTAK INDEX QUOTES · REST snapshot');
   if(!q.ok)section.append(node('p','Unavailable · '+q.error));
   else{
    section.append(node('p','Received '+q.received_at+' · Not streaming or execution eligible'));
    for(const item of q.items)section.append(node('p',item.index+' · '+item.ltp+' · '+item.freshness.replaceAll('_',' ')+' · Broker timestamp '+(item.broker_time||'unknown')));
    if(q.missing.length)section.append(node('p','Missing: '+q.missing.join(', ')));
   }
   $('kotakResult').append(section);
  }
  for(const kind of ['holdings','limits','positions','orders','trades']){
   const item=r.reports[kind], section=node('article',kind.toUpperCase());
   if(!item?.ok)section.append(node('p','Unavailable · '+(item?.error||'not requested')));
   else if(kind==='limits'){for(const key of ['Net','MarginUsed','CollateralValue'])section.append(node('p',key+': '+(item.data[key]??'Unavailable')));}
   else{section.append(node('p',item.count+' records'+(item.truncated?' · Showing first 200':'')));
    for(const row of item.data){
     const fields=kind==='holdings'?['symbol','segment','quantity','average_price','market_value']:kind==='positions'?['symbol','segment','product','quantity']:kind==='orders'?['order_id','symbol','quantity','status']:['order_id','symbol','quantity','filled_quantity'];
     section.append(node('p',fields.map(k=>k.replaceAll('_',' ')+': '+row[k]).join(' · ')));
    }
   }
   $('kotakResult').append(section);
  }

}
function kotakError(e,gen){
 if(gen!==epoch)return;
 clearBrokerPortfolio('kotak');stopKotakUI();
 if(e.message==='authentication_required'){clear();msg('Session expired; sign in again');}
 else $('kotakResult').textContent='Kotak fetch failed: '+e.message+' · Sign in to Kotak again if needed.';
}
async function refreshKotak(){
 if(!kotakId||kotakBusy||document.hidden)return;
 const gen=epoch,id=kotakId,rev=++kotakRevision;kotakBusy=true;clearTimeout(kotakTimer);
 clearBrokerPortfolio('kotak');
 $('kotakRefresh').disabled=true;$('kotakStop').disabled=true;
 try{
  const r=await api('/api/workspace/kotak/refresh',{id});
  if(gen!==epoch||rev!==kotakRevision||id!==kotakId||$('kotakSelect').value!==id)return;
  if(r.account_id!==id)throw Error('Unexpected account report');
  renderKotak(r);
  if(!r.refresh_available)stopKotakUI();
  else if(!r.complete||(r.market_quotes&&(!r.market_quotes.ok||!r.market_quotes.complete)))$('kotakAuto').checked=false;
 }catch(e){if(rev===kotakRevision)kotakError(e,gen);}
 finally{kotakBusy=false;$('kotakRefresh').disabled=false;$('kotakStop').disabled=false;scheduleKotak();}
}
$('kotakRefresh').onclick=refreshKotak;
$('kotakAuto').onchange=scheduleKotak;
$('kotakStop').onclick=async()=>{
 if(!kotakId||kotakBusy)return;
 const gen=epoch,id=kotakId;kotakBusy=true;clearTimeout(kotakTimer);
 try{await api('/api/workspace/kotak/stop',{id});if(gen===epoch){stopKotakUI();clearKotakReport();$('kotakResult').replaceChildren(node('p','Refresh disconnected'));}}
 catch(e){kotakError(e,gen);}finally{kotakBusy=false;}
};
$('growwSelect').onchange=()=>{$('growwValuationExchange').value='';clearGroww();};
$('growwValuationExchange').onchange=clearGroww;
$('growwFetch').onsubmit=async e=>{
 e.preventDefault();const gen=epoch,id=$('growwSelect').value,btn=$('growwFetch').querySelector('button');
 clearGroww();const rev=growwRevision;btn.disabled=true;$('growwResult').textContent='Fetching read-only Groww reports…';
 try{
  const exchange=$('growwValuationExchange').value;
  const r=await api('/api/workspace/groww/snapshot',exchange?{id,valuation_exchange:exchange}:{id});
  if(gen!==epoch||rev!==growwRevision||$('growwSelect').value!==id)return;
  if(!renderBrokerPortfolio('groww',r,id))throw Error('Unexpected or unverified account report');
  $('growwResult').replaceChildren(node('p',(r.complete?'Requested reports received':'Partial reports')+' · '+r.observed_at+' · UCC matched; non-atomic; not execution eligible'));
  if(r.market_quotes){
   const q=r.market_quotes,section=node('article','GROWW INDEX QUOTES · REST snapshots');
   for(const i of q.items)section.append(node('p',i.symbol+' · '+i.ltp+' · '+i.freshness.replaceAll('_',' ')+' · '+(i.broker_time||'Unknown broker timestamp')));
   for(const [sym,error] of Object.entries(q.errors))section.append(node('p',sym+' · Unavailable: '+error));
   section.append(node('p','Not streaming or execution eligible'));
   $('growwResult').append(section);
  }
  for(const [kind,item] of Object.entries(r.reports)){
   const section=node('article',kind.replaceAll('_',' ').toUpperCase());
   if(!item.ok)section.append(node('p',item.applicable===false?'Segment not active':'Unavailable · '+item.error));
   else{
    if(item.complete===false)section.append(node('p','Broker query capped / incomplete'));
    if(Array.isArray(item.data)){
     section.append(node('p',item.count+' records'+(item.truncated?' · showing first 200':'')));
     for(const row of item.data)section.append(node('p',Object.entries(row).map(([k,v])=>k.replaceAll('_',' ')+': '+v).join(' · ')));
    }else section.append(node('pre',JSON.stringify(item.data,null,2)));
   }
   $('growwResult').append(section);
  }
 }catch(e){if(gen===epoch&&rev===growwRevision){
  if(e.message==='authentication_required'){clear();msg('Session expired; sign in again');}
  else $('growwResult').textContent='Groww fetch failed: '+e.message;
 }}finally{btn.disabled=false;}
};
$('kotakSelect').onchange=()=>{stopKotakUI();clearKotakReport();};
$('kotakFetch').onsubmit=async e=>{
 e.preventDefault();if(kotakBusy)return;
 const gen=epoch, f=$('kotakFetch'), btn=f.querySelector('button'),reuse=$('kotakReuse').checked;
 const body=Object.fromEntries(new FormData(f));f.elements.mpin.value='';f.elements.totp.value='';
 stopKotakUI();clearKotakReport();const rev=kotakRevision;kotakBusy=true;btn.disabled=true;$('kotakResult').textContent='Fetching read-only Kotak reports…';
 try{
  const r=await api('/api/workspace/kotak/'+(reuse?'start':'snapshot'),body);
  if(gen!==epoch||rev!==kotakRevision||$('kotakSelect').value!==body.id)return;
  if(r.account_id!==body.id)throw Error('Unexpected account report');
  renderKotak(r);
  if(r.refresh_available){kotakId=body.id;$('kotakControls').hidden=false;}
 }catch(e){if(rev===kotakRevision)kotakError(e,gen);}
 finally{body.mpin='';body.totp='';body.mobile='';kotakBusy=false;btn.disabled=false;}
};
$('routingMode').onchange=()=>{routingMode();clearPaperFeed();};
for(const id of ['routingPrimary','routingBackup','routingExecution'])$(id).onchange=clearPaperFeed;
$('routingForm').onsubmit=async e=>{
 e.preventDefault();const gen=epoch,btn=$('routingForm').querySelector('button');
 if(!confirm('Save these inactive routing preferences? No orders will be sent.'))return;
 const mode=$('routingMode').value;
 const body={data_mode:mode,data_account_id:mode==='own'?$('routingPrimary').value||null:null,
  backup_account_id:$('routingBackup').value||null,execution_account_id:$('routingExecution').value||null,revision:routingRevision};
 btn.disabled=true;
 try{await api('/api/workspace/routing',body);if(gen===epoch){await operational();msg('Routing preferences saved; live orders disabled');}}
 catch(e){if(gen===epoch)msg(e.message);}finally{btn.disabled=false;}
};
$('safetyForm').onsubmit=async e=>{
 e.preventDefault();const gen=epoch,f=$('safetyForm'),btn=f.querySelector('button'),b=Object.fromEntries(new FormData(f));
 b.max_quantity=Number(b.max_quantity);btn.disabled=true;
 try{await api('/api/workspace/safety/limits',b);if(gen===epoch){f.reset();await operational();msg('Preview limits saved; live disabled');}}
 catch(e){if(gen===epoch)msg(e.message);}finally{btn.disabled=false;}
};
form('assignBroker','/api/admin/brokers/assign',async()=>{msg('Account assigned; not verified');await operational();});
$('next').onclick=async()=>{try{if(cursor)await users(cursor);}catch(e){msg(e.message);}};
for(const [id,path] of [['logout','logout'],['logoutAll','logout-all']])$(id).onclick=async()=>{try{epoch++;resetInstrumentFlow();clearChart();$('workspace').hidden=true;$('admin').hidden=true;await api('/api/auth/'+path,{});clear();msg('Signed out');}catch(e){clear();msg('Sign out failed: '+e.message);}};
let chartGeneration=0,chartTimer=null,chartRenderer=null;
function clearChart(){chartGeneration++;clearTimeout(chartTimer);chartTimer=null;chartRenderer=null;$('chartView').replaceChildren();$('chartStatus').textContent=$('chartAccount').options.length?'':'No configured Groww account';}
function chartAccounts(accounts){
 const prior=$('chartAccount').value;clearChart();$('chartAccount').replaceChildren();
 for(const a of accounts.filter(x=>x.provider==='groww'&&x.configured)){const o=node('option',a.account);o.value=a.id;$('chartAccount').append(o);}
 if(Array.from($('chartAccount').options).some(o=>o.value===prior))$('chartAccount').value=prior;
 $('chartForm').hidden=!$('chartAccount').options.length;
 $('chartStatus').textContent=$('chartForm').hidden?'No configured Groww account':'';
}
function drawChart(result){
 const data=result.chart;
 $('chartStatus').textContent='Chart: '+result.state+' · '+(result.mode==='market_window_observation'?'Market window · ':'Diagnostic · ')+(data?'Observed OHLC only; incomplete':'No recent observation');
 if(data&&data.gaps&&data.gaps.count)$('chartStatus').textContent+=' · '+data.gaps.count+' observation gap/reconnect marker(s); not verified missing trades';
 if(!chartRenderer)chartRenderer=new DeskCandleChart($('chartView'));
 chartRenderer.update(result);
}
async function readChart(gen=epoch,rev=chartGeneration,id=$('chartAccount').value){
 if(gen!==epoch||rev!==chartGeneration||!id||$('workspace').hidden)return;
 clearTimeout(chartTimer);
 try{const r=await api('/api/workspace/charts/groww/snapshot',{id});if(gen!==epoch||rev!==chartGeneration)return;drawChart(r);
 if(['connecting','receiving'].includes(r.state)&&!document.hidden)chartTimer=setTimeout(()=>readChart(gen,rev,id),1000);
 }catch(e){if(gen===epoch&&rev===chartGeneration){chartRenderer=null;$('chartView').replaceChildren();$('chartStatus').textContent=e.message;}}
}
$('chartAccount').onchange=clearChart;
$('chartRefresh').onclick=()=>{clearChart();readChart();};
$('chartStop').onclick=async()=>{clearChart();const gen=epoch,rev=chartGeneration,id=$('chartAccount').value;if(!id)return;
 try{const r=await api('/api/workspace/charts/groww/stop',{id});if(gen===epoch&&rev===chartGeneration)$('chartStatus').textContent=r.stopped?'Chart stopped':'Chart stopping; refresh to check';}
 catch(e){if(gen===epoch&&rev===chartGeneration)$('chartStatus').textContent=e.message;}
};
$('chartForm').onsubmit=async e=>{e.preventDefault();clearChart();const gen=epoch,rev=chartGeneration,id=$('chartAccount').value,btn=$('chartForm').querySelector('button');
 const market=$('chartDuration').value==='market';
 btn.disabled=true;$('chartStatus').textContent=market?'Starting market-window observation…':'Starting diagnostic…';
 try{await api(market?'/api/workspace/charts/groww/market-start':'/api/workspace/charts/groww/start',{id,exchange:$('chartExchange').value,segment:$('chartSegment').value,exchange_token:$('chartToken').value,interval_seconds:Number($('chartInterval').value)});if(gen===epoch&&rev===chartGeneration)await readChart(gen,rev,id);}
 catch(e){if(gen===epoch&&rev===chartGeneration)$('chartStatus').textContent=e.message;}
 finally{btn.disabled=false;}
};
""" + INSTRUMENT_JS + AI_JS + """
refresh().catch(e=>msg(e.message));
"""

def panel_routes(origin):
    from urllib.parse import urlsplit
    host=urlsplit(origin).netloc
    async def serve(request):
        if request.url.scheme!="https" or request.headers.get("host")!=host:
            return Response("HTTPS origin required",403)
        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
                 "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}
        if request.url.path=="/desk.js":return Response(CHART_JS+'\n'+JS,media_type="application/javascript",headers=headers)
        if request.url.path=="/desk.css":return Response(CSS+CHART_CSS+INSTRUMENT_CSS+AI_CSS,media_type="text/css",headers=headers)
        return HTMLResponse(HTML,headers=headers)
    return [Route(p,serve,methods=["GET"]) for p in ("/","/desk.js","/desk.css")]
