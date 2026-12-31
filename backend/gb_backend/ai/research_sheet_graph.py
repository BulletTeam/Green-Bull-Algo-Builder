"""Bounded same-Lab sheet graph with exact stable panel IDs and pinned inputs."""
from decimal import localcontext
from .lab_layout import validate,ident
from .research_sheet import CELL,CellError,prepare_sheet
from .research_evidence import canonical

MAX_EDGES=512
MAX_CROSS_DEPTH=32

def graph_scope(lab):
    """Validate only one explicit draft Lab; no cross-workspace lookup."""
    if not isinstance(lab,dict) or set(lab)-{"groups"}!={"id","name","kind","members","strategy","panels"}:
        raise ValueError("invalid linked sheet Lab scope")
    if not isinstance(lab["panels"],list) or not 1<=len(lab["panels"])<=8:
        raise ValueError("invalid linked sheet count")
    if any(not isinstance(p,dict) or p.get("tool")!="sheet" for p in lab["panels"]):
        raise ValueError("linked workbook contains non-sheet panel")
    checked=validate(dict(active=lab["id"],labs=[lab]))["labs"][0]
    groups={g["id"]:g["context"] for g in checked.get("groups",[])}
    sheets=[]
    for p in checked["panels"]:
        c=groups.get(p.get("group_id")) or p.get("context") or checked
        sheets.append(dict(sheet_id=p["id"],name=p.get("sheet_name","Sheet"),members=c["members"],
                           cells=p.get("cells",{}),settings=p.get("sheet_settings",{}),report_ids=p.get("sheet_pins",[])))
    return checked, sheets

def evaluate_graph(lab_id, sheets, sources):
    """One lazy calculator per panel; cycles detected at exact cell level."""
    ident(lab_id)
    ids=[s["sheet_id"] for s in sheets]
    if not 1<=len(ids)<=8 or len(set(ids))!=len(ids) or set(sources)!=set(ids):
        raise ValueError("invalid sheet graph scope")
    for i in ids:ident(i)
    manifest={s["sheet_id"]:dict(s,source_pins=sources[s["sheet_id"]]["pins"]) for s in sheets}
    hashes={i:canonical(manifest[i])[1] for i in ids}
    calculators={};references={i:{} for i in ids};edge_count=0;depth=0
    def resolve(source,key,target,cell):
        nonlocal edge_count,depth
        if (not isinstance(target,str) or target not in calculators or not isinstance(cell,str)
                or not CELL.fullmatch(cell) or cell not in manifest[target]["cells"]):
            raise CellError("REF")
        edge=dict(sheet_id=target,cell=cell,input_sha256=hashes[target])
        links=references[source].setdefault(key,[])
        if edge not in links:
            edge_count+=1
            if edge_count>MAX_EDGES:raise CellError("LIMIT")
            links.append(edge)
        if depth>=MAX_CROSS_DEPTH:raise CellError("LIMIT")
        depth+=1
        try:
            resolved=calculators[target]["read"](cell)
            if resolved=="":raise CellError("UNAVAILABLE")
            refs=calculators[target]["lineage"](cell)
            unique={canonical(x)[1]:x for x in refs}
            if len(unique)>64:raise CellError("LIMIT")
            return resolved,list(unique.values())
        finally:depth-=1
    for i in ids:
        m=manifest[i];s=sources[i]
        calculators[i]=prepare_sheet(m["cells"],s["results"],m["settings"],literal_lineage=s["literal_lineage"],
                                     resolve_cross=lambda key,target,cell,source=i:resolve(source,key,target,cell))
    # Deterministic ordering, shared memoized cells, exact same decimal scope.
    with localcontext() as ctx:
        ctx.prec=28
        out={i:calculators[i]["finish"]() for i in sorted(ids)}
    packet=dict(lab_id=lab_id,sheets=[dict(sheet=manifest[i],input_sha256=hashes[i],
                result=out[i],references=references[i]) for i in sorted(ids)],
                method="bounded_same_lab_sheet_graph_v1",market_inputs="owned_immutable_report_pins_only",
                execution_eligible=False,live=False,external_links=False)
    return dict(packet,evidence_sha256=canonical(packet)[1])
