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
                                            falling=1,rising=1,flat=1))
        snapshots[("instrument","A")]["chart"]["current"]["start_ms"]-=120000
        out=evaluate_verified_scopes(snapshots,declarations,now_ms=self.now)
        self.assertEqual(out["breadth"]["state"],"unavailable")
        self.assertEqual(out["breadth"]["observed"],2)
        self.assertNotIn("falling",out["breadth"])

    def test_readonly_diagnostics_cannot_be_consumed_as_owner_wide_protection(self):
        symbol="a"*64
        for kind in ("primary","observed_excursion","observed_opening_gap"):
            event=diagnostic_event_id(symbol,kind,123,"up","critical")
            self.assertTrue(event.startswith("stress_diagnostic:"))
            self.assertFalse(event.startswith("stress:"))
