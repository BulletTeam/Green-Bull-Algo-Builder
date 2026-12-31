"""Explicit selected complete mapped dates; one snapshot and exact replay."""
from datetime import datetime
import copy
import json
import sqlite3
import unittest
from unittest.mock import patch

import test_mapped_strategy_session as fixture_module
engine = fixture_module.engine
from gb_backend.strategy import mapped_session
from gb_backend.strategy.mapped_model import reproduce,digest


class MappedCompletedSessionsTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture_module.MappedSessionTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f=self.fixture
        self.key=self.f.seed("OPTIDX","NSE_FNO")
        self.first=self.f.day
        self.second="2025-01-03"
        self.start2=int(datetime.fromisoformat(self.second+"T09:15:00+05:30").timestamp())
        self.f.db.executemany("INSERT INTO bars(series_id,ts,o,h,l,c,volume,fetched_at) VALUES(?,?,?,?,?,?,?,?)",
            [(self.key,self.start2+i*60,100,101,99,100,2,self.start2+86400) for i in range(375)])
        for start,price in ((self.f.start,110),(self.start2,95)):
            self.f.db.execute("UPDATE bars SET o=?,h=?,l=?,c=? WHERE series_id=? AND ts=?",
                (price,price+1,price-1,price,self.key,start+15*60))
        self.f.db.commit()
        self.f.settings["general"].update(tf=5,lots=1,sqoff="09:30",brokerage=0,slip=0,charges_pct=0,day_profit=100)
        c=self.f.settings["cases"][0]
        c.update(trigger="time",entry_time="09:20",exit=[],sl=dict(mode="none"),tp=dict(mode="none"))

    def request(self,dates,**kw):
        return dict(instrument="OPTIDX",segment="NSE_FNO",security_id="13",interval=1,
                    days=dates,settings=self.f.settings,model_units=65,**kw)

    def run_set(self,dates):
        return mapped_session.review(engine,self.f.home,self.request(dates))

    def test_selected_two_sessions_exact_daily_reset_and_cumulative_reproduction(self):
        response=self.run_set([self.second,self.first])
        self.assertEqual(response["state"],"reviewed_session_set")
        m=response["model"]
        self.assertEqual(m["dates"],[self.first,self.second])
        self.assertTrue(m["daily_context_reset"])
        self.assertFalse(m["calendar_coverage_certified"] or m["execution_eligible"] or m["expiry_payoff_available"])
        self.assertEqual(m["net"],325.)
        self.assertEqual(m["chart"]["drawdown"],325.)
        self.assertEqual(m["trade_count"],2)
        self.assertEqual([r["net"] for r in m["sessions"]],[650.,-325.])
        self.assertEqual([r["trade_index"] for r in m["chart"]["equity"]],[0,1])
        self.assertEqual([r["net"] for r in m["chart"]["equity"]],[650.,325.])
        self.assertEqual([r["drawdown"] for r in m["chart"]["equity"]],[0.,325.])
        self.assertEqual([r["day"] for r in m["session_summary"]],[self.first,self.second])
        self.assertEqual([r["bars"] for r in m["session_summary"]],[375,375])
        self.assertEqual(m["source_binding"]["series_id"],self.key)
        # Actual exact independent re-execution without archive access.
        exported=json.loads(response["model_export"])
        self.f.db.close()
        (self.f.home/"gb_dhan.db").unlink()
        self.assertEqual(reproduce(engine,exported),exported)
        tampered=copy.deepcopy(exported)
        tampered["chart"]["equity"][1]["net"]=999
        tampered["receipt_sha256"]=digest({k:v for k,v in tampered.items() if k!="receipt_sha256"})
        with self.assertRaisesRegex(ValueError,"reproduction differs"):
            reproduce(engine,tampered)

    def test_missing_explicit_date_refuses_partial_aggregate(self):
        response=self.run_set([self.first,"2025-01-06"])
        self.assertEqual(response["state"],"requested_sessions_unavailable")
        self.assertNotIn("model",response);self.assertNotIn("model_export",response)
        self.assertEqual(response["sessions"],[
            dict(day=self.first,bars=375,state="complete"),
            dict(day="2025-01-06",bars=0,state="missing_session")])
        self.f.db.execute("DELETE FROM bars WHERE series_id=? AND ts=?",(self.key,self.start2+60))
        self.f.db.commit()
        response=self.run_set([self.first,self.second])
        self.assertEqual(response["state"],"requested_sessions_unavailable")
        self.assertEqual(response["sessions"][1]["state"],"incomplete_session")
        self.assertNotIn("model",response)

    def test_all_dates_from_one_sqlite_read_transaction(self):
        original=mapped_session.session_row_state
        touched=[]
        def after_first(rows,start,interval):
            result=original(rows,start,interval)
            if start==self.f.start and not touched:
                # Concurrent WAL writer modifies the second session after
                # the read snapshot began; same read must not see it.
                with sqlite3.connect(self.f.home/"gb_dhan.db",timeout=2) as writer:
                    writer.execute("UPDATE bars SET o=120,h=121,l=119,c=120 WHERE series_id=? AND ts=?",
                                   (self.key,self.start2+15*60))
                touched.append(True)
            return result
        with patch.object(mapped_session,"session_row_state",side_effect=after_first):
            initial=self.run_set([self.first,self.second])["model"]
        self.assertEqual(touched,[True])
        self.assertEqual([r["net"] for r in initial["sessions"]],[650.,-325.])
        later=self.run_set([self.first,self.second])["model"]
        self.assertEqual([r["net"] for r in later["sessions"]],[650.,1300.])
        self.assertNotEqual(initial["source_set_sha256"],later["source_set_sha256"])

    def test_reject_duplicate_future_and_unavailable_model_scope(self):
        for dates in ([],[self.first,self.first],["2099-01-01"],[f"2025-01-{i:02d}" for i in range(1,12)]):
            with self.subTest(dates=dates),self.assertRaises(ValueError):
                self.run_set(dates)
        with self.assertRaises(ValueError):
            mapped_session.review(engine,self.f.home,self.request([self.first],day=self.second))
        self.f.settings["general"]["to"]=self.first
        response=self.run_set([self.first,self.second])
        self.assertEqual(response["state"],"outside_strategy_dates");self.assertNotIn("model",response)
        self.f.settings["general"]["to"]=""
        self.f.settings["cases"][0]["basket"]["mtm_sl"]=100
        response=self.run_set([self.first,self.second])
        self.assertEqual(response["state"],"session_model_unavailable")
        self.assertEqual(response["unavailable_day"],self.first)
        self.assertNotIn("model",response)


if __name__=="__main__":unittest.main()
