"""Owner-only explicit current Guardian incident read from retained notices."""
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent

class GuardianNoticeDetailTest(unittest.TestCase):
    def test_actual_shared_renderer_identity_evidence_and_stale_owner(self):
        desk = (ROOT / "gb_backend/web/desk/client.py").read_text(encoding="utf-8")
        quant = (ROOT / "gb_backend/web/desk/quant_lab_shell.py").read_text(encoding="utf-8")
        js = desk.split('NOTICE_LINE_JS=r"""', 1)[1].split('"""', 1)[0]
        self.assertIn("if(deskOwner)attachGuardianNoticeDetail(row,item,node,api,()=>gen===epoch&&deskOwner", desk)
        self.assertIn("if(quantSession.isOwner())attachGuardianNoticeDetail(card,item,node,api,()=>active&&gen===generation&&quantSession.isOwner()&&owner===quantSession.account())", quant)
        test = r"""
(async()=>{
const assert=(b,m)=>{if(!b)throw Error(m)};
const item={event_id:'guardian:12345678-1234-1234-1234-123456789abc:opened',message:'System observation: memory opened',category:'system',execution_mode:'informational',severity:'warning',run_id:null,recorded_at:'2027-01-01T00:00:00+00:00'};
const id=guardianNoticeIdentity(item);
assert(id?.check==='memory'&&id.phase==='opened','exact notice');
for(const bad of [{severity:'critical'},{category:'market'},{execution_mode:'live'},{run_id:'x'},{message:'System observation: disk opened extra'},{event_id:item.event_id+'x'},{recorded_at:'yesterday'}])assert(guardianNoticeIdentity({...item,...bad})===null,'reject mismatched notice');
assert(guardianNoticeIdentity({...item,event_id:item.event_id.replace('opened','reminder:2027-01-01'),message:'Unacknowledged critical incident: memory',severity:'critical'}).phase==='reminder','exact reminder');
const record={incident_id:id.incident,check_id:id.check,severity:'critical',diagnostic_scope:'recorded_probe_symptom',root_cause:'unverified',first_seen:'2026-12-31T23:58:00Z',last_seen:'2027-01-01T00:02:00Z',occurrences:5,resolved_at:null,acknowledged_at:null,evidence_state:'observed',evidence:{available_pct:2,kind:'host_memory'}};
const source={incidents:[record]};
assert(guardianNoticeCurrent(id,source)?.evidence.includes('available pct: 2'),'exact current evidence');
assert(guardianNoticeCurrent(id,{incidents:[]})===null,'missing not resolved');
assert(guardianNoticeCurrent(id,{incidents:[record,record]})===null,'duplicate');
for(const patch of [{incident_id:'other'},{check_id:'disk'},{root_cause:'confirmed'},{diagnostic_scope:'other'},{occurrences:0},{first_seen:'2027-01-01T00:03:00Z'},{last_seen:'2026-12-31T23:57:00Z'},{resolved_at:'invalid'}])
 assert(guardianNoticeCurrent(id,{incidents:[{...record,...patch}]})===null,'reject mismatched current evidence');
assert(guardianNoticeCurrent(id,{incidents:[{...record,evidence:{secret:'hidden'}}]})?.evidence===null,'unknown evidence withheld');
function node(tag,text){return {tag,textContent:text,children:[],append(...x){this.children.push(...x)},setAttribute(){},isConnected:true};}
let calls=0,allowed=false;const row=node('article','raw prior notice');
attachGuardianNoticeDetail(row,item,node,()=>{calls++;return Promise.resolve(source)},()=>allowed);
assert(!row.children.length&&!calls,'nonowner no control/read');
allowed=true;let release;attachGuardianNoticeDetail(row,item,node,(path)=>{calls++;assert(path==='/api/admin/guardian','existing GET route');return new Promise(r=>release=r)},()=>allowed);
assert(row.children.length===2&&!calls,'no automatic read');
const [button,detail]=row.children;const pending=button.onclick();assert(calls===1&&button.disabled,'explicit read');
await button.onclick();assert(calls===1,'no duplicate');
allowed=false;release(source);await pending;assert(!detail.textContent.includes('available pct'),'principal changed no disclosure');
const next=node('article','prior raw');allowed=true;attachGuardianNoticeDetail(next,item,node,async()=>source,()=>allowed);await next.children[0].onclick();
assert(next.textContent==='prior raw'&&next.children[1].textContent.includes('available pct: 2')&&next.children[1].textContent.includes('no independent current health verification')===false&&next.children[1].textContent.includes('No independent current health verification'),'current separate');
const missing=node('article','prior');attachGuardianNoticeDetail(missing,item,node,async()=>({incidents:[]}),()=>true);await missing.children[0].onclick();assert(missing.children[1].textContent.includes('unavailable')&&missing.children[1].textContent.includes('not established'),'missing not recovered');
const detached=node('article','prior');let finish;attachGuardianNoticeDetail(detached,item,node,()=>new Promise(r=>finish=r),()=>true);const p=detached.children[0].onclick();detached.isConnected=false;finish(source);await p;assert(!detached.children[1].textContent.includes('available pct'),'detached no disclosure');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        subprocess.run(["node", "-e", js + test], check=True, capture_output=True, text=True)

if __name__ == "__main__":
    unittest.main()
