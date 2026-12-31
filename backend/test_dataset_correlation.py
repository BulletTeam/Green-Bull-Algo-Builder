from unittest import TestCase
from datetime import date,timedelta
from uuid import uuid4
from copy import deepcopy
from gb_backend.ai.dataset_correlation import compare
from gb_backend.ai.research_evidence import canonical


class PinnedCorrelationTests(TestCase):
    def setUp(self):
        def receipt(symbol,closes,skip=()):
            rows=[]
            for i,v in enumerate(closes):
                if i in skip:continue
                rows.append(dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                    open=str(v),high=str(v),low=str(v),close=str(v),volume="100",fetched_at="2025-02-01T00:00:00Z"))
            report=dict(exchange="NSE",symbol=symbol,source="stored_yahoo_daily",timeframe="daily",bars=rows,as_of=rows[-1]["day"],instrument=dict(id=str(uuid4()),isin="INE000A01001" if symbol=="ABC" else "INE000B01002"),live=False,execution_eligible=False)
            return dict(private=True,report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report)
        a=[100+i*i for i in range(20)]
        self.left=receipt("ABC",a)
        self.right=receipt("XYZ",[2*v for v in a],skip={5})
        def ref(r):return dict(report_id=r["report_id"],report_sha256=r["evidence_sha256"],exchange=r["report"]["exchange"],symbol=r["report"]["symbol"])
        self.scope=dict(left=ref(self.left),right=ref(self.right),start="2025-01-01",end="2025-01-20")

    def test_match_only_identical_adjacent_endpoints_and_exact_lineage(self):
        r=compare(self.left,self.right,self.scope);out=r["result"]
        self.assertEqual(out["pairs"],17)
        self.assertEqual(out["correlation"],"1.0000")
        self.assertFalse(r["point_in_time_verified"])
        self.assertFalse(any(x["start"]=="2025-01-05" or x["end"]=="2025-01-06" for x in out["observations"]))
        for obs in out["observations"]:
            for side,receipt in (("left",self.left),("right",self.right)):
                rows={x["day"]:x for x in receipt["report"]["bars"]}
                for ref in obs[side+"_endpoints"]:
                    self.assertEqual(ref["source_row_sha256"],canonical(rows[ref["day"]])[1])
        self.assertEqual(r["evidence_sha256"],canonical({k:v for k,v in r.items() if k!="evidence_sha256"})[1])
        self.assertEqual(r,compare(self.left,self.right,self.scope))

    def test_small_samples_unknown_and_wrong_owner_or_hash_rejected(self):
        r=compare(self.left,self.right,dict(self.scope,end="2025-01-03"))
        self.assertEqual(r["result"]["pairs"],2)
        self.assertIsNone(r["result"]["correlation"])
        with self.assertRaises(ValueError):compare(self.left,dict(self.right,private=False),self.scope)
        with self.assertRaises(ValueError):compare(self.left,self.right,dict(self.scope,right=dict(self.scope["right"],report_sha256="0"*64)))
        bad=deepcopy(self.right);bad["report"]["bars"][0]["close"]="999"
        with self.assertRaises(ValueError):compare(self.left,bad,self.scope)

    def test_exact_ui_selected_snapshots_hash_export(self):
        import shutil,json,subprocess
        if not shutil.which("node"):self.skipTest("Node required")
        from gb_backend.web.desk.lab_dataset_correlation import JS
        from gb_backend.web.desk.lab_tools import JS as tools_js
        source=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        fixture=dict(receipt=compare(self.left,self.right,self.scope),scope=self.scope,
          items=[dict(report_id=ref["report_id"],digest=ref["report_sha256"],exchange=ref["exchange"],symbol=ref["symbol"],timeframe="daily",as_of="2025-01-20")
                 for ref in (self.scope["left"],self.scope["right"])])
        setup=r"""
const assert=require('node:assert/strict'),fields={},buttons={},selects=[],calls=[];let epoch=1,download=null;
const node=(tag,text='')=>({tag,text,textContent:text,value:'',children:[],isConnected:true,append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},setAttribute(k,v){if(k==='aria-label')fields[v]=this;}});
function Option(text,value){return {text,value};}
const dockField=(name,type,value)=>{const e=node('input');e.value=value;fields[name]=e;return [node('label',name),e];};
const dockButton=(name,fn)=>{const b={name,fn};buttons[name]=b;return b};
const labTable=(host,h,rows)=>host.append({rows});const dockNumericChart=()=>{};
const dockDownload=(name,data)=>download=JSON.parse(data);
const api=async(path,data)=>{calls.push([path,data]);return path.endsWith('/library')?{private:true,items:fixture.items}:fixture.receipt;};
"""
        checks=r"""
(async()=>{
 const host=node('div');dockPinnedDatasetCorrelation(host,{members:[{exchange:'NSE',symbol:'ABC'},{exchange:'NSE',symbol:'XYZ'}]});
 await buttons['Load exact correlation snapshots'].fn();
 fields['Left saved daily snapshot'].value=fixture.scope.left.report_id;
 fields['Right saved daily snapshot'].value=fixture.scope.right.report_id;
 fields['Matched return range start'].value=fixture.scope.start;fields['Matched return range end'].value=fixture.scope.end;
 await buttons['Compare exact pinned returns'].fn();
 assert.deepEqual(calls[1],['/api/workspace/labs/dataset/correlation',fixture.scope]);
 buttons['Export exact pinned correlation'].fn();assert.deepEqual(download,fixture.receipt);
 fields['Matched return range end'].oninput();download=null;
 buttons['Export exact pinned correlation'].fn();assert.equal(download,null);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run=subprocess.run(["node","-"],input="const fixture="+json.dumps(fixture)+";"+setup+source+JS+checks,text=True,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)
