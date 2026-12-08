"""Cross-tool saved dataset scope and exact mapping formula contract."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.lab_artifacts import JS


@skipUnless(shutil.which("node"),"Node unavailable")
class ResearchDatasetViewTests(TestCase):
    def test_dataset_identity_dates_and_mapping(self):
        body="""
const assert=require('node:assert/strict');
const id='12345678-1234-4234-8234-123456789abc',day='2026-12-07';
const data={report_id:id,live:false,execution_eligible:false,evidence_sha256:'a'.repeat(64),
 rows:[{day,close:'100',volume:null}],cells:{A1:'NSE:FIXTURE',B1:day,C1:'=GB.CLOSEAT(A1,B1)',D1:'=GB.VOLUMEAT(A1,B1)'}};
const check=r=>dockDatasetMatches(r,id,day,day);
assert.equal(check(data),true);
for(const bad of [{report_id:'other'},{live:true},{execution_eligible:true},{evidence_sha256:'bad'},
 {rows:[{day:'2026-12-08'}]},{rows:[{day},{day}]},{rows:[]},
 {cells:{...data.cells,C1:'=1+1'}},{cells:{...data.cells,A1:'OTHER'}},
 {cells:{...data.cells,F12:'other'}}])
 assert.equal(check({...data,...bad}),false);
"""
        result=subprocess.run(["node","-"],input=JS+"\n"+body,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
