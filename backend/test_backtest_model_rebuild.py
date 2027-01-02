"""Isolated real shared-engine rebuild, no source authority or route."""
from dataclasses import replace
from hashlib import sha256
import zlib
from pathlib import Path
from unittest import TestCase

from gb_backend.strategy.backtest_model_rebuild import rebuild_verified_model
from gb_backend.strategy.backtest_model_snapshot import _seal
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
        self.assertEqual(self.sink.reads,list(range(len(self.sink.pages))))
        self.assertEqual(gb.replay_dataset_digest(rebuilt),self.expected)
        self.assertEqual(list(rebuilt.opt),list(self.D.opt))
        cache=rebuilt.opt.cache_info()
        self.assertLessEqual(cache["decoded_cache_bytes"],cache["decoded_budget_bytes"])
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
        for index in range(len(a["trades"])):
            self.assertEqual(canonical(gb.completed_backtest_charts(self.D,self.settings,dict(trades=[a["trades"][index]]))),
                             canonical(gb.completed_backtest_charts(rebuilt,self.settings,dict(trades=[b["trades"][index]]))))

    def test_wide_benchmark_reference_reads_legacy_three_passes_and_matches(self):
        from pg_long_wide_warm_rebuild import _baseline_rebuild
        legacy=_baseline_rebuild(gb,self.manifest,self.sink.fetch,current_witness=self.witness,
            expected_model_sha256=self.expected,**self.limits)
        from collections import Counter
        spot={f.ordinal for f in self.manifest.spot_frames}
        self.assertEqual(Counter(self.sink.reads),{ordinal:2 if ordinal in spot else 3
                                                  for ordinal in self.sink.pages})
        self.assertEqual(self.witness_reads,2)
        self.assertEqual(gb.replay_dataset_digest(legacy),self.expected)
        self.sink.reads.clear()
        rebuilt=self.rebuild()
        self.assertEqual(self.sink.reads,list(range(len(self.sink.pages))))
        self.assertEqual(gb.replay_dataset_digest(rebuilt),gb.replay_dataset_digest(legacy))
        # Both actual implementations rather than a mock result; exact
        # engine/report and all leg chart parity is covered above.
        self.assertEqual(canonical(gb.clean(gb.backtest(legacy,self.settings))),
                         canonical(gb.clean(gb.backtest(rebuilt,self.settings))))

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

    def test_self_consistent_forged_expiry_range_rejected(self):
        # Even an internally consistent seal and matching engine hash
        # cannot make false expiry boundaries authoritative.
        expiry,(lo,hi)=self.manifest.expiry_ranges[0]
        self.D.exp_range[expiry]=(lo-1,hi)
        self.expected=gb.replay_dataset_digest(self.D)
        ranges=((expiry,(lo-1,hi)),*self.manifest.expiry_ranges[1:])
        self.manifest=replace(self.manifest,expiry_ranges=ranges,
                              model_sha256=self.expected,seal_sha256="")
        self.manifest=replace(self.manifest,seal_sha256=_seal(self.manifest))
        with self.assertRaisesRegex(ValueError,"expiry witness"):
            self.rebuild()

    def test_option_raw_evidence_and_resealed_changed_price_rejected(self):
        s=self.manifest.series[0]
        f=s.frames[0]
        raw=bytearray(zlib.decompress(self.sink.pages[f.ordinal]))
        raw[f.rows*8+1]^=1
        packed=zlib.compress(raw,1)
        self.sink.pages[f.ordinal]=packed
        def reseal(frame):
            descriptor=replace(s,frames=(frame,*s.frames[1:]))
            m=replace(self.manifest,series=(descriptor,*self.manifest.series[1:]),
                      payload_bytes=self.manifest.payload_bytes-f.packed_bytes+len(packed),
                      seal_sha256="")
            return replace(m,seal_sha256=_seal(m))
        # Matching packed digest is insufficient: decoded raw hash must match.
        changed=replace(f,packed_bytes=len(packed),packed_sha256=sha256(packed).hexdigest())
        original=self.manifest
        self.manifest=reseal(changed)
        with self.assertRaisesRegex(ValueError,"raw evidence"):
            self.rebuild(max_payload_bytes=self.manifest.payload_bytes)
        self.manifest=original
        # A valid packed/raw descriptor with re-sealed manifest still
        # must match the independent original model digest.
        self.manifest=reseal(replace(changed,raw_sha256=sha256(raw).hexdigest()))
        with self.assertRaisesRegex(ValueError,"model"):
            self.rebuild(max_payload_bytes=self.manifest.payload_bytes)
