"""Exact Desk research save/read receipts, simulated in Node with no service."""
from pathlib import Path
import shutil
import subprocess
import unittest
from gb_backend.web.desk.index_archive_replay import JS as INDEX_REPLAY_JS
from gb_backend.web.desk.option_term_compare import JS as OPTION_TERM_JS


class ResearchLibraryUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for research UI checks")
    def test_save_read_and_library_export_are_exactly_bound(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/research.py").read_text()
        src = src[src.index("function exportResearch("):src.index("async function refreshResearchShares(")]
        fixture = r"""
const assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
 globalThis.crypto=crypto;
const digest=text=>require('node:crypto').createHash('sha256').update(text).digest('hex');
const nodes=new Map(),pending=[],downloads=[];
function node(tag,text=''){return {tag,textContent:text,children:[],isConnected:true,
 append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;this.textContent='';},
 setAttribute(){},click(){downloads.push(this.download);},remove(){},showModal(){this.open=true;}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id);};
const document={body:node('body')},api=(path,payload)=>new Promise(resolve=>pending.push({path,payload,resolve}));
const dockButton=(label,cb)=>{const b=node('button',label);b.onclick=cb;return b;};
const refreshResearchShares=()=>{};
const URL={createObjectURL(){return 'blob:fixture';},revokeObjectURL(){}},setTimeout=()=>0;
let epoch=1,labRequest=1,labLibraryRevision=1,labSaved=null,visible=true;
const researchViewActive=()=>visible;
const id='00000000-0000-0000-0000-000000000001',other='00000000-0000-0000-0000-000000000002';
const report={symbol:'TCS',exchange:'NSE',timeframe:'daily',window:20,as_of:'2026-12-24',
 live:false,execution_eligible:false,bars:[{}]};
const raw=JSON.stringify(report),hash=digest(raw),created='2026-12-24T10:00:00+00:00';
let labReport={...report,evidence_sha256:hash};
const saved={report_id:id,evidence_sha256:hash,created_at:created};
const read={...saved,canonical_json:raw,report,private:true};
const item={report_id:id,digest:hash,created_at:created,symbol:'TCS',exchange:'NSE',timeframe:'daily',as_of:'2026-12-24'};
const next=path=>{const p=pending.shift();assert.ok(p);assert.ok(p.path.endsWith(path));return p;};
const settle=()=>new Promise(resolve=>setImmediate(resolve));
"""
        test = r"""
(async()=>{
 let action=$('labSave').onclick(),p=next('/save');p.resolve({...saved,evidence_sha256:'f'.repeat(64)});await action;
 assert.equal(labSaved,null);assert.equal($('labExport').disabled,true);
 action=$('labSave').onclick();p=next('/save');p.resolve(saved);await action;
 assert.equal(labSaved.report_id,id);assert.equal($('labExport').disabled,false);
 p=next('/library');p.resolve({private:true,items:[item]});await settle();
 for(const invalid of [{...read,report_id:other},{...read,private:false},{...read,canonical_json:raw+' '}]){
  action=$('labExport').onclick();p=next('/read');p.resolve(invalid);await action;
  assert.equal(downloads.length,0);
 }
 action=$('labExport').onclick();p=next('/read');p.resolve(read);await action;
 assert.deepEqual(downloads,['greenbull-research-'+id+'.json']);
 const row=$('labLibrary').children[0],view=row.children.find(x=>x.textContent==='View saved evidence');
 const exp=row.children.find(x=>x.textContent==='Export immutable report');
 action=view.onclick();p=next('/read');p.resolve({...read,report_id:other});await action;
 assert.equal($('labDetail').open,undefined);
 action=view.onclick();p=next('/read');p.resolve(read);await action;
 assert.equal($('labDetail').open,true);assert.match($('labDetailTitle').textContent,/NSE TCS/);
 action=exp.onclick();p=next('/read');visible=false;p.resolve(read);await action;
 assert.equal(downloads.length,1);
 assert.equal(pending.length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result = subprocess.run(["node"], input=fixture+"\n"+src+"\n"+INDEX_REPLAY_JS+"\n"+OPTION_TERM_JS+"\n"+test,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
