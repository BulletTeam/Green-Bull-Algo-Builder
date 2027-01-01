"""Exact central model snapshot codec and actual shared model proof."""
from dataclasses import replace
from hashlib import sha256
import unittest
import zlib

import numpy as np

from gb_backend.strategy.backtest_model_archive import CompressedOptionPrices
from gb_backend.strategy.backtest_model_snapshot import (
    MAX_FRAME_ROWS, stage_model_snapshot, verify_model_snapshot,
    read_snapshot_series, read_snapshot_spot, iter_snapshot_series, encode_model_snapshot,
    decode_model_snapshot, _seal,
)
from gb_backend.strategy.pg_backtest_reports import canonical
from test_backtest_model_archive import model_fixture, fixture_settings
import algo_builder as gb


def fixtures(D, days, body):
    # Independent synthetic source witness, not a computed model hash or
    # an assertion of real exchange archive coverage.
    witness={"synthetic_source_only":True,"fixture_scope":body,"revision":1}
    receipt=dict(scope=dict(body,instrument="N50",spot_source="upstox_spot",option_archive="upstox_option"),
                 state="stored_history",calendar_verified=True,gaps=[],source_policy="one_complete_spot_archive",
                 execution_eligible=False,live=False,dataset_sha256=sha256(canonical(witness).encode()).hexdigest(),
                 reviewed_open_dates=[day.isoformat() for day in days],spot_rows=len(D.t),
                 option_rows=sum(len(D.opt[k][0]) for k in D.opt),option_contracts=len(D.opt),
                 extra_witness={"locale":"বাংলা","unknown":None})
    binding=dict(owner_id="11111111-1111-4111-8111-111111111111",
                 strategy_id="22222222-2222-4222-8222-222222222222",snapshot_hash="a"*64,
                 engine_sha256="b"*64,instrument="N50",first=body["first"],last=body["last"])
    return receipt,binding


class Sink:
    def __init__(self):
        self.pages={}
        self.manifest=None
        self.discards=0
        self.reads=[]

    def stage(self,frame,payload):
        assert self.manifest is None
        self.pages[frame.ordinal]=payload

    def discard(self):
        self.discards+=1
        self.pages.clear()
        self.manifest=None

    def fetch(self,ordinal):
        self.reads.append(ordinal)
        return self.pages[ordinal]


def build(D,receipt,binding,sink,**kw):
    bounds=dict(max_rows=receipt["option_rows"],max_series=receipt["option_contracts"],
                max_payload_bytes=16*1024*1024,frame_rows=257)
    bounds.update(kw)
    expected=bounds.pop("expected",gb.replay_dataset_digest(D))
    sink.manifest=stage_model_snapshot(D,receipt,binding,expected,sink.stage,sink.discard,**bounds)
    return sink.manifest


class SnapshotCodecTests(unittest.TestCase):
    def setUp(self):
        self.previous=gb.BASE_TF
        self.old_src,self.old_adv=dict(gb.SRC_CACHE),dict(gb.ADV_CACHE)
        gb.BASE_TF=1
        self.D,self.days,self.body=model_fixture(False)
        self.receipt,self.binding=fixtures(self.D,self.days,self.body)

    def tearDown(self):
        gb.BASE_TF=self.previous
        gb.SRC_CACHE.clear();gb.SRC_CACHE.update(self.old_src)
        gb.ADV_CACHE.clear();gb.ADV_CACHE.update(self.old_adv)

    def test_exact_typed_bits_and_independently_verified_source_binding(self):
        D=self.D
        # Unknown volume NaN payloads and signed zero are retained exactly,
        # including source arrays with nontrivial IEEE-754 bit spellings.
        special=np.array([0x7ff8000000000042,0x8000000000000000],dtype=np.uint64).view("float64")
        key=next(iter(D.opt))
        volume,oi,interval=D.opt_liq[key]
        volume[:2]=special
        oi[:2]=special[::-1]
        D.v[:2]=special
        D.opt[key][4][:2]=special
        expected=gb.replay_dataset_digest(D)
        sink=Sink()
        m=build(D,self.receipt,self.binding,sink)
        self.assertEqual(m.model_sha256,expected)
        serialized=encode_model_snapshot(m,self.receipt,self.binding)
        self.assertEqual(decode_model_snapshot(serialized,self.receipt,self.binding),m)
        self.assertEqual(encode_model_snapshot(decode_model_snapshot(serialized,self.receipt,self.binding),self.receipt,self.binding),serialized)
        with self.assertRaises(ValueError):
            decode_model_snapshot(serialized+b" ",self.receipt,self.binding)
        with self.assertRaisesRegex(ValueError,"binding mismatch"):
            decode_model_snapshot(serialized,self.receipt,dict(self.binding,snapshot_hash="c"*64))
        self.assertEqual(m.receipt_json,canonical(self.receipt).encode())
        self.assertEqual(m.binding_json,canonical(self.binding).encode())
        self.assertEqual(m.receipt_sha256,sha256(m.receipt_json).hexdigest())
        self.assertNotEqual(m.model_sha256,self.receipt["dataset_sha256"])
        self.assertEqual(verify_model_snapshot(m,self.receipt,self.binding,sink.fetch),expected)
        sink.reads.clear()
        descriptor,parts=read_snapshot_series(m,self.receipt,self.binding,key,sink.fetch)
        self.assertEqual(sink.reads,[f.ordinal for f in descriptor.frames])
        self.assertEqual(descriptor.lot,D.opt_contract_lot[key])
        self.assertEqual(descriptor.trade_days,tuple(int(x) for x in np.unique(D.opt[key][0]//1440)))
        self.assertEqual([a.tobytes() for a in parts],
                         [a.tobytes() for a in (*D.opt[key],volume,oi)])
        for a in parts:
            self.assertFalse(a.flags.writeable)
            with self.assertRaises(ValueError):
                a.setflags(write=True)
        sink.reads.clear()
        spot=read_snapshot_spot(m,self.receipt,self.binding,sink.fetch)
        self.assertEqual(sink.reads,[f.ordinal for f in m.spot_frames])
        self.assertEqual([a.tobytes() for a in spot],[a.tobytes() for a in (D.t,D.o,D.h,D.l,D.c,D.v)])
        sink.reads.clear()
        for changed in (dict(self.binding,snapshot_hash="c"*64),dict(self.binding,engine_sha256="d"*64),
                        dict(self.binding,owner_id="33333333-3333-4333-8333-333333333333")):
            with self.assertRaisesRegex(ValueError,"binding mismatch"):
                read_snapshot_series(m,self.receipt,changed,key,sink.fetch)
        with self.assertRaisesRegex(ValueError,"binding mismatch"):
            verify_model_snapshot(m,dict(self.receipt,dataset_sha256="e"*64),self.binding,sink.fetch)
        with self.assertRaisesRegex(ValueError,"binding mismatch"):
            read_snapshot_series(m,dict(self.receipt,extra_witness={}),self.binding,key,sink.fetch)
        self.assertEqual(sink.reads,[])

    def test_tampered_missing_or_self_consistent_forged_frame_fails(self):
        sink=Sink()
        m=build(self.D,self.receipt,self.binding,sink)
        descriptor=m.series[0]
        page=descriptor.frames[0]
        original=sink.pages[page.ordinal]
        sink.pages[page.ordinal]=original[:-1]+bytes([original[-1]^1])
        with self.assertRaisesRegex(ValueError,"packed evidence"):
            read_snapshot_series(m,self.receipt,self.binding,descriptor.key,sink.fetch)
        del sink.pages[page.ordinal]
        with self.assertRaises(KeyError):
            verify_model_snapshot(m,self.receipt,self.binding,sink.fetch)
        # Even an internally consistent tampered payload/descriptor/seal
        # cannot pass the independent original engine model digest.
        raw=bytearray(zlib.decompress(original))
        raw[page.rows*8+1]^=1  # one OHLC float bit, not timestamps.
        packed=zlib.compress(raw,1)
        changed=replace(page,packed_bytes=len(packed),packed_sha256=sha256(packed).hexdigest(),
                        raw_sha256=sha256(raw).hexdigest())
        forged_series=replace(descriptor,frames=(changed,*descriptor.frames[1:]))
        forged=replace(m,series=(forged_series,*m.series[1:]),
                       payload_bytes=m.payload_bytes-page.packed_bytes+len(packed),seal_sha256="")
        forged=replace(forged,seal_sha256=_seal(forged))
        sink.pages[page.ordinal]=packed
        with self.assertRaisesRegex(ValueError,"engine model"):
            verify_model_snapshot(forged,self.receipt,self.binding,sink.fetch)
        with self.assertRaisesRegex(ValueError,"seal"):
            verify_model_snapshot(replace(m,version=2),self.receipt,self.binding,sink.fetch)

    def test_partial_stage_failure_budget_or_bad_model_witness_never_seals(self):
        for mode in ("sink","budget","digest","lot","cleanup"):
            with self.subTest(mode=mode):
                sink=Sink()
                original_stage=sink.stage
                def stage(frame,payload):
                    original_stage(frame,payload)
                    if mode in ("sink","cleanup") and frame.ordinal==1:raise RuntimeError("partial stage")
                sink.stage=stage
                if mode=="cleanup":
                    def discard():raise RuntimeError("discard failed")
                    sink.discard=discard
                bounds={}
                if mode=="budget":bounds["max_payload_bytes"]=1
                if mode=="digest":bounds["expected"]="0"*64
                key=next(iter(self.D.opt))
                previous=self.D.opt_contract_lot[key]
                if mode=="lot":self.D.opt_contract_lot[key]=None
                try:
                    with self.assertRaises((ValueError,RuntimeError)) as failed:
                        build(self.D,self.receipt,self.binding,sink,**bounds)
                finally:
                    self.D.opt_contract_lot[key]=previous
                self.assertIsNone(sink.manifest)
                if mode=="cleanup":
                    self.assertTrue(any("no completed seal" in n for n in failed.exception.__notes__))
                    self.assertTrue(sink.pages)
                else:
                    self.assertEqual(sink.discards,1)
                    self.assertEqual(sink.pages,{})
        with self.assertRaises(ValueError):
            build(self.D,self.receipt,self.binding,Sink(),frame_rows=MAX_FRAME_ROWS+1)

    def test_exact_central_reader_source_digest_binds_snapshot_separately(self):
        # Existing reviewed partition fixture uses synthetic SQL transport,
        # but the actual canonical reader creates the authoritative input
        # receipt. Source evidence is not derived from a typed model.
        from gb_backend.database import builder_history as h
        from test_backtest_partition_input import PartitionReadTests
        source = PartitionReadTests()
        source.setUp()
        (data,receipt),_ = source.read(monolithic=True)
        coverage_keys={"calendar_verified","source_policy","reviewed_open_dates","calendar_evidence",
                       "reviewed_spot_minutes","excluded_outside_reviewed_session",
                       "excluded_spot_outside_reviewed_session","gaps"}
        coverage={k:receipt[k] for k in coverage_keys if k in receipt}
        self.assertEqual(receipt["dataset_sha256"],
                         sha256(canonical(dict(data,coverage=coverage)).encode()).hexdigest())
        D=h.builder_input(data,gb)
        binding=dict(self.binding,first=receipt["scope"]["first"],last=receipt["scope"]["last"])
        sink=Sink()
        manifest=build(D,receipt,binding,sink)
        self.assertEqual(manifest.receipt_json,canonical(receipt).encode())
        self.assertEqual(verify_model_snapshot(manifest,receipt,binding,sink.fetch),gb.replay_dataset_digest(D))
        self.assertNotEqual(receipt["dataset_sha256"],manifest.model_sha256)

    def test_actual_shared_model_rebuilt_one_series_at_a_time(self):
        D=self.D
        sink=Sink()
        m=build(D,self.receipt,self.binding,sink)
        expected=gb.replay_dataset_digest(D)
        m=decode_model_snapshot(encode_model_snapshot(m,self.receipt,self.binding),self.receipt,self.binding)
        self.assertEqual(verify_model_snapshot(m,self.receipt,self.binding,sink.fetch),expected)
        rebuilt=gb.Data()
        rebuilt._bars,rebuilt._cache={},{}
        rebuilt.t,rebuilt.o,rebuilt.h,rebuilt.l,rebuilt.c,rebuilt.v=read_snapshot_spot(
            m,self.receipt,self.binding,sink.fetch)
        rebuilt.opt_liq,rebuilt.opt_contract_lot,rebuilt.strikes={},{},{}
        rebuilt.exp_lot,rebuilt.exp_range=dict(m.expiry_lots),dict(m.expiry_ranges)
        visited=[]
        def prices():
            for descriptor,parts in iter_snapshot_series(m,self.receipt,self.binding,sink.fetch):
                visited.append(descriptor.key)
                rebuilt.opt_liq[descriptor.key]=(parts[5],parts[6],1)
                rebuilt.opt_contract_lot[descriptor.key]=descriptor.lot
                yield descriptor.key,parts[:5]
        rebuilt.opt=CompressedOptionPrices(prices())
        gb._spot_finish(rebuilt,lambda *a:None,view=True)
        rebuilt.base=1
        gb._opt_finish(rebuilt,lambda *a:None)
        self.assertEqual(visited,list(D.opt))
        self.assertEqual(rebuilt.exp_lot,D.exp_lot)
        self.assertEqual(rebuilt.exp_range,D.exp_range)
        self.assertEqual(gb.replay_dataset_digest(rebuilt),expected)
        settings=fixture_settings(self.body)
        a,b=gb.clean(gb.backtest(D,settings)),gb.clean(gb.backtest(rebuilt,settings))
        self.assertEqual(len(a["trades"]),len(self.days))
        self.assertTrue(all(len(t["legs"])==4 for t in a["trades"]))
        self.assertNotEqual(a["stats"]["all"]["net"],0)
        self.assertTrue(all(v==0 for v in a["meta"]["skipped"].values()))
        self.assertEqual(canonical(a),canonical(b))
        for index in (0,len(a["trades"])-1):
            self.assertEqual(canonical(gb.completed_backtest_charts(D,settings,dict(trades=[a["trades"][index]]))),
                             canonical(gb.completed_backtest_charts(rebuilt,settings,dict(trades=[b["trades"][index]]))))


if __name__=="__main__":
    unittest.main()
