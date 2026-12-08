"""Exact provider-listed historical research session, no real broker calls."""
from datetime import date,datetime,timedelta
from unittest import TestCase
from unittest.mock import patch
from gb_backend.brokers.groww import groww_historical_research as h

DAY=date(2025,1,2)
EXP="2025-01-30"
NOW=datetime(2025,2,1,10,tzinfo=h.IST)
CE="NSE-NIFTY-30Jan25-24000-CE"
PE="NSE-NIFTY-30Jan25-24000-PE"
FIRST=(datetime(2025,1,2,9,15)-h.EPOCH)//timedelta(minutes=1)


def sample(option=False):
    row=(FIRST,100,101,99,100,None)
    return dict(rows=[(*row,None) if option else row],expected_minutes=375,missing_minutes=374,
                execution_eligible=False,continuity_verified=False)


class HistoricalProviderScopeTests(TestCase):
    def test_future_month_and_naive_clock_rejected_before_transport(self):
        with patch.object(h,"payload") as provider:
            with self.assertRaises(ValueError):
                h.expiry_list(None,"fixture","NIFTY",2025,3,date(2025,2,1))
            with self.assertRaises(ValueError):
                h.completed_session(None,"fixture","NIFTY",EXP,[CE],DAY.isoformat(),NOW.replace(tzinfo=None))
            provider.assert_not_called()

    def test_exact_completed_session_and_partial_samples(self):
        with patch.object(h,"expiry_list",return_value=[EXP]),patch.object(h,"contract_list",
            return_value=[dict(symbol=CE),dict(symbol=PE)]),patch.object(h,"_fetch_verified",
            side_effect=[sample(),sample(True),sample(True)]) as fetch:
            r=h.completed_session(None,"fixture","NIFTY",EXP,[CE,PE],DAY.isoformat(),NOW)
            self.assertEqual([x["contract"]["symbol"] for x in r["items"]],[CE,PE])
            self.assertEqual(r["spot"]["missing_minutes"],374)
            self.assertFalse(r["execution_eligible"])
            self.assertEqual(fetch.call_count,3)
            self.assertEqual(fetch.call_args_list[0].kwargs["segment"],"CASH")
            self.assertTrue(fetch.call_args_list[1].kwargs["include_oi"])

    def test_invalid_minute_and_count_cannot_enter_research(self):
        good=sample()
        for bad in (dict(good,missing_minutes=0),dict(good,execution_eligible=True),
                    dict(good,expected_minutes=True),dict(good,rows=[(FIRST+375,100,101,99,100,None)]),
                    dict(good,rows=[good["rows"][0],good["rows"][0]],missing_minutes=373)):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                h.completed_sample(bad,DAY)
