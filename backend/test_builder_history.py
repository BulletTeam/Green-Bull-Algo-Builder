"""Offline validation of the canonical Builder history input contract."""
from datetime import date
from pathlib import Path
import sys
import unittest

from gb_backend.database import builder_history as h
from gb_backend.database.derivative_plans import wall_timestamp
from gb_backend.database.pg_index_minutes import SOURCE,EPOCH

TODAY=date(2026,12,6)
FIRST="2026-11-26"
LAST="2026-11-27"
BASE=dict(instrument="N50",first=FIRST,last=LAST,spot_source=SOURCE,option_archive="upstox_option")
BUILDER=str(Path(__file__).resolve().parents[1]/"builder")
if BUILDER not in sys.path:sys.path.insert(0,BUILDER)
import algo_builder as gb


class BuilderHistoryTests(unittest.TestCase):
    def test_quant_lab_home_prices_are_bounded_stored_values_not_live_quotes(self):
        from contextlib import nullcontext
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        c=Mock()
        pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(c))
        # 04:00Z = 09:30 India; the 09:30 bar is not yet complete.
        clock=datetime(2026,12,10,4,0,30,tzinfo=timezone.utc)
        at=(date(2026,12,10)-EPOCH).days*1440+569
        c.execute.return_value.mappings.return_value.all.return_value=[
            dict(instrument="N50",first_minute=at-1,samples=[dict(minute=at-1,close="26000.00000000"),
                                                              dict(minute=at,close="26010.25000000")]),
            dict(instrument="FIN",first_minute=None,samples=[])]
        spot=h.quant_lab_spot_inventory(pool,now=clock)
        query, params=c.execute.call_args.args
        self.assertEqual(params["before"],at+1)
        self.assertEqual(params["provider"],h.UPSTOX_SOURCE)
        self.assertIn("minute<:before", str(query))
        self.assertIn("ORDER BY minute DESC LIMIT 24", str(query))
        self.assertEqual(spot[0]["last_observation"],
                         {"at":"2026-12-10T09:29:00+05:30","close":"26010.25000000"})
        self.assertEqual(len(spot[0]["recent_observations"]),2)
        self.assertEqual(spot[0]["state"],"stored")
        self.assertFalse(spot[0]["coverage_verified"])
        self.assertFalse(spot[0]["live"])
        self.assertIsNone(spot[1]["last_observation"])
        self.assertEqual(spot[1]["recent_observations"],[])
        self.assertEqual(spot[1]["state"],"unavailable")
        with self.assertRaises(ValueError):
            h.quant_lab_spot_inventory(SimpleNamespace(service="writer"),now=clock)

    def test_market_breadth_uses_exact_source_dates_and_does_not_count_missing_as_flat(self):
        from contextlib import nullcontext
        from datetime import datetime, timezone
        from decimal import Decimal
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from gb_backend.database.reference_plans import session_row
        url="https://www.nseindia.com/market-data/holiday-calendar"
        dates=("2026-01-05","2026-01-06")
        clock=datetime(2026,1,7,5,tzinfo=timezone.utc)
        calendar={("NSE_EQ",d):dict(session_row("NSE_EQ",d,"open",url,[("09:15","15:30",url)]),
            source_review=dict(fetched_at="2026-01-03T01:00:00+00:00",valid_from=dates[0],valid_through=dates[1]))
            for d in dates}
        c=Mock()
        p=SimpleNamespace(service="reader",transaction=lambda:nullcontext(c))
        cohort=Mock();cohort.scalar_one.return_value=date(2026,1,6)
        values=Mock();values.mappings.return_value.all.return_value=[
            dict(symbol="UP",previous=Decimal("10"),latest=Decimal("12")),
            dict(symbol="DOWN",previous=Decimal("10"),latest=Decimal("8")),
            dict(symbol="FLAT",previous=Decimal("10"),latest=Decimal("10")),
            dict(symbol="MISSING",previous=None,latest=Decimal("10"))]
        with patch.object(h,"quant_lab_spot_inventory",return_value=[]), \
                patch("gb_backend.database.market_inspector.calendar_rows",return_value=calendar) as dates_read, \
                patch.object(h,"q",side_effect=[cohort,values]) as reads:
            out=h.quant_market_intelligence(p,now=clock)
        b=out["breadth"]
        self.assertEqual(b["state"],"observed_sample")
        self.assertEqual([b[k] for k in ("catalog_count","matched","advancing","declining","unchanged","missing")],[4,3,1,1,1,1])
        self.assertEqual(b["leaders"],[dict(symbol="UP",change_pct="20.0000")])
        self.assertEqual(b["laggards"],[dict(symbol="DOWN",change_pct="-20.0000")])
        self.assertFalse(out["live"])
        query=reads.call_args.args[1]
        self.assertIn("provider='yahoo'",query)
        self.assertIn("o.observed_at<=:stamp",query)
        self.assertEqual(reads.call_args.kwargs["prior"],date(2026,1,5))
        self.assertEqual(dates_read.call_args.args[2],"2026-01-06")
        with patch.object(h,"quant_lab_spot_inventory",return_value=[]), \
                patch("gb_backend.database.market_inspector.calendar_rows",return_value={}), \
                patch.object(h,"q") as reads:
            self.assertEqual(h.quant_market_intelligence(p,now=clock)["breadth"]["state"],"calendar_unavailable")
            reads.assert_not_called()

    def test_scope_requires_exact_sources_and_completed_bounded_window(self):
        self.assertEqual(h.request_scope(BASE,today=TODAY)[0],BASE)
        for changes in (dict(instrument="FAKE"),dict(option_archive="dhan"),
                        dict(spot_source=None),dict(last=TODAY.isoformat()),
                        dict(first="2025-01-01"),dict(first="2026-11-28"),
                        dict(account_id="private")):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    h.request_scope(dict(BASE,**changes),today=TODAY)

    def test_explicit_cutoff_uses_its_own_completed_archive_window(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(Mock()))
        saved=dict(strategy_id="id",snapshot_hash="x",instrument="BN",settings=dict(general={},cases=[]))
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value={}) as read:
            out=h.saved_backtest_availability(pool,saved,today=date(2026,12,14),archive_end="2022-03-04")
        self.assertEqual(out["archive_end"],"2022-03-04")
        self.assertEqual(out["checked_first"],"2022-02-02")
        self.assertEqual(out["checked_last"],"2022-03-04")
        self.assertEqual(out["state"],"unavailable")
        self.assertIsNone(out["coverage_token"])
        self.assertEqual(read.call_args.args[1:],("2022-02-02","2022-03-04"))

    def test_uncompleted_or_outside_saved_cutoffs_cannot_query_market(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        pool=SimpleNamespace(service="reader",transaction=Mock())
        saved=dict(strategy_id="id",snapshot_hash="x",instrument="BN",
                   settings=dict(general=dict({"from":"2022-01-03","to":"2022-12-30"}),cases=[]))
        for requested,reason in (("2026-12-14","archive_cutoff_not_completed"),
                                 ("2021-12-31","archive_cutoff_outside_saved_revision"),
                                 ("2023-01-02","archive_cutoff_outside_saved_revision")):
            with self.subTest(requested=requested):
                out=h.saved_backtest_availability(pool,saved,today=date(2026,12,14),archive_end=requested)
                self.assertEqual(out["reason"],reason)
        for bad in ("20221201","2022-W02-1","2000-13-01",20220101):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                h.saved_backtest_availability(pool,saved,today=date(2026,12,14),archive_end=bad)
        pool.transaction.assert_not_called()

    def test_automatic_reader_never_stitches_two_partial_spot_sources(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from gb_backend.database.reference_plans import session_row
        first=date.fromisoformat(FIRST);url="https://www.nseindia.com/market-data/holiday-calendar"
        spans=[("09:15","15:30",url)]
        calendar={(segment,FIRST):session_row(segment,FIRST,"open",url,spans)
                  for segment in ("NSE_EQ","NSE_FNO")}
        opening=(first-EPOCH).days*1440+555
        pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(Mock()))
        spot=[dict(minute=opening+i) for i in range(375)]
        body=dict(instrument="N50",first=FIRST,last=FIRST)
        def partial(c,scope,*args,**kwargs):
            return spot[:-1] if scope["spot_source"]==h.UPSTOX_SOURCE else spot[1:]
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=calendar), \
                patch.object(h,"_spot_rows",side_effect=partial),patch.object(h,"_option_rows") as options:
            dataset,receipt=h._automatic_history(pool,body,first,first,TODAY)
        self.assertIsNone(dataset)
        self.assertEqual(receipt["gaps"],[dict(date=FIRST,reason="missing_archived_spot_minutes",missing_minutes=1)])
        self.assertIsNone(receipt["scope"]["spot_source"])
        options.assert_not_called()

    def test_missing_private_archive_never_touches_shared_candles(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from gb_backend.database.reference_plans import session_row
        first=date.fromisoformat(FIRST)
        url="https://www.nseindia.com/market-data/holiday-calendar"
        calendar={(segment,FIRST):session_row(segment,FIRST,"open",url,[("09:15","15:30",url)])
                  for segment in ("NSE_EQ","NSE_FNO")}
        pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(Mock()))
        body=dict(instrument="N50",first=FIRST,last=FIRST)
        private=Mock(return_value=([],[],[]))
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value=calendar), \
                patch.object(h,"_spot_rows") as spot,patch.object(h,"_option_rows") as options:
            data,receipt=h._automatic_history(pool,body,first,first,TODAY,private_archive=private)
        self.assertIsNone(data)
        self.assertEqual(receipt["state"],"history_unavailable")
        self.assertEqual({g["reason"] for g in receipt["gaps"]},
                         {"missing_private_spot_archive","missing_private_option_archive"})
        private.assert_called_once()
        spot.assert_not_called()
        options.assert_not_called()

    def test_today_requires_distinct_archive_publication_evidence(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        date_iso=TODAY.isoformat()
        body=dict(instrument="N50",first=date_iso,last=date_iso)
        self.assertEqual(h._saved_window(body,TODAY),(TODAY,TODAY))
        pool=SimpleNamespace(service="reader",transaction=Mock())
        raw,receipt=h._automatic_history(pool,body,TODAY,TODAY,TODAY)
        self.assertIsNone(raw)
        self.assertEqual(receipt["gaps"],[dict(date=date_iso,reason="same_day_archive_publication_unverified")])
        pool.transaction.assert_not_called()

    def test_engine_mapping_preserves_unknown_and_exact_source_identity(self):
        minute=(date.fromisoformat(FIRST)-EPOCH).days*1440+555
        spot=dict(minute=minute,open="24000",high="24002",low="23998",close="24001",volume=None)
        ts,_=wall_timestamp(minute)
        contract=dict(series_id="a"*64,expiry=LAST,option_type="CE",strike="24000.00000000",lot_size=65)
        option=dict(series_id=contract["series_id"],ts=ts,open="100",high="105",low="95",close="102",
                    volume=9007199254740993,oi=0,volume_zero_ambiguous=False,oi_zero_ambiguous=True)
        raw=dict(scope=BASE,spot=[spot,dict(spot,minute=minute+1,volume=0)],
                 contracts=[contract],options=[option,dict(option,ts=ts+60,volume=10,oi=120,
                                                          oi_zero_ambiguous=False)])
        before=gb.BASE_TF
        D=h.builder_input(raw,gb)
        key=(gb.day_int(LAST),"CE",24000.0)
        self.assertEqual(D.t.tolist(),[minute,minute+1])
        self.assertTrue(gb.np.isnan(D.v[0]))
        self.assertEqual(D.v[1],0)
        self.assertEqual(D.opt[key][0].tolist(),[minute,minute+1])
        self.assertEqual(D.opt[key][4].tolist(),[102,102])
        vol,oi,interval=D.opt_liq[key]
        self.assertTrue(gb.np.isnan(vol[0]) and gb.np.isnan(oi[0]))
        self.assertEqual((vol[1],oi[1],interval),(10,120,1))
        self.assertEqual(D.opt_contract_lot[key],65)
        self.assertEqual(D.exp_lot[key[0]],65)
        self.assertEqual(gb.BASE_TF,before)
        self.assertEqual(D.base,1)
        from gb_backend.strategy.backtest_model_archive import CompressedOptionPrices
        compact=h.builder_input(raw,gb,compressed_prices=True)
        self.assertIs(type(D.opt),dict)
        self.assertIsInstance(compact.opt,CompressedOptionPrices)
        self.assertEqual(list(D.opt),list(compact.opt))
        self.assertEqual(D.exp_range,compact.exp_range)
        self.assertEqual(D.exp_lot,compact.exp_lot)
        self.assertEqual(D.opt_contract_lot,compact.opt_contract_lot)
        self.assertEqual(D.expiries,compact.expiries)
        self.assertEqual(gb.replay_dataset_digest(D),gb.replay_dataset_digest(compact))
        for archive in (D,compact):
            self.assertTrue(gb.np.isnan(archive.opt_liq[key][0][0]))
            self.assertTrue(gb.np.isnan(archive.opt_liq[key][1][0]))
        self.assertEqual(D.opt_liq[key][0].tobytes(),compact.opt_liq[key][0].tobytes())
        self.assertEqual(D.opt_liq[key][1].tobytes(),compact.opt_liq[key][1].tobytes())
        self.assertEqual(gb.BASE_TF,before)
        with self.assertRaisesRegex(ValueError,"strictly increasing"):
            h.builder_input(dict(raw,options=raw["options"][::-1]),gb,compressed_prices=True)
        # Ordinary mapping is still eager and doesn't introduce a new policy.
        self.assertIs(type(h.builder_input(dict(raw,options=raw["options"][::-1]),gb).opt),dict)
        with self.assertRaisesRegex(ValueError,"precision collision"):
            h.builder_input(dict(raw,contracts=[contract,dict(contract,strike="24000")]),gb,compressed_prices=True)
        self.assertEqual(h.engine_count(0),0)
        self.assertTrue(gb.np.isnan(h.engine_count(0,True)))
        with self.assertRaises(ValueError):
            h.builder_input(dict(raw,spot=[]),gb)


class SavedBacktestTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.patch=patch
        self.pool=object()
        self.saved=dict(strategy_id="saved",snapshot_hash="a"*64,instrument="N50",
                        settings=dict(general=dict(tf=1,win_from="09:20",win_to="09:30",sqoff="09:35"),
                                      ind={},cases=[dict(trigger="time",entry_time="09:20",entry=[],exit=[])]))
        self.minute=(date.fromisoformat(FIRST)-EPOCH).days*1440+555
        ts,_=wall_timestamp(self.minute)
        self.contract=dict(series_id="a"*64,expiry=LAST,option_type="CE",strike="24000",lot_size=65)
        self.raw=dict(scope=BASE,
            spot=[dict(minute=self.minute+i,open="24000",high="24002",low="23998",close="24001",volume=100)
                  for i in range(375)],
            contracts=[self.contract],
            options=[dict(series_id="a"*64,ts=ts+i*60,open="100",high="101",low="99",close="100",
                          volume=1000,oi=1000,volume_zero_ambiguous=False,oi_zero_ambiguous=False)
                     for i in range(375)])
        self.receipt=dict(state="stored_history",dataset_sha256="b"*64)

    def run_fixture(self):
        with self.patch.object(h,"read_dataset",return_value=(self.raw,self.receipt)):
            return h.run_saved_backtest(self.pool,self.saved,BASE,today=TODAY)

    def test_actual_builder_backtest_and_restored_engine_state(self):
        previous=gb.BASE_TF
        old_src=dict(gb.SRC_CACHE)
        old_adv=dict(gb.ADV_CACHE)
        result=self.run_fixture()
        self.assertTrue(result["backtest_performed"])
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["coverage_verified"])
        self.assertEqual(result["dataset"]["dataset_sha256"],"b"*64)
        self.assertEqual(result["snapshot_hash"],"a"*64)
        self.assertGreater(len(result["result"]["trades"]),0)
        self.assertEqual(result["result"]["trades"][0]["lot_size"],65)
        self.assertEqual(gb.BASE_TF,previous)
        self.assertEqual(gb.SRC_CACHE.keys(),old_src.keys())
        self.assertEqual(gb.ADV_CACHE.keys(),old_adv.keys())

    def test_central_saved_model_opt_in_parity_and_owned_data_lifetime(self):
        from weakref import ref
        from gb_backend.strategy.backtest_model_archive import CompressedOptionPrices
        scope={k:BASE[k] for k in ("instrument","first","last")}
        receipt=dict(self.receipt,reviewed_open_dates=[FIRST])
        class WeakDict(dict):
            pass
        def evaluate(compressed=False, private=None):
            references=[]
            def read(*args,**kwargs):
                data=WeakDict(scope=scope,spot=[WeakDict(r) for r in self.raw["spot"]],
                              contracts=[WeakDict(self.contract)],
                              options=[WeakDict(r,trade_day=FIRST) for r in self.raw["options"]])
                references.extend(ref(x) for x in (data,*data["spot"],*data["contracts"],*data["options"]))
                return data,receipt
            original=gb.backtest
            calls=[]
            def inspect_model(D,settings):
                calls.append(True)
                self.assertEqual(isinstance(D.opt,CompressedOptionPrices),compressed)
                self.assertEqual(any(r() is not None for r in references),private is not None)
                return original(D,settings)
            kwargs={"private_archive":private} if private is not None else {}
            if compressed:
                kwargs["compressed_prices"]=True
            with self.patch.object(h,"_automatic_history",side_effect=read), \
                 self.patch.object(gb,"backtest",side_effect=inspect_model):
                result=h.run_saved_backtest(self.pool,self.saved,scope,today=TODAY,
                                            capture_report=True,**kwargs)
            self.assertEqual(calls,[True])
            self.assertTrue(all(r() is None for r in references))
            return result
        a=evaluate()
        b=evaluate(compressed=True)
        c=evaluate(private=lambda *args:None)
        self.assertTrue(a["backtest_performed"])
        self.assertGreater(len(a["result"]["trades"]),0)
        self.assertEqual(a,b)
        self.assertEqual(a,c)
        self.assertTrue(a["_completed_charts"])
        self.assertTrue(all(x.get("spot") and x.get("prem") for x in a["_completed_charts"].values()))
        self.assertEqual(a["result"]["report"]["archive"]["dataset_sha256"],
                         b["result"]["report"]["archive"]["dataset_sha256"])

    def test_compressed_model_opt_in_scope_and_existing_denials(self):
        scope={k:BASE[k] for k in ("instrument","first","last")}
        with self.patch.object(h,"_automatic_history") as central, \
             self.patch.object(h,"read_dataset") as manual:
            for chosen,kw in ((BASE,{"compressed_prices":True}),
                    (scope,{"compressed_prices":True,"private_archive":lambda *a:None}),
                    (scope,{"compressed_prices":1})):
                with self.assertRaisesRegex(ValueError,"central saved Backtest only"):
                    h.run_saved_backtest(self.pool,self.saved,chosen,today=TODAY,**kw)
            central.assert_not_called();manual.assert_not_called()
        from copy import deepcopy
        invalid=deepcopy(self.raw)
        invalid["options"]=[dict(r,trade_day=FIRST) for r in invalid["options"]]
        receipt=dict(self.receipt,reviewed_open_dates=[FIRST])
        with self.patch.object(h,"_automatic_history",return_value=(invalid,receipt)):
            invalid["contracts"][0]["lot_size"]=None
            for compressed in (False,True):
                with self.assertRaisesRegex(ValueError,"contract lots"):
                    h.run_saved_backtest(self.pool,self.saved,scope,today=TODAY,compressed_prices=compressed)
            invalid["contracts"][0]["lot_size"]=65
            invalid["options"]=[dict(r,trade_day=LAST) for r in invalid["options"]]
            a=h.run_saved_backtest(self.pool,self.saved,scope,today=TODAY)
            b=h.run_saved_backtest(self.pool,self.saved,scope,today=TODAY,compressed_prices=True)
            self.assertEqual(a,b)
            self.assertFalse(a["backtest_performed"])
            self.assertEqual(a["dataset"]["gaps"],[dict(date=FIRST,reason="missing_strategy_expiry_archive")])

    def test_saved_payoff_uses_exact_historical_bar_and_no_execution(self):
        before=gb.BASE_TF
        with self.patch.object(h,"_automatic_history",return_value=(self.raw,self.receipt)):
            result=h.preview_saved_payoff(self.pool,self.saved,FIRST,LAST,0,today=TODAY)
        self.assertEqual(result["state"],"observed")
        self.assertEqual(result["preview"]["source"],"historical_dataset")
        self.assertEqual(result["preview"]["time"],"09:20")
        self.assertEqual(result["preview"]["legs"][0]["premium"],100)
        self.assertEqual(result["preview"]["legs"][0]["qty"],65)
        self.assertEqual(result["dataset"]["dataset_sha256"],"b"*64)
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["live_orders_enabled"])
        self.assertEqual(gb.BASE_TF,before)

    def test_saved_payoff_preserves_missing_archive_and_requires_exact_case(self):
        with self.patch.object(h,"_automatic_history",return_value=(None,{"gaps":[{"date":FIRST}]})) as read:
            result=h.preview_saved_payoff(self.pool,self.saved,FIRST,None,0,today=TODAY)
            self.assertIsNone(result["preview"])
            self.assertEqual(result["state"],"unavailable")
            self.assertEqual(result["dataset"]["gaps"],[{"date":FIRST}])
            with self.assertRaisesRegex(ValueError,"invalid case"):
                h.preview_saved_payoff(self.pool,self.saved,FIRST,None,True,today=TODAY)
            self.assertEqual(read.call_count,1)

    def test_missing_lot_and_mismatched_revision_scope_rejected(self):
        self.contract["lot_size"]=None
        with self.assertRaisesRegex(ValueError,"contract lots"):
            self.run_fixture()
        with self.assertRaisesRegex(ValueError,"instrument differs"):
            h.run_saved_backtest(self.pool,dict(self.saved,instrument="BN"),BASE,today=TODAY)
        with self.assertRaisesRegex(ValueError,"exact archived"):
            h.run_saved_backtest(self.pool,self.saved,dict(BASE,option_archive=None),today=TODAY)



class ReviewedOptionSessionTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime
        from decimal import Decimal
        from types import SimpleNamespace
        from unittest.mock import Mock
        self.day=date(2026,11,20)
        self.open=int(datetime(2026,11,20,9,15,tzinfo=h.IST).timestamp())
        self.contract={"series_id":"fixture-series","expiry":"2026-11-23",
                       "option_type":"CE","strike":"53000"}
        self.rows=[dict(series_id=self.contract["series_id"],ts=self.open+60*i,trade_day=self.day,
                        revision_epoch=0,open=Decimal("32.5")) for i in range(390)]
        self.scope={"instrument":"BN","option_archive":"upstox_option"}
        self.c=Mock()
        self.results=[]
        # A real SQL query objects' only needed method; transport is mocked.
        def response(c,sql,**params):
            self.results.append((sql,params))
            rows=[self.contract] if len(self.results)==1 else self.rows
            return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:rows))
        self.response=response

    def test_reviewed_regular_window_uses_375_and_records_15_excluded_minutes(self):
        from unittest.mock import patch
        excluded={}
        with patch.object(h,"q",side_effect=self.response),patch.object(h,"series_row",lambda x:x), \
                patch.object(h,"verify_identity",lambda x:x):
            contracts,rows=h._option_rows(self.c,self.scope,self.day,self.day,
                reviewed_days={self.day},excluded=excluded)
        self.assertEqual(contracts,[self.contract])
        self.assertEqual(rows,self.rows[:375])
        self.assertEqual(len(self.rows),390)
        self.assertEqual(excluded,{"2026-11-20":15})
        self.assertTrue(all(params["reviewed_days"]==[self.day] for _,params in self.results))
        self.assertTrue(all("b.trade_day=ANY" in sql for sql,_ in self.results))

    def test_backtest_spot_query_uses_the_same_exact_reviewed_days(self):
        from datetime import timedelta
        from unittest.mock import Mock,patch
        scope=dict(self.scope,spot_source=h.UPSTOX_SOURCE)
        day_number=(self.day-EPOCH).days
        good={"minute":day_number*1440+555}
        result=Mock()
        result.mappings.return_value.all.return_value=[good]
        with patch.object(h,"q",return_value=result) as query:
            actual=h._spot_rows(self.c,scope,self.day-timedelta(days=1),self.day,
                                reviewed_days={self.day})
        self.assertEqual(actual,[good])
        self.assertEqual(query.call_args.kwargs["reviewed_day_numbers"],[day_number])
        self.assertEqual(query.call_args.kwargs["cap"],376)
        self.assertIn("minute / 1440=ANY",query.call_args.args[1])
        # Even a wrong database response from the scoped query fails closed.
        result.mappings.return_value.all.return_value=[dict(good,minute=good["minute"]-1440)]
        with patch.object(h,"q",return_value=result):
            with self.assertRaisesRegex(ValueError,"unsupported non-nominal session"):
                h._spot_rows(self.c,scope,self.day-timedelta(days=1),self.day,reviewed_days={self.day})

    def test_automatic_spot_projects_regular_session_and_counts_closing_auction_minutes(self):
        from datetime import timedelta
        from unittest.mock import Mock,patch
        scope=dict(self.scope,spot_source=h.UPSTOX_SOURCE)
        day_number=(self.day-EPOCH).days
        good={"minute":day_number*1440+555}
        main=Mock();main.mappings.return_value.all.return_value=[good]
        extra=Mock();extra.mappings.return_value.all.return_value=[dict(day_number=day_number,n=10)]
        excluded={}
        with patch.object(h,"q",side_effect=[main,extra]) as query:
            actual=h._spot_rows(self.c,scope,self.day-timedelta(days=1),self.day,
                                reviewed_days={self.day},excluded=excluded)
        self.assertEqual(actual,[good])
        self.assertEqual(excluded,{self.day.isoformat():10})
        self.assertIn("minute%1440>=555 AND minute%1440<930",query.call_args_list[0].args[1])
        self.assertIn("NOT (minute%1440>=555",query.call_args_list[1].args[1])
        # The raw/manual read has no reviewed days and still refuses non-nominal minutes.
        bad=Mock();bad.mappings.return_value.all.return_value=[dict(good,minute=day_number*1440+940)]
        with patch.object(h,"q",return_value=bad):
            with self.assertRaisesRegex(ValueError,"unsupported non-nominal session"):
                h._spot_rows(self.c,scope,self.day-timedelta(days=1),self.day)

    def test_exact_setup_filter_binds_full_tuple_and_rejects_unexpected_strike(self):
        from decimal import Decimal
        from unittest.mock import patch
        exact=((date(2026,11,23),"CE",Decimal("53000")), (date(2026,12,31),"PE",Decimal("52500")))
        self.rows=self.rows[:375]
        with patch.object(h,"q",side_effect=self.response),patch.object(h,"series_row",lambda x:x), \
                patch.object(h,"verify_identity",lambda x:x):
            contracts,rows=h._option_rows(self.c,self.scope,self.day,self.day,exact_keys=exact)
        self.assertEqual(contracts,[self.contract])
        self.assertEqual(rows,self.rows)
        sql,params=self.results[0]
        self.assertIn("selected.expiry=s.expiry AND selected.side=s.option_type AND selected.strike=s.strike",sql)
        self.assertEqual(params["selected_expiries"],[k[0] for k in exact])
        self.assertEqual(params["selected_sides"],[k[1] for k in exact])
        self.assertEqual(params["selected_strikes"],[k[2] for k in exact])
        self.results.clear()
        self.contract["strike"]="52500"  # right strike, wrong expiry/type tuple
        with patch.object(h,"q",side_effect=self.response),patch.object(h,"series_row",lambda x:x), \
                patch.object(h,"verify_identity",lambda x:x):
            with self.assertRaisesRegex(ValueError,"unexpected exact setup option key"):
                h._option_rows(self.c,self.scope,self.day,self.day,exact_keys=exact)

    def test_explicit_raw_archive_read_remains_strict(self):
        from unittest.mock import patch
        with patch.object(h,"q",side_effect=self.response),patch.object(h,"series_row",lambda x:x), \
                patch.object(h,"verify_identity",lambda x:x):
            with self.assertRaisesRegex(ValueError,"unsupported exact archived option observation"):
                h._option_rows(self.c,self.scope,self.day,self.day)

    def test_revision_and_duplicate_are_still_rejected_with_reviewed_days(self):
        from unittest.mock import patch
        cases=([dict(self.rows[0],revision_epoch=1)], [self.rows[0],self.rows[0]])
        for bad in cases:
            with self.subTest(rows=bad):
                self.rows=bad
                self.results.clear()
                with patch.object(h,"q",side_effect=self.response),patch.object(h,"series_row",lambda x:x), \
                        patch.object(h,"verify_identity",lambda x:x):
                    with self.assertRaisesRegex(ValueError,"unsupported exact archived option observation"):
                        h._option_rows(self.c,self.scope,self.day,self.day,reviewed_days={self.day})

    def test_backtest_availability_cannot_turn_unknown_session_into_verified_day(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        pool=SimpleNamespace(service="reader",transaction=lambda:nullcontext(self.c))
        saved={"strategy_id":"fixture","snapshot_hash":"a"*64,"instrument":"BN",
               "settings":{"general":{"from":"2026-11-20","to":"2026-11-20"},"cases":[{"opt":"CE"}]}}
        with patch("gb_backend.database.market_inspector.calendar_rows",return_value={}), \
                patch.object(h,"_option_rows") as observations:
            out=h.saved_backtest_availability(pool,saved,today=date(2026,11,21))
        observations.assert_not_called()
        self.assertEqual(out["state"],"unavailable")
        self.assertEqual(out["reason"],"no_reviewed_fully_covered_session")

if __name__=="__main__":
    unittest.main()


class NominalSpanTests(unittest.TestCase):
    def test_nominal_span_accepts_later_close_and_rejects_the_rest(self):
        from gb_backend.database.builder_history import _nominal_span
        self.assertTrue(_nominal_span([[555,930]]))
        self.assertTrue(_nominal_span([[555,945]]))
        self.assertFalse(_nominal_span([[555,900]]))
        self.assertFalse(_nominal_span([[860,940]]))
        self.assertFalse(_nominal_span([[555,600],[700,945]]))
        self.assertFalse(_nominal_span([]))
        self.assertFalse(_nominal_span(None))
