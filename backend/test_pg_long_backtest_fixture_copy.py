"""Fixture-only bulk seed guards; no real database, provider or broker."""
import os
from datetime import date, datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import pg_long_backtest_benchmark as benchmark
import pg_long_backtest_fixture_copy as fixture
from gb_backend.database import derivative_plans as plans
from gb_backend.database.derivative_identity import upstox_option_identity


def sample():
    day="2024-10-01"
    identity=upstox_option_identity("NSE_FO|long_fixture_2024-10-03_CE_100",
        "N50","2024-10-03","100","CE",1,25,"SYNTH CE")
    wall=(date.fromisoformat(day)-date(1970,1,1)).days*1440+555
    rows=[plans.option_row((wall+i,1000,1200,900,1100,None,0),identity) for i in range(3)]
    p=dict(version=1,archive="upstox_option",identity=identity,
        scope=dict(first=day,last=day,after=None,source_native_key=1,limit=plans.MAX_PAGE,
            legacy_downloader_state=None),observations=rows,jobs=[])
    return p, plans.report(p)["sha256"]


class FixtureCopyGuardTests(TestCase):
    def test_explicit_mode_default_disabled(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(benchmark.seed_mode(),"normal")
            self.assertEqual(benchmark.seed_mode("fixture-copy"),"fixture-copy")
        for bad in ("", "copy", "production"):
            with self.assertRaises(SystemExit):
                benchmark.seed_mode(bad)
        with patch.dict(os.environ,{"PGSERVICE":"unsafe"},clear=True),self.assertRaises(SystemExit):
            benchmark.seed_mode("fixture-copy")

    def test_fixture_only_and_exact_receipts_rows(self):
        p,digest=sample()
        identity,receipts,buckets=fixture.verify_inputs([(p,digest)])
        self.assertEqual(identity,[p["identity"]])
        self.assertEqual(receipts,[dict(digest=digest,archive="upstox_option",
            series_id=p["identity"]["series_id"],first_day="2024-10-01",last_day="2024-10-01",
            observation_count=3,source_scope=p["scope"])])
        self.assertEqual(list(buckets.values()),[[
            (p["identity"]["series_id"],*(r[k] for k in fixture.OBS),digest)
            for r in p["observations"]]])
        with self.assertRaises(ValueError):fixture.verify_inputs([(p,"0"*64)])
        with self.assertRaises(ValueError):fixture.verify_inputs([(p,digest),(p,digest)])
        with patch.object(fixture,"MAX_COPY_ROWS",2),self.assertRaises(ValueError):
            fixture.verify_inputs([(p,digest)])
        with patch.object(fixture,"MAX_COPY_PLANS",0),self.assertRaises(ValueError):
            fixture.verify_inputs([(p,digest)])
        identity=upstox_option_identity("NSE_FO|real_contract","N50",
            "2024-10-03","100","CE",1,25,"SYNTH CE")
        p=dict(p,identity=identity)
        with self.assertRaisesRegex(ValueError,"synthetic option plans"):
            fixture.verify_inputs([(p,plans.report(p)["sha256"])])

    def test_fresh_cluster_proof_before_creation(self):
        started=datetime(2024,10,1)
        good=("127.0.0.1",5433,"gb_admin","postgres","180007",
              "12345",started,False)
        def db(row=good,databases=None,roles=None,busy=None):
            admin=Mock(); values=[Mock(),Mock(),Mock(),Mock()]
            values[0].fetchone.return_value=row
            values[1].fetchall.return_value=databases or [
                ("postgres",),("template0",),("template1",)]
            values[2].fetchall.return_value=roles or [("gb_admin",)]
            values[3].fetchone.return_value=busy
            admin.execute.side_effect=values
            return admin
        with patch.object(benchmark,"guard",return_value=None),patch.object(benchmark,"seed_mode",return_value="fixture-copy"):
            self.assertEqual(fixture.fresh_fixture_cluster(db()),fixture.FixtureCluster("12345",started))
            for changes in (dict(row=("10.0.0.1",*good[1:])),dict(row=(*good[:7],True)),
                dict(databases=[("gb_market",)]),dict(roles=[("other",)]),dict(busy=(1,))):
                with self.subTest(changes=changes),self.assertRaises(SystemExit):
                    fixture.fresh_fixture_cluster(db(**changes))

    def test_market_cluster_mismatch_stops(self):
        started=datetime(2024,10,1)
        token=fixture.FixtureCluster("12345",started)
        admin=Mock()
        good=("127.0.0.1",5433,"gb_admin","gb_market","12345",started,False,16384)
        admin.execute.return_value.fetchone.return_value=good
        self.assertEqual(fixture.market_witness(admin,token),16384)
        admin.execute.return_value.fetchone.return_value=(*good[:4],"99999",*good[5:])
        with self.assertRaises(RuntimeError):fixture.market_witness(admin,token)
