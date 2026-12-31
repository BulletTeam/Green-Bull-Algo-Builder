"""Bounded literal XLSX interchange for the private research grid.

No external relationships, macros, formula execution or workbook engine.
Export includes calculated values and provenance as inert inline strings.
Single-sheet import remains literal and first-sheet only (including Results export).
Explicit multi-sheet preview accepts bounded visible unstyled literal worksheets
only; actual formulas, hidden data or external workbook features are rejected.
"""
import base64
import hashlib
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
            value=str(value)
            if any(not (c in "\t\r\n" or 0x20<=ord(c)<=0xD7FF or 0xE000<=ord(c)<=0xFFFD or 0x10000<=ord(c)<=0x10FFFF) for c in value):
                raise ValueError("unsupported workbook XML character")
            s.text=value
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
    return _write_workbook(["Results","Inputs (literal)","Provenance"],[result,inputs,provenance])


def export_graph_workbook(packet):
    """Inert multi-sheet results/inputs plus exact graph provenance manifest."""
    from .research_evidence import canonical
    if (not isinstance(packet,dict) or packet.get("method")!="bounded_same_lab_sheet_graph_v1"
        or packet.get("live") is not False or packet.get("execution_eligible") is not False
        or canonical({k:v for k,v in packet.items() if k!="evidence_sha256"})[1]!=packet.get("evidence_sha256")):
        raise ValueError("invalid linked workbook receipt")
    names=[];rows=[];meta=[["Graph evidence SHA256",packet["evidence_sha256"]],["Lab ID",packet["lab_id"]],
        ["Source scope","Pinned owner reports only"],["Worksheet","Sheet ID","Name","Input SHA256"]]
    links=[["Sheet ID","Cell","Referenced sheet ID","Referenced cell","Referenced input SHA256"]]
    lineage=[["Sheet ID","Cell","Instrument","Field","Day","Acquired","Report ID","Evidence SHA256"]]
    sheets=packet["sheets"]
    if not 1<=len(sheets)<=8:raise ValueError("invalid linked workbook sheet bound")
    for i,entry in enumerate(sheets,1):
        sheet=entry["sheet"];result=entry["result"];sid=sheet["sheet_id"]
        if canonical(sheet)[1]!=entry["input_sha256"]:raise ValueError("linked sheet digest mismatch")
        title=f"S{i:02d}";names.extend([title+" Results",title+" Inputs"])
        values=result["cells"];cells=validate_cells(sheet["cells"])
        rows.append([[values.get(f"{c}{r}",{}).get("value") if not values.get(f"{c}{r}",{}).get("error")
                      else "#"+values[f"{c}{r}"]["error"] for c in "ABCDEF"] for r in range(1,13)])
        rows.append([[cells.get(f"{c}{r}") for c in "ABCDEF"] for r in range(1,13)])
        meta.append([title,sid,sheet["name"],entry["input_sha256"]])
        for pin in sheet["source_pins"]:meta.append(["Pinned report",sid,pin["report_id"],pin["evidence_sha256"]])
        meta.append(["Sheet settings",sid,canonical(sheet["settings"])[0]])
        for cell,refs in sorted(entry["references"].items()):
            for ref in refs:links.append([sid,cell,ref["sheet_id"],ref["cell"],ref["input_sha256"]])
        for cell,refs in sorted(result["lineage"].items()):
            for ref in refs:lineage.append([sid,cell,ref["exchange"]+":"+ref["symbol"],ref["field"],ref["day"],
                ref["fetched_at"],ref.get("report_id"),ref.get("evidence_sha256")])
    if sum(map(len,(meta,links,lineage)))>2000:raise ValueError("linked workbook lineage exceeds export bound; use exact JSON")
    names.extend(["Graph manifest","Linked cells","Source lineage"]);rows.extend([meta,links,lineage])
    return _write_workbook(names,rows)


def _write_workbook(names,all_rows):
    types=xml("Types",{"xmlns":CT})
    for ext,mime in [("rels","application/vnd.openxmlformats-package.relationships+xml"),("xml","application/xml")]:
        ET.SubElement(types,"Default",Extension=ext,ContentType=mime)
    ET.SubElement(types,"Override",PartName="/xl/workbook.xml",ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    wb=xml("workbook",{"xmlns":NS,"xmlns:r":REL});sheets=ET.SubElement(wb,"sheets")
    rootrels=xml("Relationships",{"xmlns":PKG})
    ET.SubElement(rootrels,"Relationship",Id="rId1",Type=REL+"/officeDocument",Target="xl/workbook.xml")
    rels=xml("Relationships",{"xmlns":PKG})
    files={}
    for i,(name,rows) in enumerate(zip(names,all_rows),1):
        ET.SubElement(sheets,"sheet",{"name":name,"sheetId":str(i),"r:id":"rId"+str(i)})
        ET.SubElement(rels,"Relationship",Id="rId"+str(i),Type=REL+"/worksheet",Target="worksheets/sheet"+str(i)+".xml")
        ET.SubElement(types,"Override",PartName="/xl/worksheets/sheet"+str(i)+".xml",ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        files["xl/worksheets/sheet"+str(i)+".xml"]=worksheet(rows)
    files.update({"[Content_Types].xml":bytes_xml(types),"_rels/.rels":bytes_xml(rootrels),
                  "xl/workbook.xml":bytes_xml(wb),"xl/_rels/workbook.xml.rels":bytes_xml(rels)})
    if sum(map(len,files.values()))>MAX_XML:raise ValueError("workbook XML exceeds export bound")
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():
            member=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
            member.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(member,data)
    if stream.tell()>MAX_ARCHIVE:raise ValueError("workbook archive exceeds export bound")
    return base64.b64encode(stream.getvalue()).decode("ascii")

def _import_workbook(encoded,*,multi=False):
    if not isinstance(encoded,str) or len(encoded)>4*((MAX_ARCHIVE+2)//3):raise ValueError("workbook too large")
    try:raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):raise ValueError("invalid workbook encoding") from None
    if len(raw)>MAX_ARCHIVE:raise ValueError("workbook too large")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries=z.infolist();names=[i.filename for i in entries]
            if len(entries)>32 or len(set(names))!=len(names) or sum(i.file_size for i in entries)>MAX_XML:
                raise ValueError("workbook archive bounds")
            sheet_pattern=r"sheet[1-8]\.xml" if multi else r"sheet[1-3]\.xml"
            allowed=re.compile(r"(?:\[Content_Types\]\.xml|_rels/\.rels|xl/workbook\.xml|xl/_rels/workbook\.xml\.rels|xl/worksheets/"+sheet_pattern+r"|xl/styles\.xml|xl/sharedStrings\.xml|docProps/(?:app|core)\.xml|xl/theme/theme1\.xml)")
            if any(not allowed.fullmatch(n) for n in names):raise ValueError("unsupported workbook part")
            def parse(name):
                data=z.read(name)
                if b"\x00" in data or b"<!" in data.upper():raise ValueError("unsupported XML declaration")
                return ET.fromstring(data)
            for name in names:
                if name.endswith(".rels"):
                    for rel in parse(name):
                        target=rel.get("Target","")
                        if rel.get("TargetMode","Internal")!="Internal" or "://" in target or ".." in target.split("/") or multi and ("\\" in target or ":" in target):
                            raise ValueError("external workbook relationship")
            workbook=parse("xl/workbook.xml")
            sheets=workbook.findall(f"{{{NS}}}sheets/{{{NS}}}sheet")
            if not sheets or len(sheets)>(8 if multi else 3) or any(s.get("state","visible")!="visible" for s in sheets):raise ValueError("unsupported or hidden sheet scope")
            if multi:
                if workbook.tag!=f"{{{NS}}}workbook" or any(x.tag.rsplit("}",1)[-1] in ("externalReferences","externalReference","definedNames","definedName","pivotCaches","workbookProtection") for x in workbook.iter()):
                    raise ValueError("unsupported literal workbook feature")
                for entry in parse("[Content_Types].xml"):
                    mime=entry.get("ContentType","").lower()
                    if any(x in mime for x in ("macro","vbaproject","externallink","activex","oleobject")):raise ValueError("unsupported macro or external workbook type")
                titles=[]
                for sheet in sheets:
                    title=sheet.get("name")
                    if not isinstance(title,str) or not 1<=len(title)<=31 or title!=title.strip() or any(ord(c)<32 or c in "[]:*?/\\" for c in title) or title[0]=="'" or title[-1]=="'" or title.casefold() in titles:
                        raise ValueError("invalid or duplicate visible worksheet name")
                    titles.append(title.casefold())
                if "xl/styles.xml" in names:
                    styles=parse("xl/styles.xml")
                    cell_xfs=styles.find(f"{{{NS}}}cellXfs")
                    if cell_xfs is not None and len(cell_xfs) and cell_xfs[0].get("numFmtId","0")!="0":raise ValueError("non-General default literal cell format")
                    if any(x.tag.rsplit("}",1)[-1]=="protection" and x.get("hidden","0") not in ("0","false") for x in styles.iter()):raise ValueError("hidden literal workbook style")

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
                if not re.fullmatch(r"xl/worksheets/"+sheet_pattern,name) or name in paths:
                    raise ValueError("invalid or duplicate worksheet path")
                root=parse(name)
                if root.tag!=f"{{{NS}}}worksheet" or any(node.tag.rsplit("}",1)[-1]=="f" for node in root.iter()):
                    raise ValueError("formula or invalid worksheet")
                if multi:
                    for item in root.iter():
                        tag=item.tag.rsplit("}",1)[-1]
                        if tag in ("hyperlink","hyperlinks","drawing","legacyDrawing","oleObjects","controls","rPh","phoneticPr"):
                            raise ValueError("unsupported embedded or hidden workbook data")
                        if any(item.get(a,"0") not in ("0","false") for a in ("hidden","collapsed","zeroHeight")) or tag in ("row","col","c") and any(item.get(k,"0")!="0" for k in ("s","style")):
                            raise ValueError("hidden or non-default styled literal cells not accepted")
                        for attribute in ("ht","width","defaultRowHeight","defaultColWidth"):
                            if attribute in item.attrib:
                                size=Decimal(item.get(attribute))
                                if not size.is_finite() or not 0<size<=10000:raise ValueError("hidden or invalid row or column size")
                paths.append(name);roots.append(root)
            if set(paths)!={n for n in names if n.startswith("xl/worksheets/")}:
                raise ValueError("unreferenced worksheet part")
            strings=[]
            if "xl/sharedStrings.xml" in names:
                shared=parse("xl/sharedStrings.xml")
                if multi and any(x.tag.rsplit("}",1)[-1] in ("rPh","phoneticPr") for x in shared.iter()):raise ValueError("hidden shared-string data")
                strings=["".join(t.text or "" for t in si.iter(f"{{{NS}}}t")) for si in shared.findall(f"{{{NS}}}si")]
            if not multi:return _literal_cells(roots[0],strings)
            from .research_evidence import canonical
            projected=[]
            for sheet,root in zip(sheets,roots):
                cells=_literal_cells(root,strings)
                item=dict(name=sheet.get("name"),cells=cells)
                projected.append(dict(item,cell_count=len(cells),sheet_sha256=canonical(item)[1]))
            return dict(sheets=projected,source_sha256=hashlib.sha256(raw).hexdigest(),
                        format="visible_literal_workbook_v1",live=False,execution_eligible=False)
    except (zipfile.BadZipFile,KeyError,ET.ParseError,RuntimeError,InvalidOperation,OverflowError) as e:
        raise ValueError("invalid literal workbook") from None


def _literal_cells(root,strings):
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

def import_workbook(encoded):
    return _import_workbook(encoded)

def preview_visible_workbook(encoded):
    """Preview at most eight bounded visible literal sheets; never mutate a Lab."""
    return _import_workbook(encoded,multi=True)
