import json
from unittest import TestCase,mock
from gb_backend.ai.research_evidence import canonical
from gb_backend.strategy.pg_strategy_library import _validate
from gb_backend.strategy.setup_scan import scan,engine_module
from gb_backend.strategy.setup_context import scan_context
from gb_backend.strategy.setup_premium_context import scan_premium_context
from gb_backend.strategy.setup_mapped_archive import evaluate_mapped
from gb_backend.strategy.setup_reproduction import prepare,reproduce
import test_setup_context as spot_fixture
import test_setup_premium_context as premium_fixture
import test_mapped_setup_archive as mapped_fixture


class SetupReproductionTests(TestCase):
    def revision(self,saved):
        saved=dict(saved,name="Exact replay fixture")
        _,_,saved["snapshot_hash"]=_validate(saved["name"],saved["instrument"],saved["settings"])
        return saved

    def export(self,s,first,end,inputs,result,**extra):
        request=dict(strategy_id=s["strategy_id"],snapshot_hash=s["snapshot_hash"],start=first.isoformat(),end=end.isoformat(),**extra)
        p=prepare(s,request,inputs,result)
        self.assertEqual(canonical(json.loads(p["export_json"]))[1],p["file_sha256"])
        self.assertEqual(reproduce(p["export_json"])["receipt"],result)
        self.assertFalse(reproduce(p["export_json"])["execution_eligible"])
        self.assertNotIn("owner_id",json.loads(p["export_json"])["strategy_revision"])
        return p

    def test_session_local_and_finite_spot_reproduction(self):
        t=spot_fixture.RetainedSetupContextTests();t.setUp();s=self.revision(t.saved)
        rows=t.rows1+t.rows2
        r=scan(s,rows,t.first,t.second,engine=t.engine)
        self.export(s,t.first,t.second,dict(kind="session_local",spot_rows=rows),r)
        archive=t.archive(rows,t.second);r=scan_context(s,archive,t.first,t.second,t.second,engine=t.engine)
        p=self.export(s,t.second,t.second,dict(kind="spot_context",archive=archive),r,context_start=t.first.isoformat())
        payload=json.loads(p["export_json"]);payload["input_snapshot"]["archive"]["rows"][0]["close"]="999"
        with self.assertRaisesRegex(ValueError,"package digest"):reproduce(canonical(payload)[0])
        payload["input_snapshot"]["archive"]["rows"][0]["close"]="100"
        payload["component_sha256"]["builder_engine"]="0"*64
        payload["package_sha256"]=canonical({k:v for k,v in payload.items() if k!="package_sha256"})[1]
        with self.assertRaisesRegex(ValueError,"component revision"):reproduce(canonical(payload)[0])
        with mock.patch("gb_backend.strategy.setup_reproduction.MAX_EXPORT_BYTES",32):
            with self.assertRaisesRegex(ValueError,"size_limit"):prepare(s,dict(strategy_id=s["strategy_id"],snapshot_hash=s["snapshot_hash"],start=t.second.isoformat(),end=t.second.isoformat(),context_start=t.first.isoformat()),dict(kind="spot_context",archive=archive),r)

    def test_exact_premium_and_mapped_reproduction(self):
        t=premium_fixture.ExactPremiumContextTests();t.setUp();s=self.revision(t.saved)
        session=scan(s,t.dataset["spot"],t.first,t.second,engine=t.engine,contract_data=t.dataset)
        self.export(s,t.first,t.second,dict(kind="session_local",dataset=t.dataset),session)
        r=scan_premium_context(s,t.dataset,t.first,t.second,t.second,engine=t.engine)
        self.export(s,t.second,t.second,dict(kind="premium_context",dataset=t.dataset),r,context_start=t.first.isoformat())
        m=mapped_fixture.CentralMappedSetupTests();engine,day,s,a=m.fixture("FUTSTK","NSE_FNO",5);s=self.revision(s)
        r=evaluate_mapped(s,a,day,day,engine=engine)
        self.export(s,day,day,dict(kind="mapped",archive=a),r)
