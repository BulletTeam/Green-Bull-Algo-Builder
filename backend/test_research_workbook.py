import base64
import io
import zipfile
from unittest import TestCase
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.research_workbook import export_workbook,import_workbook

class WorkbookTests(TestCase):
    def test_values_and_provenance_round_trip(self):
        source=dict(exchange="NSE",symbol="ABC",bars=[dict(day="2025-01-01",fetched_at="2025-01-02T00:00:00Z",close="12",volume="0")],metrics={})
        cells={"A1":"NSE:ABC","B1":"=GB.PRICE(A1)","C1":"=B1*2","A2":"-3","B2":"=GB.VOLUME(A1)"}
        result=evaluate_sheet(cells,[source])
        book=export_workbook(cells,result)
        self.assertEqual(import_workbook(book),{"A1":"NSE:ABC","B1":"12","C1":"24","A2":"-3","B2":"0"})
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(book))) as z:
            self.assertIsNone(z.testzip())
            self.assertIn(b"=GB.PRICE(A1)",z.read("xl/worksheets/sheet2.xml"))
            self.assertIn(b"2025-01-02T00:00:00Z",z.read("xl/worksheets/sheet3.xml"))
            self.assertNotIn(b"<f>",z.read("xl/worksheets/sheet2.xml"))

    def test_reject_formula_external_and_oversize_archives(self):
        book=export_workbook({"A1":"1"},evaluate_sheet({"A1":"1"},[]))
        def modify(path,transform,extra=None):
            out=io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(book))) as old,zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
                for name in old.namelist():
                    data=old.read(name)
                    z.writestr(name,transform(data) if name==path else data)
                if extra:z.writestr(*extra)
            return base64.b64encode(out.getvalue()).decode()
        for bad in (
            modify("xl/worksheets/sheet1.xml",lambda x:x.replace(b"<is>",b"<f>1+2</f><is>",1)),
            modify("xl/_rels/workbook.xml.rels",lambda x:x.replace(b'Target="worksheets/sheet1.xml"',b'Target="https://example.com/a" TargetMode="External"')),
            modify("",lambda x:x,("xl/vbaProject.bin",b"macro")),
            modify("xl/worksheets/sheet1.xml",lambda x:x+b" "*270000),
            "not base64",
        ):
            with self.subTest(bad=bad[:60]),self.assertRaises(ValueError):import_workbook(bad)

    def test_export_preserves_missing_values_and_transitive_pinned_receipts(self):
        from xml.etree import ElementTree as ET

        cells = {"A1": "NSE:INFY", "A2": "2025-01-01", "B1": "=GB.CLOSEAT(A1,A2)",
                 "C1": "=B1*2", "D1": "=GB.VOLUMEAT(A1,A2)"}
        report = {"exchange": "NSE", "symbol": "INFY", "report_id": "snapshot-a", "evidence_sha256": "a" * 64,
                  "bars": [{"day": cells["A2"], "fetched_at": "2025-01-02T10:00:00Z", "close": "12", "volume": None}]}
        output = export_workbook(cells, evaluate_sheet(cells, [report]))
        values = import_workbook(output)
        self.assertEqual((values["C1"], values["D1"]), ("24", "#UNAVAILABLE"))
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(output))) as archive:
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet3.xml"))
            rows = [[t.text for t in row.findall(".//{*}t")] for row in sheet.findall(".//{*}row")]
        expected = ["NSE:INFY", "CLOSEAT", cells["A2"], report["bars"][0]["fetched_at"],
                    report["report_id"], report["evidence_sha256"]]
        self.assertIn(["C1", *expected], rows)
        self.assertIn(["B1", *expected], rows)
        self.assertFalse(any(row[0] == "D1" for row in rows))
