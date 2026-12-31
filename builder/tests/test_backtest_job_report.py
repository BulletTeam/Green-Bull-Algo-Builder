import sys
import copy
import hashlib
import json
import time
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_option_liquidity import Tests as OptionFixture
import algo_builder as gb


class JobReport(unittest.TestCase):
    def test_report_captures_normalized_inputs_without_secrets(self):
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            D,key,_=OptionFixture().fixture(home)
            cfg={"general":{"slip":1.25,"api_token":"not-in-report"},"secret":"not-in-report"}
            result={"meta":{"days":1,"skipped":{"missing":2}}}
            src={"inst":"N50","mode":"db","db_dir":home,"token":"not-in-report"}
            receipt=gb.backtest_job_report(D,cfg,src,result)
            self.assertEqual(receipt["settings"]["general"]["slip"],1.25)
            self.assertEqual(receipt["archive"]["dataset_sha256"],gb.replay_dataset_digest(D))
            self.assertEqual(receipt["archive"]["coverage"]["option_contracts"],2)
            self.assertEqual(receipt["outcome"]["skipped"],{"missing":2})
            self.assertFalse(receipt["coverage_certified"])
            self.assertNotIn(home,str(receipt))
            self.assertNotIn("not-in-report",str(receipt))

    def test_report_retains_exact_formula_operands_not_unconsumed_fields(self):
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            D,key,_=OptionFixture().fixture(home)
            row=dict(gb.slot("close","above","number",0),left_formula="close - open",
                     right_formula="ma1 * 1.01",secret="not-in-report")
            raw={"cases":[{"entry":[row],"exit":[]}]}
            a=gb.backtest_job_report(D,raw,{"inst":"N50","mode":"db"},{"meta":{}})
            condition=a["settings"]["cases"][0]["entry"][0]
            self.assertEqual((condition["left_formula"],condition["right_formula"]),("close - open","ma1 * 1.01"))
            self.assertNotIn("secret",condition)
            row["left_formula"]="close - high"
            b=gb.backtest_job_report(D,raw,{"inst":"N50","mode":"db"},{"meta":{}})
            self.assertNotEqual(a["settings_sha256"],b["settings_sha256"])

    def test_exact_normal_report_inputs_independent_engine_archive_reproduction(self):
        from test_model_condition_bar_evidence import ModelConditionBarEvidenceTests
        f=ModelConditionBarEvidenceTests()
        D=f.fixture();raw=f.raw({});raw["general"]["slip"]=1.0
        with patch.object(gb,"BASE_TF",1):
            result=gb.clean(gb.backtest(D,raw))
            receipt=gb.backtest_job_report(D,raw,{"inst":"N50"},result)
        canonical=receipt["settings_canonical_json"]
        self.assertEqual(hashlib.sha256(canonical.encode()).hexdigest(),receipt["settings_sha256"])
        self.assertEqual(json.loads(canonical),receipt["settings"])
        self.assertIs(type(json.loads(canonical)["general"]["slip"]),float)
        self.assertEqual(len(result["trades"]),1)
        document=dict(receipt=receipt,stats=result["stats"],analytics=result["an"],trades=result["trades"],equity=result["equity"],
                      complete_result=dict(result,report=receipt,saved_run={"run_id":"fixture"}))
        exported=json.loads(json.dumps(document,allow_nan=False))
        reproduced=gb.reproduce_backtest_export(f.fixture(),exported,instrument="N50")
        self.assertEqual(result,reproduced)
        # Browser JSON.stringify without exact producer bytes changed 1.0 to 1.
        altered=copy.deepcopy(exported);altered["receipt"]["settings"]["general"]["slip"]=1
        with self.assertRaisesRegex(ValueError,"settings digest differs"):
            gb.reproduce_backtest_export(f.fixture(),altered,instrument="N50")
        altered=copy.deepcopy(exported);altered["receipt"]["engine_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"engine revision unavailable"):
            gb.reproduce_backtest_export(f.fixture(),altered,instrument="N50")
        mismatched=f.fixture();mismatched.v[0]+=1
        with self.assertRaisesRegex(ValueError,"archive differs"):
            gb.reproduce_backtest_export(mismatched,exported,instrument="N50")
        with self.assertRaisesRegex(ValueError,"archive differs"):
            gb.reproduce_backtest_export(f.fixture(),exported,instrument="BN")
        altered=copy.deepcopy(exported);altered["trades"][0]["net"]+=1
        with self.assertRaisesRegex(ValueError,"reproduction differs"):
            gb.reproduce_backtest_export(f.fixture(),altered,instrument="N50")

    def test_completed_job_authoritative_export_preserves_integer_and_owner(self):
        big=1000000000000000128
        result=dict(report={"schema_version":1},stats={"all":{"n":1}},trades=[{"volume":big}],equity=[])
        jid="export-fixture"
        handler=object.__new__(gb.BuilderRequestHandler)
        handler.path="/api/job/export?id="+jid
        handler._json=Mock()
        with patch.dict(gb.JOBS,{jid:{"_owner":"alice","status":"done","result":result}}):
            with patch.object(gb,"get_current_user",return_value="alice"):
                handler.do_GET()
            document=handler._json.call_args.args[0]
            self.assertEqual(json.loads(json.dumps(document))["trades"][0]["volume"],big)
            with patch.object(gb,"get_current_user",return_value="bob"):
                handler.do_GET()
            self.assertEqual(handler._json.call_args.args[0]["status"],"error")
            self.assertNotIn("trades",handler._json.call_args.args[0])
        with patch.dict(gb.JOBS,{jid:{"_owner":"alice","status":"running"}}),patch.object(gb,"get_current_user",return_value="alice"):
            handler.do_GET()
            self.assertEqual(handler._json.call_args.args[1],404)

    def test_queued_job_rejects_standard_workspace_change(self):
        saved=gb.DATA.copy()
        gb.DATA.update(D=object(),src={"mode":"db"})
        try:
            with patch.object(gb,"backtest") as engine, patch.object(gb.traceback,"print_exc"), gb.RUN_LOCK:
                jid=gb.start_job("run",{"settings":{}})
                gb.DATA["D"]=object()
                gb.RUN_LOCK.release()
                try:
                    for _ in range(100):
                        if gb.JOBS[jid]["status"]=="error":
                            break
                        time.sleep(.01)
                    self.assertIn("Workspace changed",gb.JOBS[jid].get("error",""))
                    engine.assert_not_called()
                finally:
                    gb.RUN_LOCK.acquire()
        finally:
            gb.DATA.update(saved)

    def test_unknown_kind_not_a_sweep(self):
        with self.assertRaisesRegex(ValueError,"Unknown backtest job"):
            gb.start_job("something_else",{})
