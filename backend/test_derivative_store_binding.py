"""Real derivative plan receipt, with only the database transaction transport faked."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import json

from gb_backend.database import derivative_store as store,derivative_plans as plans
from test_derivative_archive import fixture_options,pages


class DerivativeStoreBindingTests(TestCase):
    def test_reject_wrong_role_before_inspecting_payload(self):
        with patch.object(store,"verify_plan") as verify:
            with self.assertRaisesRegex(ValueError,"role"):
                store.apply_plan(SimpleNamespace(service="reader"),None,"a"*64)
            verify.assert_not_called()

    def test_verified_snapshot_survives_caller_mutation(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"fixture.db";fixture_options(path)
            original=pages(path,"upstox_option")[0]
        expected=plans.report(original)["sha256"]
        old_close=original["observations"][0]["close"]
        calls=[]
        class Pool:
            service="ingest"
            @contextmanager
            def transaction(self):
                original["observations"][0]["close"]="9999.00000000"
                yield object()
        def query(c,sql,**params):
            calls.append((sql,params))
            if sql==store.SERIES_VERIFY:return SimpleNamespace(scalar_one=lambda:1)
            if sql in (store.BAR_VERIFY,store.JOB_VERIFY):
                return SimpleNamespace(scalar_one=lambda:len(json.loads(params["rows"])))
            return SimpleNamespace(scalar=lambda:None)
        with patch.object(store,"q",side_effect=query):
            result=store.apply_plan(Pool(),original,expected)
        self.assertEqual(result["sha256"],expected)
        self.assertEqual(result["state"],"imported")
        bars=[json.loads(p["rows"]) for sql,p in calls if sql==store.BAR_INSERT]
        self.assertEqual(bars[0][0]["close"],old_close)
        self.assertNotEqual(original["observations"][0]["close"],old_close)
