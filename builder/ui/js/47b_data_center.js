/* Data Center tab, extending the existing Data Manager without replacing its pages. */
DMT.unshift(['dc', 'Data Center', 'data']);
const dcPreviousRender = renderData;
let dcRequestId = 0;
renderData = async function () {
  const request = ++dcRequestId;
  const active = DMS.tab === 'dc';
  await dcPreviousRender();
  if (active && request === dcRequestId && DMS.tab === 'dc') {
    const root = $('#t-data');
    if (root && root.lastElementChild) await dcRender(root.lastElementChild);
  }
};
async function dcFetch(path, action) {
  const opts = action ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({action})} : {};
  const res = await fetch('/api/data-center/' + path, {...opts, cache:'no-store'});
  const data = await res.json();
  if (!res.ok || data.error) throw new Error(data.error || 'HTTP ' + res.status);
  return data;
}
async function dcRender(body) {
  const format = n => n == null ? '—' : Number(n).toLocaleString('en-IN');
  body.replaceChildren(h('div', {class:'note'}, 'Data Center loading…'));
  try {
    const r = await dcFetch('status');
    if (!body.isConnected) return;
    const state = r.pause_requested ? 'Pause requested / paused' : r.running === true ? 'Scheduler lock active' : r.running === false ? 'Not running' : 'Unknown';
    const msg = h('div', {class:'note'}, 'Pause stops new batches after the active batch finishes. Exit status is not proof of data coverage.');
    const controls = ['start','pause','resume'].map(action => h('button', {class:'btn', on:{click:async e=>{
      e.currentTarget.disabled = true;
      try { const x = await dcFetch('control',action); msg.textContent = x.state; }
      catch(err) { msg.textContent = String(err); }
      finally { setTimeout(()=>{if(body.isConnected) dcRender(body);},1000); }
    }}}, action[0].toUpperCase()+action.slice(1)));
    controls.push(h('button',{class:'btn',on:{click:()=>dcRender(body)}},'Refresh'));
    const kpi = (label,value) => h('div',{class:'kpi'},h('small',{},label),h('b',{},value));
    const table = (headers,rows) => h('div',{class:'card tbl'},h('table',{},h('thead',{},h('tr',{},headers.map(v=>h('th',{},v)))),h('tbody',{},rows.map(row=>h('tr',{},row.map(v=>h('td',{},v)))))));
    const countLabels = {exchange_eod_rows:'Exchange EOD records',delivery_rows:'NSE delivery records',corporate_action_events:'Corporate action events',active_stocks:'NSE active stocks',stocks_with_prices:'Stocks with Yahoo prices',equity_candles:'Equity daily candles',financial_snapshots:'Financial snapshots',dhan_series:'Dhan series',dhan_candles:'Dhan candles',shareholding_filings:'Shareholding filings',stored_xbrl:'Stored XBRL',normalized_facts:'Normalized facts',calendar_days:'Calendar days',gap_candidates:'Gap candidates',upstox_spot_candles:'Upstox spot candles',upstox_futures_candles:'Upstox futures candles',upstox_contracts:'Upstox option contracts',upstox_option_candles:'Upstox option candles'};
    const universe = r.metrics.active_stocks, covered = r.metrics.stocks_with_prices;
    const coverage = universe > 0 && covered != null ? (100*covered/universe).toFixed(1)+'% (any price history)' : '—';
    body.replaceChildren(h('div',{class:'h2'},'GREEN BULL DATA CENTER'),h('div',{class:'card',style:'padding:12px'},h('b',{},state),h('div',{class:'frow'},controls),msg),
      h('div',{class:'kpirow'},kpi('Free storage',r.free_bytes==null?'—':fmtB(r.free_bytes)),kpi('Universe coverage',coverage),kpi('Database files',format(r.files.length))),
      h('div',{class:'note'},'Dhan credential: '+(r.tokens.dhan?'present (not verified)':'missing')+' · Upstox credential: '+(r.tokens.upstox?'present (not verified)':'missing')),
      h('div',{class:'h2'},'Stored data'),table(['Dataset','Records'],Object.entries(countLabels).map(([k,label])=>[label,format(r.metrics[k])])),
      h('div',{class:'h2'},'Database storage'),table(['Database','Size incl. WAL'],r.files.map(f=>[f.name,fmtB(f.bytes)])),
      h('div',{class:'h2'},'Job status'),table(['Source','Status','Count'],Object.entries(r.groups).flatMap(([k,v])=>v?Object.entries(v).map(([s,n])=>[k,s,format(n)]):[[k,'unknown','—']])),
      h('div',{class:'h2'},'Last scheduler stages'),table(['Stage','Last result','Time'],Object.entries(r.stages).map(([k,v])=>[k,v.status,new Date(v.at*1000).toLocaleString()])),
      h('div',{class:'note'},r.errors.length?'Some counts unavailable or timed out: '+r.errors.join(', '):'— means no verified count; no synthetic statistics.'));
  } catch(e) { if(body.isConnected) body.replaceChildren(h('div',{class:'note'},String(e)),h('button',{class:'btn',on:{click:()=>dcRender(body)}},'Retry')); }
}
