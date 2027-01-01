"""Retained benchmark/sector scope and freshness, no provider/fill claims."""
from datetime import datetime,timedelta
from unittest import TestCase
from unittest.mock import patch
from gb_backend.reliability.retained_index_stress import (
    IST,LANES,evaluate_retained_index,collect_retained_index_stress,add_retained_index_scope,
)
from gb_backend.database.pg_index_minutes import PROVIDER_INDEX_KEYS,PROVIDER_FINAL_INDEX_SOURCE

NOW=datetime(2024,6,3,9,21,10,tzinfo=IST)
START=int(datetime(2024,6,3,9,15,tzinfo=IST).timestamp()*1000)

def receipt(symbol,*,gap=False,stale=False,wrong_source=False):
    rows=[]
    for n in range(6 if not stale else 5):
        if n==4 and gap:continue
        t=START+n*60000
        rows.append(dict(start_ms=t,calendar_known=True,calendar_digest="a"*64,
            session_start_ms=START,session_end_ms=START+375*60000,open="100",high="101" if n==5 else "100",
            low="96" if n==5 else "100",close="96" if n==5 else "100",volume=None))
    return dict(symbol=symbol,source="wrong" if wrong_source else PROVIDER_FINAL_INDEX_SOURCE,exchange="INDEX",
        trade_day=NOW.date().isoformat(),state="stored_behind_expected" if stale else "stored_with_gaps" if gap else "stored_closed_minutes",
        closed_minutes_expected=6,latest_ist=datetime.fromtimestamp(rows[-1]["start_ms"]/1000,IST).isoformat(),
        chart_minutes=rows,live=False,execution_eligible=False)


class RetainedIndexStress(TestCase):
    def test_realized_range_exact_same_session_median_and_unavailable(self):
        from gb_backend.reliability.retained_realized_range import evaluate_retained_range
        lane,symbol,label=LANES[0]
        now=NOW+timedelta(minutes=11)
        r=receipt(symbol)
        rows=[]
        for n in range(17):
            bar=dict(r["chart_minutes"][0],start_ms=START+n*60000,high="101",low="99")
            rows.append(bar)
        rows[-1].update(high="106",low="94")
        r.update(chart_minutes=rows,closed_minutes_expected=17,
                 latest_ist=datetime.fromtimestamp(rows[-1]["start_ms"]/1000,IST).isoformat())
        range_result=evaluate_retained_index(lane,symbol,label,r,now)["realized_range"]
        self.assertEqual((range_result["state"],range_result["current_range_pct"],range_result["median_prior_range_pct"],
                          range_result["range_ratio"],range_result["threshold_ratio"]),
                         ("elevated","12.000000","2.000000","6.000000","3"))
        self.assertFalse(range_result["execution_eligible"])
        rows[-1].update(high="101",low="99")
        self.assertEqual(evaluate_retained_range(rows)["state"],"below_threshold")
        # Exactly 3x is classified elevated by the unrounded observed ratio.
        rows[-1].update(high="103",low="97")
        self.assertEqual(evaluate_retained_range(rows)["state"],"elevated")
        self.assertEqual(evaluate_retained_index(lane,symbol,label,r,now+timedelta(minutes=1))["realized_range"]["state"],"unavailable")
        r.update(state="stored_with_gaps",chart_minutes=rows[:2]+rows[3:])
        partial=evaluate_retained_index(lane,symbol,label,r,now)["realized_range"]
        self.assertEqual(partial["reason"],"incomplete_retained_session")
        self.assertEqual(evaluate_retained_range(rows[:-1])["reason"],"insufficient_same_session_minutes")
        for bar in rows[:-1]:bar.update(high="100",low="100")
        self.assertEqual(evaluate_retained_range(rows)["reason"],"zero_prior_range_baseline")
        rows[-1]["high"]="NaN"
        self.assertEqual(evaluate_retained_range(rows)["reason"],"invalid_contiguous_range_evidence")


    def test_actual_lanes_are_distinct_closed_sources(self):
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                   side_effect=[receipt("N50"),receipt("BN",gap=True)]) as read:
            bundle=collect_retained_index_stress(object(),now=NOW)
        self.assertEqual([c.args[1] for c in read.call_args_list],["N50","BN"])
        self.assertTrue(all(c.kwargs["now"]==NOW for c in read.call_args_list))
        a,b=bundle["benchmarks"][0],bundle["sectors"][0]
        self.assertEqual((a["scope"],a["source_key"],a["state"],a["direction"]),
                         ("benchmark",PROVIDER_INDEX_KEYS["N50"],"critical","down"))
        self.assertEqual(a["coverage"],"observed")
        self.assertEqual(b["coverage"],"partial")
        self.assertEqual(b["missing_closed_minutes"],1)
        self.assertEqual(b["windows"][1]["state"],"unavailable")
        self.assertFalse(bundle["read_snapshots_atomic"] or bundle["live"] or bundle["execution_eligible"])
        charts=dict(coverage=dict(benchmark="unavailable",sector="unavailable",breadth="unavailable",instrument="unavailable"),
                    instruments=[],derivatives=[],breadth=dict(state="unavailable"),declared_count=0)
        out=add_retained_index_scope(charts,bundle)
        self.assertEqual(out["coverage"],dict(benchmark="observed",sector="partial",breadth="unavailable",instrument="unavailable"))
        self.assertEqual(out["declared_count"],0)
        self.assertFalse(out["market_coverage_verified"])

    def test_stale_closed_and_wrong_mapping_remain_unavailable(self):
        lane,symbol,label=LANES[0]
        for report,now in ((receipt(symbol,stale=True),NOW),(receipt(symbol,wrong_source=True),NOW),
                           (receipt(symbol),NOW+timedelta(hours=7))):
            with self.subTest(report=report["state"],time=now):
                r=evaluate_retained_index(lane,symbol,label,report,now)
                self.assertEqual(r["state"],"unavailable")
                self.assertNotIn("return_pct",r)
        r=receipt(symbol);r["chart_minutes"][-1]["calendar_digest"]="b"*64
        self.assertEqual(evaluate_retained_index(lane,symbol,label,r,NOW)["state"],"unavailable")
        r=receipt(symbol);r["latest_ist"]=r["latest_ist"].split("+")[0]
        self.assertEqual(evaluate_retained_index(lane,symbol,label,r,NOW)["state"],"unavailable")
        self.assertTrue(all(x["reason"]=="storage_unavailable" for x in
            collect_retained_index_stress(None,now=NOW)["benchmarks"]+collect_retained_index_stress(None,now=NOW)["sectors"]))

    def test_alert_only_requires_complete_fresh_lane_and_opt_in(self):
        from threading import RLock
        from types import SimpleNamespace
        from gb_backend.reliability.retained_index_alerts import notices
        from gb_backend.reliability.stress import StressObserver
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                   side_effect=[receipt("N50"),receipt("BN",gap=True)]):
            bundle=collect_retained_index_stress(object(),now=NOW)
        alerts=notices(bundle,NOW)
        self.assertEqual(len(alerts),2) # Primary down and opposing up excursion.
        self.assertTrue(all(x["e"].startswith("stress_retained_index:N50:") for x in alerts))
        self.assertTrue(all("Upstox provider-final; alert only" in x["m"] for x in alerts))
        self.assertEqual(notices(bundle,NOW+timedelta(minutes=1)),[])
        self.assertEqual(notices(bundle,NOW+timedelta(hours=7)),[])
        auth=SimpleNamespace(chart_sessions=SimpleNamespace(lock=RLock(),sessions={},revoked=set(),closed=False),market_reader=object())
        with patch("gb_backend.reliability.retained_index_alerts.collect_retained_index_stress",return_value=bundle) as read, \
             patch("gb_backend.reliability.retained_index_alerts.stress_clock",side_effect=[NOW,NOW+timedelta(minutes=1),NOW]):
            StressObserver(auth).cycle()
            read.assert_not_called()
            obs=StressObserver(auth,retained_index_alerts=True)
            # Stale publication clock: should return before identity access.
            obs.cycle();obs.cycle()
            self.assertEqual(read.call_count,1)


    def test_opposing_critical_excursion_survives_rounded_window_tie(self):
        from gb_backend.reliability.retained_index_alerts import notices
        from gb_backend.reliability.stress import replay

        # In both directions, the last minute is just under the exact
        # critical threshold, while the five-minute window exceeds it.
        # Both round to the same displayed 1.5000%, so ranking by rounded
        # magnitude alone would lose the critical secondary notice.
        for opening, high, low, direction, primary, display in (
                ("100.00002","101.50001","95","up","down","1.5000"),
                ("99.99998","105","98.49999","down","up","-1.5000")):
            with self.subTest(direction=direction):
                report=receipt("N50")
                report["chart_minutes"][-1].update(open=opening,high=high,low=low,close="100")
                with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                           side_effect=[report,receipt("BN",gap=True)]):
                    bundle=collect_retained_index_stress(object(),now=NOW)
                reading=bundle["benchmarks"][0]
                self.assertEqual((reading["state"],reading["direction"]),("critical",primary))
                self.assertEqual([(w[direction+"_state"],w[direction+"_pct"]) for w in reading["windows"]],
                                 [("warning",display),("critical",display)])
                alerts=notices(bundle,NOW)
                self.assertEqual(len(alerts),2)
                secondary=[a for a in alerts if ":observed_excursion:" in a["e"]]
                self.assertEqual(len(secondary),1)
                self.assertTrue(secondary[0]["e"].endswith(":"+direction+":critical"))
                self.assertEqual(secondary[0]["s"],"critical")
                self.assertIn(display+"% / 5 minute(s), threshold 1.50%",secondary[0]["m"])
                self.assertTrue(all("alert only" in a["m"] for a in alerts))
                historical=replay(report["chart_minutes"])
                self.assertEqual([(e["direction"],e["state"],e["minutes"]) for e in historical["diagnostic_events"]],
                                 [(direction,"critical",5)])
                self.assertFalse(historical["execution_eligible"] or historical["live"])

    def test_primary_critical_not_duplicated_as_warning_on_rounded_tie(self):
        from gb_backend.reliability.retained_index_alerts import notices
        from gb_backend.reliability.stress import replay
        report=receipt("N50")
        report["chart_minutes"][-1].update(open="100.00002",high="101.50001",low="100",close="100")
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                   side_effect=[report,receipt("BN",gap=True)]):
            bundle=collect_retained_index_stress(object(),now=NOW)
        reading=bundle["benchmarks"][0]
        self.assertEqual((reading["direction"],reading["state"],reading["minutes"]),("up","critical",5))
        alerts=notices(bundle,NOW)
        self.assertEqual(len(alerts),1)
        self.assertIn(":primary:",alerts[0]["e"])
        self.assertEqual(alerts[0]["s"],"critical")
        self.assertEqual(replay(report["chart_minutes"])["diagnostic_events"],[])


    def test_alert_waiting_for_workspace_does_not_publish_previous_bucket(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import Mock
        from gb_backend.reliability.retained_index_alerts import RetainedIndexAlerts
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                   side_effect=[receipt("N50"),receipt("BN",gap=True)]):
            bundle=collect_retained_index_stress(object(),now=NOW)
        identity=Mock();c=Mock()
        identity.execute.return_value.scalars.return_value.all.return_value=["fixture-owner"]
        @contextmanager
        def txn():yield identity
        @contextmanager
        def workspace(owner):yield c
        auth=SimpleNamespace(identity=SimpleNamespace(transaction=txn),
                             workspaces=SimpleNamespace(workspace=workspace),market_reader=object())
        with patch("gb_backend.reliability.retained_index_alerts.collect_retained_index_stress",return_value=bundle), \
             patch("gb_backend.reliability.retained_index_alerts.stress_clock",
                   side_effect=[NOW,NOW,NOW,NOW+timedelta(minutes=1)]):
            RetainedIndexAlerts(auth,"0.75","1.50").cycle()
        c.execute.assert_not_called()


    def test_late_lane_rechecks_only_pending_evidence_and_consumes_qualified(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import Mock
        from gb_backend.reliability.retained_index_alerts import RetainedIndexAlerts,READ_RECHECK_MS
        identity=Mock();connection=Mock()
        identity.execute.return_value.scalars.return_value.all.return_value=["fixture-owner"]
        @contextmanager
        def txn():yield identity
        @contextmanager
        def workspace(owner):yield connection
        auth=SimpleNamespace(identity=SimpleNamespace(transaction=txn),
            workspaces=SimpleNamespace(workspace=workspace),market_reader=object())
        # N50 is qualified immediately, BN lacks one minute but later has
        # a complete same-due session. Re-read only BN, not the consumed N50.
        def read(pool,symbol,*,now):
            return receipt(symbol,gap=symbol=="BN" and now==NOW)
        clock=NOW
        observer=RetainedIndexAlerts(auth,"0.75","1.50")
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",side_effect=read) as provider, \
             patch("gb_backend.reliability.retained_index_alerts.stress_clock",side_effect=lambda:clock):
            observer.cycle()
            first=[call.args[1]["e"] for call in connection.execute.call_args_list]
            self.assertEqual(len(first),2)
            self.assertTrue(all(x.startswith("stress_retained_index:N50:") for x in first))
            observer.cycle()
            clock=NOW+timedelta(milliseconds=READ_RECHECK_MS-1)
            observer.cycle()
            self.assertEqual(provider.call_count,2)
            clock=NOW+timedelta(milliseconds=READ_RECHECK_MS)
            observer.cycle()
            events=[call.args[1]["e"] for call in connection.execute.call_args_list]
            self.assertEqual(len(events),4)
            self.assertEqual(events[:2],first)
            self.assertTrue(all(x.startswith("stress_retained_index:BN:") for x in events[2:]))
            self.assertEqual([call.args[1] for call in provider.call_args_list],["N50","BN","BN"])
            clock+=timedelta(milliseconds=READ_RECHECK_MS)
            observer.cycle()
            self.assertEqual(provider.call_count,3)
            self.assertEqual(connection.execute.call_count,4)

    def test_missing_lane_read_budget_is_bounded_and_resets_on_next_bucket(self):
        from types import SimpleNamespace
        from gb_backend.reliability.retained_index_alerts import (
            RetainedIndexAlerts,MAX_READ_ATTEMPTS,READ_RECHECK_MS,
        )
        auth=SimpleNamespace(market_reader=object())
        observer=RetainedIndexAlerts(auth,"0.75","1.50")
        # At first due clock (9:21:05), both sources unavailable. Normal
        # cycles faster than the recheck spacing cannot spend more budget.
        clock=NOW.replace(second=5)
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",return_value=None) as provider, \
             patch("gb_backend.reliability.retained_index_alerts.stress_clock",side_effect=lambda:clock):
            for _ in range(MAX_READ_ATTEMPTS):
                observer.cycle();observer.cycle()
                clock+=timedelta(milliseconds=READ_RECHECK_MS)
            self.assertEqual(provider.call_count,2*MAX_READ_ATTEMPTS)
            # At the subsequent due boundary the independent read budgets reset.
            observer.cycle()
            self.assertEqual(provider.call_count,2*MAX_READ_ATTEMPTS+2)
            # A clock rollback must not reset consumed/attempt evidence.
            clock-=timedelta(minutes=1)
            observer.cycle()
            self.assertEqual(provider.call_count,2*MAX_READ_ATTEMPTS+2)

    def test_notice_receipt_source_scope_clock_and_threshold_are_exact(self):
        from copy import deepcopy
        from gb_backend.reliability.retained_index_alerts import notices
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                   side_effect=[receipt("N50"),receipt("BN",gap=True)]):
            bundle=collect_retained_index_stress(object(),now=NOW)
        self.assertEqual(len(notices(bundle,NOW)),2)
        for field,value in (
            ("source","foreign_provider"),("source_key","foreign_key"),("basis","wrong"),
            ("calendar_digest","bad"),("archive_state","stored_with_gaps"),
            ("expected_closed_minutes",5),("observed_closed_minutes",5),
            ("missing_closed_minutes",False),("closed_age_seconds",999),
            ("warning_pct","0.1"),("critical_pct","0.2"),("live_orders_enabled",True),
            ("windows",[]),("observed_gap",None),("minutes",9),
        ):
            altered=deepcopy(bundle);altered["benchmarks"][0][field]=value
            self.assertEqual(notices(altered,NOW),[],field)
        altered=deepcopy(bundle);altered["as_of"]=(NOW-timedelta(seconds=1)).isoformat()
        self.assertEqual(notices(altered,NOW),[])
        altered=deepcopy(bundle);altered["source_scope"]="other"
        self.assertEqual(notices(altered,NOW),[])
        altered=deepcopy(bundle);altered["benchmarks"][0]["direction"]="up"
        self.assertEqual(notices(altered,NOW),[])
        for path,field,value in (
            (("windows",0),"minutes",True), (("windows",0),"last_ms",float(bundle["benchmarks"][0]["last_closed_minute_start_ms"])),
            (("windows",0),"return_pct","1E999999"), (("windows",0),"up_pct","1E999999"),
            (("observed_gap",),"current_ms",float(bundle["benchmarks"][0]["last_closed_minute_start_ms"])),
        ):
            altered=deepcopy(bundle);target=altered["benchmarks"][0]
            for part in path:target=target[part]
            target[field]=value
            self.assertEqual(notices(altered,NOW),[],(path,field))

    def test_uncertain_notice_mutation_is_never_retried_in_same_due_bucket(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import Mock
        from gb_backend.reliability.retained_index_alerts import RetainedIndexAlerts,READ_RECHECK_MS
        identity=Mock();connection=Mock()
        identity.execute.return_value.scalars.return_value.all.return_value=["fixture-owner"]
        connection.execute.side_effect=RuntimeError("fixture uncertain write")
        @contextmanager
        def txn():yield identity
        @contextmanager
        def workspace(owner):yield connection
        auth=SimpleNamespace(identity=SimpleNamespace(transaction=txn),
            workspaces=SimpleNamespace(workspace=workspace),market_reader=object())
        observer=RetainedIndexAlerts(auth,"0.75","1.50")
        clock=NOW
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                   side_effect=lambda pool,symbol,now:receipt(symbol,gap=symbol=="BN")) as provider, \
             patch("gb_backend.reliability.retained_index_alerts.stress_clock",side_effect=lambda:clock):
            with self.assertRaisesRegex(RuntimeError,"fixture uncertain write"):observer.cycle()
            self.assertEqual(connection.execute.call_count,1)
            clock+=timedelta(milliseconds=READ_RECHECK_MS)
            observer.cycle()
            self.assertEqual([c.args[1] for c in provider.call_args_list],["N50","BN","BN"])
            self.assertEqual(connection.execute.call_count,1)


    def test_notice_journal_checks_bucket_again_before_each_insert(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import Mock
        from gb_backend.reliability.retained_index_alerts import RetainedIndexAlerts
        with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",
                   side_effect=[receipt("N50"),receipt("BN",gap=True)]):
            bundle=collect_retained_index_stress(object(),now=NOW)
        identity=Mock();connection=Mock()
        identity.execute.return_value.scalars.return_value.all.return_value=["fixture-owner"]
        @contextmanager
        def txn():yield identity
        @contextmanager
        def workspace(owner):yield connection
        auth=SimpleNamespace(identity=SimpleNamespace(transaction=txn),
            workspaces=SimpleNamespace(workspace=workspace),market_reader=object())
        observer=RetainedIndexAlerts(auth,"0.75","1.50")
        with patch("gb_backend.reliability.retained_index_alerts.collect_retained_index_stress",return_value=bundle), \
             patch("gb_backend.reliability.retained_index_alerts.stress_clock",side_effect=[NOW]*5+[NOW+timedelta(minutes=1)]):
            observer.cycle()
        # First idempotent notice admitted in time, second becomes stale.
        self.assertEqual(connection.execute.call_count,1)
        self.assertTrue(observer.lanes["N50"]["consumed"])
