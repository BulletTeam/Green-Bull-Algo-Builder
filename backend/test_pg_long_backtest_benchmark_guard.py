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
