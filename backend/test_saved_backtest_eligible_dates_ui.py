"""Exact retained Backtest eligible sessions and selected archive date preview."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class SavedBacktestEligibleDatesUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for saved Backtest UI checks")
    def test_exact_eligible_session_map_and_duration(self):
        source = Path(__file__).parent / "gb_backend/web/desk/client.py"
        tree = ast.parse(source.read_text())
        handler = next(ast.literal_eval(item.value) for item in tree.body
                       if isinstance(item, ast.Assign) and
                       any(getattr(target, "id", None) == "BACKTEST_JS" for target in item.targets))
        scenario = r"""
const assert=require('node:assert/strict');
let epoch=9;
function node(tag,text){
 return {tag,_text:text,children:[],value:'',validity:{valid:true},disabled:false,isConnected:true,
  get textContent(){return this._text;},set textContent(text){this._text=text;this.children=[];},
  append(...items){this.children.push(...items);},replaceChildren(...items){this._text='';this.children=[...items];},
  setAttribute(k,v){this[k]=v;},contains(item){return this.children.includes(item);}};
}
const requests=[],id={strategy_id:'known',snapshot_hash:'f'.repeat(64),instrument:'BN'};
const identity=scope=>({...id,archive_source:scope.archive_source,archive_end:scope.archive_end,
  execution_eligible:false,live_orders_enabled:false});
const verified=scope=>({...identity(scope),state:'verified',max_days:2,coverage_token:'a'.repeat(64),through_date:'2026-11-23'});
function api(path,scope){return new Promise((resolve,reject)=>requests.push({path,scope,resolve,reject}));}
const row=node('div',''),panel=savedBacktestPanel(id,row);row.append(panel);panel.open=true;
const form=panel.children[1],archive=form.children[0].children[0],cutoff=form.children[1].children[0],
  line=form.children[3],days=form.children[4].children[0],run=form.children[5],
  retry=form.children.find(x=>x.tag==='button'&&x.textContent==='Check archive availability');
const flush=async()=>{for(let i=0;i<6;i++)await Promise.resolve();};
(async()=>{
 const preview=form.children[7];
 assert.ok(preview,'exact eligible session preview missing');
 const [note,selection,details]=preview.children;
 const dates=()=>details.children[1]?.children.map(x=>x.textContent)||[];
 const reply=(req,list=req.scope.archive_end?['2026-11-20','2026-11-19','2026-11-18']:['2026-11-23','2026-11-20','2026-11-18'])=>({...identity(req.scope),state:'verified',
   max_days:list.length,coverage_token:'b'.repeat(64),through_date:list[0],covered_dates:list,
   checked_first:'2026-11-01',checked_last:req.scope.archive_end||'2026-11-23'});
 const last=()=>requests.at(-1);
 async function recheck(transform){
  retry.onclick();const req=last();assert.equal(preview.hidden,true);assert.equal(run.disabled,true);
  req.resolve(transform(reply(req)));await flush();return req;
 }
 const noSubmit=()=>requests.filter(r=>r.path.endsWith('/saved')).length;
 panel.ontoggle();last().resolve(reply(last()));await flush();
 assert.equal(preview.hidden,false);assert.equal(run.disabled,false);
 assert.match(note.textContent,/Checked archive window: 2026-11-01 → 2026-11-23/);
 assert.match(note.textContent,/other dates are not classified as missing or closed/);
 assert.equal(selection.textContent,'Selected archive date window: 2026-11-23 → 2026-11-23 · 1 listed session (IST).');
 assert.deepEqual(dates(),['2026-11-23 · Selected','2026-11-20','2026-11-18']);
 details.open=true;const before=requests.length;days.value='2';days.oninput();
 assert.equal(requests.length,before);assert.equal(details.open,true);
 assert.equal(selection.textContent,'Selected archive date window: 2026-11-20 → 2026-11-23 · 2 listed sessions (IST).');
 assert.deepEqual(dates(),['2026-11-23 · Selected','2026-11-20 · Selected','2026-11-18']);
 days.value='4';days.oninput();assert.equal(run.disabled,true);
 assert.match(selection.textContent,/Choose a valid trading-day count/);
 assert.deepEqual(dates(),['2026-11-23','2026-11-20','2026-11-18']);
 // A new explicit cutoff supersedes pending preview; stale responses cannot
 // expose dates from the previous selected archive.
 retry.onclick();const stale=last();assert.equal(preview.hidden,true);
 cutoff.value='2026-11-20';cutoff.onchange();const newer=last();
 stale.resolve(reply(stale));await flush();assert.equal(preview.hidden,true);
 newer.resolve(reply(newer,['2026-11-20','2026-11-18']));await flush();
 assert.equal(preview.hidden,false);assert.equal(selection.textContent,'Selected archive date window: 2026-11-20 → 2026-11-20 · 1 listed session (IST).');
 days.value='2';days.oninput();assert.deepEqual(dates(),['2026-11-20 · Selected','2026-11-18 · Selected']);
 const task=form.onsubmit({preventDefault(){}}),runReq=last();
 assert.ok(runReq.path.endsWith('/saved'));
 const actual={...runReq.scope};delete actual.run_id;
 assert.deepEqual(actual,{strategy_id:id.strategy_id,snapshot_hash:id.snapshot_hash,archive_source:'existing_archive',archive_end:'2026-11-20',days:2,coverage_token:'b'.repeat(64)}); // only existing request fields
 runReq.resolve({...identity(runReq.scope),backtest_performed:false,result:null,dataset:{scope:{},gaps:[]}});
 await task;assert.equal(noSubmit(),1);
 for(const change of [
  r=>({...r,covered_dates:null}),r=>({...r,covered_dates:[r.through_date]}),
  r=>({...r,through_date:'2026-11-19'}),r=>({...r,covered_dates:['2026-11-20','2026-11-20','2026-11-18'],through_date:'2026-11-20'}),
  r=>({...r,covered_dates:['2026-11-20','2026-11-18','2026-11-19'],through_date:'2026-11-20'}),
  r=>({...r,covered_dates:['2026-11-20','2026-02-30','2026-01-01'],through_date:'2026-11-20'}),
  r=>({...r,covered_dates:['2026-11-20','2026-11-18','2026-10-30'],through_date:'2026-11-20'}),
  r=>({...r,covered_dates:['2026-11-21','2026-11-19','2026-11-18'],through_date:'2026-11-21'}),
  r=>({...r,checked_first:null}),r=>{delete r.checked_last;return r;}
 ]){
  await recheck(change);assert.equal(run.disabled,true);assert.equal(days.disabled,true);assert.equal(preview.hidden,true);
  assert.match(line.textContent,/eligible session date list is inconsistent/);
  await form.onsubmit({preventDefault(){}});assert.equal(noSubmit(),1);
 }
 // A legacy receipt lacking the date map does not invent dates or change the
 // existing server-token count path.
 await recheck(r=>{delete r.covered_dates;return r;});
 assert.equal(run.disabled,false);assert.equal(preview.hidden,false);
 assert.match(note.textContent,/Exact eligible session dates unavailable/);
 assert.equal(selection.textContent,'Selected exact date window unavailable.');
 assert.equal(details.hidden,true);assert.deepEqual(dates(),[]);
 // A valid explicit date list without retained bounds remains exact as listed;
 // checked window provenance is explicitly unavailable, never inferred.
 await recheck(r=>{delete r.checked_first;delete r.checked_last;
   return {...r,through_date:'2026-11-20',covered_dates:['2026-11-20','2026-11-19','2026-11-18']};});
 assert.equal(run.disabled,false);assert.match(note.textContent,/Checked archive window unavailable/);
 assert.deepEqual(dates(),['2026-11-20 · Selected','2026-11-19 · Selected','2026-11-18']);
 cutoff.validity.valid=false;retry.onclick();
 assert.equal(preview.hidden,true);assert.equal(run.disabled,true);assert.match(line.textContent,/valid archive cutoff/);
 cutoff.validity.valid=true;cutoff.onchange();const oldEpoch=last();epoch++;oldEpoch.resolve(reply(oldEpoch));await flush();
 assert.equal(preview.hidden,true);assert.equal(run.disabled,true);
 assert.equal(noSubmit(),1);
 console.log('Saved Backtest exact eligible session date window preview PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        completed = subprocess.run(["node", "-"], input=handler + scenario, text=True,
                                   capture_output=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
