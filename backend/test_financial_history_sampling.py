"""Financial history selection contract at the actual SQL query boundary."""
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from gb_backend.database.financial_facts import research_history


class Connection:
    def __init__(self,rows):
        self.rows=rows
        self.statement=None
        self.params=None

    def execute(self,statement,params):
        self.statement=str(statement)
        self.params=params
        return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:self.rows))


def row(period,day,rank,value):
    return dict(dataset="income_stmt",metric="Net Income",source="yahoo",period=period,
                published_day=period,observed_at=day,version="a"*64,value=Decimal(value),
                unit="INR",period_revision_rank=rank)


class FinancialHistorySamplingTests(TestCase):
    def test_distinct_period_first_query_and_bounded_output(self):
        a,b=date(2024,3,31),date(2025,3,31)
        start=datetime(2025,4,1,tzinfo=timezone.utc)
        # Emulate rows returned in the SQL's rank-first ordering: newest
        # evidence of both periods first, then older same-period revisions.
        rows=[row(b,start+timedelta(days=30),1,"200"),
              row(a,start+timedelta(days=1),1,"100")]
        rows.extend(row(b,start+timedelta(days=30-i),i+1,str(200-i)) for i in range(1,16))
        c=Connection(rows)
        report=research_history(c,"instrument-fixture",through_day=date(2025,5,2))
        self.assertIn("row_number() OVER (PARTITION BY period ORDER BY observed_at DESC)",c.statement)
        self.assertIn("ORDER BY period_revision_rank,period DESC,observed_at DESC LIMIT 17",c.statement)
        self.assertEqual(len(report["facts"]),16)
        self.assertEqual({x["period"] for x in report["facts"]},{a.isoformat(),b.isoformat()})
        self.assertEqual(report["truncated"],[dict(dataset="income_stmt",metric="Net Income")])
        self.assertTrue(all("period_revision_rank" not in x for x in report["facts"]))
        self.assertEqual(report["facts"][0]["value"],"200")
        self.assertEqual(report["facts"][-1]["value"],"100")
        self.assertEqual(c.params["through"],date(2025,5,2))
        self.assertEqual(report["per_metric_limit"],16)
