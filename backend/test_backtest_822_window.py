"""Exact owner-requested date span; pure gates, not actual archive acceptance."""
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256
from unittest import TestCase
from unittest.mock import MagicMock
from uuid import uuid4

from gb_backend.database import backtest_source_generation as generation
from gb_backend.strategy import backtest_model_snapshot as codec
from gb_backend.strategy import long_backtest_worker_capacity as capacity
from gb_backend.strategy import pg_backtest_long_jobs as jobs
from gb_backend.strategy.backtest_partition_input import (
    plan_history_windows, read_partitioned_saved_history,
)
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from test_long_backtest_worker import _admission_fixture

FIRST, LAST, TODAY = date(2024,10,1), date(2026,12,31), date(2027,1,3)


class ExactWindowTest(TestCase):
    def test_four_exact_windows_no_trim_or_overlap_and_bound(self):
        for instrument in ("BN", "N50", "FIN", "SEN"):
            with self.subTest(instrument=instrument):
                scope=dict(instrument=instrument,first=FIRST.isoformat(),last=LAST.isoformat())
                windows=plan_history_windows(scope,TODAY,partition_days=7)
                self.assertEqual(windows[0][0],FIRST)
                self.assertEqual(windows[-1][1],LAST)
                self.assertEqual(sum((b-a).days+1 for a,b in windows),822)
                self.assertTrue(all(b+timedelta(days=1)==c for (_,b),(c,_) in zip(windows,windows[1:])))
                self.assertEqual(generation._scope(**scope),(FIRST,LAST))
                self.assertEqual(jobs._scope(scope,scope),(FIRST,LAST))
                too_long=dict(scope,first=(FIRST-timedelta(days=1)).isoformat())
                for check in (lambda:plan_history_windows(too_long,TODAY),
                              lambda:generation._scope(**too_long),
                              lambda:jobs._scope(too_long,scope)):
                    with self.assertRaises(ValueError):check()
                pool=MagicMock(service="reader")
                with self.assertRaisesRegex(ValueError,"exceeds capacity profile"):
                    read_partitioned_saved_history(pool,scope,today=TODAY)
                pool.transaction.assert_not_called()

    def test_matching_822_snapshot_binding_accepts_scope_not_coverage_claim(self):
        binding=dict(owner_id=str(uuid4()),strategy_id=str(uuid4()),snapshot_hash="a"*64,
            engine_sha256="b"*64,instrument="BN",first=FIRST.isoformat(),last=LAST.isoformat())
        scope={k:binding[k] for k in ("instrument","first","last")}
        # Metadata only, synthetic endpoint dates do not establish real coverage.
        receipt=dict(scope=dict(scope,spot_source="upstox_spot",option_archive="upstox_option"),
            state="stored_history",calendar_verified=True,gaps=[],source_policy="one_complete_spot_archive",
            execution_eligible=False,live=False,dataset_sha256="c"*64,
            reviewed_open_dates=[scope["first"],scope["last"]],spot_rows=750,
            option_rows=750,option_contracts=1)
        self.assertEqual(len(codec._bind(receipt,binding)[2]),2)
        self.assertEqual(codec.MAX_WINDOW_ROWS,732*375)  # row cap not raised

    def test_822_structural_policy_cannot_reuse_732_measurement(self):
        base,profile,limits,sample=_admission_fixture()
        p732=replace(base,input=replace(base.input,calendar_days=732))
        p822=replace(base,input=replace(base.input,calendar_days=822))
        prof732=replace(profile,calendar_days=732,
            policy_sha256=sha256(capacity._canonical(p732.receipt())).hexdigest())
        old_limits=replace(limits,approved_profile_sha256=prof732.digest())
        with self.assertRaises(ValueError):capacity.admit(prof732,old_limits,sample,p822,"a"*64)
        # Even pretending the policy receipt was the newer one cannot make
        # the measured calendar envelope contain 822 days.
        insufficient=replace(prof732,policy_sha256=sha256(capacity._canonical(p822.receipt())).hexdigest())
        with self.assertRaisesRegex(ValueError,"does not cover admitted input"):
            capacity.admit(insufficient,replace(limits,approved_profile_sha256=insufficient.digest()),sample,p822,"a"*64)
        for illegal in (dict(calendar_days=823),dict(max_raw_option_rows=6_000_001),
                        dict(max_series=1601),dict(max_series_rows=732*375+1)):
            with self.assertRaises(ValueError):
                replace(p822.input,**illegal)
