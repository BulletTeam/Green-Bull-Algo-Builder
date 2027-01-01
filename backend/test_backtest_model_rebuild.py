"""Isolated real shared-engine rebuild, no source authority or route."""
from hashlib import sha256
from pathlib import Path
from unittest import TestCase

from gb_backend.strategy.backtest_model_rebuild import rebuild_verified_model
from gb_backend.strategy.pg_backtest_reports import canonical
from test_backtest_model_snapshot import Sink, build, fixtures
from test_backtest_model_archive import model_fixture, fixture_settings
import algo_builder as gb


class VerifiedModelRebuildTests(TestCase):
    def setUp(self):
        self.previous=gb.BASE_TF
        self.old_src,self.old_adv=dict(gb.SRC_CACHE),dict(gb.ADV_CACHE)
        gb.BASE_TF=1
        self.D,self.days,body=model_fixture(False)
        self.settings=fixture_settings(body)
        self.receipt,self.binding=fixtures(self.D,self.days,body)
        self.binding=dict(self.binding,engine_sha256=sha256(Path(gb.__file__).read_bytes()).hexdigest())
        self.sink=Sink()
        self.manifest=build(self.D,self.receipt,self.binding,self.sink)
        self.expected=gb.replay_dataset_digest(self.D)
        self.limits=dict(max_rows=self.receipt["option_rows"],max_series=self.receipt["option_contracts"],
                         max_payload_bytes=self.manifest.payload_bytes)
        self.witness_reads=0

    def tearDown(self):
        gb.BASE_TF=self.previous
        gb.SRC_CACHE.clear();gb.SRC_CACHE.update(self.old_src)
        gb.ADV_CACHE.clear();gb.ADV_CACHE.update(self.old_adv)

    def witness(self):
        self.witness_reads+=1
        return dict(self.receipt),dict(self.binding)

    def rebuild(self,witness=None,expected=None,**limits):
        return rebuild_verified_model(gb,self.manifest,self.sink.fetch,
            current_witness=witness or self.witness,
            expected_model_sha256=self.expected if expected is None else expected,
            **dict(self.limits,**limits))

    def test_real_engine_report_trade_and_chart_parity(self):
        rebuilt=self.rebuild()
        self.assertEqual(self.witness_reads,2)
        self.assertEqual(gb.replay_dataset_digest(rebuilt),self.expected)
        self.assertEqual(list(rebuilt.opt),list(self.D.opt))
        self.assertEqual(rebuilt.exp_lot,self.D.exp_lot)
        self.assertEqual(rebuilt.exp_range,self.D.exp_range)
        a,b=(gb.clean(gb.backtest(model,self.settings)) for model in (self.D,rebuilt))
        self.assertEqual(canonical(a),canonical(b))
        self.assertEqual(canonical(gb.backtest_job_report(self.D,self.settings,{"inst":"N50"},a)),
                         canonical(gb.backtest_job_report(rebuilt,self.settings,{"inst":"N50"},b)))
        self.assertTrue(a["trades"])
        self.assertEqual(len(a["trades"]),len(self.days))
        self.assertTrue(all(len(t["legs"])==4 for t in a["trades"]))
        self.assertNotEqual(a["stats"]["all"]["net"],0)
        for index in (0,len(a["trades"])-1):
            self.assertEqual(canonical(gb.completed_backtest_charts(self.D,self.settings,dict(trades=[a["trades"][index]]))),
                             canonical(gb.completed_backtest_charts(rebuilt,self.settings,dict(trades=[b["trades"][index]]))))

    def test_stale_source_or_wrong_owner_engine_fails_before_frame_read(self):
        for receipt,binding in (
            (dict(self.receipt,dataset_sha256="0"*64),self.binding),
            (self.receipt,dict(self.binding,owner_id="33333333-3333-4333-8333-333333333333")),
            (self.receipt,dict(self.binding,strategy_id="33333333-3333-4333-8333-333333333333")),
            (self.receipt,dict(self.binding,snapshot_hash="c"*64)),
            (self.receipt,dict(self.binding,engine_sha256="f"*64)),
        ):
            with self.subTest(receipt=receipt,binding=binding), self.assertRaises(ValueError):
                self.rebuild(witness=lambda:(receipt,binding))
        self.assertEqual(self.sink.reads,[])
        for options in (dict(expected="0"*64), dict(max_rows=self.limits["max_rows"]-1),
                        dict(max_series=self.limits["max_series"]-1),
                        dict(max_payload_bytes=self.limits["max_payload_bytes"]-1)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.rebuild(**options)
        self.assertEqual(self.sink.reads,[])

    def test_source_change_during_read_and_frame_tampering_fail_closed(self):
        def changed():
            receipt,binding=self.witness()
            if self.witness_reads>1:receipt["dataset_sha256"]="0"*64
            return receipt,binding
        with self.assertRaises(ValueError):
            self.rebuild(witness=changed)
        self.assertEqual(self.witness_reads,2)
        self.assertTrue(self.sink.reads)
        frame=self.manifest.spot_frames[0]
        self.sink.pages[frame.ordinal]=b"bogus"
        with self.assertRaises(ValueError):
            self.rebuild()
