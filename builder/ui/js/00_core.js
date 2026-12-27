let META = null, S = null, SW = [], LAST = null, TUNE = {a: {i: 0, from: 5, to: 30, step: 5}, b: {i: -1, from: 0, to: 0, step: 1}, min: 20, sort: 'net'};
const $ = (s, r) => (r || document).querySelector(s);
const MATYPES = [['ema','EMA'],['sma','SMA'],['wma','WMA'],['rma','RMA'],['hma','HMA']];
let TFS = [[0,'চার্ট TF'],[5,'5m'],[10,'10m'],[15,'15m'],[30,'30m'],[60,'60m']];
let CTFS = TFS.slice(1);
function setBase(b) { const L = [1,3,5,6,9,10,12,15,18,21,30,45,60].filter(x => x % b === 0 && x >= b); TFS = [[0,'চার্ট TF']].concat(L.map(x => [x, x + 'm'])); CTFS = TFS.slice(1); }
const PSRC = [['close','Close'],['open','Open'],['high','High'],['low','Low'],['hl2','HL2'],['hlc3','HLC3'],['ohlc4','OHLC4']];
const OFFS = (() => { const a = []; for (let k = -5; k <= 15; k++) a.push([k, k < 0 ? 'ITM ' + (-k) : k === 0 ? 'ATM' : 'OTM ' + k]); return a; })();

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === 'class') e.className = v;
    else if (k === 'value') e.value = v;
    else if (k === 'checked') e.checked = !!v;
    else if (k === 'on') for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
    else if (k === 'html') e.innerHTML = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(9)) { if (kid == null || kid === false) continue; e.append(kid.nodeType ? kid : document.createTextNode(String(kid))); }
  return e;
}

// Evidence-aware presentation shared by navigation and read-only shell views.
// An unavailable count is never converted to zero or a verified data claim.
const GB_UI_STATES=Object.freeze({
  loading:'Loading…',empty:'No records',stale:'Stale evidence',unauthorized:'Authorization required',
  partial:'Partial evidence',error:'Request failed',unavailable:'Unavailable'
});
function gbFailureState(error){
  const status=error&&error.status,code=String(error&&(error.code||error.message)||'').toLowerCase();
  if(status===401||status===403||['authentication_required','admin_authentication_required','forbidden','unauthorized'].includes(code))return 'unauthorized';
  if(['stale','stale_evidence','stale_revision','stale_snapshot'].includes(code))return 'stale';
  if(status===503||['unavailable','identity_service_unavailable','market_service_unavailable'].includes(code))return 'unavailable';
  return 'error';
}
function gbUIState(state,detail='',options={}){
  if(!Object.hasOwn(GB_UI_STATES,state))state='unavailable';
  const alert=state==='error'||state==='unauthorized';
  const wrap=h('div',{class:'note gb-state','data-state':state,role:alert?'alert':'status',
    'aria-live':alert?'assertive':'polite','aria-busy':state==='loading'?'true':'false'},
    h('strong',{},GB_UI_STATES[state]));
  if(typeof detail==='string'&&detail.trim())wrap.append(h('div',{},detail));
  if(typeof options.source==='string'&&options.source.trim())wrap.append(h('small',{},'Source: '+options.source));
  if(typeof options.evidence==='string'&&options.evidence.trim())wrap.append(h('small',{},'Evidence: '+options.evidence));
  if(typeof options.retry==='function'&&state!=='loading')wrap.append(h('button',{class:'btn',type:'button',on:{click:options.retry}},'Retry'));
  return wrap;
}

function getp(p) { return p.split('.').reduce((o, k) => o[k], S); }
function setp(p, v) { const ks = p.split('.'); let o = S; for (let i = 0; i < ks.length - 1; i++) o = o[ks[i]]; o[ks[ks.length - 1]] = v; return persist(); }
const GB_DRAFT_NUMERIC_INVALID='Finish the numeric input. The last valid draft value is retained.';
const GB_DRAFT_RUN_INVALID='Finish the invalid numeric input before running a backtest.';
let GB_DRAFT_RECOVERY=null;
const GB_DRAFT_RECOVERY_BLOCKED='Resolve browser draft recovery before saving or running this temporary draft.';
const GB_DRAFT_SAVE_FAILED='Draft could not be saved in this browser. Keep this page open until you can export or save it.';
function persist() {
  const status=typeof document!=='undefined'?$('#status'):null;
  if(GB_DRAFT_RECOVERY){if(status)status.textContent=GB_DRAFT_RECOVERY_BLOCKED;return false;}
  try{
    localStorage.setItem('ab_S2',JSON.stringify(S));
    if(status?.textContent===GB_DRAFT_SAVE_FAILED)status.textContent='Draft saved in this browser.';
    return true;
  }catch(_){
    if(status)status.textContent=GB_DRAFT_SAVE_FAILED;
    return false;
  }
}
function merge(def, inc) {
  if (inc == null) return JSON.parse(JSON.stringify(def));
  if (Array.isArray(def) || typeof def !== 'object') return inc;
  const out = JSON.parse(JSON.stringify(def));
  for (const k of Object.keys(inc)) out[k] = (k in def && def[k] && typeof def[k] === 'object' && !Array.isArray(def[k])) ? merge(def[k], inc[k]) : inc[k];
  return out;
}
function fixSettings(inp) {
  const d = META.defaults, s = {general: merge(d.general, (inp || {}).general), ind: merge(d.ind, (inp || {}).ind), cases: []};
  for (const c of ((inp || {}).cases || d.cases)) {
    const m = merge(META.case, Object.assign({}, c, {entry: undefined, exit: undefined}));
    m.entry = (c.entry || META.case.entry).map(x => merge(META.slot, x));
    m.exit = (c.exit || META.case.exit).map(x => merge(META.slot, x));
    s.cases.push(m);
  }
  return s;
}

/* ---------- ফিল্ড বিল্ডার ---------- */
function selCtl(path, opts, cb, numeric) {
  const s = h('select');
  for (const [v, t] of opts) s.append(h('option', {value: v}, t));
  s.value = String(getp(path));
  s.addEventListener('change', () => { setp(path, numeric ? parseFloat(s.value) : s.value); cb && cb(); });
  return s;
}
function numCtl(path, label, step, noreg) {
  const i=h('input',{type:'number',step:step||'any',inputmode:'decimal',value:getp(path),'data-gb-draft-number':'true'});
  const sync=()=>{
    const value=i.valueAsNumber,valid=i.value.trim()!==''&&Number.isFinite(value)&&
      !i.validity?.badInput&&!i.validity?.rangeUnderflow&&!i.validity?.rangeOverflow;
    const status=$('#status');
    if(!valid){
      i.setCustomValidity('Enter a valid numeric value.');i.setAttribute('aria-invalid','true');
      if(status)status.textContent=GB_DRAFT_NUMERIC_INVALID;return;
    }
    i.setCustomValidity('');i.removeAttribute('aria-invalid');
    if([GB_DRAFT_NUMERIC_INVALID,GB_DRAFT_RUN_INVALID].includes(status?.textContent)&&
       !$('#t-build input[data-gb-draft-number][aria-invalid="true"]'))status.textContent='';
    // Save on input, not just blur/change: refreshing or leaving the page
    // must retain the most recent valid value. Blank is never an implicit 0.
    setp(path,value);
  };
  i.addEventListener('input',sync);i.addEventListener('change',sync);
  if(!noreg)SW.push({path,label});
  return i;
}
function txtCtl(path, ph) {
  const i=h('input',{type:'text',value:getp(path),placeholder:ph||''});
  const sync=e=>{if(!e?.isComposing)setp(path,i.value.trim());};
  i.addEventListener('input',sync);i.addEventListener('change',sync);
  return i;
}
function chkCtl(path, cb) {
  const i = h('input', {type: 'checkbox', checked: !!getp(path)});
  i.addEventListener('change', () => { setp(path, i.checked); cb && cb(); });
  return i;
}
const F = (label, ctl) => h('label', {class: 'f'}, h('span', {}, label), ctl);
const FC = (label, ctl) => h('label', {class: 'f chk'}, ctl, h('span', {style: 'font-size:13px;color:var(--tx)'}, label));


