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


if __name__=="__main__":
    unittest.main()
