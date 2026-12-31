"""Bounded literal XLSX interchange for the private research grid.

No external relationships, macros, formula execution or workbook engine.
Export includes calculated values and provenance as inert inline strings.
Import accepts only literal numeric/inline-string cells in a single sheet,
including the Results sheet of our own export; it never imports formulas.
"""
import base64
import binascii
import io
import re
import zipfile
from xml.etree import ElementTree as ET
from decimal import Decimal, InvalidOperation
from .research_sheet import validate_cells, CELL

NS="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG="http://schemas.openxmlformats.org/package/2006/relationships"
CT="http://schemas.openxmlformats.org/package/2006/content-types"
MAX_ARCHIVE=32768
MAX_XML=262144

def xml(tag,attrs=None,text=None):
    e=ET.Element(tag,attrs or {})
    if text is not None:e.text=str(text)
    return e

def bytes_xml(root):
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)

def worksheet(rows):
    root=xml("worksheet",{"xmlns":NS});data=ET.SubElement(root,"sheetData")
    for i,row in enumerate(rows,1):
        r=ET.SubElement(data,"row",{"r":str(i)})
        for j,value in enumerate(row):
            if value is None:continue
            cell=ET.SubElement(r,"c",{"r":chr(65+j)+str(i),"t":"inlineStr"})
            inline=ET.SubElement(cell,"is")
            s=ET.SubElement(inline,"t",{"xml:space":"preserve"})
            s.text=str(value)
    return bytes_xml(root)

def export_workbook(cells,calculated):
    cells=validate_cells(cells)
    # Calculated cells come from the server's existing safe formula evaluator.
    values=calculated["cells"]
    result=[[values.get(f"{col}{row}",{}).get("value") if not values.get(f"{col}{row}",{}).get("error")
             else "#"+values[f"{col}{row}"]["error"] for col in "ABCDEF"] for row in range(1,13)]
    inputs=[[cells.get(f"{col}{row}") for col in "ABCDEF"] for row in range(1,13)]
    provenance=[["Cell","Instrument","Field","Day","Acquired","Report ID","Evidence SHA256","Unit"]]
    for key,refs in sorted(calculated["lineage"].items()):
        for r in refs:
            provenance.append([key,r["exchange"]+":"+r["symbol"],r["field"],r["day"],r["fetched_at"],r.get("report_id"),r.get("evidence_sha256"),r.get("unit")])
    # Preserve named range, validation and display/view metadata as inert
    # provenance rows; imports remain literal first-sheet only.
    if calculated.get("sheet_settings"):
        import json
        for key,value in sorted(calculated["sheet_settings"].items()):
            provenance.append(["Sheet setting",key,json.dumps(value,sort_keys=True,separators=(",",":")),None,None,None,None,None])
    # Keep large lineage explicit in the separately downloadable JSON receipt.
    if len(provenance)>2000:raise ValueError("workbook lineage exceeds export bound")
    names=["Results","Inputs (literal)","Provenance"]
    types=xml("Types",{"xmlns":CT})
    for ext,mime in [("rels","application/vnd.openxmlformats-package.relationships+xml"),("xml","application/xml")]:
        ET.SubElement(types,"Default",Extension=ext,ContentType=mime)
    ET.SubElement(types,"Override",PartName="/xl/workbook.xml",ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    wb=xml("workbook",{"xmlns":NS,"xmlns:r":REL});sheets=ET.SubElement(wb,"sheets")
    rootrels=xml("Relationships",{"xmlns":PKG})
    ET.SubElement(rootrels,"Relationship",Id="rId1",Type=REL+"/officeDocument",Target="xl/workbook.xml")
    rels=xml("Relationships",{"xmlns":PKG})
    files={}
    for i,(name,rows) in enumerate(zip(names,[result,inputs,provenance]),1):
        ET.SubElement(sheets,"sheet",{"name":name,"sheetId":str(i),"r:id":"rId"+str(i)})
        ET.SubElement(rels,"Relationship",Id="rId"+str(i),Type=REL+"/worksheet",Target="worksheets/sheet"+str(i)+".xml")
        ET.SubElement(types,"Override",PartName="/xl/worksheets/sheet"+str(i)+".xml",ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        files["xl/worksheets/sheet"+str(i)+".xml"]=worksheet(rows)
    files.update({"[Content_Types].xml":bytes_xml(types),"_rels/.rels":bytes_xml(rootrels),
                  "xl/workbook.xml":bytes_xml(wb),"xl/_rels/workbook.xml.rels":bytes_xml(rels)})
    if sum(map(len,files.values()))>MAX_XML:raise ValueError("workbook XML exceeds export bound")
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():z.writestr(name,data)
    if stream.tell()>MAX_ARCHIVE:raise ValueError("workbook archive exceeds export bound")
    return base64.b64encode(stream.getvalue()).decode("ascii")

def import_workbook(encoded):
    if not isinstance(encoded,str) or len(encoded)>4*((MAX_ARCHIVE+2)//3):raise ValueError("workbook too large")
    try:raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):raise ValueError("invalid workbook encoding") from None
    if len(raw)>MAX_ARCHIVE:raise ValueError("workbook too large")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries=z.infolist();names=[i.filename for i in entries]
            if len(entries)>32 or len(set(names))!=len(names) or sum(i.file_size for i in entries)>MAX_XML:
                raise ValueError("workbook archive bounds")
            allowed=re.compile(r"(?:\[Content_Types\]\.xml|_rels/\.rels|xl/workbook\.xml|xl/_rels/workbook\.xml\.rels|xl/worksheets/sheet[1-3]\.xml|xl/styles\.xml|xl/sharedStrings\.xml|docProps/(?:app|core)\.xml|xl/theme/theme1\.xml)")
            if any(not allowed.fullmatch(n) for n in names):raise ValueError("unsupported workbook part")
            def parse(name):
                data=z.read(name)
                if b"\x00" in data or b"<!" in data.upper():raise ValueError("unsupported XML declaration")
                return ET.fromstring(data)
            for name in names:
                if name.endswith(".rels"):
                    for rel in parse(name):
                        if rel.get("TargetMode","Internal")!="Internal" or "://" in rel.get("Target","") or ".." in rel.get("Target","").split("/"):
                            raise ValueError("external workbook relationship")
            workbook=parse("xl/workbook.xml")
            sheets=workbook.findall(f"{{{NS}}}sheets/{{{NS}}}sheet")
            if not sheets or len(sheets)>3 or any(s.get("state","visible")!="visible" for s in sheets):raise ValueError("unsupported sheet scope")
            # Resolve every visible sheet via its exact internal relationship.
            # Only the first sheet is imported, but formulas anywhere in the
            # workbook violate the literal-interchange contract. The Inputs
            # sheet of our own export contains inert inline strings, not <f>.
            relationships=list(parse("xl/_rels/workbook.xml.rels"))
            paths=[];roots=[]
            for sheet in sheets:
                rid=sheet.get(f"{{{REL}}}id")
                links=[r for r in relationships if r.get("Id")==rid and r.get("Type")==REL+"/worksheet"]
                if not rid or len(links)!=1:raise ValueError("invalid worksheet relationship")
                target=links[0].get("Target","")
                name=target.lstrip("/") if target.startswith("/") else "xl/"+target
                if not re.fullmatch(r"xl/worksheets/sheet[1-3]\.xml",name) or name in paths:
                    raise ValueError("invalid or duplicate worksheet path")
                root=parse(name)
                if root.tag!=f"{{{NS}}}worksheet" or any(node.tag.rsplit("}",1)[-1]=="f" for node in root.iter()):
                    raise ValueError("formula or invalid worksheet")
                paths.append(name);roots.append(root)
            if set(paths)!={n for n in names if n.startswith("xl/worksheets/")}:
                raise ValueError("unreferenced worksheet part")
            root=roots[0];strings=[]
            if "xl/sharedStrings.xml" in names:
                strings=["".join(t.text or "" for t in si.iter(f"{{{NS}}}t")) for si in parse("xl/sharedStrings.xml").findall(f"{{{NS}}}si")]
            out={};seen=set()
            for c in root.iter(f"{{{NS}}}c"):
                key=c.get("r");typ=c.get("t","n")
                if not key or not CELL.fullmatch(key) or key in seen or c.find(f"{{{NS}}}f") is not None:raise ValueError("formula or cell outside literal grid")
                seen.add(key)
                values=c.findall(f"{{{NS}}}v")
                inline=c.findall(f"{{{NS}}}is")
                if len(values)>1 or len(inline)>1:
                    raise ValueError("ambiguous literal cell")
                if any(len(node) for node in values):
                    raise ValueError("invalid literal cell value")
                v=values[0].text if values else None
                if typ=="inlineStr":
                    if values:raise ValueError("ambiguous inline string")
                    v="".join(t.text or "" for t in inline[0].iter(f"{{{NS}}}t")) if inline else ""
                elif typ=="s":
                    if inline or v is None or not re.fullmatch(r"[0-9]{1,8}",v) or int(v)>=len(strings):
                        raise ValueError("invalid shared string")
                    v=strings[int(v)]
                elif typ=="n":
                    if inline:raise ValueError("ambiguous numeric cell")
                    if v is None:continue
                    # Limit lexical input before Decimal parsing. Reject
                    # non-OOXML number spellings and unbounded exponents.
                    if len(v)>96 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?",v):
                        raise ValueError("invalid numeric cell")
                    d=Decimal(v)
                    if not d.is_finite() or abs(d)>Decimal("1e20") or not -20<=d.as_tuple().exponent<=20:
                        raise ValueError("numeric cell outside bounds")
                    v=format(d,"f")
                else:raise ValueError("unsupported literal cell type")
                if v and v.lstrip().startswith(("=","+","-","@")) and not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?",v):
                    raise ValueError("formula-like text is not accepted")
                if v:out[key]=v
            return validate_cells(out)
    except (zipfile.BadZipFile,KeyError,ET.ParseError,RuntimeError,InvalidOperation,OverflowError) as e:
        raise ValueError("invalid literal workbook") from None
