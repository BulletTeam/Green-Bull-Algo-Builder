"""Synthetic retained evidence exercises the reviewed weekly alert contract."""
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
from unittest import TestCase
from zoneinfo import ZoneInfo
from gb_backend.database.saved_scan_alerts import rule_definition,eligible
from gb_backend.database.weekly_alert_evidence import weekly_receipt
from gb_backend.ai.research_evidence import canonical
from gb_backend.database.reference_plans import session_row

IST=ZoneInfo("Asia/Kolkata")

class WeeklyAlertTests(TestCase):
    def setUp(self):
        _,self.criteria=rule_definition(dict(name="Week cross",exchange="NSE",symbol="ABC",
            field="close",operator="cross_above",threshold="100",params={},timeframe="weekly"))
        self.now=datetime(2024,6,17,10,tzinfo=timezone.utc)
        bars=[];calendar={}
        start=date(2024,6,3)
        for offset in range(14):
            day=start+timedelta(days=offset);key=day.isoformat()
            opened=day.weekday()<5 and day!=date(2024,6,13)
            url="https://www.nseindia.com/market-data/holiday-calendar"
            row=session_row("NSE_EQ",key,"open" if opened else "closed",url,[("09:15","15:30",url)] if opened else [])
            calendar[key]=dict(row,source_review=dict(fetched_at="2024-06-01T08:00:00+00:00",
                    valid_from="2024-06-03",valid_through="2024-06-16"),batch_digest="a"*64)
            if opened:
                price="90" if offset<7 else "120"
                bars.append(dict(day=key,fetched_at=key+"T16:00:00+05:30",open=price,high=price,low=price,close=price,
                    volume="100",price_basis="auto_adjust_false"))
        self.data=dict(symbol="ABC",exchange="NSE",source="stored_yahoo_daily",status="stored_history",
            live=False,execution_eligible=False,instrument=dict(id="00000000-0000-4000-8000-000000000001",isin="INE123A01001"),
            bars=bars,reviewed_calendar=calendar)

    def test_exact_holiday_week_and_cross(self):
        self.assertTrue(eligible(self.criteria))
        self.assertFalse(eligible(dict(self.criteria,symbols=["ABC","XYZ"])))
        self.assertFalse(eligible(dict(self.criteria,filters={"group":"all","children":[self.criteria["filters"]]})))
        r=weekly_receipt(self.criteria,self.data,self.now)
        self.assertEqual(r["state"],"match",r)
        self.assertEqual((r["week_start"],r["week_end_exclusive"],r["observed_day"]),("2024-06-10","2024-06-17","2024-06-14"))
        self.assertEqual((r["calendar"]["expected_sessions"],len(r["calendar"]["reviewed_days"]),r["verified_periods"]),(4,7,2))
        cond,=r["items"][0]["conditions"]
        self.assertEqual((cond["left"],cond["previous_left"],cond["right"]),("120","90","100"))
        self.assertEqual(r["calendar"]["calendar_evidence_sha256"],canonical(r["calendar"]["reviewed_days"])[1])
        self.assertFalse(r["live"]);self.assertFalse(r["execution_eligible"])

    def test_latest_week_unknown_or_incomplete_never_fallback(self):
        for mutation in ("missing_day","unknown_weekend","missing_basis","preclose","future_clock","unreviewed_calendar","future_review","closed_extra"):
            with self.subTest(mutation=mutation):
                data=deepcopy(self.data)
                if mutation=="missing_day":data["bars"].pop()
                elif mutation=="unknown_weekend":del data["reviewed_calendar"]["2024-06-16"]
                elif mutation=="missing_basis":data["bars"][-1]["price_basis"]="unknown"
                elif mutation=="preclose":data["bars"][-1]["fetched_at"]="2024-06-14T15:29:59+05:30"
                elif mutation=="future_clock":data["bars"][-1]["fetched_at"]="2024-06-18T10:00:00+00:00"
                elif mutation=="unreviewed_calendar":data["reviewed_calendar"]["2024-06-15"]["source_review"]=None
                elif mutation=="future_review":data["reviewed_calendar"]["2024-06-15"]["source_review"]["fetched_at"]="2024-06-18T08:00:00+00:00"
                else:
                    data["bars"].append(dict(data["bars"][-1],day="2024-06-15",fetched_at="2024-06-15T16:00:00+05:30"))
                r=weekly_receipt(self.criteria,data,self.now)
                self.assertEqual(r["state"],"unavailable",r);self.assertEqual(r["items"],[])

    def test_gap_breaks_contiguous_cross_and_open_week_excluded(self):
        data=deepcopy(self.data);data["bars"].pop(0)
        r=weekly_receipt(self.criteria,data,self.now)
        self.assertEqual(r["state"],"unavailable",r)
        self.assertEqual(r["verified_periods"],1)
        self.assertEqual(r["reason"],"condition_history_unavailable")
        altered=dict(self.criteria,filters=dict(self.criteria["filters"],op="gt"))
        self.assertEqual(weekly_receipt(altered,data,self.now)["state"],"match")
        # On Friday of the newer week only the previous completed Mon–Sun is
        # eligible; never use the newer week's higher partial observations.
        friday=datetime(2024,6,14,10,tzinfo=timezone.utc)
        prefix=deepcopy(self.data);prefix["bars"]=[x for x in prefix["bars"] if x["day"]<"2024-06-14"]
        r=weekly_receipt(altered,prefix,friday)
        self.assertEqual((r["week_start"],r["observed_day"],r["state"]),("2024-06-03","2024-06-07","no_match"))
