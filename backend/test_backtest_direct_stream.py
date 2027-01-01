"""Direct typed iterator staging trial; exact central SQL shape and fail-closed parity."""
from contextlib import nullcontext
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from pathlib import Path
import sys
from unittest.mock import Mock, patch
import unittest

from gb_backend.database import builder_history as h
from gb_backend.database import derivative_plans as plans
from gb_backend.database.derivative_identity import upstox_option_identity
from gb_backend.database.reference_plans import session_row
from gb_backend.strategy.backtest_partition_input import read_partitioned_saved_history
from gb_backend.strategy.backtest_typed_series import TypedOptionSeriesSink

FIRST,LAST,TODAY=date(2026,9,1),date(2026,9,9),date(2026,12,6)
BODY=dict(instrument="N50",first=FIRST.isoformat(),last=LAST.isoformat())
DAYS=[FIRST+timedelta(days=i) for i in range(9)]
OPEN=[day for day in DAYS if day.weekday()<5]
URL="https://www.nseindia.com/market-data/holiday-calendar"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))

def minute(day,m):
    return (day-plans.EPOCH).days*1440+m

def contract(key="NSE_FO|91401|10-09-2026",strike="26000",lot=65):
    return upstox_option_identity(key,"N50","2026-09-10",strike,"CE",1,lot,
                                  "SYNTHETIC CI NIFTY CE")

def saved():
    return dict(strategy_id="fixture-seven-day",snapshot_hash="a"*64,instrument="N50",
        settings={"general":{"from":BODY["first"],"to":BODY["last"],"tf":1,"win_from":"09:15",
                  "win_to":"09:20","sqoff":"09:25","chart":"spot","min_dte":0,"max_dte":30},
                  "ind":{},"cases":[{"trigger":"time","entry_time":"09:16",
                  "action":"BUY","opt":"CE","entry":[],"exit":[],
                  "strike":{"mode":"offset","off":0},
                  "sl":{"mode":"none"},"tp":{"mode":"none"},"time_stop":1}]})

class FakeResult:
    def __init__(self,rows,observation=None):
        self.rows=rows
        self.observation=observation
    def mappings(self):
        return self
    def all(self):
        if self.observation is not None:
            raise AssertionError("partition option result must use yield_per")
        return list(self.rows)
    def yield_per(self,batch):
        self.observation["batch"]=batch
        for row in self.rows:
            self.observation["yielded"]+=1
            yield row
    def close(self):
        self.observation["closed"]+=1

class DirectTypedStreamTests(unittest.TestCase):
    def setUp(self):
        c=contract()
        self.contracts={c["series_id"]:c}
        self.options=[dict(series_id=c["series_id"],ts=plans.wall_timestamp(minute(d,m))[0],
            trade_day=d,revision_epoch=0,open=Decimal("100"),high=Decimal("101"),
            low=Decimal("99"),close=Decimal("100"),volume=500,oi=1500,
            volume_zero_ambiguous=False,oi_zero_ambiguous=False,batch_digest="b"*64)
            for d in OPEN for m in range(555,930)]
        self.spot=[dict(minute=minute(d,m),open=Decimal("26000"),high=Decimal("26001"),
            low=Decimal("25999"),close=Decimal("26000"),volume=100)
            for d in OPEN for m in range(555,930)]
        self.calendar={(segment,d.isoformat()):session_row(segment,d.isoformat(),
            "open" if d in OPEN else "closed",URL,[("09:15","15:30",URL)] if d in OPEN else [])
            for segment in ("NSE_EQ","NSE_FNO") for d in DAYS}
        self.pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(Mock()))
        self.cursors=[]
        self.statements=[]
        self.sinks=[]
        self.contract_override=None

    def query(self,connection,statement,**params):
        self.statements.append((statement,params))
        lo,hi=params["lo"],params["hi"]
        if "gb_market.index_minute_bars" in statement:
            rows=[] if "GROUP BY" in statement or params["source"]!="legacy_gb_spot" else [
                r for r in self.spot if lo<=r["minute"]<hi]
            return FakeResult(rows)
        chosen=set(params["reviewed_days"])
        if "gb_market.derivative_series s" in statement:
            ids={r["series_id"] for r in self.options
                 if lo<=r["ts"]<hi and r["trade_day"] in chosen}
            # Only the exact selected contract metadata; older fixtures can
            # inject a conflicting retained identity to exercise fail-closed.
            rows=[self.contracts[i] for i in sorted(ids)]
            if self.contract_override is not None:
                rows=self.contract_override(rows,chosen)
            return FakeResult([dict(r,expiry=date.fromisoformat(r["expiry"]),
                                    strike=Decimal(r["strike"])) for r in rows])
        if "SELECT b.series_id,b.ts,b.trade_day" not in statement:
            raise AssertionError(statement)
        cursor=dict(batch=None,yielded=0,closed=0)
        self.cursors.append(cursor)
        rows=(r for r in self.options if lo<=r["ts"]<hi and r["trade_day"] in chosen
              and r["series_id"] in params["ids"])
        return FakeResult(rows,cursor)

    def sink(self,*args,**kwargs):
        result=TypedOptionSeriesSink(*args,**kwargs)
        self.sinks.append(result)
        return result

    def read(self,*,direct,cap=250000,contract_cap=1000):
        self.cursors=[];self.statements=[];self.sinks=[]
        with (patch("gb_backend.database.market_inspector.calendar_rows",return_value=self.calendar),
              patch.object(h,"q",side_effect=self.query),
              patch.object(h,"MAX_OPTION_ROWS",cap),patch.object(h,"MAX_CONTRACTS",contract_cap),
              patch("gb_backend.strategy.backtest_typed_series.TypedOptionSeriesSink",side_effect=self.sink)):
            result=read_partitioned_saved_history(self.pool,BODY,today=TODAY,partition_days=7,
                        typed_source=True,experimental_stream_typed=direct)
        self.assertTrue(self.cursors)
        self.assertTrue(all(c["batch"]==2048 and c["closed"]==1 for c in self.cursors))
        if direct and result[0] is None:
            # Hold a reference deliberately: discarded backing must not
            # depend on Python garbage collection after a failed proof.
            self.assertEqual(len(self.sinks),1)
            self.assertEqual(self.sinks[0].storage_info()["state"],"invalid")
            self.assertEqual(self.sinks[0].storage_info()["remaining_typed_payload_bytes"],0)
        return result,[dict(c) for c in self.cursors],list(self.statements)

    def compare(self,*,cap=250000,contract_cap=1000):
        first,old_cursors,old_sql=self.read(direct=False,cap=cap,contract_cap=contract_cap)
        second,direct_cursors,direct_sql=self.read(direct=True,cap=cap,contract_cap=contract_cap)
        self.assertEqual(first[1],second[1])
        self.assertEqual(old_cursors,direct_cursors)
        self.assertEqual(old_sql,direct_sql)
        self.assertEqual(first[0] is None,second[0] is None)
        return first,second,direct_cursors

    def test_direct_source_exact_receipt_excluded_model_and_no_transport_list(self):
        self.options.insert(0,dict(self.options[0],ts=self.options[0]["ts"]-60))
        old,direct,cursors=self.compare()
        self.assertEqual(sum(c["yielded"] for c in cursors),len(self.options))
        self.assertEqual(direct[1]["excluded_outside_reviewed_session"],{BODY["first"]:1})
        self.assertEqual(direct[0]["_typed_series"].evidence()["raw_option_rows"],len(self.options))
        self.assertNotIn("options",direct[0])
        self.assertEqual(old[0]["spot"],direct[0]["spot"])
        self.assertEqual(old[0]["contracts"],direct[0]["contracts"])
        import algo_builder as gb
        with patch.object(gb,"BASE_TF",1):
            D=h.builder_input(old[0],gb,compressed_prices=True,typed_series=old[0]["_typed_series"])
            E=h.builder_input(direct[0],gb,compressed_prices=True,typed_series=direct[0]["_typed_series"])
        self.assertEqual(gb.replay_dataset_digest(D),gb.replay_dataset_digest(E))

    def test_saved_strategy_preview_and_token_run_exact_without_raw_transport_list(self):
        original=h._option_rows
        counts=[]
        def spy(*args,**kwargs):
            contracts,rows=original(*args,**kwargs)
            if not kwargs.get("eligibility_counts"):
                counts.append(None if not isinstance(rows,list) else len(rows))
                if kwargs.get("typed_consumer") is not None:
                    self.assertIsInstance(rows,dict)
                    self.assertNotIn("options",rows)
            return contracts,rows
        settings=saved()
        with (patch("gb_backend.database.market_inspector.calendar_rows",return_value=self.calendar),
              patch.object(h,"q",side_effect=self.query),patch.object(h,"_option_rows",side_effect=spy)):
            expected=h.run_saved_backtest(self.pool,settings,BODY,today=TODAY,capture_report=True,
                                    typed_source=True,compressed_prices=True,experimental_weekly_typed=True)
            self.assertTrue(all(n>0 for n in counts))
            counts.clear()
            actual=h.run_saved_backtest(self.pool,settings,BODY,today=TODAY,capture_report=True,
                    typed_source=True,compressed_prices=True,experimental_weekly_typed=True,
                    experimental_stream_typed=True)
            self.assertEqual(counts,[None,None])
            self.assertEqual(expected,actual)
            self.assertEqual(len(actual["result"]["trades"]),len(OPEN))
            self.assertTrue(actual["_completed_charts"])
            eager=h.saved_backtest_availability(self.pool,settings,today=TODAY)
            self.assertEqual(eager["state"],"verified")
            request=(len(OPEN),eager["coverage_token"])
            eager_full=h.saved_backtest_availability(self.pool,settings,today=TODAY,full_window_request=request)
            run=h.run_saved_backtest
            def stream(*args,**kwargs):
                return run(*args,typed_source=True,compressed_prices=True,
                    experimental_weekly_typed=True,experimental_stream_typed=True,**kwargs)
            with patch.object(h,"run_saved_backtest",side_effect=stream):
                verified=h.saved_backtest_availability(self.pool,settings,today=TODAY)
                full=h.saved_backtest_availability(self.pool,settings,today=TODAY,full_window_request=request)
            self.assertEqual(verified,eager)
            self.assertEqual(full,eager_full)
            self.assertEqual(actual,full["_full_window_candidate"])

    def test_missing_invalid_raw_cap_and_sink_error_exact_precedence(self):
        original=self.options[:]
        missing=[r for r in original if r["trade_day"]!=FIRST]
        cases=[
            ("missing",missing,250000,"history_unavailable","missing_exact_archived_options"),
            ("missing_then_duplicate",missing+[missing[-1]],250000,"history_unavailable","unsupported_archived_option_evidence"),
            ("missing_plus_early_sink_error",[dict(missing[0],open=Decimal("NaN"))]+missing[1:],
                    250000,"history_unavailable","missing_exact_archived_options"),
            ("complete_sink_error",[dict(original[0],open=Decimal("NaN"))]+original[1:],
                    250000,"history_unavailable","unsupported_archived_option_evidence"),
            ("aggregate_cap",original,2000,"partition_aggregate_option_budget_exceeded","unsupported_archived_option_evidence"),
            ("raw_bad_then_cap",[dict(original[0],revision_epoch=1)]+original[1:],
                    1000,"history_unavailable","unsupported_archived_option_evidence"),
            ("inverted_rows",[original[1],original[0]]+original[2:],
                    250000,"history_unavailable","unsupported_archived_option_evidence"),
        ]
        for name,rows,cap,reason,gap in cases:
            with self.subTest(name=name):
                self.options=rows
                _,(data,receipt),cursors=self.compare(cap=cap)
                self.assertIsNone(data)
                self.assertEqual(receipt["reason"],reason)
                self.assertTrue(all(g["reason"]==gap for g in receipt["gaps"]))
                if name=="raw_bad_then_cap":self.assertEqual(cursors[0]["yielded"],cap+1)

    def test_conflicting_contract_identity_and_aggregate_contract_cap(self):
        original=list(self.contracts.values())[0]
        altered=contract(lot=70)
        self.assertEqual(original["series_id"],altered["series_id"])
        self.contract_override=lambda rows,chosen:([altered] if LAST in chosen else rows)
        _,(data,receipt),_=self.compare()
        self.assertIsNone(data)
        self.assertEqual(receipt["reason"],"history_unavailable")
        self.contract_override=None
        other=contract("NSE_FO|91402|10-09-2026","26100")
        self.contracts[other["series_id"]]=other
        self.options=[dict(r,series_id=other["series_id"]) if r["trade_day"]>=FIRST+timedelta(days=7)
                      else r for r in self.options]
        _,(data,receipt),_=self.compare(contract_cap=1)
        self.assertIsNone(data)
        self.assertEqual(receipt["reason"],"partition_aggregate_contract_budget_exceeded")

    def test_internal_only_scope_validation(self):
        for kwargs in ({"experimental_stream_typed":True},
                       {"typed_source":True,"experimental_stream_typed":1},
                       {"typed_source":True,"experimental_stream_typed":True,"private_archive":lambda *a:None}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                h.run_saved_backtest(self.pool,saved(),BODY,today=TODAY,**kwargs)
        self.assertRaises(ValueError,read_partitioned_saved_history,self.pool,BODY,today=TODAY,
                          experimental_stream_typed=True)

if __name__=="__main__":
    unittest.main()
