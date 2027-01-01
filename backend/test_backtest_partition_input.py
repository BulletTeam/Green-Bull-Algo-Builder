"""Partitioned retained history uses one snapshot + the existing Builder engine."""
from contextlib import nullcontext
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import sys
import unittest

from gb_backend.database import builder_history as h
from gb_backend.database.derivative_identity import upstox_option_identity
from gb_backend.database.derivative_plans import wall_timestamp
from gb_backend.database.pg_index_minutes import EPOCH, SOURCE, UPSTOX_SOURCE
from gb_backend.database.reference_plans import session_row
from gb_backend.strategy.backtest_partition_input import plan_history_windows, read_partitioned_saved_history

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "builder"))
import algo_builder as gb


FIRST, LAST, TODAY = date(2026, 12, 7), date(2026, 12, 9), date(2026, 12, 10)
BODY = dict(instrument="N50", first=FIRST.isoformat(), last=LAST.isoformat())
DAYS = {FIRST + timedelta(days=i) for i in range(3)}
URL = "https://www.nseindia.com/market-data/holiday-calendar"


def make_contract(side, key=None):
    return upstox_option_identity(key or "NSE_FO|fixture_" + side, "N50",
                                  "2026-12-16", "100", side, 1, 5, "FIXTURE " + side)


class PartitionReadTests(unittest.TestCase):
    def setUp(self):
        self.connection = Mock()
        self.pool = SimpleNamespace(service="reader", transaction=Mock(
            return_value=nullcontext(self.connection)))
        self.contracts = [make_contract(side) for side in ("CE", "PE")]
        self.calendar = {}
        self.spot = {}
        self.options = {}
        for day in sorted(DAYS):
            stamp = day.isoformat()
            for segment in ("NSE_EQ", "NSE_FNO"):
                self.calendar[(segment, stamp)] = session_row(
                    segment, stamp, "open", URL, [("09:15", "15:30", URL)])
            opening = (day-EPOCH).days * 1440 + 555
            actual, _ = wall_timestamp(opening)
            self.spot[day] = []
            self.options[day] = []
            for i in range(375):
                # Non-constant closes across session boundary exercise
                # continuous source arrays; all rows are simulated fixtures.
                px = Decimal(100) + Decimal((i % 9) - 4) / 100
                self.spot[day].append(dict(minute=opening+i, open=px, high=px+1,
                                           low=px-1, close=px, volume=100))
                for contract in self.contracts:
                    cp = Decimal(50 if contract["option_type"] == "PE" else 100)
                    if i >= 7 and contract["option_type"] == "CE":
                        cp += Decimal(-50 if day == FIRST else 50)
                    self.options[day].append(dict(series_id=contract["series_id"], ts=actual+i*60,
                        trade_day=day, revision_epoch=0, open=cp, high=cp+1, low=cp-1,
                        close=cp, volume=1000, oi=1000, volume_zero_ambiguous=False,
                        oi_zero_ambiguous=False, batch_digest="e"*64))
            
    def spot_read(self, connection, scope, first, last, *, reviewed_days, excluded):
        self.assertIs(connection, self.connection)
        self.assertTrue(all(first <= d <= last for d in reviewed_days))
        for d in reviewed_days:
            excluded[d.isoformat()] = 2
        return [r for d in sorted(reviewed_days) for r in self.spot[d]]

    def option_read(self, connection, scope, first, last, *, reviewed_days, excluded, expiry_scope=None):
        self.assertIs(connection, self.connection)
        self.assertTrue(all(first<=day<=last for day in reviewed_days))
        # The global expiry horizon must not shrink with each partition.
        self.assertEqual(expiry_scope or (first,last),(FIRST,LAST))
        for d in reviewed_days:
            excluded[d.isoformat()] = 3
        return self.contracts, sorted(
            (r for d in reviewed_days for r in self.options[d]),
            key=lambda r:(r["series_id"], r["ts"], r["revision_epoch"]))

    def read(self, *, days=1, spot=None, options=None, monolithic=False):
        with patch("gb_backend.database.market_inspector.calendar_rows",
                   return_value=self.calendar) as cal, \
                patch.object(h, "_spot_rows", side_effect=spot or self.spot_read) as spr, \
                patch.object(h, "_option_rows", side_effect=options or self.option_read) as opr:
            if monolithic:
                result=h._automatic_history(self.pool, BODY, FIRST, LAST, TODAY)
            else:
                result=read_partitioned_saved_history(self.pool, BODY, today=TODAY,
                                                      partition_days=days)
            return result, (cal, spr, opr)

    def test_completed_two_year_partition_plan_has_no_missing_or_repeated_dates(self):
        body = dict(instrument="N50", first="2024-01-01", last="2025-12-31")
        windows = plan_history_windows(body, TODAY)
        self.assertEqual(len(windows), 24)
        self.assertEqual(windows[0][0], date(2024,1,1))
        self.assertEqual(windows[-1][-1], date(2025,12,31))
        self.assertEqual(sum((b-a).days+1 for a,b in windows), 731)
        self.assertTrue(all(b+timedelta(days=1)==c for (_,b),(c,_) in zip(windows,windows[1:])))
        for changed in (dict(first="2023-12-01"),dict(last=TODAY.isoformat()),
                        dict(last="2025-02-30"),dict(first="20240101"),dict(instrument="FAKE")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                plan_history_windows(dict(body, **changed), TODAY)
        with self.assertRaises(ValueError):
            plan_history_windows(body, TODAY, partition_days=32)

    def test_partitioned_data_and_receipt_equal_exact_monolithic_snapshot(self):
        (whole, receipt), _ = self.read(monolithic=True)
        for days in (1,2,3,31):
            with self.subTest(days=days):
                self.pool.transaction.reset_mock()
                self.connection.reset_mock()
                (split, evidence), (cal,spr,opr) = self.read(days=days)
                self.pool.transaction.assert_called_once_with()
                self.connection.exec_driver_sql.assert_called_once_with(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                cal.assert_called_once_with(self.connection, BODY["first"], BODY["last"])
                self.assertIsNotNone(split)
                self.assertEqual(split, whole)
                self.assertEqual(evidence, receipt)
                self.assertEqual(evidence["dataset_sha256"], receipt["dataset_sha256"])
                self.assertFalse(evidence["coverage_verified"] or evidence["execution_eligible"])
                self.assertEqual(evidence["excluded_outside_reviewed_session"],
                                 {d.isoformat():3 for d in DAYS})
                self.assertEqual(evidence["excluded_spot_outside_reviewed_session"],
                                 {d.isoformat():2 for d in DAYS})
                self.assertTrue(all(len(z.kwargs["reviewed_days"]) <= days
                                    for z in opr.call_args_list))
        # Same canonical underlying Data object contents; evaluate one
        # uninterrupted engine run on each whole interval (not one per day).
        raw = dict(general=dict(chart="spot",tf=1,win_from="09:15",win_to="09:23",
                     sqoff="09:24",capital=1000,lots=2,size_mode="compound",max_lots=10,
                     slip=0,brokerage=0,charges_pct=0,**{"from":BODY["first"],"to":BODY["last"]}),
                   ind={},cases=[dict(on=True,name="Basket",trigger="time",
                     entry_time="09:20",time_stop=2,basket={},legs=[
                     dict(action="BUY",opt=side,strike=dict(mode="offset",off=0),
                          sl=dict(mode="none"),tp=dict(mode="none")) for side in ("CE","PE")])])
        with patch.object(gb,"BASE_TF",1), patch.object(gb,"SRC_CACHE",{}), \
                patch.object(gb,"ADV_CACHE",{}):
            d1=h.builder_input(whole,gb)
            d2=h.builder_input(split,gb)
            a=gb.clean(gb.backtest(d1,raw))
            b=gb.clean(gb.backtest(d2,raw))
            self.assertEqual(a,b)
            self.assertEqual(len(b["trades"]),3)
            self.assertFalse(any(t["open"] for t in b["trades"]))
            # First loss affects future whole-lot compound sizing. A separate
            # daily run would not retain this exact inter-session history.
            self.assertNotEqual(b["trades"][0]["lots"],b["trades"][1]["lots"])

    def test_owned_receipt_reuses_private_lists_and_preserves_exact_raw_evidence(self):
        from copy import deepcopy
        from gb_backend.database.reference_plans import canonical
        scope=dict(BODY,spot_source=UPSTOX_SOURCE,option_archive="upstox_option")
        spot=[dict(r) for r in self.spot[FIRST][:4]]
        options=[dict(r) for r in self.options[FIRST][:4]]
        # Include raw count precision limits and unknowns in the same input;
        # both default and consuming callers must keep the exact receipt.
        spot[0]["volume"]=None
        options[0]["volume"]=None
        options[1]["oi"]=None
        options[2]["volume"]=2**53+1
        options[3]["oi_zero_ambiguous"]=True
        before_spot,before_options=deepcopy(spot),deepcopy(options)
        refs=list(spot)+list(options)
        expected=h._dataset_receipt(scope,spot,self.contracts,options,reviewed_open_dates=[FIRST.isoformat()])
        self.assertEqual((spot,options),(before_spot,before_options))
        self.assertIsNot(expected[0]["spot"],spot)
        self.assertIsNot(expected[0]["options"],options)
        # Consuming is explicit; only the new result and this private list
        # share references. No externally held raw row is mutated.
        data,receipt=h._dataset_receipt(scope,spot,self.contracts,options,consume_rows=True,
                                        reviewed_open_dates=[FIRST.isoformat()])
        self.assertIs(data["spot"],spot)
        self.assertIs(data["options"],options)
        self.assertEqual((data,receipt),expected)
        self.assertEqual(canonical(data),canonical(expected[0]))
        self.assertEqual(canonical(receipt),canonical(expected[1]))
        self.assertEqual(refs,before_spot+before_options)
        self.assertEqual(receipt["option_volume_precision_limited"],1)
        self.assertEqual(receipt["option_oi_unknown"],2)

    def test_partition_reader_consumes_only_its_own_accumulations(self):
        from copy import deepcopy
        before_spot,before_options=deepcopy(self.spot),deepcopy(self.options)
        with patch.object(h,"_dataset_receipt",wraps=h._dataset_receipt) as finalize:
            (data,receipt),_=self.read(days=1)
        finalize.assert_called_once()
        self.assertIs(finalize.call_args.kwargs.get("consume_rows"),True)
        self.assertIs(data["spot"],finalize.call_args.args[1])
        self.assertIs(data["options"],finalize.call_args.args[3])
        self.assertEqual((self.spot,self.options),(before_spot,before_options))
        self.assertEqual(receipt["state"],"stored_history")
        self.assertIsInstance(data["options"][0]["trade_day"],str)
        self.assertIsInstance(self.options[FIRST][0]["trade_day"],date)

    def test_central_eligibility_releases_preliminary_rows_before_fresh_proof(self):
        import weakref

        # Track the actual lifetime of the preliminary read, including the
        # final loop row. The separate proof can reread the same retained
        # evidence but must not keep the first raw collection alive.
        class TrackedList(list):
            pass

        class TrackedRow(dict):
            pass

        references=[]
        def option_read(c,scope,first,last,*,reviewed_days,excluded=None,expiry_scope=None,eligibility_counts=False):
            cs,rows=self.option_read(c,scope,first,last,reviewed_days=reviewed_days,
                                     excluded={} if excluded is None else excluded,expiry_scope=expiry_scope)
            if excluded is not None:return cs,rows
            cs=TrackedList(TrackedRow(r) for r in cs)
            rows=TrackedList(TrackedRow(r) for r in rows)
            references.extend(weakref.ref(v) for v in [cs,rows,*cs,*rows])
            if eligibility_counts:
                counted={}
                for row in rows:
                    key=(row["trade_day"],row["series_id"])
                    counted[key]=counted.get(key,0)+1
                return cs,counted
            return cs,rows

        def spot_read(c,scope,first,last,*,reviewed_days,excluded=None):
            return self.spot_read(c,scope,first,last,reviewed_days=reviewed_days,
                                  excluded={} if excluded is None else excluded)

        raw=dict(general=dict(chart="spot",tf=1,win_from="09:15",win_to="09:23",
                 sqoff="09:24",capital=20000,lots=2,size_mode="fixed",max_lots=10,
                 slip=0,brokerage=0,charges_pct=0,**{"from":BODY["first"],"to":BODY["last"]}),
                 ind={},cases=[dict(on=True,name="Basket",trigger="time",entry_time="09:20",
                 time_stop=2,basket={},legs=[dict(action="BUY",opt=side,strike=dict(mode="offset",off=0),
                    sl=dict(mode="none"),tp=dict(mode="none")) for side in ("CE","PE")])])
        saved=dict(strategy_id="saved-fixture",snapshot_hash="a"*64,instrument="N50",settings=raw)
        original=h.run_saved_backtest
        def proof(*args,**kwargs):
            self.assertTrue(references)
            self.assertEqual(sum(ref() is not None for ref in references),0,
                             "preliminary option evidence retained during fresh proof")
            return original(*args,**kwargs)

        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=self.calendar), \
             patch.object(h,"_spot_rows",side_effect=spot_read), \
             patch.object(h,"_option_rows",side_effect=option_read), \
             patch.object(h,"run_saved_backtest",side_effect=proof) as run:
            preview=h.saved_backtest_availability(self.pool,saved,today=TODAY,archive_end=BODY["last"])
            self.assertEqual(preview["state"],"verified")
            self.assertEqual(preview["max_days"],3)
            complete=h.saved_backtest_availability(self.pool,saved,today=TODAY,archive_end=BODY["last"],
                         full_window_request=(3,preview["coverage_token"]))
            candidate=complete.pop("_full_window_candidate")
            self.assertEqual(complete,preview)
            self.assertEqual(candidate["dataset"]["dataset_sha256"],preview["dataset_sha256"])
            self.assertEqual(len(candidate["result"]["trades"]),3)
            self.assertEqual(len(candidate["_completed_charts"]),6)
            self.assertTrue(all(chart.get("spot") and chart.get("prem") for chart in candidate["_completed_charts"].values()))
            self.assertEqual(run.call_count,2)

    def test_saved_route_partitions_31_day_window_and_keeps_exact_whole_receipt(self):
        early=FIRST-timedelta(days=28)
        long_body=dict(BODY,first=early.isoformat())
        open_days={early,*DAYS}
        for i in range(28):
            day=early+timedelta(days=i)
            stamp=day.isoformat()
            for seg in ("NSE_EQ","NSE_FNO"):
                self.calendar[(seg,stamp)]=session_row(seg,stamp,
                    "open" if day==early else "closed",URL,
                    [("09:15","15:30",URL)] if day==early else [])
        self.spot[early]=[dict(r,minute=r["minute"]-28*1440) for r in self.spot[FIRST]]
        self.options[early]=[dict(r,ts=r["ts"]-28*86400,trade_day=early)
                             for r in self.options[FIRST]]
        def options(c,scope,first,last,*,reviewed_days,excluded,expiry_scope=None):
            self.assertIs(c,self.connection)
            self.assertEqual(expiry_scope or (first,last),(early,LAST))
            for day in reviewed_days:
                excluded[day.isoformat()]=3
            return self.contracts,sorted(
                (r for day in reviewed_days for r in self.options[day]),
                key=lambda r:(r["series_id"],r["ts"],r["revision_epoch"]))
        # Independent whole-window canonical reference, not a second call to
        # the segmented helper. Include closed days' calendar witnesses.
        from gb_backend.market_data.chart_sessions import reviewed_calendar_day
        scope=dict(long_body,spot_source=UPSTOX_SOURCE,option_archive="upstox_option")
        expected=h._dataset_receipt(scope,
            [r for day in sorted(open_days) for r in self.spot[day]],
            sorted(self.contracts,key=lambda c:(c["expiry"],c["option_type"],Decimal(c["strike"]),c["series_id"])),
            sorted((r for day in open_days for r in self.options[day]),
                key=lambda r:(r["series_id"],r["ts"],r["revision_epoch"])),
            calendar_verified=True,source_policy="one_complete_spot_archive",
            reviewed_open_dates=sorted(d.isoformat() for d in open_days),
            calendar_evidence={
                day.isoformat():[reviewed_calendar_day(self.calendar,seg,day.isoformat()).get("evidence_digest")
                                 for seg in ("NSE_EQ","NSE_FNO")]
                for day in (early+timedelta(days=i) for i in range(31))},
            reviewed_spot_minutes=len(open_days)*375,
            excluded_outside_reviewed_session={d.isoformat():3 for d in open_days},
            excluded_spot_outside_reviewed_session={d.isoformat():2 for d in open_days},
            gaps=[])
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=self.calendar) as cal, \
                patch.object(h,"_spot_rows",side_effect=self.spot_read) as spr, \
                patch.object(h,"_option_rows",side_effect=options) as opr:
            actual=h._automatic_history(self.pool,long_body,early,LAST,TODAY)
            self.assertEqual(actual,expected)
            self.pool.transaction.assert_called_once_with()
            self.connection.exec_driver_sql.assert_called_once_with(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cal.assert_called_once_with(self.connection,long_body["first"],long_body["last"])
            self.assertEqual([x.args[2:] for x in spr.call_args_list],
                             [(early,FIRST-timedelta(days=1)),(FIRST,LAST)])
            self.assertEqual([x.args[2:] for x in opr.call_args_list],
                             [(early,FIRST-timedelta(days=1)),(FIRST,LAST)])
            self.assertTrue(all(x.kwargs["expiry_scope"]==(early,LAST)
                                for x in opr.call_args_list))
            # The actual saved Backtest entry point consumes the same dataset
            # and calls the existing engine once, over the full chronology.
            raw=dict(general=dict(chart="spot",tf=1,win_from="09:15",win_to="09:23",
                     sqoff="09:24",capital=20000,lots=2,size_mode="fixed",max_lots=10,
                     slip=0,brokerage=0,charges_pct=0,**{"from":long_body["first"],"to":long_body["last"]}),
                     ind={},cases=[dict(on=True,name="Basket",trigger="time",
                     entry_time="09:20",time_stop=2,basket={},legs=[
                     dict(action="BUY",opt=side,strike=dict(mode="offset",off=0),
                          sl=dict(mode="none"),tp=dict(mode="none")) for side in ("CE","PE")])])
            saved=dict(strategy_id="saved-fixture",snapshot_hash="fixture-hash",instrument="N50",settings=raw)
            with patch.object(gb,"backtest",wraps=gb.backtest) as run:
                out=h.run_saved_backtest(self.pool,saved,long_body,today=TODAY)
            self.assertTrue(out["backtest_performed"],out["dataset"])
            self.assertEqual(out["dataset"],expected[1])
            self.assertEqual(len(out["result"]["trades"]),len(open_days))
            self.assertFalse(out["live_orders_enabled"])
            run.assert_called_once()
            self.assertEqual(opr.call_count,4)
        # Neither private nor automatic public path can use the helper
        # to expand the route cap.
        with self.assertRaisesRegex(ValueError,"1 to 31 calendar days"):
            h.run_saved_backtest(self.pool,saved,dict(long_body,first=(early-timedelta(days=1)).isoformat()),
                                 today=TODAY)

    def test_legacy_unavailable_receipt_shape_remains_exact(self):
        keys={"scope","state","gaps","source_policy","spot_rows","option_rows",
              "coverage_verified","calendar_verified","live","execution_eligible"}
        removed=self.calendar.pop(("NSE_EQ",LAST.isoformat()))
        (data,receipt),_=self.read(monolithic=True)
        self.assertIsNone(data)
        self.assertEqual(set(receipt),keys)
        self.assertEqual(receipt["state"],"history_unavailable")
        self.assertEqual(receipt["gaps"],[dict(date=LAST.isoformat(),reason="reviewed_calendar_unavailable")])
        self.calendar[("NSE_EQ",LAST.isoformat())]=removed
        for day in DAYS:
            for seg in ("NSE_EQ","NSE_FNO"):
                self.calendar[(seg,day.isoformat())]=session_row(seg,day.isoformat(),"closed",URL,[])
        (data,receipt),(_,spr,opr)=self.read(monolithic=True)
        self.assertIsNone(data)
        self.assertEqual(set(receipt),keys)
        self.assertEqual(receipt["state"],"no_reviewed_open_sessions")
        spr.assert_not_called()
        opr.assert_not_called()

    def test_missing_options_report_all_partitions_and_invalid_later_wins(self):
        self.options[FIRST]=[]
        self.options[LAST]=[]
        (data,receipt),_=self.read(days=1)
        self.assertIsNone(data)
        self.assertEqual(receipt["gaps"],
            [dict(date=d.isoformat(),reason="missing_exact_archived_options") for d in (FIRST,LAST)])
        def invalid(c,scope,a,b,**kw):
            if LAST in kw["reviewed_days"]:
                raise ValueError("invalid archive evidence")
            return self.option_read(c,scope,a,b,**kw)
        (data,receipt),_=self.read(days=1,options=invalid)
        self.assertIsNone(data)
        self.assertEqual(receipt["gaps"],
            [dict(date=d.isoformat(),reason="unsupported_archived_option_evidence") for d in sorted(DAYS)])

    def test_actual_reader_binds_local_observations_and_global_expiry_horizon(self):
        from gb_backend.database.derivative_plans import epoch_bounds
        contract=self.contracts[0]
        rows=[r for r in self.options[FIRST] if r["series_id"]==contract["series_id"]]
        # SQL transport is mocked in this offline guard; the corresponding
        # real disposable PostgreSQL test runs the same reader without mocks.
        q1=SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:[contract]))
        q2=Mock()
        q2.mappings.return_value.yield_per.return_value=iter(rows)
        scope=dict(BODY,spot_source=SOURCE,option_archive="upstox_option")
        with patch.object(h,"q",side_effect=[q1,q2]) as query, \
                patch.object(h,"series_row",side_effect=lambda x:x):
            contracts, observations=h._option_rows(self.connection,scope,FIRST,FIRST,
                reviewed_days={FIRST},expiry_scope=(FIRST,LAST))
        self.assertEqual(contracts,[contract])
        self.assertEqual(observations,rows)
        self.assertEqual(query.call_count,2)
        for call in query.call_args_list:
            lo,hi=epoch_bounds(FIRST,FIRST)
            self.assertEqual((call.kwargs["lo"],call.kwargs["hi"]),(lo,hi))
            self.assertEqual(call.kwargs["reviewed_days"],[FIRST])
        self.assertEqual(query.call_args_list[0].kwargs["first"],FIRST)
        self.assertEqual(query.call_args_list[0].kwargs["expiry_limit"],LAST+timedelta(days=45))
        self.assertEqual(query.call_args_list[0].kwargs["cap"],h.MAX_CONTRACTS+1)
        self.assertEqual(query.call_args_list[1].kwargs["cap"],h.MAX_OPTION_ROWS+1)
        self.assertEqual(query.call_args_list[1].kwargs["_option_stream_rows"],2048)
        self.assertNotIn("_option_stream_rows",query.call_args_list[0].kwargs)
        q2.mappings.return_value.yield_per.assert_called_once_with(2048)
        q2.mappings.return_value.all.assert_not_called()
        q2.close.assert_called_once_with()
        for horizon in ((FIRST+timedelta(days=1),LAST),(FIRST,FIRST-timedelta(days=1)),
                        (FIRST,FIRST+timedelta(days=732)),(FIRST,LAST-timedelta(days=1)),[FIRST,LAST]):
            with self.subTest(horizon=horizon), patch.object(h,"q") as query:
                with self.assertRaisesRegex(ValueError,"invalid partition expiry horizon"):
                    h._option_rows(self.connection,scope,FIRST,FIRST,
                        reviewed_days={FIRST},expiry_scope=horizon)
                query.assert_not_called()
        with patch.object(h,"q") as query, self.assertRaisesRegex(ValueError,"invalid partition expiry horizon"):
            h._option_rows(self.connection,scope,FIRST,LAST,reviewed_days={FIRST},
                expiry_scope=(FIRST,LAST),exact_keys=[(LAST,"CE",Decimal("100"))])
        query.assert_not_called()

    def test_central_option_stream_statement_and_errors_match_legacy_raw_reader(self):
        contract=self.contracts[0]
        base=[r for r in self.options[FIRST] if r["series_id"]==contract["series_id"]]
        outside=dict(base[-1],ts=base[-1]["ts"]+60)
        scope=dict(BODY,last=FIRST.isoformat(),spot_source=SOURCE,option_archive="upstox_option")

        class Result:
            def __init__(self,factory):
                self.factory=factory
                self.all_calls=0
                self.batches=[]
                self.closed=0

            def mappings(self):return self
            def all(self):
                self.all_calls+=1
                return list(self.factory())
            def yield_per(self,n):
                self.batches.append(n)
                return self
            def __iter__(self):return iter(self.factory())
            def close(self):self.closed+=1

        def run(factory,stream,cap=10,counts=False):
            c=Mock()
            source=Result(factory)
            c.execute.side_effect=[Result(lambda:iter([contract])),source]
            excluded={}
            with patch.object(h,"series_row",side_effect=lambda row:row),patch.object(h,"MAX_OPTION_ROWS",cap):
                try:
                    out=h._option_rows(c,scope,FIRST,FIRST,reviewed_days={FIRST},excluded=excluded,
                        **({"expiry_scope":(FIRST,FIRST)} if stream else {}),
                        **({"eligibility_counts":True} if counts else {}))
                except (ValueError,OSError) as exc:out=(type(exc),str(exc))
            self.assertEqual(c.execute.call_count,2)
            calls=c.execute.call_args_list
            statements=[(str(call.args[0]),call.args[1]) for call in calls]
            self.assertEqual(calls[0].args[0].get_execution_options(),{})
            self.assertEqual(calls[1].args[0].get_execution_options(),{"yield_per":2048} if stream else {})
            self.assertNotIn("_option_stream_rows",calls[1].args[1])
            self.assertEqual(calls[1].args[1]["cap"],cap+1)
            if stream:
                self.assertEqual((source.all_calls,source.batches,source.closed),(0,[2048],1))
            else:
                self.assertEqual((source.all_calls,source.batches,source.closed),(1,[],0))
            return out,excluded,statements

        bad=dict(base[1],revision_epoch=1)
        bad_after_outside=dict(outside,ts=outside["ts"]+60,revision_epoch=1)
        def transport_error():
            yield outside
            raise OSError("fixture cursor interruption")
        for name,factory,cap,error,count in (
            ("success",lambda:iter([base[0],outside]),10,None,1),
            ("invalid",lambda:iter([base[0],bad]),10,"unsupported exact archived option observation",0),
            ("duplicate",lambda:iter([base[0],base[0]]),10,"unsupported exact archived option observation",0),
            ("invalid after exclusion",lambda:iter([outside,bad_after_outside]),10,"unsupported exact archived option observation",1),
            ("overflow before validation",lambda:iter([bad,base[0]]),1,"historical option candle budget exceeded",0),
            ("overflow includes excluded",lambda:iter([base[0],outside]),1,"historical option candle budget exceeded",0),
            ("transport failure",transport_error,10,"fixture cursor interruption",0),
        ):
            with self.subTest(name=name):
                legacy=run(factory,False,cap)
                streamed=run(factory,True,cap)
                self.assertEqual(streamed,legacy)
                self.assertEqual(streamed[1].get(FIRST.isoformat(),0),count)
                counted=run(factory,True,cap,counts=True)
                self.assertEqual(counted[1:],legacy[1:])
                if error:
                    self.assertEqual(streamed[0][1],error)
                    self.assertEqual(counted[0],legacy[0])
                else:
                    self.assertEqual(streamed[0],([contract],[base[0]]))
                    self.assertEqual(counted[0],([contract],{(FIRST,contract["series_id"]):1}))

        # This internal mode cannot silently summarize manual/raw or a
        # partial horizon with different expiry identity.
        with patch.object(h,"q") as query:
            for kw in ({},{"expiry_scope":(FIRST,FIRST),"reviewed_days":None},
                       {"expiry_scope":(FIRST,LAST),"reviewed_days":{FIRST}}):
                with self.subTest(kw=kw),self.assertRaisesRegex(ValueError,"invalid central eligibility count scope"):
                    h._option_rows(self.connection,scope,FIRST,FIRST,eligibility_counts=True,**kw)
            query.assert_not_called()
            contracts,counts=h._option_rows(self.connection,scope,FIRST,FIRST,
                eligibility_counts=True,expiry_scope=(FIRST,FIRST),reviewed_days=set())
            self.assertEqual((contracts,counts),([],{}))
            query.assert_not_called()

    def test_central_eligibility_counts_keep_exact_contract_right_and_session(self):
        ce,pe=self.contracts
        another_pe=upstox_option_identity("NSE_FO|fixture_PE_other","N50",
                                         pe["expiry"],"105","PE",1,5,"FIXTURE PE OTHER")
        all_contracts=[ce,pe,another_pe]
        raw=[]
        for day in sorted(DAYS):
            part=self.options[day]
            pe_rows=[r for r in part if r["series_id"]==pe["series_id"]]
            # 374 observations of one PE + 1 of a different strike do not
            # establish any fully covered PE contract on that day.
            raw.extend(r for r in part if r is not pe_rows[-1])
            raw.append(dict(pe_rows[-1],series_id=another_pe["series_id"]))
        raw.sort(key=lambda r:(r["series_id"],r["ts"],r["revision_epoch"]))
        q1=SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:all_contracts))
        q2=Mock()
        q2.mappings.return_value.all.return_value=raw
        q2.mappings.return_value.yield_per.return_value=iter(raw)
        saved=dict(strategy_id="saved-fixture",snapshot_hash="a"*64,instrument="N50",
            settings=dict(general={"from":BODY["first"],"to":BODY["last"]},cases=[
                dict(on=True,legs=[dict(opt="CE"),dict(opt="PE")])]))
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=self.calendar), \
             patch.object(h,"q",side_effect=[q1,q2]),patch.object(h,"series_row",side_effect=lambda x:x), \
             patch.object(h,"_spot_rows") as spot,patch.object(h,"run_saved_backtest") as proof:
            coverage=h.saved_backtest_availability(self.pool,saved,today=TODAY,archive_end=BODY["last"])
        self.assertEqual(coverage["reason"],"no_complete_exact_option_archive_in_checked_window")
        self.assertIsNone(coverage["coverage_token"])
        self.assertEqual(coverage["covered_dates"],[])
        spot.assert_not_called()
        proof.assert_not_called()
        q2.mappings.return_value.yield_per.assert_called_once_with(2048)
        q2.mappings.return_value.all.assert_not_called()
        q2.close.assert_called_once_with()

    def test_two_partial_sources_never_form_a_complete_window(self):
        def partial(c, scope, a, b, **kw):
            part=self.spot_read(c,scope,a,b,**kw)
            days=kw["reviewed_days"]
            if ((scope["spot_source"]==UPSTOX_SOURCE and FIRST not in days)
                    or (scope["spot_source"]==SOURCE and FIRST in days)):
                return []
            return part
        (data,receipt), (_,_,opr) = self.read(spot=partial)
        self.assertIsNone(data)
        self.assertEqual(receipt["state"],"history_unavailable")
        self.assertTrue(receipt["gaps"])
        self.assertIsNone(receipt["scope"]["spot_source"])
        opr.assert_not_called()

    def test_complete_fallback_source_applies_to_whole_window(self):
        def partial_primary(c,scope,a,b,**kw):
            part=self.spot_read(c,scope,a,b,**kw)
            if scope["spot_source"]==UPSTOX_SOURCE and FIRST not in kw["reviewed_days"]:
                return part[1:]
            return part
        (data,receipt), _ = self.read(spot=partial_primary)
        self.assertIsNotNone(data)
        self.assertEqual(receipt["scope"]["spot_source"],SOURCE)
        self.assertEqual(receipt["spot_rows"],1125)

    def test_aggregate_option_limit_counts_rows_and_excluded_minutes(self):
        # Each daily partition fits (750 + 3 rows) but the total does not.
        with patch.object(h,"MAX_OPTION_ROWS",1505):
            (data,receipt), (_,_,opr) = self.read()
        self.assertIsNone(data)
        self.assertEqual(receipt["reason"],"partition_aggregate_option_budget_exceeded")
        self.assertEqual(opr.call_count,2)
        self.assertEqual(receipt["option_rows"],0)

    def test_internal_long_profile_preserves_receipt_model_and_legacy_limits(self):
        from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
        def direct(c,scope,a,b,*,reviewed_days,excluded,expiry_scope,typed_consumer):
            contracts,rows=self.option_read(c,scope,a,b,reviewed_days=reviewed_days,
                                           excluded=excluded,expiry_scope=expiry_scope)
            # Exact local SQL cap is independent of the internal profile.
            self.assertLessEqual(len(rows)+sum(excluded.values()),h.MAX_OPTION_ROWS)
            self.assertLessEqual(len(contracts),h.MAX_CONTRACTS)
            return contracts,typed_consumer(contracts,iter(rows))
        (whole,expected),_=self.read(monolithic=True)
        policy=LongInputPolicy(3,1,2259,2,4*1024*1024,1024*1024,1125)
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=self.calendar),\
                patch.object(h,"_spot_rows",side_effect=self.spot_read),\
                patch.object(h,"_option_rows",side_effect=direct) as query,\
                patch.object(h,"MAX_OPTION_ROWS",1505):
            def read(**kw):
                return read_partitioned_saved_history(self.pool,BODY,today=TODAY,
                        partition_days=1,typed_source=True,experimental_stream_typed=True,**kw)
            missing,rejected=read()
            self.assertIsNone(missing)
            self.assertEqual(rejected["reason"],"partition_aggregate_option_budget_exceeded")
            query.reset_mock()
            data,receipt=read(long_policy=policy)
            self.assertEqual(query.call_count,3)
            self.assertEqual(receipt,expected)
            compact=h.builder_input(data,gb,compressed_prices=True,typed_series=data["_typed_series"])
            eager=h.builder_input(whole,gb)
            self.assertEqual(gb.replay_dataset_digest(compact),gb.replay_dataset_digest(eager))
            self.assertEqual(data["_typed_series"].storage_info()["remaining_typed_payload_bytes"],0)
            low=LongInputPolicy(3,1,2258,2,4*1024*1024,1024*1024,1125)
            denied,evidence=read(long_policy=low)
            self.assertIsNone(denied)
            self.assertEqual(evidence["reason"],"partition_aggregate_option_budget_exceeded")
            fewer=LongInputPolicy(3,1,2259,1,4*1024*1024,1024*1024,1125)
            denied,evidence=read(long_policy=fewer)
            self.assertIsNone(denied)
            self.assertEqual(evidence["reason"],"partition_aggregate_contract_budget_exceeded")
            narrow=LongInputPolicy(2,1,2259,2,4*1024*1024,1024*1024,1125)
            query.reset_mock()
            with self.assertRaises(ValueError):read(long_policy=narrow)
            query.assert_not_called()
        for options in (dict(typed_source=False,experimental_stream_typed=False),
                        dict(typed_source=True,experimental_stream_typed=False),
                        dict(typed_source=True,experimental_stream_typed=True,partition_days=2)):
            with self.subTest(options=options),self.assertRaises(ValueError):
                read_partitioned_saved_history(self.pool,BODY,today=TODAY,long_policy=policy,**options)
        for bad in (False,0,733):
            with self.assertRaises(ValueError):
                LongInputPolicy(bad,1,2259,2,4*1024*1024,1024*1024,1125)

    def test_duplicate_option_tuple_across_partitions_is_not_stitched(self):
        def conflict(c,scope,a,b,**kw):
            contracts, rows=self.option_read(c,scope,a,b,**kw)
            if FIRST in kw["reviewed_days"]:
                return contracts,rows
            changed=make_contract("CE","NSE_FO|different_key")
            original=self.contracts[0]["series_id"]
            rows=[dict(r,series_id=changed["series_id"]) if r["series_id"]==original else r for r in rows]
            return [changed, self.contracts[1]],sorted(rows,key=lambda r:(r["series_id"],r["ts"]))
        (data,receipt), _ = self.read(options=conflict)
        self.assertIsNone(data)
        self.assertTrue(any(g["reason"]=="unsupported_archived_option_evidence" for g in receipt["gaps"]))

    def test_unknown_calendar_and_missing_option_day_never_pass(self):
        removed=self.calendar.pop(("NSE_EQ",LAST.isoformat()))
        (data,receipt),(_,spr,opr)=self.read()
        self.assertIsNone(data)
        self.assertEqual(receipt["reason"],"calendar_unavailable")
        spr.assert_not_called();opr.assert_not_called()
        self.calendar[("NSE_EQ",LAST.isoformat())]=removed
        self.options[LAST]=[]
        (data,receipt),_=self.read()
        self.assertIsNone(data)
        self.assertEqual(receipt["gaps"],[dict(date=LAST.isoformat(),reason="missing_exact_archived_options")])

    def test_closed_only_partition_does_not_read_archive_or_break_whole_digest(self):
        mid=FIRST+timedelta(days=1)
        for segment in ("NSE_EQ","NSE_FNO"):
            self.calendar[(segment,mid.isoformat())]=session_row(segment,mid.isoformat(),"closed",URL,[])
        (whole, monolithic),_=self.read(monolithic=True)
        (split, evidence),(_,spr,opr)=self.read()
        self.assertEqual(whole,split)
        self.assertEqual(evidence,monolithic)
        self.assertNotIn(mid.isoformat(),evidence["reviewed_open_dates"])
        self.assertEqual(spr.call_count,2)
        self.assertEqual(opr.call_count,2)


if __name__ == "__main__":
    unittest.main()
