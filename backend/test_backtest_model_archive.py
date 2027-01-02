"""Actual shared-model parity of isolated immutable option price input."""
from datetime import date, timedelta
from pathlib import Path
import gc
import hashlib
import sys
import unittest
from weakref import ref
import zlib

import numpy as np
from gb_backend.strategy.backtest_model_archive import CompressedOptionPrices, _unpack
from gb_backend.strategy.pg_backtest_reports import canonical

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "builder"))
import algo_builder as gb

def price_columns(n=30):
    time = np.arange(100, 100+n, dtype=np.int64)
    o = np.arange(n, dtype=np.float64) + 100.25
    h, l, c = o+1.5, o-1.75, o.copy()
    c[0] = np.array([0x7ff8000000000042], dtype=np.uint64).view(np.float64)[0]
    c[1] = -0.0
    return time, o, h, l, c

class CompressedOptionPricesTest(unittest.TestCase):
    def test_exact_immutable_owned_bits_and_mapping(self):
        key = (99, "CE", 100.5)
        original = price_columns()
        evidence = [a.tobytes() for a in original]
        archive = CompressedOptionPrices([(key, original)])
        original[1][:] = 0
        self.assertEqual(list(archive), [key])
        self.assertIn(key, archive)
        self.assertEqual(archive.cache_info()["decoded_cache_bytes"], 0)
        self.assertIsNone(archive.get((99,"PE",100.5)))
        with self.assertRaises(KeyError):
            archive[(99,"PE",100.5)]
        bundle = archive[key]
        self.assertEqual([a.tobytes() for a in bundle], evidence)
        self.assertEqual([a.dtype for a in bundle], [np.dtype("int64")]+[np.dtype("float64")]*4)
        for array in bundle:
            self.assertFalse(array.flags.writeable)
            with self.assertRaises(ValueError):
                array.setflags(write=True)
        self.assertIs(archive[key], bundle)
        # A strided source is copied in exact logical order, not reinterpreted.
        strided=tuple(a[::2] for a in price_columns())
        other=CompressedOptionPrices([(key,strided)])[key]
        self.assertEqual([a.tobytes() for a in other],[a.tobytes() for a in strided])
        self.assertEqual(archive.cache_info()["decoded_cache_bytes"], bundle.nbytes)
        with self.assertRaises(TypeError):
            archive[key] = bundle

    def test_active_identity_after_eviction_and_oversized_value(self):
        keys = [(99,"CE",float(x)) for x in range(100,110)]
        archive = CompressedOptionPrices(((key,price_columns()) for key in keys),
                                          decoded_budget_bytes=30*40)
        active = archive[keys[0]]
        active_ref = ref(active)
        for key in keys[1:]:
            transient = archive[key]
            self.assertLessEqual(archive.cache_info()["decoded_cache_bytes"], 1200)
        self.assertEqual(archive.cache_info()["pinned_contract_bytes"], 1200)
        self.assertIs(archive[keys[0]], active)
        del active, transient
        archive[keys[-1]]
        gc.collect()
        self.assertIsNone(active_ref())
        self.assertLessEqual(archive.cache_info()["decoded_cache_bytes"], 1200)
        no_fit = CompressedOptionPrices([(keys[0],price_columns())],decoded_budget_bytes=0)
        active = no_fit[keys[0]]
        self.assertIs(no_fit[keys[0]], active)
        self.assertEqual(no_fit.cache_info()["decoded_cache_bytes"], 0)
        self.assertEqual(no_fit.cache_info()["pinned_contract_bytes"], 1200)
        del active
        gc.collect()
        self.assertEqual(no_fit.cache_info()["pinned_contract_bytes"], 0)

    def test_rejects_malformed_input_and_compressed_frame(self):
        key = (99,"CE",100.)
        arrays = price_columns()
        variants = [
            [(key, arrays[:4])],
            [(key, (arrays[0].astype(float),*arrays[1:]))],
            [(key, (arrays[0],arrays[1].astype("float32"),*arrays[2:]))],
            [(key, (arrays[0],arrays[1][:-1],*arrays[2:]))],
            [(key, (arrays[0][::-1],*arrays[1:]))],
            [(key, (np.zeros(len(arrays[0]),dtype="int64"),*arrays[1:]))],
            [(key, tuple(a[:0] for a in arrays))],
            [(key, arrays),(key, arrays)],
            [((99,"CE",float("nan")),arrays)],
            [((99,"X",100.),arrays)],
        ]
        for series in variants:
            with self.subTest(series=repr(series)[:70]), self.assertRaises(ValueError):
                CompressedOptionPrices(series)
        for budget in (-1,False,1.5):
            with self.assertRaises(ValueError):
                CompressedOptionPrices([],decoded_budget_bytes=budget)
        good = zlib.compress(b"".join(a.tobytes() for a in arrays))
        for packed in (good[:-1],good+b"extra",zlib.compress(b"short"),
                       zlib.compress(b"x"*(len(arrays[0])*40+1)),b"broken"):
            with self.assertRaises(ValueError):
                _unpack(len(arrays[0]),packed)

def model_fixture(compressed, length=14, budget=192*1024, *,
                  expiry_offsets=(0,7), strike_values=None, closed_dates=()):
    # Model-only synthetic weekdays and varied OHLC, never exchange evidence.
    FIRST=date(2024,10,1)
    LAST=FIRST+timedelta(days=length-1)
    days=[FIRST+timedelta(days=i) for i in range(length)
          if (FIRST+timedelta(days=i)).weekday()<5 and FIRST+timedelta(days=i) not in closed_dates]
    def expiry(d):return d+timedelta(days=(3-d.weekday())%7)
    def expiries(d):return tuple(expiry(d)+timedelta(days=n) for n in expiry_offsets)
    strikes=range(23850,24151,50) if strike_values is None else tuple(strike_values)
    rng=np.random.default_rng(114007)
    D=gb.Data();D._bars={};D._cache={};D.opt_liq={};D.opt_contract_lot={};D.strikes={};D.exp_range={};D.exp_lot={};D.expiries=[]
    i=np.arange(375); spot={}
    for d in days:
        day=(d-FIRST).days
        # Keep prices inside the same broad option strike grid; deterministic varied noise across days and contracts.
        o=2400000+(day%7-3)*2500+((i*7)%19-9)*30+i*3+rng.integers(-23,24,size=375)
        c=o+rng.integers(-23,24,size=375); hi=np.maximum(c,o)+rng.integers(50,180,size=375);lo=np.minimum(c,o)-rng.integers(50,180,size=375)
        spot[d]=(i+gb.day_int(d.isoformat())*1440+555,o/100.,hi/100.,lo/100.,c/100.,rng.integers(1000,8500,size=375).astype("float64"))
    D.t,D.o,D.h,D.l,D.c,D.v=(np.concatenate([x[k] for x in spot.values()]) for k in range(6));gb._spot_finish(D,lambda *a:None,view=True);D.base=1
    def series():
        for exp in sorted({x for d in days for x in expiries(d)}):
            ex=gb.day_int(exp.isoformat()); act=[d for d in days if exp in expiries(d)]
            for side in ("CE","PE"):
                for strike in strikes:
                    chunks=[]
                    for d in act:
                        st,so,sh,sl,sc,sv=spot[d]; dte=(exp-d).days
                        intrinsic=np.maximum(0,(np.rint(so*100).astype("int64")-strike*100)*(1 if side=="CE" else -1))
                        ext=7800+dte*650-abs(strike-24000)*9+((i*13)%37-18)*8
                        move=np.maximum(0,i-30)*(3+(strike-23850)//50 if side=="CE" else -3)
                        p=np.maximum(100,intrinsic+ext+move+rng.integers(-45,46,size=375))
                        c=p+rng.integers(-15,16,size=375); hi=np.maximum(p,c)+rng.integers(10,50,size=375);lo=np.minimum(p,c)-rng.integers(10,50,size=375)
                        vol=rng.integers(0,2100,size=375).astype("float64");oi=rng.integers(9000,14000,size=375).astype("float64")
                        if d==days[2]:vol[13]=np.nan;oi[23]=np.nan
                        chunks.append((st,p/100.,hi/100.,lo/100.,c/100.,vol,oi))
                    arrays=tuple(np.concatenate([c[k] for c in chunks]) for k in range(7)); key=(ex,side,float(strike))

                    D.opt_liq[key]=(arrays[5],arrays[6],1)
                    D.opt_contract_lot[key]=65;D.exp_lot[ex]=65;D.exp_range[ex]=(int(arrays[0][0]),int(arrays[0][-1]))
                    yield key,arrays[:5]
    D.opt=CompressedOptionPrices(series(),decoded_budget_bytes=budget) if compressed else dict(series())
    gb._opt_finish(D,lambda *a:None)
    return D,days,dict(first=FIRST.isoformat(),last=LAST.isoformat())

def fixture_settings(body):
    def leg(action,side,exp,role,mode="prem",prem=150,off=0,lots=1):
        l=dict(action=action,opt=side,role=role,exp=exp,lots=lots,strike=dict(mode=mode,prem=prem,off=off,search_steps=6,delta=.25),sl=dict(mode="none",val=0),tp=dict(mode="none",val=0))
        return l
    raw=dict(general=dict(chart="spot",tf=1,win_from="10:00",win_to="10:10",sqoff="14:45",
                capital=200000,lots=1,size_mode="fixed",max_lots=10,slip=0,brokerage=0,charges_pct=0,
                max_trades=1,**{"from":body["first"],"to":body["last"]}),
            ind={},cases=[dict(on=True,name="Multi-expiry four-leg fixture",trigger="time",entry_time="10:00",
                entry=[gb.slot("rsi","above","number",30),gb.slot("adx","above","number",10)],
                exit=[],time_stop=0,basket={},legs=[
                    leg("BUY","CE","near","main",prem=150,lots=2),
                    leg("SELL","PE","near","main",prem=145),
                    leg("BUY","PE","next","hedge",prem=130),
                    leg("SELL","CE","next","hedge",prem=155),
                ])])
    return raw

def source_evidence(D, settings):
    st=gb.norm_settings(settings)
    values,_=gb.compute_sources(D,1,st["ind"])
    return {key:(array.dtype.str,array.shape,hashlib.sha256(array.tobytes()).hexdigest())
            for key,array in values.items()}

class SharedModelCompressedPricesTest(unittest.TestCase):
    def test_actual_multileg_model_indicators_digest_and_charts(self):
        previous = gb.BASE_TF
        old_src,old_adv=dict(gb.SRC_CACHE),dict(gb.ADV_CACHE)
        gb.BASE_TF = 1
        try:
            eager,days,body = model_fixture(False)
            compact,_,_ = model_fixture(True)
            settings=fixture_settings(body)
            self.assertEqual(len(eager.opt),len(compact.opt))
            self.assertEqual(sum(len(v[0]) for v in eager.opt.values()),len(days)*28*375)
            self.assertEqual(gb.replay_dataset_digest(eager),gb.replay_dataset_digest(compact))
            self.assertEqual(source_evidence(eager,settings),source_evidence(compact,settings))
            key=next(key for key,series in eager.opt_liq.items() if np.isnan(series[0]).any())
            pin=compact.opt[key]
            for other in compact.opt:
                compact.opt[other]
            self.assertIs(pin,compact.opt[key])
            v1=gb.contract_view(eager,eager.opt[key],key)
            v2=gb.contract_view(compact,pin,key)
            self.assertTrue(np.isnan(v1.v).any())
            self.assertEqual(v1.v.tobytes(),v2.v.tobytes())
            self.assertEqual(source_evidence(v1,settings),source_evidence(v2,settings))
            a,b=gb.backtest(eager,settings),gb.backtest(compact,settings)
            self.assertEqual(len(a["trades"]),len(days))
            self.assertTrue(all(len(t["legs"])==4 for t in a["trades"]))
            self.assertNotEqual(a["stats"]["all"]["net"],0)
            self.assertTrue(all(x==0 for x in a["meta"]["skipped"].values()))
            self.assertEqual(canonical(gb.clean(a)),canonical(gb.clean(b)))
            for number in (0,len(a["trades"])-1):
                ac=gb.completed_backtest_charts(eager,settings,dict(trades=[a["trades"][number]]))
                bc=gb.completed_backtest_charts(compact,settings,dict(trades=[b["trades"][number]]))
                self.assertEqual(len(ac),4)
                self.assertTrue(all(v.get("spot") and v.get("prem") for v in ac.values()))
                self.assertEqual(canonical(ac),canonical(bc))
            self.assertLess(compact.opt.cache_info()["backing_bytes"],compact.opt.cache_info()["source_bytes"])
            self.assertLessEqual(compact.opt.cache_info()["decoded_cache_bytes"],192*1024)
        finally:
            gb.BASE_TF=previous
            gb.SRC_CACHE.clear();gb.SRC_CACHE.update(old_src)
            gb.ADV_CACHE.clear();gb.ADV_CACHE.update(old_adv)

if __name__=="__main__":
    unittest.main()
