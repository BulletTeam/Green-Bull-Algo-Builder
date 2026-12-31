"""Synthetic retained-minute alert evidence; no provider or production data."""
import unittest
from copy import deepcopy
from datetime import datetime,timedelta
from uuid import UUID
from gb_backend.database.reference_plans import session_row,calendar_source_review
from gb_backend.database.intraday_alert_evidence import intraday_receipt,SOURCE
from gb_backend.database.saved_scan_alerts import rule_definition,eligible
from gb_backend.ai.advanced_scan import evaluate

DAY="2024-07-09"
START=datetime.fromisoformat(DAY+"T09:15:00+05:30")
NOW=START+timedelta(minutes=2,seconds=5)

def fixture(op="cross_above",field="close",spans=(("09:15","15:30"),)):
    _,criteria=rule_definition(dict(name="Fixture",exchange="NSE",symbol="FIXTURE",field=field,
        operator=op,threshold="100",params={},timeframe="intraday"))
    url="https://www.nseindia.com/market-data/holiday-calendar"
    calendar=session_row("NSE_EQ",DAY,"open",url,[(a,b,url) for a,b in spans])
    calendar["batch_digest"]="a"*64
    calendar["source_review"]=calendar_source_review(DAY,dict(fetched_at=DAY+"T08:00:00+05:30",valid_from=DAY,valid_through=DAY))
    def row(i,close):
        mark=START+timedelta(minutes=i)
        return dict(minute_start=mark.isoformat(),observed_at=(mark+timedelta(seconds=62)).isoformat(),
            source_digest=str(i+1)*64,finality="provider_final",revision_ties=1,open="100",high="120",low="80",
            close=str(close),volume="500")
    return criteria,dict(source=SOURCE,exchange="NSE",symbol="FIXTURE",trade_day=DAY,live=False,execution_eligible=False,
        instrument=dict(instrument_id=str(UUID(int=1)),isin="INE123Z01001",kind="equity",segment="NSE_EQ",
            source_key="NSE_EQ|INE123Z01001",identity_digest="b"*64,mapping_digest="c"*64),
        calendar=calendar,rows=[row(0,90),row(1,110)])

class IntradayAlertEvidenceTests(unittest.TestCase):
    def test_cross_exact_latest(self):
        criteria,data=fixture()
        self.assertTrue(eligible(criteria))
        result=intraday_receipt(criteria,data,NOW)
        self.assertEqual(result["state"],"match")
        self.assertEqual(result["observed_minute"],(START+timedelta(minutes=1)).isoformat())
        self.assertEqual(result["expected_minutes"],2)
        cond=result["items"][0]["conditions"][0]
        self.assertEqual((cond["left"],cond["previous_left"],cond["right"]),("110","90","100"))
        self.assertFalse(result["live"]);self.assertFalse(result["execution_eligible"])

    def test_negative_and_unknown(self):
        criteria,data=fixture()
        data["rows"][-1]["close"]="95"
        self.assertEqual(intraday_receipt(criteria,data,NOW)["state"],"no_match")
        for alter in (
            lambda d:d["rows"].pop(0),
            lambda d:d["rows"].pop(),
            lambda d:d["rows"].reverse(),
            lambda d:d["rows"][-1].update(revision_ties=2),
            lambda d:d["rows"][-1].update(finality="sampled"),
            lambda d:d["rows"][-1].update(observed_at=(NOW+timedelta(seconds=1)).isoformat()),
            lambda d:d["rows"][-1].update(observed_at=(START+timedelta(minutes=1)).isoformat()),
            lambda d:d["instrument"].update(kind="index"),
            lambda d:d["instrument"].update(source_key="NSE_EQ|FOREIGN"),
            lambda d:d["instrument"].update(mapping_digest="bad"),
            lambda d:d["calendar"].update(source_review=None),
            lambda d:d["calendar"]["source_review"].update(fetched_at=(NOW+timedelta(seconds=1)).isoformat()),
            lambda d:d.update(source="stored_yahoo_daily"),
        ):
            altered=deepcopy(data);alter(altered)
            self.assertEqual(intraday_receipt(criteria,altered,NOW)["state"],"unavailable",altered)
        self.assertEqual(intraday_receipt(criteria,data,NOW+timedelta(minutes=1))["state"],"unavailable")
        self.assertEqual(intraday_receipt(criteria,data,NOW-timedelta(seconds=1))["state"],"unavailable")
        self.assertEqual(intraday_receipt(criteria,data,NOW+timedelta(days=1))["state"],"unavailable")

    def test_split_span_and_volume(self):
        criteria,data=fixture(spans=(("09:15","09:16"),("09:17","15:30")))
        row=data["rows"][1]
        row["minute_start"]=(START+timedelta(minutes=2)).isoformat()
        row["observed_at"]=(START+timedelta(minutes=3,seconds=2)).isoformat()
        result=intraday_receipt(criteria,data,NOW+timedelta(minutes=1))
        self.assertEqual(result["state"],"unavailable")
        self.assertEqual(result["reason"],"condition_history_unavailable")
        criteria,data=fixture("gt","volume")
        data["rows"][-1]["volume"]=None
        self.assertEqual(intraday_receipt(criteria,data,NOW)["state"],"unavailable")

    def test_unsupported_daily_indicator_never_accepted(self):
        _,criteria=rule_definition(dict(name="Daily",exchange="NSE",symbol="FIXTURE",field="rsi",
            operator="gt",threshold="100",params={"period":14}))
        bad=dict(criteria,timeframe="intraday")
        self.assertFalse(eligible(bad))
        with self.assertRaises(ValueError):evaluate([],bad["filters"],intraday_price_only=True)
        with self.assertRaises(ValueError):rule_definition(dict(name="Minute",exchange="NSE",symbol="FIXTURE",
            field="rsi",operator="gt",threshold="100",params={"period":14},timeframe="intraday"))
