"""Bounded literal multi-sheet preview and old single-sheet import compatibility."""
from unittest import TestCase
from hashlib import sha256
from gb_backend.ai.research_workbook import preview_visible_workbook,import_workbook,worksheet,xml,bytes_xml,NS,REL,PKG,CT
from gb_backend.ai.research_evidence import canonical
import base64,io,zipfile

def _write_workbook(names,rows):
    """Independent minimal literal OOXML fixture; no workbook engine."""
    from xml.etree import ElementTree as ET
    wb=xml("workbook",{"xmlns":NS,"xmlns:r":REL});sheets=ET.SubElement(wb,"sheets")
    rels=xml("Relationships",{"xmlns":PKG});root=xml("Relationships",{"xmlns":PKG})
    ET.SubElement(root,"Relationship",Id="rId1",Type=REL+"/officeDocument",Target="xl/workbook.xml")
    types=xml("Types",{"xmlns":CT})
    ET.SubElement(types,"Override",PartName="/xl/workbook.xml",ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    files={}
    for i,(name,value) in enumerate(zip(names,rows),1):
        ET.SubElement(sheets,"sheet",{"name":name,"sheetId":str(i),"r:id":"rId"+str(i)})
        path=f"worksheets/sheet{i}.xml"
        ET.SubElement(rels,"Relationship",Id="rId"+str(i),Type=REL+"/worksheet",Target=path)
        ET.SubElement(types,"Override",PartName="/xl/"+path,ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        files["xl/"+path]=worksheet(value)
    files.update({"[Content_Types].xml":bytes_xml(types),"_rels/.rels":bytes_xml(root),"xl/workbook.xml":bytes_xml(wb),"xl/_rels/workbook.xml.rels":bytes_xml(rels)})
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,value in files.items():z.writestr(name,value)
    return base64.b64encode(stream.getvalue()).decode()

def mutate(encoded,part,change):
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(encoded))) as source:
        files={n:source.read(n) for n in source.namelist()}
    if part in files:files[part]=change(files[part])
    else:files[part]=change(b"")
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_DEFLATED) as out:
        for n,data in files.items():out.writestr(n,data)
    return base64.b64encode(stream.getvalue()).decode()

class VisibleWorkbookImportTest(TestCase):
    def test_named_literal_sheets_exact_digest_and_existing_single(self):
        raw=_write_workbook(
            ["First","বাংলা","Third"],[[["101.25","text"]],[["20",None,"-3"]],[["untouched"]]])
        p=preview_visible_workbook(raw)
        self.assertEqual(p["source_sha256"],sha256(base64.b64decode(raw)).hexdigest())
        self.assertEqual([s["name"] for s in p["sheets"]],["First","বাংলা","Third"])
        self.assertEqual(p["sheets"][1]["cells"],{"A1":"20","C1":"-3"})
        for s in p["sheets"]:
            self.assertEqual(s["sheet_sha256"],canonical(dict(name=s["name"],cells=s["cells"]))[1])
        self.assertEqual(import_workbook(raw),p["sheets"][0]["cells"])
        self.assertFalse(p["execution_eligible"]);self.assertFalse(p["live"])
    def test_eight_visible_sheet_bound_and_no_more(self):
        self.assertEqual(len(preview_visible_workbook(_write_workbook([str(i) for i in range(8)],[[[str(i)]] for i in range(8)]))["sheets"]),8)
        with self.assertRaises(ValueError):preview_visible_workbook(_write_workbook([str(i) for i in range(9)],[[["1"]]]*9))
    def test_hidden_names_external_macro_and_formula_reject_entire_preview(self):
        raw=_write_workbook(["First","Second"],[[["1"]],[["2"]]])
        wb="xl/workbook.xml";sheet="xl/worksheets/sheet2.xml";rels="xl/_rels/workbook.xml.rels"
        bad=[
            mutate(raw,wb,lambda x:x.replace(b'name="Second"',b'name="Second" state="hidden"')),
            mutate(raw,wb,lambda x:x.replace(b'name="Second"',b'name="first"')),
            mutate(raw,wb,lambda x:x.replace(b'name="Second"',b'name=" Leading"')),
            mutate(raw,wb,lambda x:x.replace(b"</workbook>",b"<definedNames><definedName>=X</definedName></definedNames></workbook>")),
            mutate(raw,sheet,lambda x:x.replace(b'<row r="1">',b'<row r="1" hidden="1">')),
            mutate(raw,sheet,lambda x:x.replace(b'<sheetData>',b'<cols><col min="1" max="1" width="0"/></cols><sheetData>')),
            mutate(raw,sheet,lambda x:x.replace(b'<row r="1">',b'<row r="1" ht="0">')),
            mutate(raw,sheet,lambda x:x.replace(b'<c r="A1"',b'<c r="A1" s="1"')),
            mutate(raw,sheet,lambda x:x.replace(b'<c r="A1" t="inlineStr"><is>',b'<c r="A1" t="inlineStr"><f>1+1</f><is>')),
            mutate(raw,sheet,lambda x:x.replace(b'>2</t>',b'>=WEBSERVICE("bad")</t>')),
            mutate(raw,rels,lambda x:x.replace(b'Target="worksheets/sheet2.xml"',b'Target="https://external.invalid/file" TargetMode="External"')),
            mutate(raw,"xl/vbaProject.bin",lambda _:b"not a macro"),
            mutate(raw,"[Content_Types].xml",lambda x:x.replace(b'worksheet+xml',b'macroEnabled.12')),
            mutate(raw,sheet,lambda x:x.replace(b'r="A1"',b'r="G13"')),
            mutate(raw,sheet,lambda x:x.replace(b'<sheetData>',b'<!DOCTYPE bad><sheetData>')),
        ]
        for i,encoded in enumerate(bad):
            with self.subTest(i=i),self.assertRaises(ValueError):preview_visible_workbook(encoded)
    def test_no_hidden_or_unsupported_second_sheet_imported_by_multi(self):
        raw=_write_workbook(["Results","Inputs"],[[["8"]],[["=A1+2"]]])
        self.assertEqual(import_workbook(raw),{"A1":"8"})
        with self.assertRaisesRegex(ValueError,"formula-like"):preview_visible_workbook(raw)
