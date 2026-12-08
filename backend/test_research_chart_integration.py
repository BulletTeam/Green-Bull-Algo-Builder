"""Combined stored-market chart, cache, research sheet and workbook contract."""
from datetime import date,timedelta
from decimal import Decimal
from unittest import TestCase
import base64
import io
import zipfile

from gb_backend.ai.instrument_research import chart_sma_series
from gb_backend.ai.prepared_math import prepared_daily_metrics
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.research_workbook import export_workbook,import_workbook


class ResearchChartIntegrationTests(TestCase):
    def test_source_revision_reaches_chart_metrics_grid_and_export(self):
        rows=[]
        for i in range(50):
            day=(date(2026,1,1)+timedelta(days=i)).isoformat()
            price=100+i
            rows.append(dict(day=day,open=str(price),high=str(price+1),
                low=str(price-1),close=str(price),volume="10",fetched_at=day+"T18:00:00+05:30"))
        first=prepared_daily_metrics(rows)
        self.assertEqual(first["sma20"],"139.5000")
        self.assertEqual(first["atr14"],"2.0000")
        first["sma20"]="tampered"
        self.assertEqual(prepared_daily_metrics(rows)["sma20"],"139.5000")
        corrected=[dict(r) for r in rows]
        corrected[-1].update(close="145",low="144",volume=None,
                             fetched_at="2026-02-20T18:00:00+05:30")
        metrics=prepared_daily_metrics(corrected)
        self.assertEqual(metrics["sma20"],"139.3000")
        self.assertNotEqual(metrics["sample_max_drawdown_pct"],"0.0000")
        overlay=chart_sma_series(corrected)[-1]
        self.assertEqual((overlay["sma20"],overlay["sma50"]),(metrics["sma20"],metrics["sma50"]))
        source=dict(exchange="NSE",symbol="FIXTURE",bars=corrected,metrics=metrics,
                    report_id="00000000-0000-0000-0000-000000000001",evidence_sha256="a"*64)
        cells={"A1":"NSE:FIXTURE","B1":"=GB.PRICE(A1)","B2":"=GB.SMA20(A1)",
               "B3":"=GB.VOLUME(A1)","C1":"=B1-B2"}
        result=evaluate_sheet(cells,[source])
        self.assertEqual(Decimal(result["cells"]["C1"]["value"]),Decimal("5.7"))
        self.assertEqual(result["cells"]["B3"]["error"],"UNAVAILABLE")
        self.assertFalse(result["live"])
        self.assertFalse(result["execution_eligible"])
        self.assertEqual({r["field"] for r in result["lineage"]["C1"]},{"PRICE","SMA20"})
        for ref in result["lineage"]["C1"]:
            self.assertEqual(ref["unit"],"INR")
            self.assertEqual(ref["fetched_at"],corrected[-1]["fetched_at"])
            self.assertEqual(ref["report_id"],source["report_id"])
        workbook=export_workbook(cells,result)
        exported=import_workbook(workbook)
        self.assertEqual(exported["B1"],"145")
        self.assertEqual(exported["B3"],"#UNAVAILABLE")
        self.assertEqual(Decimal(exported["C1"]),Decimal("5.7"))
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(workbook))) as archive:
            evidence=archive.read("xl/worksheets/sheet3.xml")
            self.assertIn(b"2026-02-20T18:00:00+05:30",evidence)
            self.assertIn(b"INR",evidence)
        self.assertEqual(prepared_daily_metrics(rows)["sma20"],"139.5000")
