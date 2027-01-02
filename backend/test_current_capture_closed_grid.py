"""Current capture scheduling regression: pure fixture, real PG exercise in pg_index_minutes_ci."""
from contextlib import nullcontext
from datetime import date,datetime,timedelta
import unittest
from unittest.mock import Mock,patch
from uuid import UUID
import gap_recovery as m


class ClosedGridTests(unittest.TestCase):
    day=date(2022,2,9)
    iid=str(UUID(int=1))
    spans=[[555,557],[561,563]]
    mapping=dict(instrument_id=iid,segment="NSE_FNO",source_key="NSE_FO|fixture",
                 kind="option",spans=spans)

    def stamp(self,minute):
        return datetime.combine(self.day,datetime.min.time(),m.IST)+timedelta(minutes=minute)

    def bar(self,minute):
        return [self.stamp(minute).isoformat(),100,101,99,100,10,5]

    def fixture(self,present):
        pool=Mock();pool.transaction.side_effect=lambda:nullcontext(object())
        calls=[]
        def access(c,sql,**params):
            calls.append((sql,params));result=Mock()
            if "FROM gb_market.minute_source_mapping m" in sql:
                result.mappings.return_value.first.return_value=self.mapping
            elif "SELECT DISTINCT minute_start FROM gb_market.minute_observations" in sql:
                result.scalars.return_value.all.return_value=[self.stamp(i) for i in present]
            elif "INSERT INTO gb_market.minute_observations" in sql:
                result.rowcount=0 if params["slot"] in [self.stamp(i) for i in present] else 1
            else:
                self.fail("unexpected query: "+sql)
            return result
        return pool,calls,access

    def test_closed_complete_exact_provider_grid_uses_no_transport(self):
        pool,calls,access=self.fixture([555,556,561,562])
        fetch=Mock(side_effect=AssertionError("unexpected request for a complete day"))
        with patch.object(m,"_db",side_effect=access):
            cursor,receipt=m.capture_current_once(pool,"upstox",fetch,
                clock=lambda:self.stamp(563)+timedelta(seconds=5))
        self.assertEqual(cursor,self.iid)
        self.assertEqual(receipt,dict(state="idle",observed=0,stored=0))
        fetch.assert_not_called()
        self.assertEqual(len(calls),2)
        sql,params=calls[1]
        for predicate in ("segment=:segment","trade_day=:day","provider=:provider",
                          "source_key=:source_key","finality='provider_final'","SELECT DISTINCT"):
            self.assertIn(predicate,sql)
        self.assertEqual(params["day"],self.day)
        self.assertEqual(params["provider"],"upstox")
        self.assertEqual(params["source_key"],self.mapping["source_key"])

    def test_closed_partial_grid_still_fetches_and_appends_without_overwrite(self):
        pool,calls,access=self.fixture([555,556,561])
        fetch=Mock(return_value=[self.bar(i) for i in [555,556,561,562]])
        with patch.object(m,"_db",side_effect=access):
            cursor,receipt=m.capture_current_once(pool,"upstox",fetch,
                clock=lambda:self.stamp(563)+timedelta(seconds=5))
        fetch.assert_called_once_with(self.mapping["source_key"],self.day)
        self.assertEqual(receipt,dict(state="captured",observed=4,stored=1))
        self.assertEqual(len(calls),6)
        for sql,_ in calls[2:]:
            self.assertIn("DO NOTHING",sql)
            self.assertNotIn("DO UPDATE",sql)

    def test_first_split_session_uses_live_capture_and_ignores_future_session(self):
        pool,calls,access=self.fixture([])
        fetch=Mock(return_value=[self.bar(555),self.bar(556),self.bar(561)])
        with patch.object(m,"_db",side_effect=access):
            _,receipt=m.capture_current_once(pool,"upstox",fetch,
                clock=lambda:self.stamp(557)+timedelta(seconds=5))
        self.assertEqual(receipt,dict(state="captured",observed=2,stored=2))
        self.assertEqual(len(calls),3)
        self.assertTrue(all("SELECT DISTINCT" not in sql for sql,_ in calls))

    def test_last_minute_remains_eligible_after_close_grace(self):
        pool,calls,access=self.fixture([555,556,561])
        fetch=Mock(return_value=[self.bar(i) for i in [555,556,561,562]])
        with patch.object(m,"_db",side_effect=access):
            _,before=m.capture_current_once(pool,"upstox",fetch,
                clock=lambda:self.stamp(563)+timedelta(seconds=4))
            _,after=m.capture_current_once(pool,"upstox",fetch,
                clock=lambda:self.stamp(563)+timedelta(seconds=5))
        self.assertEqual(before,dict(state="captured",observed=3,stored=0))
        self.assertEqual(after,dict(state="captured",observed=4,stored=1))
        self.assertEqual(fetch.call_count,2)

    def test_pause_during_closed_grid_preflight_denies_fetch(self):
        pool,calls,access=self.fixture([555,556,561,562])
        fetch=Mock();guard=Mock(side_effect=[None,"paused"])
        with patch.object(m,"_db",side_effect=access):
            _,receipt=m.capture_current_once(pool,"upstox",fetch,guard=guard,
                clock=lambda:self.stamp(563)+timedelta(seconds=5))
        self.assertEqual(receipt["state"],"paused")
        fetch.assert_not_called()
        self.assertEqual(len(calls),1)
