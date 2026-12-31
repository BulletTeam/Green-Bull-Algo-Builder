from unittest import TestCase
from copy import deepcopy
from uuid import UUID
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.research_sheet_graph import graph_scope,evaluate_graph
from gb_backend.ai.research_evidence import canonical

LAB=str(UUID(int=1));A=str(UUID(int=2));B=str(UUID(int=3));C=str(UUID(int=4));FOREIGN=str(UUID(int=5))
def link(i,cell):return f'=GB.CELL("{i}","{cell}")'
def panel(i,name,cells,**kw):
    return dict(id=i,tool="sheet",wide=False,note="",sheet_name=name,cells=cells,**kw)
def lab(panels):
    return dict(id=LAB,name="Graph fixture",kind="stock",members=[dict(exchange="NSE",symbol="FIXTURE",weight="1")],strategy=None,panels=panels)
def run(panels,inputs=None):
    checked,sheets=graph_scope(lab(panels))
    sources={s["sheet_id"]:dict(results=[],literal_lineage=None,pins=[]) for s in sheets}
    sources.update(inputs or {})
    return evaluate_graph(checked["id"],sheets,sources)
def by(result,i):
    return next(x for x in result["sheets"] if x["sheet"]["sheet_id"]==i)
def cell(result,i,k):
    return by(result,i)["result"]["cells"][k]

class LinkedSheetTests(TestCase):
    def test_disjoint_cell_graph_and_same_name_stable_ids(self):
        # Sheet graph has two opposite edges, but exact *cells* are acyclic.
        p=[panel(A,"Same",{"A1":link(B,"A1")+"+1","A2":"10"}),
           panel(B,"Same",{"A1":"5","A2":link(A,"A2")+"*2","B2":"=A2+1"})]
        r=run(p)
        self.assertEqual(cell(r,A,"A1")["value"],"6")
        self.assertEqual(cell(r,B,"A2")["value"],"20")
        self.assertEqual(cell(r,B,"B2")["value"],"21")
        ref=by(r,A)["references"]["A1"][0]
        self.assertEqual(ref,dict(sheet_id=B,cell="A1",input_sha256=by(r,B)["input_sha256"]))
        self.assertEqual(r["evidence_sha256"],canonical({k:v for k,v in r.items() if k!="evidence_sha256"})[1])
        self.assertEqual(run(list(reversed(p))),r)
        renamed=deepcopy(p);renamed[1]["sheet_name"]="Renamed"
        self.assertEqual(cell(run(renamed),A,"A1")["value"],"6")
        self.assertNotEqual(run(renamed)["evidence_sha256"],r["evidence_sha256"])
    def test_cycle_missing_and_external_reference_never_zero(self):
        p=[panel(A,"A",{"A1":link(B,"A1"),"B1":link(FOREIGN,"A1"),"C1":link(B,"F12"),"D1":'='+f'GB.CELL("{B}",A2)',"A2":"5"}),
           panel(B,"B",{"A1":link(A,"A1"),"B1":"1"})]
        r=run(p)
        self.assertEqual(cell(r,A,"A1")["error"],"CYCLE")
        self.assertEqual(cell(r,B,"A1")["error"],"CYCLE")
        for k in ("B1","C1","D1"):self.assertEqual(cell(r,A,k)["error"],"REF")
        self.assertEqual(cell(r,B,"B1")["value"],"1")
        self.assertEqual(evaluate_sheet({"A1":link(B,"A1")},[])["cells"]["A1"]["error"],"REF")
    def test_pinned_market_and_scan_literal_lineage_crosses_exact_refs(self):
        pin=str(UUID(int=10));scan=str(UUID(int=11))
        daily=dict(exchange="NSE",symbol="FIXTURE",report_id=pin,evidence_sha256="0"*64,
                   bars=[dict(day="2026-01-02",close="110",volume="300",fetched_at="2026-01-02T11:00:00Z")])
        literal=dict(report_id=scan,evidence_sha256="1"*64,exchange="NSE",symbol="FIXTURE",field="close",day="2026-01-02",
                     fetched_at="2026-01-02T11:00:00Z",unit="INR")
        p=[panel(A,"Pinned",{"A1":"NSE:FIXTURE","B1":"=GB.PRICE(A1)","C1":"50"},sheet_pins=[pin,scan]),
           panel(B,"Destination",{"A1":link(A,"B1"),"B1":link(A,"C1"),"A2":"=A1+B1","A3":"=A2*2","B2":"NSE:FIXTURE","C1":"=GB.PRICE(B2)"})]
        r=run(p,{A:dict(results=[daily],literal_lineage={"C1":[literal]},pins=[dict(report_id=pin,evidence_sha256="0"*64),dict(report_id=scan,evidence_sha256="1"*64)])})
        self.assertEqual(cell(r,B,"A2")["value"],"160")
        self.assertEqual(cell(r,B,"A3")["value"],"320")
        self.assertEqual(cell(r,B,"C1")["error"],"UNAVAILABLE") # no implicit latest/pin inheritance
        refs=by(r,B)["result"]["lineage"]["A3"]
        self.assertEqual({x["report_id"] for x in refs},{pin,scan})
        self.assertEqual({x["cell"] for refs in by(r,B)["references"].values() for x in refs},{"B1","C1"})
    def test_browser_canonical_hash_contract_rejects_float_and_unsafe_integer(self):
        from gb_backend.ai.research_sheet_graph import browser_canonical_safe
        browser_canonical_safe({"decimal":"1.0","integer":1,"bool":True,"name":"বাংলা","nullable":None})
        for invalid in ({"float":1.0},{"integer":2**53},{"বাংলা":"unsafe key"}):
            with self.assertRaises(ValueError):browser_canonical_safe(invalid)
        p=panel(A,"Pinned",{"A1":"1"})
        with self.assertRaises(ValueError):
            run([p],{A:dict(results=[],literal_lineage={"A1":[{"future_float":1.0}]},pins=[])})

    def test_inert_xlsx_exact_graph_manifest(self):
        from gb_backend.ai.research_workbook import export_graph_workbook
        from io import BytesIO
        from base64 import b64decode
        import zipfile
        r=run([panel(A,"Source",{"A1":"13"}),panel(B,"Target",{"A1":link(A,"A1"),"B1":"=A1*2"})])
        self.assertEqual(export_graph_workbook(r),export_graph_workbook(r))
        with zipfile.ZipFile(BytesIO(b64decode(export_graph_workbook(r)))) as z:
            sheets=[n for n in z.namelist() if n.startswith("xl/worksheets/")]
            self.assertEqual(len(sheets),7)
            self.assertIn(b"26",z.read("xl/worksheets/sheet3.xml"))
            self.assertIn(b'GB.CELL',z.read("xl/worksheets/sheet4.xml"))
            self.assertIn(r["evidence_sha256"].encode(),z.read("xl/worksheets/sheet5.xml"))
            self.assertTrue(all(b'TargetMode="External"' not in z.read(n) for n in z.namelist() if n.endswith(".rels")))
            self.assertTrue(all(b"<f>" not in z.read(n) for n in sheets))
        bad=deepcopy(r);bad["evidence_sha256"]="0"*64
        with self.assertRaises(ValueError):export_graph_workbook(bad)

    def test_scope_is_one_lab_and_only_sheet_panels(self):
        p=panel(A,"A",{"A1":"10"})
        for draft in (dict(lab([p]),owner_id=FOREIGN),lab([p,p]),lab([dict(p,tool="notes")]),dict(lab([p]),panels=[])):
            with self.assertRaises(ValueError):graph_scope(draft)
        with self.assertRaises(ValueError):run([p],{FOREIGN:dict(results=[],pins=[],literal_lineage=None)})

    def test_graph_decimal_context_is_private(self):
        from decimal import localcontext, ROUND_UP, Inexact
        p=[panel(A,"Source",{"A1":"=1/3"}),panel(B,"Target",{"A1":link(A,"A1")+"*3"})]
        baseline=run(p)
        with localcontext() as outer:
            outer.prec=5;outer.rounding=ROUND_UP;outer.traps[Inexact]=True
            self.assertEqual(run(p),baseline)
            self.assertEqual(outer.prec,5)
            self.assertTrue(outer.traps[Inexact])
