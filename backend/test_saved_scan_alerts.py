from datetime import datetime,timezone
from unittest import TestCase
from gb_backend.database.saved_scan_alerts import eligible,evaluate_page,positive_notice,_first_notice
from gb_backend.ai.scan_receipts import seal_page
from gb_backend.ai.research_evidence import canonical

class SavedAlertTests(TestCase):
    def setUp(self):
        self.criteria=dict(exchange="NSE",as_of=None,timeframe="daily",symbols=["ABC"])
        self.calendar=dict(trade_day="2024-10-10",spans=[[555,930]])
        self.now=datetime.fromisoformat("2024-10-11T09:00:00+00:00")
        self.row=dict(instrument_id="fixture",symbol="ABC",exchange="NSE",day="2024-10-10",
            fetched_at="2024-10-10T16:00:00+05:30",state="match",observation_sha256="a"*64)
        self.page=dict(criteria=self.criteria,criteria_sha256=canonical(self.criteria)[1],source="stored_yahoo_daily",
            live=False,execution_eligible=False,next=None,missing_catalog_symbols=[],page_snapshot_atomic=True,
            timeframe="daily",items=[self.row])
    def evaluate(self,page=None,calendar=True):
        return evaluate_page(self.criteria,seal_page(self.page if page is None else page),self.calendar if calendar else None,self.now)
    def test_exact_current_and_preclose_abstention(self):
        self.assertTrue(eligible(self.criteria))
        self.assertEqual(self.evaluate()["state"],"match")
        for row in (dict(self.row,fetched_at="2024-10-10T15:29:59+05:30"),dict(self.row,day="2024-10-09"),
                    dict(self.row,state="unknown"),dict(self.row,exchange="BSE")):
            with self.subTest(row=row):self.assertEqual(self.evaluate(dict(self.page,items=[row]))["state"],"unavailable")
        self.assertEqual(self.evaluate(dict(self.page,items=[dict(self.row,state="no_match")]))["state"],"no_match")
        self.assertEqual(self.evaluate(calendar=False)["state"],"unavailable")
    def test_exact_seal_and_explicit_scope(self):
        for criteria in (dict(self.criteria,symbols=[]),dict(self.criteria,timeframe="weekly"),dict(self.criteria,as_of="2024-10-10")):
            self.assertFalse(eligible(criteria))
        tampered=seal_page(self.page);tampered["items"][0]["state"]="no_match"
        self.assertEqual(evaluate_page(self.criteria,tampered,self.calendar,self.now)["state"],"unavailable")
        for page in (dict(self.page,items=[]),dict(self.page,items=[self.row,self.row]),dict(self.page,missing_catalog_symbols=["B"])):
            self.assertEqual(self.evaluate(page)["state"],"unavailable")

    def test_first_exact_notice_survives_later_match_count_and_detects_tamper(self):
        original=dict(self.evaluate(),scan_id="test",scan_digest="b"*64)
        event="scan:"+"c"*64
        def sealed(value):
            r={k:v for k,v in value.items() if k!="receipt_sha256"}
            return dict(r,receipt_sha256=canonical(r)[1])
        legacy=sealed(original)
        first=sealed(dict(original,notice_state="recorded",notice_event_id=event))
        corrected=dict(original,items=[self.row,dict(self.row,symbol="SECOND")])
        expected=positive_notice("test",original)
        self.assertIn("1 match(es)",expected["message"])
        self.assertIn("2 match(es)",positive_notice("test",corrected)["message"])
        self.assertEqual(_first_notice("test",legacy,corrected,event),expected)
        self.assertEqual(_first_notice("test",first,corrected,event),expected)
        self.assertIsNone(_first_notice("test",dict(first,items=corrected["items"]),corrected,event))
        self.assertIsNone(_first_notice("test",sealed(dict(first,notice_event_id="other")),corrected,event))
        self.assertIsNone(_first_notice("test",sealed(dict(first,notice_state="conflicting_event")),corrected,event))
        self.assertIsNone(_first_notice("test",sealed(dict(first,scan_digest="0"*64)),corrected,event))
