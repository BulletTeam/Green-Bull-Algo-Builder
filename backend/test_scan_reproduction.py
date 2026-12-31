"""Exact page inputs reproduce the real evaluator without data/provider access."""
from datetime import date, timedelta
from hashlib import sha256
from copy import deepcopy
from unittest import TestCase
import json

from gb_backend.ai.advanced_scan import VERSION, evaluate, validate
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import observation_digest, seal_page
from gb_backend.ai.scan_reproduction import prepare, reproduce, replay_page, MAX_EXPORT_BYTES
from gb_backend.ai.workspace_research import weekly_bars


def observed(n=35):
    start = date(2025, 9, 1)
    result = []
    for i in range(n):
        day = (start + timedelta(days=i)).isoformat()
        result.append(dict(day=day,fetched_at=day+"T18:00:00+05:30",
                           open=str(100+i),high=str(102+i),low=str(99+i),close=str(101+i),
                           volume=None if i == 2 else str(1000+i)))
    return result


def sample(timeframe="daily", filters=None, *, raw=None):
    raw = observed() if raw is None else raw
    criteria=dict(exchange="NSE",as_of="2025-10-10",timeframe=timeframe,symbols=["FIXTURE","MISSING"],
                  filters=validate(filters or dict(left=dict(field="close",offset=0),
                                      op="gt",right=dict(number="100"))))
    captured=[dict(instrument_id="first",symbol="FIXTURE",has_catalog_isin=True,retained_rows=raw),
              dict(instrument_id="second",symbol="MISSING",has_catalog_isin=False,retained_rows=[])]
    cutoff=date(2025,10,11)
    inputs=weekly_bars(raw,cutoff,len(raw)==700)[-131:] if timeframe=="weekly" else raw
    items=[dict(evaluate(rows,criteria["filters"]),instrument_id=item["instrument_id"],
                symbol=item["symbol"],exchange="NSE",observation_sha256=observation_digest(rows))
           for rows,item in zip((inputs,[]),captured)]
    counts={k:sum(x["state"]==k for x in items) for k in ("match","no_match","unknown")}
    page=seal_page(dict(criteria=criteria,criteria_sha256=canonical(criteria)[1],items=items,counts=counts,
        method=VERSION,timeframe=timeframe,scanned=2,next=None,source="stored_yahoo_daily",
        missing_catalog_symbols=[],live=False,execution_eligible=False,calendar_verified=False,
        historical_catalog_verified=False,whole_universe_complete=False,page_snapshot_atomic=True,
        across_pages_snapshot_atomic=False,as_of_cutoff_exclusive=cutoff.isoformat()))
    return page,captured


class ExactScanReproduction(TestCase):
    def test_exact_daily_page_all_states_and_offline_file_hash(self):
        page,captured=sample()
        result=prepare(page,captured,None)
        raw=result["export_json"]
        self.assertEqual(sha256(raw.encode()).hexdigest(),result["file_sha256"])
        self.assertEqual(len(raw.encode()),result["byte_count"])
        out=reproduce(raw)
        self.assertEqual(out["evaluated_page"],page)
        self.assertEqual(out["evidence_sha256"],page["evidence_sha256"])
        self.assertEqual(out["evaluated_page"]["counts"],dict(match=1,no_match=0,unknown=1))
        self.assertFalse(out["catalog_membership_verified"])
        self.assertFalse(out["execution_eligible"])

    def test_weekly_recomputed_from_exact_daily_rows_with_null_volume(self):
        page,captured=sample("weekly")
        out=reproduce(prepare(page,captured,"prior-cursor")["export_json"])
        self.assertEqual(out["evaluated_page"],page)
        payload=json.loads(prepare(page,captured,None)["export_json"])
        self.assertEqual(payload["retained_inputs"][0]["retained_rows"],observed())
        self.assertLess(page["items"][0]["observations"],len(observed()))

    def test_canonical_indicator_and_pattern_receipts(self):
        filters=dict(group="all",children=[
            dict(left=dict(indicator="rsi",params={"period":14},offset=0),op="gt",right=dict(number="1")),
            dict(left=dict(pattern=[1,2,3,4,5],offset=0),op="lte",right=dict(number="0.5"))])
        page,captured=sample(filters=filters)
        self.assertEqual(reproduce(prepare(page,captured,None)["export_json"])["evaluated_page"],page)
        self.assertTrue(page["items"][0]["conditions"][1]["pattern_windows"])

    def test_modified_rows_fail_even_if_envelope_hash_is_resealed(self):
        page,captured=sample()
        package=json.loads(prepare(page,captured,None)["export_json"])
        package["retained_inputs"][0]["retained_rows"][-1]["close"]="134"
        package["retained_inputs_sha256"]=canonical(package["retained_inputs"])[1]
        package["package_sha256"]=canonical({k:v for k,v in package.items() if k!="package_sha256"})[1]
        with self.assertRaisesRegex(ValueError,"independent scan item"):
            reproduce(canonical(package)[0])
        missing=deepcopy(captured);missing.pop()
        with self.assertRaisesRegex(ValueError,"incomplete"):
            replay_page(page,missing)

    def test_invalid_cutoff_acquisition_and_order_fail_closed(self):
        page,captured=sample()
        future=deepcopy(captured);future[0]["retained_rows"][-1]["fetched_at"]="2025-10-11T00:00:00+05:30"
        with self.assertRaisesRegex(ValueError,"outside exact cutoff"):
            replay_page(page,future)
        reordered=deepcopy(captured);reordered[0]["retained_rows"].reverse()
        with self.assertRaisesRegex(ValueError,"outside exact cutoff"):
            replay_page(page,reordered)
        with self.assertRaisesRegex(ValueError,"size_limit"):
            reproduce("x"*(MAX_EXPORT_BYTES+1))

    def test_component_revision_mismatch_not_silently_replayed(self):
        page,captured=sample()
        package=json.loads(prepare(page,captured,None)["export_json"])
        package["component_sha256"]["advanced_scan"]="0"*64
        package["package_sha256"]=canonical({k:v for k,v in package.items() if k!="package_sha256"})[1]
        with self.assertRaisesRegex(ValueError,"component revision"):
            reproduce(canonical(package)[0])
