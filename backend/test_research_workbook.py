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
            self.assertIn(b"reported_volume",z.read("xl/worksheets/sheet3.xml"))
            self.assertIn(b"INR",z.read("xl/worksheets/sheet3.xml"))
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
            modify("xl/worksheets/sheet2.xml",lambda x:x.replace(b"<is>",b"<f>1+2</f><is>",1)),
            modify("xl/worksheets/sheet3.xml",lambda x:x.replace(b"<is>",b"<f>1+2</f><is>",1)),
            modify("xl/_rels/workbook.xml.rels",lambda x:x.replace(b'Target="worksheets/sheet2.xml"',b'Target="worksheets/sheet1.xml"')),
            modify("xl/_rels/workbook.xml.rels",lambda x:x.replace(b'Target="worksheets/sheet1.xml"',b'Target="https://example.com/a" TargetMode="External"')),
            modify("",lambda x:x,("xl/vbaProject.bin",b"macro")),
            modify("xl/worksheets/sheet1.xml",lambda x:x+b" "*270000),
            "not base64",
        ):
            with self.subTest(bad=bad[:60]),self.assertRaises(ValueError):import_workbook(bad)

    def test_export_rejects_oversized_xml_and_archive(self):
        from unittest.mock import patch
        cells={"A1":"1"};result=evaluate_sheet(cells,[])
        with patch("gb_backend.ai.research_workbook.MAX_XML",100):
            with self.assertRaisesRegex(ValueError,"XML exceeds export bound"):
                export_workbook(cells,result)
        with patch("gb_backend.ai.research_workbook.MAX_ARCHIVE",100):
            with self.assertRaisesRegex(ValueError,"archive exceeds export bound"):
                export_workbook(cells,result)

    def test_literal_cell_ambiguity_and_numeric_lexical_bounds(self):
        cells={"A1":"1"}
        book=export_workbook(cells,evaluate_sheet(cells,[]))
        def replace_cell(cell):
            out=io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(book))) as old,zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
                for name in old.namelist():
                    data=old.read(name)
                    if name=="xl/worksheets/sheet1.xml":
                        start=data.index(b'<c r="A1"')
                        end=data.index(b'</c>',start)+4
                        data=data[:start]+cell+data[end:]
                    z.writestr(name,data)
            return base64.b64encode(out.getvalue()).decode()
        for cell in (
            b'<c r="A1" t="n"><v>1</v><v>2</v></c>',
            b'<c r="A1" t="inlineStr"><is><t>1</t></is><v>2</v></c>',
            b'<c r="A1" t="inlineStr"><is><t>1</t></is><is><t>2</t></is></c>',
            b'<c r="A1" t="n"><is><t>1</t></is><v>2</v></c>',
            b'<c r="A1" t="n"><v>1_0</v></c>',
            b'<c r="A1" t="n"><v>0E+999999999</v></c>',
            b'<c r="A1" t="n"><v>1<x/>2</v></c>',
        ):
            with self.subTest(cell=cell),self.assertRaises(ValueError):
                import_workbook(replace_cell(cell))
        self.assertEqual(import_workbook(replace_cell(b'<c r="A1" t="n"><v>-1.25E+2</v></c>')),{"A1":"-125"})
        self.assertEqual(import_workbook(replace_cell(b'<c r="A1" t="n"><v>0</v></c>')),{"A1":"0"})

    def test_export_closes_calculation_graph_into_plain_values(self):
        import xml.etree.ElementTree as ET
        cells={"A1":"17","A2":"13","B1":"=SUM(A1:A2)","C1":"=B1*2"}
        result=evaluate_sheet(cells,[])
        packet=export_workbook(cells,result)
        self.assertEqual(import_workbook(packet),{"A1":"17","A2":"13","B1":"30","C1":"60"})
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(packet))) as package:
            for member in package.namelist():
                if not member.endswith(".xml"):
                    continue
                contents=ET.fromstring(package.read(member))
                self.assertFalse(any(x.tag.rsplit("}",1)[-1] in ("f","externalLink","macroSheet") for x in contents.iter()))
        cells["A1"]="18"
        self.assertEqual(import_workbook(packet)["C1"],"60")
