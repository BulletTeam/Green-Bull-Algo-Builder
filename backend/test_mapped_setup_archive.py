import json
from datetime import date,datetime
from unittest import TestCase
from copy import deepcopy
from hashlib import sha256
from gb_backend.database.derivative_identity import dhan_identity
from gb_backend.strategy.setup_mapped_archive import evaluate_mapped
from gb_backend.strategy.setup_scan import engine_module,scan
from gb_backend.ai.scan_receipts import seal_page


class CentralMappedSetupTests(TestCase):
    def fixture(self,kind="EQUITY",segment="NSE_EQ",interval=1):
        engine=engine_module();day=date(2023,2,2);label=day.isoformat()
        spec=dict(instrument=kind,exchangeSegment=segment,securityId="991",interval=str(interval),oi=kind.startswith("FUT"))
        raw=json.dumps(spec,sort_keys=True,separators=(",",":"));key=sha256(("intraday"+raw).encode()).hexdigest()
        identity=dhan_identity(key,"intraday",raw)
        binding=dict(source="dhan_intraday",instrument=kind,segment=segment,security_id="991",interval=interval,series_id=key)
        settings=engine.default_settings();settings["general"].update(tf=5 if interval<=5 else interval,fresh=False,win_from="09:20",win_to="09:30",mapped_series=binding)
        settings["cases"]=[engine.default_case()];settings["cases"][0]["entry"]=[engine.slot("close","above","number",100)]
        saved=dict(strategy_id="mapped",snapshot_hash="a"*64,instrument="MAPPED",settings=settings)
        start=int(datetime.fromisoformat(label+"T09:15:00+05:30").timestamp())
        rows=[dict(ts=start+i*60,trade_day=label,revision_epoch=start+i*60+3600,open="120",high="121",low="119",close="120",volume="10",
                  volume_zero_ambiguous=False,batch_digest="b"*64,observed_at="2023-02-02T11:00:00+00:00") for i in range(0,375,interval)]
        archive=dict(scope=dict(series_id=identity["series_id"],first=label,last=label,as_of=None),binding=binding,identity=identity,rows=rows,
                     calendar={label:dict(segment=segment,trade_day=label,status="open",spans=[[555,930]],evidence_digest="c"*64,batch_digest="d"*64)})
        return engine,day,saved,archive

    def test_exact_equity_and_coarse_future_reuse_canonical_condition_engine(self):
        for variant in (("EQUITY","NSE_EQ",1),("FUTSTK","NSE_FNO",5)):
            with self.subTest(variant=variant):
                engine,day,saved,archive=self.fixture(*variant)
                with self.assertRaises(ValueError):scan(saved,[],day,day,engine=engine)
                r=evaluate_mapped(saved,archive,day,day,engine=engine)
                self.assertEqual(r,seal_page(r));self.assertFalse(r["execution_eligible"] or r["acquisition_cutoff_verified"])
                self.assertEqual(r["mapped_binding"],saved["settings"]["general"]["mapped_series"])
                c=r["days"][0]["cases"][0]
                self.assertEqual(c["matches"],3)
                sample=c["samples"][0]
                self.assertEqual(sample["closed_at"],"2023-02-02T09:20:00+05:30")
                self.assertEqual(sample["retained_mapped_close"]["series_id"],archive["identity"]["series_id"])
                self.assertEqual(sample["retained_mapped_close"]["close"],"120")
                self.assertEqual(r["days"][0]["source_candle_count"],375//variant[2])
                self.assertEqual(r["days"][0]["minute_count"],375 if variant[2]==1 else None)

    def test_exact_identity_and_missing_scope_never_fallback(self):
        engine,d,saved,a=self.fixture()
        wrong=deepcopy(a);wrong["identity"]["source_key"]="0"*64
        with self.assertRaises(ValueError):evaluate_mapped(saved,wrong,d,d,engine=engine)
        absent=dict(a,identity=None,rows=[])
        r=evaluate_mapped(saved,absent,d,d,engine=engine)
        self.assertEqual(r["days"][0]["cases"][0]["state"],"exact_mapped_archive_unavailable")
        missing=dict(a,rows=a["rows"][1:])
        r=evaluate_mapped(saved,missing,d,d,engine=engine)
        self.assertEqual(r["days"][0]["cases"][0]["state"],"incomplete_session")
        unknown=deepcopy(a);unknown["calendar"][d.isoformat()].update(status="unknown",spans=None,evidence_digest=None,batch_digest=None)
        self.assertEqual(evaluate_mapped(saved,unknown,d,d,engine=engine)["days"][0]["cases"][0]["state"],"reviewed_regular_session_unavailable")
