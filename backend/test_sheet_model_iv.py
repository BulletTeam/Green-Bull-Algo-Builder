"""Exact model IV sheet evidence, no latest fallback or provider assumption."""
from unittest import TestCase
from uuid import uuid4
from copy import deepcopy
from datetime import datetime,date,time
from gb_backend.ai.sheet_model_iv import prepare,pinned_value,parse_scope,IST
from gb_backend.ai.option_archive_snapshot import prepare as archive_prepare
from gb_backend.ai.derivative_research import _engine
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_artifacts import pinned_results
from gb_backend.ai.research_sheet import evaluate_sheet

def fixture():
    from test_option_archive_snapshot import OptionArchiveSnapshotTests
    f=OptionArchiveSnapshotTests();f.setUp()
    bundle=deepcopy(f.bundle)
    bundle["expiry"]="2025-02-02"
    for item in bundle["items"]:item["contract"]["expiry"]=bundle["expiry"]
    base=archive_prepare(bundle)
    row=base["series"][0]["points"][1];close=datetime.fromtimestamp(row["close_ms"]/1000,IST)
    years=(datetime.combine(date.fromisoformat(bundle["expiry"]),time(15,30),IST)-close).total_seconds()/(365*86400)
    p=format(float(_engine().bs_price(100,100,years,.2,"CE",r=.06)),".8f")
    original=bundle["items"][0]["sample"]["rows"][1]
    bundle["items"][0]["sample"]["rows"][1]=(original[0],p,p,p,p,original[5],original[6])
    report=archive_prepare(bundle);rid=str(uuid4())
    receipt=dict(private=True,report_id=rid,evidence_sha256=canonical(report)[1],report=report)
    scope=dict(report_id=rid,series_id=report["series"][0]["contract"]["series_id"],close_ms=row["close_ms"],
               rate_pct="6",expiry_cutoff_ist="15:30",expected_sha256=None)
    return receipt,scope

class SheetModelIvTest(TestCase):
    def test_known_model_and_exact_pinned_formula(self):
        source,scope=fixture();result=prepare(source,scope)
        self.assertEqual(result["state"],"model_implied_from_matched_close")
        self.assertAlmostEqual(float(result["implied_volatility_pct"]),20,places=5)
        self.assertFalse(result["provider_reported"])
        self.assertIsNone(result["source_receipt"]["source_acquired_at"])
        self.assertEqual(result["source_receipt"]["evidence_sha256"],source["evidence_sha256"])
        rid=str(uuid4());receipt=dict(private=True,report_id=rid,evidence_sha256=canonical(result)[1],report=result)
        cells={"A1":'=GB.IV("'+rid+'")',"B1":"=A1*2","A2":'=GB.IV("NIFTY")'}
        out=evaluate_sheet(cells,pinned_results([], [receipt]))
        self.assertAlmostEqual(float(out["cells"]["A1"]["value"]),20,places=5)
        self.assertAlmostEqual(float(out["cells"]["B1"]["value"]),40,places=5)
        self.assertEqual(out["cells"]["A2"]["error"],"UNAVAILABLE")
        self.assertEqual(out["lineage"]["B1"][0]["source_report_sha256"],source["evidence_sha256"])
        self.assertEqual(out["lineage"]["B1"][0]["unit"],"model_IV_percent")
        self.assertEqual(out["lineage"]["B1"][0]["day"],result["source_receipt"]["day"])
        self.assertIsNone(out["lineage"]["B1"][0]["fetched_at"])
        # Existing workbook export must retain the exact model report receipt
        # with explicit unknown acquisition; never fabricate a fetched_at.
        from gb_backend.ai.research_workbook import export_workbook
        import base64,io,zipfile
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(export_workbook(cells,out)))) as archive:
            provenance=archive.read("xl/worksheets/sheet3.xml").decode()
            self.assertIn(receipt["evidence_sha256"],provenance)
            self.assertIn("model_IV_percent",provenance)
        self.assertEqual(evaluate_sheet(cells,[])["cells"]["A1"]["error"],"UNAVAILABLE")
    def test_no_nearest_fallback_tamper_or_provider_iv(self):
        source,scope=fixture()
        for changed in (dict(close_ms=scope["close_ms"]-60000),dict(series_id="9"*64),dict(report_id=str(uuid4())),dict(rate_pct="1.000000001")):
            with self.subTest(changed=changed),self.assertRaises(ValueError):prepare(source,dict(scope,**changed))
        bad=deepcopy(source);bad["report"]["series"][0]["points"][1]["close"]="5"
        with self.assertRaises(ValueError):prepare(bad,scope)
        with self.assertRaises(ValueError):prepare(dict(source,private=False),scope)
    def test_bounds_unknown_not_zero_and_typed_denial(self):
        source,scope=fixture();report=source["report"]
        report["series"][0]["points"][1]["close"]="1000"
        report["source_snapshot_sha256"]=canonical(dict(scope=report["source_scope"],spot=report["bars"],series=report["series"],pairs=report["pairs"]))[1]
        source["evidence_sha256"]=canonical(report)[1]
        result=prepare(source,scope);self.assertIsNone(result["implied_volatility_pct"])
        rid=str(uuid4());r=dict(private=True,report_id=rid,evidence_sha256=canonical(result)[1],report=result)
        cell=evaluate_sheet({"A1":'=GB.IV("'+rid+'")'},pinned_results([], [r]))["cells"]["A1"]
        self.assertEqual(cell,dict(value=None,error="UNAVAILABLE"))
        bad=deepcopy(r);bad["report"]["provider_reported"]=True;bad["evidence_sha256"]=canonical(bad["report"])[1]
        with self.assertRaises(ValueError):pinned_value(bad)
