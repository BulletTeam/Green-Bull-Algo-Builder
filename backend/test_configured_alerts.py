"""Alert Center is a first-class bounded input into the canonical saved scan engine."""
from datetime import datetime
from unittest import TestCase

from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page
from gb_backend.database.saved_scan_alerts import rule_definition,evaluate_page

class ConfiguredAlertTests(TestCase):
    def setUp(self):
        self.body=dict(name="Close",exchange="NSE",symbol="ABC",field="close",operator="gt",threshold="100",params={})
    def test_canonical_definition(self):
        name,criteria=rule_definition(self.body)
        self.assertEqual(name,"Close")
        self.assertEqual(criteria,dict(exchange="NSE",as_of=None,timeframe="daily",symbols=["ABC"],
            filters=dict(left=dict(field="close",offset=0),op="gt",right=dict(number="100"))))
        _,rsi=rule_definition(dict(self.body,field="rsi",params={"period":21},threshold="40"))
        self.assertEqual(rsi["filters"]["left"],{"indicator":"rsi","params":{"period":21},"offset":0})
        for patch in (dict(field="unknown"),dict(symbol="abc"),dict(threshold="NaN"),dict(params={"period":14}),
                      dict(operator="unknown"),dict(field="rsi",params={"period":1}),dict(exchange="FAKE"),
                      dict(field="macd",params={"fast":20,"slow":10,"signal":9}),dict(name=" ")):
            with self.subTest(patch=patch),self.assertRaises(ValueError):rule_definition(dict(self.body,**patch))
        with self.assertRaises(ValueError):rule_definition(dict(self.body,owner_id="foreign"))
    def test_exact_condition_evidence(self):
        _,criteria=rule_definition(self.body)
        f=criteria["filters"];condition=dict(left="120",right="100",previous_left=None,previous_right=None,
            path=[],op="gt",matched=True,left_operand=f["left"],right_operand=f["right"])
        row=dict(instrument_id="one",symbol="ABC",exchange="NSE",day="2024-10-10",fetched_at="2024-10-10T16:00:00+05:30",
            state="match",observation_sha256="a"*64,conditions=[condition])
        page=dict(criteria=criteria,criteria_sha256=canonical(criteria)[1],source="stored_yahoo_daily",live=False,
            execution_eligible=False,next=None,missing_catalog_symbols=[],page_snapshot_atomic=True,timeframe="daily",items=[row])
        cal=dict(trade_day="2024-10-10",spans=[[555,930]])
        now=datetime.fromisoformat("2024-10-11T09:00:00+00:00")
        receipt=evaluate_page(criteria,seal_page(page),cal,now)
        self.assertEqual(receipt["items"][0]["conditions"],[condition])
        for bad in ([],[dict(condition,matched=False)],[dict(condition,right_operand={"number":"101"})]):
            result=evaluate_page(criteria,seal_page(dict(page,items=[dict(row,conditions=bad)])),cal,now)
            self.assertEqual(result["state"],"unavailable")
