"""Pinned paired index research: exact aligned closed buckets, no execution."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from uuid import uuid4

from desk_auth import Denied
from gb_backend.strategy.setup_scan import scan,engine_module
from gb_backend.strategy import pg_strategy_library as library
from gb_backend.strategy.pg_paper_start import selected_template
from gb_backend.database import builder_history as history


class PairedIndexSetupTests(unittest.TestCase):
    def setUp(self):
        self.engine=engine_module()
        self.day=date(2025,10,1);self.minute0=(self.day-date(1970,1,1)).days*1440
        self.rows=[dict(minute=self.minute0+m,open="101",high="102",low="100",close="101",volume=2)
                   for m in range(555,930)]
        reference=[]
        for m in range(555,930):
            price=90 if m<560 else 95 if m<565 else 110 if m<570 else 95
            if m!=562:
                reference.append(dict(minute=self.minute0+m,open=str(price),high=str(price+1),
                          low=str(price-1),close=str(price),volume=3))
        self.secondary=dict(scope=dict(instrument="BN",spot_source="legacy_gb_spot",
            first=self.day.isoformat(),last=self.day.isoformat(),option_archive=None),rows=reference)
        self.settings=self.engine.default_settings()
        self.settings["general"].update(tf=5,fresh=False,secondary_index="BN",win_from="09:20",win_to="09:30")
        self.settings["cases"][0]["entry"]=[self.engine.slot("close","above","ref_close")]
        self.saved=dict(strategy_id="fixture",snapshot_hash="a"*64,instrument="N50",settings=self.settings)

    def run_scan(self,data=None):
        return scan(self.saved,self.rows,self.day,self.day,engine=self.engine,
                    secondary_data=self.secondary if data is None else data)

    def test_exact_closed_alignment_and_missing_bucket_not_filled(self):
        r=self.run_scan();day,=r["days"];case,=day["cases"]
        self.assertEqual(r["scope"],"paired_index_entry_condition_research")
        self.assertEqual(r["secondary_source"],self.secondary["scope"])
        self.assertEqual((case["matches"],case["unknown_bars"],case["window_bars"]),(1,1,3))
        sample,=case["samples"]
        self.assertEqual(sample["closed_at"],"2025-10-01T09:20:00+05:30")
        self.assertEqual(sample["conditions"][0]["right"],"90.0")
        self.assertEqual(sample["secondary_bar"]["ref_close"],"90.0")
        self.assertEqual(sample["secondary_bar"]["ref_volume"],"15.0")
        secondary=day["secondary_evidence"]
        self.assertEqual((secondary["minute_count"],secondary["missing_minutes"],
                          secondary["complete_chart_buckets"],secondary["aligned_chart_buckets"]),(374,1,74,75))
        self.assertFalse(r["execution_eligible"] or r["live"])
        # Later data changes the receipt digest but never the earlier close.
        for row in self.secondary["rows"]:
            if self.minute0+565<=row["minute"]<self.minute0+570:
                row.update(open="80",high="81",low="79",close="80")
        changed=self.run_scan()
        self.assertEqual(changed["days"][0]["cases"][0]["samples"][0],sample)
        self.assertNotEqual(changed["paired_input_sha256"],r["paired_input_sha256"])
        self.assertNotEqual(changed["secondary_dataset_sha256"],r["secondary_dataset_sha256"])
        self.assertEqual(changed["days"][0]["cases"][0]["matches"],2)

    def test_formula_reference_and_volume_precision_unknown(self):
        self.settings["cases"][0]["entry"]=[dict(self.engine.slot("close","above","number",1),left_formula="close/ref_close")]
        r=self.run_scan();case,=r["days"][0]["cases"]
        self.assertEqual((case["matches"],case["unknown_bars"]),(1,1))
        self.assertEqual(r["cases"][0]["entry_conditions"][0]["left_formula"],"close/ref_close")
        self.settings["cases"][0]["entry"]=[self.engine.slot("ref_volume","above","number",0)]
        self.secondary["rows"][0]["volume"]=2**53
        r=self.run_scan();case,=r["days"][0]["cases"]
        self.assertEqual((case["matches"],case["unknown_bars"]),(1,2))
        self.assertEqual(r["days"][0]["secondary_evidence"]["volume_known_buckets"],73)

    def test_wrong_identity_source_day_and_duplicate_rows_rejected(self):
        for key,val in (("instrument","FIN"),("spot_source","upstox_spot"),("first","2025-10-02")):
            bad=deepcopy(self.secondary);bad["scope"][key]=val
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,"scope differs"):
                self.run_scan(bad)
        bad=deepcopy(self.secondary);bad["rows"][1]=bad["rows"][0]
        with self.assertRaisesRegex(ValueError,"Duplicate or unordered"):
            self.run_scan(bad)
        with self.assertRaisesRegex(ValueError,"binding required"):
            scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        bad=deepcopy(self.secondary);bad["rows"]=[]
        case,=self.run_scan(bad)["days"][0]["cases"]
        self.assertEqual((case["state"],case["matches"],case["unknown_bars"]),("unknown",0,3))

    def test_immutable_secondary_binding_and_execution_fences(self):
        with self.assertRaisesRegex(ValueError,"historical saved setup research only"):
            self.engine.backtest(None,self.settings)
        name,raw,digest=library._validate("Paired","N50",self.settings)
        row=dict(name=name,instrument="N50",settings=self.settings,revision_hash=digest)
        library.verify_saved_revision(row)
        invalid=deepcopy(self.settings);invalid["general"]["secondary_index"]="N50"
        with self.assertRaisesRegex(Denied,"invalid_secondary_index"):
            library._validate("Paired","N50",invalid)
        invalid=deepcopy(self.settings);invalid["general"].pop("secondary_index")
        with self.assertRaisesRegex(Denied,"secondary_index_binding_required"):
            library._validate("Paired","N50",invalid)
        with self.assertRaisesRegex(ValueError,"pinned secondary index"):
            self.engine.norm_settings(invalid)
        owner,sid=uuid4(),str(uuid4())
        with patch("gb_backend.strategy.pg_paper_start.own_selected",return_value=dict(row,strategy_id=sid)):
            with self.assertRaisesRegex(Denied,"secondary_index_research_only"):
                selected_template(object(),owner,sid,sid,digest)
        pool=SimpleNamespace(service="reader",transaction=Mock(side_effect=AssertionError("must not query")))
        coverage=history.saved_backtest_availability(pool,self.saved,today=date(2025,10,3))
        self.assertEqual((coverage["state"],coverage["reason"]),("unavailable","secondary_index_research_only"))
        pool.transaction.assert_not_called()

    def test_same_repeatable_read_transaction_and_exact_source_queries(self):
        c=Mock()
        pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(c))
        body=dict(instrument="N50",spot_source="legacy_gb_spot",first="2025-10-01",last="2025-10-01",option_archive=None)
        with patch.object(history,"_spot_rows",side_effect=[self.rows,self.secondary["rows"]]) as records,patch.object(history,"_option_rows") as options:
            data,receipt=history.read_setup_dataset(pool,body,[],today=date(2025,10,2),secondary_index="BN")
        c.exec_driver_sql.assert_called_once_with("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        self.assertEqual(records.call_args_list[0].args,(c,body,self.day,self.day))
        self.assertEqual(records.call_args_list[1].args,(c,self.secondary["scope"],self.day,self.day))
        self.assertEqual(data["secondary"],self.secondary)
        self.assertEqual(receipt["secondary_rows"],374)
        options.assert_not_called()
        with self.assertRaisesRegex(ValueError,"invalid secondary"):
            history.read_setup_dataset(pool,body,[],today=date(2025,10,2),secondary_index="N50")


if __name__=="__main__":
    unittest.main()
