from unittest import TestCase

from gb_backend.reliability.stress import diagnostic_event_id, evaluate_verified_scopes




class ScopedStressBundle(TestCase):
    def fixture(self,token,move,*,segment="CASH",source="fixture"):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        now=int(datetime(2026,12,4,9,15,tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()*1000)
        self.now=now+1000
        return dict(state="receiving",interval_seconds=60,instrument=["NSE",segment,token],
            chart=dict(current=dict(start_ms=now,open="100",close=str(100+move),
                high=str(max(100,100+move)),low=str(min(100,100+move)),source=source,
                segment="nse_cm" if segment=="CASH" else "nse_fo",token=token),
                closed=[],generation=1,execution_eligible=False))

    def inputs(self,scope,move,token):
        key=(scope,token)
        result=dict(instrument=("NSE","CASH",token),source="fixture")
        return key,result,self.fixture(token,move)

    def test_single_instrument_does_not_promote_to_market_or_breadth(self):
        key,required,snap=self.inputs("instrument",-4,"A")
        out=evaluate_verified_scopes({key:snap},{key:required},now_ms=self.now)
        self.assertEqual(out["instruments"][0]["state"],"critical")
        self.assertEqual(out["coverage"]["benchmark"],"unavailable")
        self.assertEqual(out["breadth"]["state"],"unavailable")
        self.assertEqual(out["coverage"]["exchange_halt"],"unavailable")
        self.assertEqual(out["coverage"]["account_exposure"],"unavailable")
        self.assertFalse(out["execution_eligible"])

    def test_benchmark_and_breadth_are_separate_and_stale_never_normal(self):
        declarations={}; snapshots={}
        for scope,token,move in [("benchmark","IDX",-2),("sector","BANK",3),("instrument","A",-4),
                                 ("instrument","B",0),("instrument","C",2)]:
            key,decl,snap=self.inputs(scope,move,token)
            declarations[key],snapshots[key]=decl,snap
        out=evaluate_verified_scopes(snapshots,declarations,now_ms=self.now)
        self.assertEqual(out["coverage"]["benchmark"],"observed")
        self.assertEqual(out["coverage"]["sector"],"observed")
        self.assertEqual(out["breadth"],dict(state="observed_universe_only",expected=3,observed=3,
                                            falling=1,rising=1,flat=1,
                                            basis="same_observed_current_minute_close_vs_open",
                                            bucket_start_ms=self.now-1000))
        snapshots[("instrument","A")]["chart"]["current"]["start_ms"]-=120000
        out=evaluate_verified_scopes(snapshots,declarations,now_ms=self.now)
        self.assertEqual(out["breadth"]["state"],"unavailable")
        self.assertEqual(out["breadth"]["observed"],2)
        self.assertNotIn("falling",out["breadth"])

    def test_breadth_never_mixes_excursion_windows_or_rounded_directions(self):
        from decimal import Decimal
        declarations={};snapshots={}
        for token,close in (("A","100.000001"),("B","99.999999"),("C","100")):
            key,decl,snap=self.inputs("instrument",0,token)
            current=snap["chart"]["current"]
            current.update(close=close,high=max("100",close,key=Decimal),low=min("100",close,key=Decimal))
            if token=="A":
                # A's largest excursion is a *negative* five-minute return,
                # but its current minute rises. B's minute rounds to -0.0000.
                # fixture's default 09:15 would cross a session boundary.
                current["start_ms"]+=4*60000
                snap["chart"]["closed"]=[dict(current,start_ms=current["start_ms"]-(4-i)*60000,
                    open="110",high="110",low="100",close="100") for i in range(4)]
            else:
                current["start_ms"]+=4*60000
            declarations[key]=decl;snapshots[key]=snap
        now=self.now+4*60000
        result=evaluate_verified_scopes(snapshots,declarations,now_ms=now)
        a=next(x for x in result["instruments"] if x["key"]=="A")
        self.assertLess(float(a["close_return_pct"]),0)
        self.assertEqual(a["one_minute_close_direction"],"up")
        self.assertEqual((result["breadth"]["rising"],result["breadth"]["falling"],result["breadth"]["flat"]),(1,1,1))
        # Both 61s-old and current minute buckets are individually admissible,
        # but no mixed time horizon may label a breadth count.
        snapshots[("instrument","B")]["chart"]["current"]["start_ms"]-=60000
        result=evaluate_verified_scopes(snapshots,declarations,now_ms=now)
        self.assertEqual(result["breadth"],dict(state="unavailable",expected=3,observed=3,
                                               reason="misaligned_current_minute_buckets"))

    def test_readonly_diagnostics_cannot_be_consumed_as_owner_wide_protection(self):
        symbol="a"*64
        for kind in ("primary","observed_excursion","observed_opening_gap"):
            event=diagnostic_event_id(symbol,kind,123,"up","critical")
            self.assertTrue(event.startswith("stress_diagnostic:"))
            self.assertFalse(event.startswith("stress:"))

    def test_actual_collector_uses_only_owned_pinned_diagnostic_leases(self):
        from threading import Lock
        from types import SimpleNamespace
        from unittest.mock import Mock
        from uuid import uuid4
        from dedicated_feed_worker import FeedKey
        from gb_backend.reliability.stress import collect_owner_diagnostic_scopes
        owner=uuid4();foreign=uuid4()
        entries={}; snapshots={}; rows={}
        def add(token,move,*,uid=owner,segment="CASH",mode="bounded_diagnostic",source="groww_sdk_snapshot",revision="valid"):
            key=FeedKey(uid,uuid4(),"groww")
            lease=(revision,("NSE",segment,token),60,mode)
            entries[key]=lease
            snapshots[key]=self.fixture(token,move,segment=segment,source=source)
            rows[key.account]=dict(groww_session=b"valid",envelope=b"valid")
            return key
        a=add("1",-3); b=add("2",2);c=add("3",0); d=add("4",1,segment="FNO")
        f=add("FOREIGN",-4,uid=foreign); run=add("RUN",-4,mode="strategy_run_observation")
        changed=add("CHANGED",-4,revision="outdated")
        wrong=add("WRONG",-4,source="other")
        def read(key,revision,*,expected):
            self.assertIs(expected,entries[key]);return snapshots[key]
        conn=Mock();sessions=SimpleNamespace(lock=Lock(),sessions=entries,revoked=set(),snapshot=Mock(side_effect=read))
        auth=SimpleNamespace(chart_sessions=sessions,
            _chart_account=Mock(side_effect=lambda conn,uid,account:rows[account]),
            groww_sessions=SimpleNamespace(revision=lambda data:data.decode()))
        out=collect_owner_diagnostic_scopes(auth,conn,owner,now_ms=self.now)
        self.assertEqual(out["coverage"]["instrument"],"partial")
        self.assertEqual(out["coverage"]["derivatives"],"observed")
        self.assertEqual(out["coverage"]["benchmark"],"unavailable")
        self.assertEqual(out["excluded_unverified"],1)
        self.assertFalse(out["execution_eligible"])
        called={call.args[0] for call in sessions.snapshot.call_args_list}
        self.assertEqual(called,{a,b,c,d,wrong})
        self.assertNotIn(f,called);self.assertNotIn(run,called);self.assertNotIn(changed,called)
        self.assertEqual(out["breadth"]["state"],"unavailable")
        self.assertNotIn(str(a.account),str(out))
        self.assertEqual(conn.mock_calls,[])
        # A second account cannot make the same instrument two breadth votes.
        duplicate=add("1",5)
        out=collect_owner_diagnostic_scopes(auth,conn,owner,now_ms=self.now)
        self.assertEqual(out["duplicate_bindings"],1)
        reading=next(x for x in out["instruments"] if x["key"]=="NSE:CASH:1")
        self.assertEqual((reading["state"],reading["reason"]),("unavailable","duplicate_account_observation"))
        # If no owned sessions exist, report no observed coverage, not normal.
        out=collect_owner_diagnostic_scopes(auth,conn,uuid4(),now_ms=self.now)
        self.assertEqual(out["declared_count"],0)
        self.assertTrue(all(v=="unavailable" for v in out["coverage"].values()))
