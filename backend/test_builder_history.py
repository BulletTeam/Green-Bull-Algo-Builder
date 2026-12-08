"""Offline validation of the canonical Builder history input contract."""
from datetime import date
from pathlib import Path
import sys
import unittest

from gb_backend.database import builder_history as h
from gb_backend.database.derivative_plans import wall_timestamp
from gb_backend.database.pg_index_minutes import SOURCE,EPOCH

TODAY=date(2026,12,6)
FIRST="2026-11-26"
LAST="2026-11-27"
BASE=dict(instrument="N50",first=FIRST,last=LAST,spot_source=SOURCE,option_archive="upstox_option")
BUILDER=str(Path(__file__).resolve().parents[1]/"builder")
if BUILDER not in sys.path:sys.path.insert(0,BUILDER)
import algo_builder as gb


class BuilderHistoryTests(unittest.TestCase):
    def test_scope_requires_exact_sources_and_completed_bounded_window(self):
        self.assertEqual(h.request_scope(BASE,today=TODAY)[0],BASE)
        for changes in (dict(instrument="FAKE"),dict(option_archive="dhan"),
                        dict(spot_source=None),dict(last=TODAY.isoformat()),
                        dict(first="2025-01-01"),dict(first="2026-11-28"),
                        dict(account_id="private")):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    h.request_scope(dict(BASE,**changes),today=TODAY)

    def test_engine_mapping_preserves_unknown_and_exact_source_identity(self):
        minute=(date.fromisoformat(FIRST)-EPOCH).days*1440+555
        spot=dict(minute=minute,open="24000",high="24002",low="23998",close="24001",volume=None)
        ts,_=wall_timestamp(minute)
        contract=dict(series_id="a"*64,expiry=LAST,option_type="CE",strike="24000.00000000",lot_size=65)
        option=dict(series_id=contract["series_id"],ts=ts,open="100",high="105",low="95",close="102",
                    volume=9007199254740993,oi=0,volume_zero_ambiguous=False,oi_zero_ambiguous=True)
        raw=dict(scope=BASE,spot=[spot,dict(spot,minute=minute+1,volume=0)],
                 contracts=[contract],options=[option,dict(option,ts=ts+60,volume=10,oi=120,
                                                          oi_zero_ambiguous=False)])
        before=gb.BASE_TF
        D=h.builder_input(raw,gb)
        key=(gb.day_int(LAST),"CE",24000.0)
        self.assertEqual(D.t.tolist(),[minute,minute+1])
        self.assertTrue(gb.np.isnan(D.v[0]))
        self.assertEqual(D.v[1],0)
        self.assertEqual(D.opt[key][0].tolist(),[minute,minute+1])
        self.assertEqual(D.opt[key][4].tolist(),[102,102])
        vol,oi,interval=D.opt_liq[key]
        self.assertTrue(gb.np.isnan(vol[0]) and gb.np.isnan(oi[0]))
        self.assertEqual((vol[1],oi[1],interval),(10,120,1))
        self.assertEqual(D.opt_contract_lot[key],65)
        self.assertEqual(D.exp_lot[key[0]],65)
        self.assertEqual(gb.BASE_TF,before)
        self.assertEqual(D.base,1)
        self.assertEqual(h.engine_count(0),0)
        self.assertTrue(gb.np.isnan(h.engine_count(0,True)))
        with self.assertRaises(ValueError):
            h.builder_input(dict(raw,spot=[]),gb)


    def test_engine_count_never_truncates_or_converts_invalid_evidence(self):
        self.assertEqual(h.engine_count("12"),12)
        self.assertEqual(h.engine_count(2**53),float(2**53))
        self.assertTrue(gb.np.isnan(h.engine_count(2**53+1)))
        self.assertTrue(gb.np.isnan(h.engine_count(None)))
        for value,ambiguous in ((True,False),(-1,False),(2**63,False),
                                ("1.5",False),(1,True),(None,True),(0,1)):
            with self.subTest(value=value,ambiguous=ambiguous),self.assertRaises(ValueError):
                h.engine_count(value,ambiguous)


class SavedBacktestTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.patch=patch
        self.pool=object()
        self.saved=dict(strategy_id="saved",snapshot_hash="a"*64,instrument="N50",
                        settings=dict(general=dict(tf=1,win_from="09:20",win_to="09:30",sqoff="09:35"),
                                      ind={},cases=[dict(trigger="time",entry_time="09:20",entry=[],exit=[])]))
        self.minute=(date.fromisoformat(FIRST)-EPOCH).days*1440+555
        ts,_=wall_timestamp(self.minute)
        self.contract=dict(series_id="a"*64,expiry=LAST,option_type="CE",strike="24000",lot_size=65)
        self.raw=dict(scope=BASE,
            spot=[dict(minute=self.minute+i,open="24000",high="24002",low="23998",close="24001",volume=100)
                  for i in range(375)],
            contracts=[self.contract],
            options=[dict(series_id="a"*64,ts=ts+i*60,open="100",high="101",low="99",close="100",
                          volume=1000,oi=1000,volume_zero_ambiguous=False,oi_zero_ambiguous=False)
                     for i in range(375)])
        self.receipt=dict(state="stored_history",dataset_sha256="b"*64)

    def run_fixture(self):
        with self.patch.object(h,"read_dataset",return_value=(self.raw,self.receipt)):
            return h.run_saved_backtest(self.pool,self.saved,BASE,today=TODAY)

    def test_actual_builder_backtest_and_restored_engine_state(self):
        previous=gb.BASE_TF
        old_src=dict(gb.SRC_CACHE)
        old_adv=dict(gb.ADV_CACHE)
        result=self.run_fixture()
        self.assertTrue(result["backtest_performed"])
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["coverage_verified"])
        self.assertEqual(result["dataset"]["dataset_sha256"],"b"*64)
        self.assertEqual(result["snapshot_hash"],"a"*64)
        self.assertGreater(len(result["result"]["trades"]),0)
        self.assertEqual(result["result"]["trades"][0]["lot_size"],65)
        self.assertEqual(gb.BASE_TF,previous)
        self.assertEqual(gb.SRC_CACHE.keys(),old_src.keys())
        self.assertEqual(gb.ADV_CACHE.keys(),old_adv.keys())

    def test_missing_lot_and_mismatched_revision_scope_rejected(self):
        self.contract["lot_size"]=None
        with self.assertRaisesRegex(ValueError,"contract lots"):
            self.run_fixture()
        with self.assertRaisesRegex(ValueError,"instrument differs"):
            h.run_saved_backtest(self.pool,dict(self.saved,instrument="BN"),BASE,today=TODAY)
        with self.assertRaisesRegex(ValueError,"exact archived"):
            h.run_saved_backtest(self.pool,self.saved,dict(BASE,option_archive=None),today=TODAY)


if __name__=="__main__":
    unittest.main()
