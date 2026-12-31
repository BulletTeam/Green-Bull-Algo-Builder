from datetime import date
from uuid import uuid4
from unittest import TestCase,mock
from desk_auth import Denied
from gb_backend.ai.scan_receipts import seal_page
from gb_backend.strategy.setup_batch import scope,evaluate_row,seal_batch


class ExplicitSavedSetupBatchTests(TestCase):
    def setUp(self):
        self.a=dict(strategy_id=str(uuid4()),snapshot_hash="a"*64,spot_source="legacy_gb_spot")
        self.b=dict(strategy_id=str(uuid4()),snapshot_hash="b"*64,spot_source="upstox_spot")
        self.body=dict(items=[self.a,self.b],start="2023-02-01",end="2023-02-02")
        self.today=date(2026,12,31)

    def receipt(self,request,count=3):
        return seal_page(dict(strategy_id=request["strategy_id"],snapshot_hash=request["snapshot_hash"],instrument="N50",
            start=request["start"],end=request["end"],source=request["spot_source"],live=False,execution_eligible=False,
            cases=[dict(case_index=0)],days=[dict(day=request["start"],cases=[dict(matches=count,unknown_bars=1)]),
                                           dict(day=request["end"],cases=[dict(matches=0,unknown_bars=None)])]))

    def test_exact_revision_independent_result_and_unavailable(self):
        requests=scope(self.body,self.today);calls=[]
        def run(req):
            calls.append(req)
            if req["strategy_id"]==self.b["strategy_id"]:raise Denied("not_found")
            return self.receipt(req)
        rows=[evaluate_row(req,run) for req in requests]
        r=seal_batch(rows,self.body["start"],self.body["end"])
        self.assertEqual(calls,requests)
        self.assertEqual(r,seal_page(r))
        self.assertEqual(r["selected_revisions"],2)
        self.assertEqual(r["receipt_available_revisions"],1)
        self.assertEqual(r["unavailable_revisions"],1)
        self.assertEqual(r["case_condition_occurrences"],3)
        self.assertEqual(r["case_days_with_unknown_evidence"],2)
        self.assertEqual(r["unknown_bars_observed"],1)
        self.assertIsNone(r["rows"][1]["receipt"])
        self.assertEqual(r["rows"][1]["reason"],"revision_or_source_scope_unavailable")
        self.assertFalse(r["live"] or r["execution_eligible"])

    def test_duplicate_budget_and_wrong_receipt_scope(self):
        with self.assertRaisesRegex(ValueError,"duplicate"):
            scope(dict(self.body,items=[self.a,self.a]),self.today)
        with self.assertRaisesRegex(ValueError,"budget"):
            scope(dict(self.body,items=[dict(self.a,context_start="2023-01-05"),dict(self.b,context_start="2023-01-05")]),self.today)
        req=scope(self.body,self.today)[0]
        wrong=dict(req,spot_source="upstox_spot")
        row=evaluate_row(req,lambda _:self.receipt(wrong))
        self.assertEqual(row["reason"],"invalid_saved_setup_source_scope")
        with mock.patch("gb_backend.strategy.setup_batch.MAX_ROW_BYTES",1):
            row=evaluate_row(req,lambda r:self.receipt(r))
        self.assertEqual(row["reason"],"batch_receipt_size_limit_run_individually")
        self.assertIsNone(row["receipt"])
