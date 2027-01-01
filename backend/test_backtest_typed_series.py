"""Exact canonical receipt and typed-model parity without rebuilding raw rows."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo
import sys
import unittest

from gb_backend.database import builder_history as history
from gb_backend.database.derivative_identity import upstox_option_identity
from gb_backend.database.pg_index_minutes import EPOCH
from gb_backend.database.reference_plans import canonical
from gb_backend.strategy.backtest_model_archive import CompressedOptionPrices
from gb_backend.strategy.backtest_typed_series import TypedOptionSeriesSink

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "builder"))
import algo_builder as gb


FIRST = date(2026, 12, 7)
DAYS = tuple(FIRST + timedelta(days=i) for i in range(3))
WINDOWS = tuple((day,day) for day in DAYS)
IST = ZoneInfo("Asia/Kolkata")
CONTRACTS = [upstox_option_identity("NSE_FO|typed_" + side, "N50",
             "2026-12-16", "100", side, 1, 5, "TYPED " + side)
             for side in ("CE", "PE")]
IDS = sorted(contract["series_id"] for contract in CONTRACTS)


def rows_for(days, minutes=375):
    for identity in IDS:
        for day in sorted(days):
            start = int(datetime(day.year,day.month,day.day,9,15,tzinfo=IST).timestamp())
            for i in range(minutes):
                price = Decimal("20.00000000") + Decimal(i % 17) / 100
                yield dict(series_id=identity,ts=start+i*60,trade_day=day,revision_epoch=0,
                    open=price,high=price+1,low=price-1,close=price,
                    volume=None if i%19==0 else 2**53+1 if i%29==0 else 1000+i,
                    oi=0 if i%7==0 else 100,volume_zero_ambiguous=False,
                    oi_zero_ambiguous=i%7==0,batch_digest="b"*64)


def fixture(days=DAYS, minutes=375):
    scope = dict(instrument="N50",first=days[0].isoformat(),last=days[-1].isoformat(),
                 spot_source="legacy_gb_spot",option_archive="upstox_option")
    spot = []
    for day in days:
        base = (day-EPOCH).days*1440+555
        for i in range(minutes):
            px = Decimal("100.125") + Decimal(i%9-4)/100
            spot.append(dict(minute=base+i,open=px,high=px+1,low=px-1,
                             close=px,volume=None if i==2 else 1000))
    coverage = dict(calendar_verified=True,reviewed_open_dates=[day.isoformat() for day in days],
                    gaps=[],source_policy="one_complete_spot_archive",
                    calendar_evidence={day.isoformat():["a"*64,"b"*64] for day in days})
    data, receipt = history._dataset_receipt(scope,spot,CONTRACTS,list(rows_for(days,minutes)),**coverage)
    metadata = dict(data,coverage=coverage)
    del metadata["options"]
    return data,receipt,metadata


def make(windows=WINDOWS, days=DAYS, **kwargs):
    limits = dict(max_rows=10000,max_series=10,max_source_payload_bytes=2*1024*1024,
                  max_typed_payload_bytes=2*1024*1024,max_series_rows=2000,frame_rows=256)
    limits.update(kwargs)
    return TypedOptionSeriesSink(windows,days,**limits)


class TypedOptionSeriesTests(unittest.TestCase):
    def test_actual_builder_input_digest_chart_and_expiry_presence(self):
        data,receipt,metadata=fixture()
        sink=make()
        for day in DAYS:
            sink.append_partition(day,day,rows_for((day,)),series_ids=IDS)
        sink.seal(metadata)
        evidence=sink.evidence()
        self.assertEqual(evidence["dataset_sha256"],receipt["dataset_sha256"])
        for key in ("option_volume_unknown","option_volume_precision_limited",
                    "option_oi_unknown","option_oi_precision_limited","option_rows"):
            self.assertEqual(evidence[key],receipt[key])
        self.assertIsNone(sink._source)
        descriptors=sink.descriptors()
        self.assertEqual([d.series_id for d in descriptors],[c["series_id"] for c in CONTRACTS])
        by_id={c["series_id"]:gb.day_int(c["expiry"]) for c in data["contracts"]}
        expected_dates={(by_id[row["series_id"]],row["trade_day"]) for row in data["options"]}
        self.assertEqual({(gb.day_int(d.expiry),day) for d in descriptors for day in d.trade_days},
                         expected_dates)
        settings=dict(general=dict(chart="spot",tf=1,win_from="09:15",win_to="09:23",
                         sqoff="09:24",capital=100000,lots=2,size_mode="fixed",max_lots=10,
                         slip=0,brokerage=0,charges_pct=0,
                         **{"from":DAYS[0].isoformat(),"to":DAYS[-1].isoformat()}),
                   ind={},cases=[dict(on=True,name="Basket",trigger="time",
                         entry_time="09:20",time_stop=2,basket={},legs=[
                         dict(action="BUY",opt=side,strike=dict(mode="offset",off=0),
                              sl=dict(mode="none"),tp=dict(mode="none")) for side in ("CE","PE")])])
        with patch.object(gb,"BASE_TF",1),patch.object(gb,"SRC_CACHE",{}),patch.object(gb,"ADV_CACHE",{}):
            old=history.builder_input(data,gb)
            D=gb.Data()
            for key in ("t","o","h","l","c","v"):
                setattr(D,key,getattr(old,key))
            D._bars,D._cache={},{}
            gb._spot_finish(D,lambda *args:None,view=True)
            D.base=1
            D.opt_liq,D.opt_contract_lot,D.strikes,D.exp_lot,D.exp_range={},{},{},{},{}
            D.expiries=[]
            lots={}
            retained_bytes=sink.storage_info()["remaining_typed_payload_bytes"]

            def transfer():
                nonlocal retained_bytes
                for descriptor,parts in sink.consume_series():
                    self.assertLess(sink.storage_info()["remaining_typed_payload_bytes"],retained_bytes)
                    retained_bytes=sink.storage_info()["remaining_typed_payload_bytes"]
                    ex=gb.day_int(descriptor.expiry)
                    key=(ex,descriptor.option_type,float(descriptor.strike))
                    expected=(*old.opt[key],*old.opt_liq[key][:2])
                    for actual,want in zip(parts,expected):
                        self.assertEqual((actual.dtype.str,actual.shape,actual.tobytes()),
                                         (want.dtype.str,want.shape,want.tobytes()))
                    D.opt_liq[key]=(parts[5],parts[6],1)
                    if descriptor.lot_size is not None:D.opt_contract_lot[key]=descriptor.lot_size
                    lots.setdefault(ex,set()).add(descriptor.lot_size)
                    low,high=int(parts[0][0]),int(parts[0][-1])
                    if ex in D.exp_range:
                        low,high=min(low,D.exp_range[ex][0]),max(high,D.exp_range[ex][1])
                    D.exp_range[ex]=(low,high)
                    yield key,parts[:5]
            D.opt=CompressedOptionPrices(transfer(),decoded_budget_bytes=1024)
            for ex,values in lots.items():
                if len(values)==1 and None not in values:D.exp_lot[ex]=next(iter(values))
            gb._opt_finish(D,lambda *args:None)
            self.assertEqual(D.exp_lot,old.exp_lot)
            self.assertEqual(D.exp_range,old.exp_range)
            self.assertEqual(D.opt_contract_lot,old.opt_contract_lot)
            self.assertEqual(sink.storage_info()["remaining_typed_payload_bytes"],0)
            self.assertEqual(sink.storage_info()["state"],"consumed")
            self.assertEqual(gb.replay_dataset_digest(old),gb.replay_dataset_digest(D))
            a,b=gb.backtest(old,settings),gb.backtest(D,settings)
            self.assertEqual(len(a["trades"]),len(DAYS))
            self.assertTrue(all(len(t["legs"])==2 for t in a["trades"]))
            self.assertNotEqual(a["stats"]["all"]["net"],0)
            self.assertEqual(canonical(gb.clean(a)),canonical(gb.clean(b)))
            for result in (0,len(a["trades"])-1):
                ca=gb.completed_backtest_charts(old,settings,dict(trades=[a["trades"][result]]))
                cb=gb.completed_backtest_charts(D,settings,dict(trades=[b["trades"][result]]))
                self.assertEqual(len(ca),2)
                self.assertTrue(all(item.get("spot") and item.get("prem") for item in ca.values()))
                self.assertEqual(canonical(ca),canonical(cb))
        with self.assertRaises(ValueError):
            list(sink.consume_series())

    def test_unknown_lot_and_exact_signed_zero(self):
        data,_,metadata=fixture((FIRST,),minutes=2)
        original=CONTRACTS[0]
        unknown=upstox_option_identity(original["source_key"],"N50",
                        original["expiry"],original["strike"],"CE",1,None,"TYPED CE")
        self.assertEqual(unknown["series_id"],original["series_id"])
        contracts=[unknown,CONTRACTS[1]]
        rows=list(rows_for((FIRST,),minutes=2))
        changed=next(row for row in rows if row["series_id"]==unknown["series_id"])
        changed["open"]=Decimal("-0.00000000")
        changed["volume"]=2**53+1
        expected,receipt=history._dataset_receipt(metadata["scope"],
                    data["spot"],contracts,rows,**metadata["coverage"])
        bound=dict(metadata,contracts=contracts)
        sink=make(((FIRST,FIRST),),(FIRST,),frame_rows=1)
        sink.append_partition(FIRST,FIRST,rows,series_ids=IDS)
        sink.seal(bound)
        self.assertEqual(sink.evidence()["dataset_sha256"],receipt["dataset_sha256"])
        self.assertEqual(sink.descriptors()[0].lot_size,None)
        self.assertEqual(sink.descriptors()[1].lot_size,5)
        with patch.object(gb,"BASE_TF",1):
            old=history.builder_input(expected,gb)
        key=(gb.day_int(unknown["expiry"]),"CE",float(unknown["strike"]))
        self.assertNotIn(key,old.opt_contract_lot)
        self.assertNotIn(key[0],old.exp_lot)
        actual=dict((d.series_id,parts) for d,parts in sink.consume_series())
        want=old.opt[key][1]
        self.assertTrue(gb.np.signbit(actual[unknown["series_id"]][1][0]))
        self.assertEqual(actual[unknown["series_id"]][1].tobytes(),want.tobytes())
        self.assertTrue(gb.np.isnan(actual[unknown["series_id"]][5][0]))

    def test_failed_append_budget_and_missing_partition_discard_both_stores(self):
        rows=list(rows_for([FIRST],minutes=2))
        for changed,settings in (
                ([dict(rows[0],revision_epoch=1)],{}),
                (rows+[rows[0]],{}),
                (rows,{"max_series_rows":1}),
                (rows,{"max_typed_payload_bytes":1}),
                (rows,{"max_source_payload_bytes":1}),
                ([],{})):
            with self.subTest(settings=settings):
                sink=make(((FIRST,FIRST),),(FIRST,),**settings)
                with self.assertRaises(ValueError):
                    sink.append_partition(FIRST,FIRST,changed,series_ids=IDS)
                self.assertIsNone(sink._source)
                self.assertEqual(sink.storage_info()["remaining_typed_payload_bytes"],0)
                self.assertEqual(sink.storage_info()["state"],"invalid")
                with self.assertRaises(ValueError):sink.evidence()
                with self.assertRaises(ValueError):list(sink.consume_series())
        sink=make()
        sink.append_partition(FIRST,FIRST,rows,series_ids=IDS)
        with self.assertRaises(ValueError):sink.seal({})
        self.assertEqual(sink.storage_info()["state"],"invalid")

    def test_metadata_binding_and_corrupt_frame_fail_closed(self):
        _,_,metadata=fixture((FIRST,),minutes=2)
        for bad in (dict(metadata,contracts=list(reversed(CONTRACTS))),
                    dict(metadata,contracts=CONTRACTS[:1]),
                    dict(metadata,coverage=dict(metadata["coverage"],gaps=[{"date":FIRST.isoformat()}])),
                    dict(metadata,scope=dict(metadata["scope"],instrument="BN"))):
            sink=make(((FIRST,FIRST),),(FIRST,))
            sink.append_partition(FIRST,FIRST,rows_for([FIRST],minutes=2),series_ids=IDS)
            with self.assertRaises(ValueError):sink.seal(bad)
            self.assertEqual(sink.storage_info()["state"],"invalid")
        sink=make(((FIRST,FIRST),),(FIRST,))
        sink.append_partition(FIRST,FIRST,rows_for([FIRST],minutes=2),series_ids=IDS)
        sink.seal(metadata)
        first=sink.descriptors()[0].series_id
        count,packed=sink._typed[first][0]
        sink._typed[first][0]=(count,packed+b"x")
        with self.assertRaises(ValueError):list(sink.consume_series())
        self.assertEqual(sink.storage_info()["remaining_typed_payload_bytes"],0)
        self.assertEqual(sink.storage_info()["state"],"invalid")

    def test_early_consumer_close_discards_remaining_frames(self):
        _,_,metadata=fixture((FIRST,),minutes=2)
        sink=make(((FIRST,FIRST),),(FIRST,),frame_rows=1)
        sink.append_partition(FIRST,FIRST,rows_for([FIRST],minutes=2),series_ids=IDS)
        sink.seal(metadata)
        transfer=sink.consume_series()
        first,parts=next(transfer)
        self.assertEqual(first.rows,2)
        self.assertEqual(len(parts),7)
        transfer.close()
        self.assertEqual(sink.storage_info()["remaining_typed_payload_bytes"],0)
        self.assertEqual(sink.storage_info()["state"],"invalid")


if __name__=="__main__":
    unittest.main()
