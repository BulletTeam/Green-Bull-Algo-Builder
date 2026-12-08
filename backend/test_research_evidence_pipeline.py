"""Integrated read-only research evidence contracts across comparative tools."""
from datetime import date,timedelta
from decimal import Decimal
from unittest import TestCase
from gb_backend.ai.market_workbench import price_equation,financial_history
from gb_backend.ai.research_evidence import evidence,relationships,canonical
from gb_backend.ai.scan_receipts import observation_digest,seal_page
from gb_backend.ai.research_artifacts import dataset,pinned_results


def history(symbol,missing=()):
    bars=[]
    for i in range(30):
        if i in missing:continue
        day=(date(2026,1,1)+timedelta(days=i)).isoformat()
        close=100+i
        bars.append(dict(day=day,open=str(close),high=str(close+1),low=str(close-1),
                         close=str(close),volume=None if i==29 else "10",
                         fetched_at=day+"T18:00:00+05:30"))
    return dict(exchange="NSE",symbol=symbol,source="stored_fixture",bars=bars,
                live=False,execution_eligible=False)


class ResearchEvidencePipelineTests(TestCase):
    def test_shared_prices_missing_dates_and_immutable_cross_tool_receipt(self):
        left=history("A");right=history("B",missing=(10,))
        expr=dict(mode="ratio",coefficients={"NSE:A":"1","NSE:B":"1"},offset="0",solve_for=None,target=None)
        ratio=price_equation([left,right],expr)
        rel=relationships(left["bars"],right["bars"])
        self.assertEqual(ratio["common_days"],29)
        self.assertEqual(rel["pairs"],27)
        self.assertTrue(all(Decimal(row["value"])==1 for row in ratio["rows"]))
        self.assertNotIn("2026-01-11",{row["day"] for row in ratio["rows"]})
        self.assertFalse(ratio["execution_eligible"])
        report=dict(left,timeframe="daily",as_of=left["bars"][-1]["day"],
                    advanced_evidence=evidence(left["bars"],[]))
        digest=canonical(report)[1]
        receipt=dict(report_id="00000000-0000-0000-0000-000000000001",evidence_sha256=digest,report=report)
        mapped=dataset(receipt,"2026-01-29","2026-01-30")
        self.assertIsNone(mapped["rows"][-1]["volume"])
        pinned=pinned_results([dict(exchange="NSE",symbol="A",weight="1")],[receipt])
        sealed=seal_page(dict(items=pinned,source_digest=observation_digest(left["bars"])))
        original=sealed["evidence_sha256"]
        pinned[0]["bars"][-1]["close"]="1000"
        self.assertEqual(seal_page(sealed)["evidence_sha256"],original)
        self.assertEqual(sealed["items"][0]["bars"][-1]["close"],"129")
        self.assertEqual(canonical(report)[1],digest)
        self.assertIsNone(report["advanced_evidence"]["xray"][-1]["relative_volume20"])

    def test_mixed_financial_facts_preserve_sources_without_invented_ratios(self):
        bars=history("A")["bars"]
        facts=[dict(dataset="info",metric="pe",value=str(v),source=src,unit="ratio",
              period="2025-12-31",published_day=None,observed_at=f"2026-01-0{i+1}T12:00:00+05:30",
              version="a"*64) for i,(v,src) in enumerate([(10,"a"),(20,"a"),(30,"b"),(40,"b")])]
        report=financial_history(bars,facts)
        self.assertEqual(report["bands"][0]["observations"],4)
        self.assertEqual(report["bands"][0]["comparable_observations"],0)
        self.assertIsNone(report["bands"][0]["median"])
        self.assertEqual({v["source"] for v in report["valuations"]},{"a","b"})
        self.assertTrue(all(e["kind"]=="acquisition" for e in report["events"]))
        self.assertFalse(report["live"])
        self.assertFalse(report["execution_eligible"])
