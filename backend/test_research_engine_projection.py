"""Canonical five-engine projection scope, provenance and copy isolation."""
from copy import deepcopy
from unittest import TestCase
from gb_backend.ai.research_engine_views import project
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.workspace_research import analyze
from test_workspace_research import history,TODAY


def seal(report):
    return dict(report,evidence_sha256=canonical({k:v for k,v in report.items() if k!="evidence_sha256"})[1])


class ResearchProjectionTests(TestCase):
    def setUp(self):
        source=history(25)
        source["bars"][-1]["volume"]=None
        source["facts"]=[dict(dataset="info",metric="pe",value="12",unit=None,period="2025-01-01",
                             published_day=None,observed_at="2025-01-01T18:00:00+05:30",source="yahoo")]
        self.report=seal(analyze(source,"daily",20,today=TODAY))

    def test_projection_cannot_mutate_canonical_report(self):
        original=deepcopy(self.report)
        view=project(self.report)
        self.assertEqual(view["volume"]["missing_observations"],1)
        self.assertEqual(view["volume"]["volume_coverage_pct"],"95.0000")
        view["financial"]["groups"]["info"][0]["value"]="tampered"
        view["fusion"]["engine_states"]["financial"]="tampered"
        view["trend"]["genesis"]["quality"]["unknown_volume"]=999
        self.assertEqual(self.report,original)
        self.assertEqual(project(self.report),project(original))

    def test_valid_digest_does_not_certify_unsupported_report_scope(self):
        for changes in (dict(live=True),dict(execution_eligible=True),dict(as_of="2026-12-08"),
                        dict(window=999),dict(timeframe="intraday")):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                project(seal(dict(self.report,**changes)))

    def test_missing_source_history_not_claimed_present(self):
        old=deepcopy(self.report)
        old["trend_genesis"].pop("source_history")
        self.assertFalse(project(seal(old))["trend"]["genesis"]["source_history_in_canonical_report"])
