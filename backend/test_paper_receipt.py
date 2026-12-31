"""Stored Paper receipt refuses mismatched identity, incomplete totals or duplicates."""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from unittest import TestCase
from uuid import uuid4

from gb_backend.strategy.paper_receipt import project_paper_receipt


class PaperReceiptTests(TestCase):
    def setUp(self):
        strategy=uuid4();day="2026-12-03"
        minute=(date.fromisoformat(day)-date(1970,1,1)).days*1440+558
        settings=dict(general={},ind={},cases=[dict(on=True,name="Same"),dict(on=False),dict(on=True,name="Same")])
        engine=sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        a=dict(case_index=0,case="Same",side="Basket",date=day,**{"in":"09:16"},open=True,net=60)
        b=dict(a,case_index=2,net=-40)
        self.row=dict(strategy_id=strategy,strategy_revision=engine,snapshot=dict(strategy_id=str(strategy),
            saved_strategy_revision="a"*64,strategy_revision=engine,settings=settings,
            closed=[],today=[a,b],open=a,now=minute,day_pnl=20,mtm=[[minute,20]]))

    def project(self,source="paper_model_ledger"):
        return project_paper_receipt(self.row,source)

    def test_exact_saved_and_runtime_hash_and_cases(self):
        r=self.project()
        self.assertEqual(r["state"],"reconciled_model_receipt")
        self.assertEqual(r["saved_strategy_revision"],"a"*64)
        self.assertNotEqual(r["saved_strategy_revision"],r["engine_settings_sha256"])
        self.assertEqual((r["total_pnl"],r["closed_trade_pnl"],r["open_trade_mtm"]),(20,0,20))
        self.assertEqual([(g["case_index"],g["open_trade_mtm"]) for g in r["cases"]],[(0,60),(2,-40)])
        self.assertFalse(r["execution_eligible"] or r["live_orders_enabled"])
        self.assertEqual(self.project("legacy_model_snapshot")["state"],"retained_model_summary")

    def test_missing_and_conflicting_revision_never_infer_latest(self):
        self.row["snapshot"]["settings"]["general"]["capital"]=100
        self.assertEqual(self.project()["state"],"revision_unavailable")
        self.assertNotIn("saved_strategy_revision",self.project())
        self.assertNotIn("total_pnl",self.project())

    def test_no_invented_totals_for_summary_or_inconsistent_model_mtm(self):
        original=deepcopy(self.row)
        edits=(
            lambda s:s.update(today=[],open=s["open"]),
            lambda s:s["today"].append(deepcopy(s["today"][0])),
            lambda s:s["mtm"][-1].__setitem__(1,60),
            lambda s:s.update(day_pnl=60),
            lambda s:s["today"][1].update(case_index=1),
            lambda s:s["today"][1].update(net=float("nan")),
            lambda s:s.pop("mtm"),
        )
        for edit in edits:
            self.row=deepcopy(original);edit(self.row["snapshot"])
            with self.subTest(edit=edit):
                r=self.project()
                self.assertEqual(r["state"],"model_evidence_incomplete",r)
                self.assertNotIn("total_pnl",r)
                self.assertNotIn("open_trades",r)

    def test_initial_and_finalized_day_leave_identity_intact(self):
        self.row["snapshot"]["now"]=0
        self.assertEqual(self.project()["state"],"not_sampled")
        self.row["snapshot"]["now"]=self.row["snapshot"]["mtm"][-1][0]
        s=self.row["snapshot"]
        s["closed"]=[dict(t,open=False) for t in s["today"]]
        s["today"]=[];s["open"]=None
        r=self.project()
        self.assertEqual((r["state"],r["closed_count"],r["open_count"],r["total_pnl"]),
                         ("reconciled_model_receipt",2,0,20))

    def test_future_entries_and_contradictory_native_time_never_certify_totals(self):
        original=deepcopy(self.row)
        # Each mutation preserves the same reconciled MTM/cents and case
        # identity. Chronology alone must defeat the otherwise valid receipt.
        edits=(
            lambda s:s["today"][0].update({"in":"09:19"}),
            lambda s:s["today"][1].update(entry_minute=s["now"]+1),
            lambda s:s["today"][1].update(entry_minute=s["now"]-1),
            lambda s:s["today"][1].update(entry_minute=bool(s["now"])),
            lambda s:s["today"][1].update(te_abs=s["now"]+1),
            lambda s:s["today"][1].update({"out":"09:19"}),
            lambda s:s["today"][1].update({"out":"09:15"}),
            lambda s:s["today"][1].update({"out":"9:16"}),
        )
        for edit in edits:
            self.row=deepcopy(original);edit(self.row["snapshot"])
            with self.subTest(edit=edit):
                r=self.project()
                self.assertEqual(r["state"],"model_evidence_incomplete",r)
                self.assertNotIn("total_pnl",r)
                self.assertNotIn("open_trades",r)
        # A finalized receipt can also contain a same-day trade. It is not
        # allowed to bypass the observation bound just because it is closed.
        self.row=deepcopy(original);s=self.row["snapshot"]
        s["closed"]=[dict(t,open=False) for t in s["today"]]
        s["closed"][0]["in"]="23:59"
        s["today"]=[];s["open"]=None
        self.assertEqual(self.project()["state"],"model_evidence_incomplete")

    def test_exact_native_entry_and_current_mark_or_previous_closed_day(self):
        s=self.row["snapshot"];entry=s["now"]-2
        s["today"][0].update(entry_minute=entry,out="09:18")
        s["today"][1].update(te_abs=entry,out="09:16")
        r=self.project()
        self.assertEqual((r["state"],r["total_pnl"]),("reconciled_model_receipt",20))
        previous=dict(s["today"].pop(),open=False,date="2026-12-02",te_abs=entry-1440,out="15:30")
        s["closed"]=[previous];s["day_pnl"]=60
        r=self.project()
        self.assertEqual((r["state"],r["closed_trade_pnl"],r["open_trade_mtm"],r["total_pnl"]),
                         ("reconciled_model_receipt",-40,60,20))
