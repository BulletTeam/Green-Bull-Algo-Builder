"""Local disposable long benchmark guard: no database connection or write."""
from unittest import TestCase
from unittest.mock import patch,Mock
from pathlib import Path
import os

import pg_long_backtest_benchmark as benchmark

DIR="/workspace/scratch/example/pg18-bench/data"
SID="7725930026329542672"
LOCAL=dict(GB_LONG_BACKTEST_BENCHMARK="local-disposable",GB_PG_DISPOSABLE="yes",
           GB_PG_FIXTURE_PASSWORD="disposable-ci-fixture",GB_PG_PORT="5433",
           GB_PG_LOCAL_DATA_DIR=DIR,GB_PG_LOCAL_SYSTEM_ID=SID)
CI=dict(GITHUB_ACTIONS="true",GB_LONG_BACKTEST_BENCHMARK="disposable",GB_PG_DISPOSABLE="yes",
        GB_PG_FIXTURE_PASSWORD="disposable-ci-fixture",GB_PG_PORT="5433")

class LongBenchmarkGuardTests(TestCase):
    def test_ci_profile_unchanged(self):
        with patch.dict(os.environ,CI,clear=True):
            self.assertIsNone(benchmark.guard())
        for key in CI:
            with patch.dict(os.environ,{k:v for k,v in CI.items() if k!=key},clear=True):
                if key=="GB_PG_PORT":
                    self.assertIsNone(benchmark.guard())
                else:
                    with self.assertRaises(SystemExit):benchmark.guard()

    def test_local_profile_path_system_id_and_environment(self):
        with patch.object(Path,"resolve",lambda p,strict=True:p),\
                patch.object(Path,"read_text",return_value="18\n"),\
                patch.object(Path,"is_file",return_value=True):
            with patch.dict(os.environ,LOCAL,clear=True):
                self.assertEqual(benchmark.guard(),(DIR,SID))
            for k,v in (("GITHUB_ACTIONS","true"),("GB_PG_PORT","5432"),
                        ("GB_PG_DISPOSABLE","no"),("GB_PG_FIXTURE_PASSWORD","other"),
                        ("PGHOSTADDR","10.0.0.1"),("PGSERVICE","bad"),
                        ("GB_PG_LOCAL_DATA_DIR","/var/lib/postgresql/18/data"),
                        ("GB_PG_LOCAL_DATA_DIR","/tmp/data"),
                        ("GB_PG_LOCAL_SYSTEM_ID","01"),("GB_PG_LOCAL_SYSTEM_ID","0"),
                        ("GB_PG_LOCAL_SYSTEM_ID","18446744073709551616")):
                with self.subTest(key=k,value=v),patch.dict(os.environ,dict(LOCAL,**{k:v}),clear=True):
                    with self.assertRaises(SystemExit):benchmark.guard()
            with patch.dict(os.environ,LOCAL,clear=True),patch.object(Path,"resolve",return_value=Path("/tmp/elsewhere")):
                with self.assertRaises(SystemExit):benchmark.guard()

    def test_exact_hosted_positive_tuple_and_marker(self):
        # Pure authorization predicates only; these are not an actual CI
        # marker or a database run. Existing measurement tuple stays exact.
        common=dict(LOCAL,GB_LONG_BACKTEST_BENCHMARK="ci-local-disposable",
                    GITHUB_ACTIONS="true",RUNNER_ENVIRONMENT="github-hosted",RUNNER_OS="Linux",
                    GITHUB_REPOSITORY="BulletTeam/Green-Bull-Algo-Builder",GITHUB_EVENT_NAME="pull_request")
        measure=dict(common,GITHUB_HEAD_REF="review/bounded-732-worker-capacity-20270102",
            GITHUB_WORKFLOW="Disposable bounded 732 worker measurement",GITHUB_JOB="bounded-732-worker")
        positive=dict(common,GITHUB_HEAD_REF="review/bounded-732-positive-browser-20270102",
            GITHUB_WORKFLOW="Disposable bounded 732 positive browser",GITHUB_JOB="bounded-732-positive-browser",
            GB_LONG_WORKER_POSITIVE_FIXTURE="approved-bounded-732d-single")
        with patch.object(Path,"resolve",lambda p,strict=True:p), \
                patch.object(Path,"read_text",return_value="18\n"), \
                patch.object(Path,"is_file",return_value=True):
            for env in (measure,positive):
                with patch.dict(os.environ,env,clear=True):self.assertEqual(benchmark.guard(),(DIR,SID))
            for key,value in (("GITHUB_HEAD_REF","other"),("GITHUB_WORKFLOW","other"),
                    ("GITHUB_JOB","other"),("GITHUB_ACTIONS","false"),("RUNNER_ENVIRONMENT","self-hosted"),
                    ("RUNNER_OS","Windows"),("GITHUB_REPOSITORY","other/other"),("GITHUB_EVENT_NAME","push"),
                    ("GB_LONG_WORKER_POSITIVE_FIXTURE",""),("GB_LONG_BACKTEST_BENCHMARK","local-disposable"),
                    ("GB_LONG_BACKTEST_BENCHMARK","disposable")):
                with self.subTest(key=key,value=value),patch.dict(os.environ,dict(positive,**{key:value}),clear=True):
                    with self.assertRaises(SystemExit):benchmark.guard()
            for env in ({k:v for k,v in positive.items() if k!="GB_LONG_WORKER_POSITIVE_FIXTURE"},
                        dict(measure,GB_LONG_WORKER_POSITIVE_FIXTURE="approved-bounded-732d-single")):
                with patch.dict(os.environ,env,clear=True),self.assertRaises(SystemExit):
                    benchmark.guard()

    def test_exact_hosted_822_measurement_and_positive_are_distinct(self):
        common=dict(LOCAL,GB_LONG_BACKTEST_BENCHMARK="ci-local-disposable",
            GITHUB_ACTIONS="true",RUNNER_ENVIRONMENT="github-hosted",RUNNER_OS="Linux",
            GITHUB_REPOSITORY="BulletTeam/Green-Bull-Algo-Builder",GITHUB_EVENT_NAME="pull_request",
            GB_LONG_WORKER_CAPACITY_BENCHMARK="bounded-822d-single",
            GB_LONG_BACKTEST_SEED_MODE="fixture-copy")
        measure=dict(common,GITHUB_HEAD_REF="review/bounded-822-worker-capacity-20270103",
            GITHUB_WORKFLOW="Disposable bounded 822 worker measurement",GITHUB_JOB="bounded-822-worker")
        positive=dict(common,GITHUB_HEAD_REF="review/backtest-production-supervisor-integration-20270103",
            GITHUB_WORKFLOW="Disposable bounded 822 positive browser",GITHUB_JOB="bounded-822-positive-browser",
            GB_LONG_WORKER_POSITIVE_FIXTURE="approved-bounded-822d-single")
        with patch.object(Path,"resolve",lambda p,strict=True:p), \
                patch.object(Path,"read_text",return_value="18\n"), \
                patch.object(Path,"is_file",return_value=True):
            for v in (measure,positive):
                with patch.dict(os.environ,v,clear=True):
                    self.assertEqual(benchmark.guard(),(DIR,SID))
            for v in (
                dict(measure,GB_LONG_WORKER_POSITIVE_FIXTURE="approved-bounded-822d-single"),
                dict(positive,GB_LONG_WORKER_POSITIVE_FIXTURE="approved-bounded-732d-single"),
                dict(positive,GB_LONG_WORKER_CAPACITY_BENCHMARK="bounded-732d-single"),
                dict(positive,GB_LONG_BACKTEST_SEED_MODE="normal"),
                dict(measure,GITHUB_HEAD_REF="main"),
                dict(measure,RUNNER_ENVIRONMENT="self-hosted"),
                dict(measure,GB_LONG_BACKTEST_BENCHMARK="local-disposable"),
                {k:v for k,v in positive.items() if k!="GB_LONG_WORKER_POSITIVE_FIXTURE"}):
                with patch.dict(os.environ,v,clear=True),self.assertRaises(SystemExit):
                    benchmark.guard()

    def test_exact_hosted_wide_tuple_and_marker(self):
        wide=dict(LOCAL,GB_LONG_BACKTEST_BENCHMARK="ci-local-disposable",
            GITHUB_ACTIONS="true",RUNNER_ENVIRONMENT="github-hosted",RUNNER_OS="Linux",
            GITHUB_REPOSITORY="BulletTeam/Green-Bull-Algo-Builder",GITHUB_EVENT_NAME="pull_request",
            GITHUB_HEAD_REF="review/wide-732-worker-measurement-20270102",
            GITHUB_WORKFLOW="Disposable wide 732 four-leg worker measurement",
            GITHUB_JOB="wide-732-worker-measurement",
            GB_LONG_WORKER_CAPACITY_BENCHMARK="wide-732d-four-leg",
            GB_LONG_BACKTEST_SEED_MODE="fixture-copy")
        with patch.object(Path,"resolve",lambda p,strict=True:p), \
                patch.object(Path,"read_text",return_value="18\n"), \
                patch.object(Path,"is_file",return_value=True):
            with patch.dict(os.environ,wide,clear=True):
                self.assertEqual(benchmark.guard(),(DIR,SID))
            for key,value in (("GITHUB_HEAD_REF","other"),("GITHUB_WORKFLOW","other"),
                    ("GITHUB_JOB","other"),("GITHUB_ACTIONS","false"),("RUNNER_ENVIRONMENT","self-hosted"),
                    ("RUNNER_OS","Windows"),("GITHUB_REPOSITORY","other/other"),("GITHUB_EVENT_NAME","push"),
                    ("GB_LONG_WORKER_CAPACITY_BENCHMARK","bounded-732d-single"),
                    ("GB_LONG_BACKTEST_SEED_MODE","normal"),
                    ("GB_LONG_WORKER_POSITIVE_FIXTURE","approved-bounded-732d-single"),
                    ("GB_LONG_BACKTEST_BENCHMARK","local-disposable"),
                    ("GB_LONG_BACKTEST_BENCHMARK","disposable")):
                with self.subTest(key=key,value=value),patch.dict(os.environ,dict(wide,**{key:value}),clear=True):
                    with self.assertRaises(SystemExit):benchmark.guard()
            for missing in ("GB_LONG_WORKER_CAPACITY_BENCHMARK","GB_LONG_BACKTEST_SEED_MODE"):
                env={k:v for k,v in wide.items() if k!=missing}
                with patch.dict(os.environ,env,clear=True),self.assertRaises(SystemExit):
                    benchmark.guard()

    def test_exact_hosted_wide_warm_tuple_requires_marker(self):
        wide=dict(LOCAL,GB_LONG_BACKTEST_BENCHMARK="ci-local-disposable",
            GITHUB_ACTIONS="true",RUNNER_ENVIRONMENT="github-hosted",RUNNER_OS="Linux",
            GITHUB_REPOSITORY="BulletTeam/Green-Bull-Algo-Builder",GITHUB_EVENT_NAME="pull_request",
            GITHUB_HEAD_REF="review/verified-model-wide-warm-20270102",
            GITHUB_WORKFLOW="Disposable wide 732 four-leg worker measurement",
            GITHUB_JOB="wide-732-worker-measurement",
            GB_LONG_WORKER_CAPACITY_BENCHMARK="wide-732d-four-leg",
            GB_LONG_BACKTEST_SEED_MODE="fixture-copy",
            GB_LONG_WORKER_WARM_REBUILD="approved-wide-732d")
        with patch.object(Path,"resolve",lambda p,strict=True:p), \
                patch.object(Path,"read_text",return_value="18\n"), \
                patch.object(Path,"is_file",return_value=True):
            with patch.dict(os.environ,wide,clear=True):
                self.assertEqual(benchmark.guard(),(DIR,SID))
            for key,value in (("GITHUB_HEAD_REF","review/wide-732-worker-measurement-20270102"),
                    ("GITHUB_WORKFLOW","other"),("GITHUB_JOB","other"),("GITHUB_ACTIONS","false"),
                    ("RUNNER_ENVIRONMENT","self-hosted"),("RUNNER_OS","Windows"),
                    ("GITHUB_REPOSITORY","other/other"),("GITHUB_EVENT_NAME","push"),
                    ("GB_LONG_WORKER_WARM_REBUILD",""),("GB_LONG_WORKER_WARM_REBUILD","other"),
                    ("GB_LONG_BACKTEST_SEED_MODE","normal"),
                    ("GB_LONG_WORKER_CAPACITY_BENCHMARK","bounded-732d-single"),
                    ("GB_LONG_WORKER_POSITIVE_FIXTURE","approved-bounded-732d-single"),
                    ("GB_LONG_BACKTEST_BENCHMARK","local-disposable"),
                    ("GB_LONG_BACKTEST_BENCHMARK","disposable")):
                with self.subTest(key=key,value=value),patch.dict(os.environ,dict(wide,**{key:value}),clear=True):
                    with self.assertRaises(SystemExit):benchmark.guard()
            for missing in ("GB_LONG_WORKER_WARM_REBUILD","GB_LONG_WORKER_CAPACITY_BENCHMARK",
                            "GB_LONG_BACKTEST_SEED_MODE"):
                env={k:v for k,v in wide.items() if k!=missing}
                with patch.dict(os.environ,env,clear=True),self.assertRaises(SystemExit):
                    benchmark.guard()
        with patch.dict(os.environ,dict(CI,GB_LONG_WORKER_WARM_REBUILD="approved-wide-732d"),clear=True):
            with self.assertRaises(SystemExit):benchmark.guard()

    def test_warm_child_environment_reproduces_runtime_boundary(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from gb_backend.strategy import long_backtest_worker_runtime as runtime
        from pg_long_wide_warm_rebuild import _warm_child_environment
        with TemporaryDirectory() as root:
            # Real production runtime config validates the private directory
            # and strict environment before reading keys or opening pools.
            boot=SimpleNamespace(directory=root)
            parent=dict(GITHUB_ACTIONS="true",GB_PG_DISPOSABLE="yes",
                        GB_LONG_WORKER_WARM_REBUILD="approved-wide-732d")
            with patch.dict(os.environ,parent,clear=True):
                env=_warm_child_environment(runtime,boot)
            self.assertNotIn("GB_LONG_WORKER_WARM_REBUILD",env)
            with patch.dict(os.environ,dict(env,GB_LONG_WORKER_WARM_REBUILD="approved-wide-732d"),clear=True):
                with self.assertRaisesRegex(ValueError,"dedicated historical supervisor environment required"):
                    runtime._config()
            with patch.dict(os.environ,env,clear=True):
                self.assertEqual(runtime._config(),(Path(root).resolve(),5433))

    def test_connected_cluster_requires_all_witnesses(self):
        def admin(changed=None):
            answers=[(DIR,),(SID,),("127.0.0.1",5433,"gb_admin"),
                     [("postgres",),("template0",),("template1",)],[("gb_admin",)],None]
            if changed is not None:answers[changed[0]]=changed[1]
            conn=Mock()
            results=[]
            for i,a in enumerate(answers):
                result=Mock()
                if i in (3,4):result.fetchall.return_value=a
                else:result.fetchone.return_value=a
                results.append(result)
            conn.execute.side_effect=results
            return conn
        benchmark.verify_local_cluster(admin(),(DIR,SID))
        for changed in ((0,("/tmp/other",)),(1,("1",)),(2,("10.0.0.1",5433,"gb_admin")),
                        (2,("127.0.0.1",5432,"gb_admin")),(2,("127.0.0.1",5433,"postgres")),
                        (3,[("postgres",),("template0",),("template1",),("gb_core",)]),
                        (3,[("postgres",),("template0",),("template1",),("custom",)]),
                        (4,[("gb_admin",),("other_role",)]),(5,(1,))):
            with self.subTest(changed=changed),self.assertRaises(SystemExit):
                benchmark.verify_local_cluster(admin(changed),(DIR,SID))
        conn=Mock()
        benchmark.verify_local_cluster(conn,None)
        conn.execute.assert_not_called()

    def test_explicit_smaller_profile_crosses_both_legacy_caps(self):
        from datetime import date,timedelta
        profile=benchmark.benchmark_profile("bounded-35d")
        first=date(2024,10,1)
        opens=[first+timedelta(days=i) for i in range(profile["days"])
               if (first+timedelta(days=i)).weekday()<5]
        expiry=lambda day:day+timedelta(days=(3-day.weekday())%7)
        expiries={ex for d in opens for ex in (expiry(d),expiry(d)+timedelta(days=7))}
        self.assertEqual(len(opens),profile["open_days"])
        self.assertEqual(len(opens)*375,profile["spot_rows"])
        self.assertEqual(len(opens)*28*375,profile["option_rows"])
        self.assertEqual(len(expiries)*14,profile["contracts"])
        self.assertGreater(profile["days"],31)
        self.assertGreater(profile["option_rows"],250000)
        self.assertGreaterEqual(profile["capacity"][2],profile["option_rows"])
        self.assertEqual(benchmark.benchmark_profile()["days"],731)
        self.assertEqual(benchmark.benchmark_profile("wide-731d"),benchmark.benchmark_profile())
        for invalid in ("", "31d", "production", "732d"):
            with self.assertRaises(SystemExit):benchmark.benchmark_profile(invalid)
