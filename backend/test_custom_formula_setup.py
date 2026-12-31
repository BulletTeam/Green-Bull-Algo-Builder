"""Saved formula condition evidence preserves exact operands and uncertainty."""
from datetime import date
import unittest
from gb_backend.strategy.setup_scan import scan,engine_module


class SavedSetupFormulaTests(unittest.TestCase):
    def setUp(self):
        self.engine=engine_module()
        self.day=date(2025,10,1)
        minute0=(self.day-date(1970,1,1)).days*1440
        self.rows=[dict(minute=minute0+m,open="101",high="102",low="100",close="101",volume=None)
                   for m in range(555,930)]
        self.settings=self.engine.default_settings()
        self.settings["general"].update(tf=5,fresh=False,win_from="09:20",win_to="09:30")
        self.saved=dict(strategy_id="fixture",snapshot_hash="a"*64,instrument="N50",settings=self.settings)

    def test_formula_receipt_preserves_custom_inputs_and_unknown_arithmetic(self):
        c=self.settings["cases"][0]
        c["entry"]=[dict(self.engine.slot("close","above","number",200),
                         left_formula="(close+high)",right_formula="open*2")]
        result=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)
        evidence=result["days"][0]["cases"][0]
        self.assertEqual(evidence["matches"],3)
        self.assertEqual(evidence["samples"][0]["conditions"][0]["left"],"203.0")
        self.assertEqual(evidence["samples"][0]["conditions"][0]["right"],"202.0")
        self.assertEqual(result["cases"][0]["entry_conditions"][0]["left_formula"],"(close+high)")
        c["entry"][0]["right_formula"]="open/(close-open)"
        evidence=scan(self.saved,self.rows,self.day,self.day,engine=self.engine)["days"][0]["cases"][0]
        self.assertEqual((evidence["state"],evidence["matches"],evidence["unknown_bars"]),("unknown",0,3))
