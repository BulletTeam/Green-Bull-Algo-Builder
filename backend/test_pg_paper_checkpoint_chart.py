"""Regression for checkpoint chart provenance; no broker I/O."""
import unittest
from uuid import uuid4
from datetime import date
from pg_paper_checkpoints import checkpoint_chart, IST_SHIFT_MS
from desk_auth import Denied

class Tests(unittest.TestCase):
    def test_model_markers_preserve_option_evidence_and_exact_ist_time(self):
        rid=uuid4()
        minute=(date(2026,12,3)-date(1970,1,1)).days*1440+555
        trade={"date":"2026-12-03","in":"09:15","side":"BUY CE 24000","qty":65,"entry":100.25,
               "exit_details":[{"minute":minute+1,"quantity":25,"price":102.5},
                               {"minute":minute+2,"quantity":40,"price":103.75}]}
        row={"execution_mode":"paper","instrument":"N50","status":"done","version":2,"route_binding":{},
             "snapshot":{"id":str(rid),"execution_mode":"paper","now":minute+3,"closed":[trade],
                         "chart_bars":[[minute+i,24000,24001,23999,24000] for i in range(3)]}}
        out=checkpoint_chart(row,rid)
        self.assertEqual([m["kind"] for m in out["markers"]],["entry","partial","exit"])
        self.assertEqual([m["quantity"] for m in out["markers"]],[65,25,40])
        self.assertEqual([m["premium"] for m in out["markers"]],[100.25,102.5,103.75])
        self.assertEqual(out["bars"][0]["start_ms"],minute*60000-IST_SHIFT_MS)
        self.assertEqual(out["markers"][0]["time_ms"],out["bars"][0]["start_ms"])
        self.assertTrue(all(m["source"]=="paper_model" for m in out["markers"]))
        self.assertEqual(len({m["id"] for m in out["markers"]}),3)
        self.assertFalse(out["live_orders_enabled"])
        row["snapshot"]["chart_bars"].append([minute+3,24000,24001,23999,24000])
        self.assertEqual(checkpoint_chart(row,rid)["bars"],[])
        with self.assertRaises(Denied):checkpoint_chart(row,uuid4())
        row["execution_mode"]="live"
        with self.assertRaises(Denied):checkpoint_chart(row,rid)
