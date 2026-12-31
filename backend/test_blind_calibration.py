"""Frozen prior-only blind calibration, no arbitrary horizon double count."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import date, timedelta
import json
import unittest
from unittest.mock import Mock,patch
from uuid import uuid4

from gb_backend.ai.blind_calibration import prepare,evaluate,summarize_evaluations
from gb_backend.ai.research_evidence import canonical
from gb_backend.web.desk_gb_ai import desk_blind_request
from desk_auth import Denied

BEGIN=date(2025,1,1)
CUTOFF=BEGIN+timedelta(days=59)
DIGEST="a"*64


def row(day,price,basis="auto_adjust_false",split="0"):
    return dict(day=day.isoformat(),open=str(price),high=str(price),low=str(price),close=str(price),
                volume="50",fetched_at=day.isoformat()+"T14:00:00+05:30",price_basis=basis,stock_splits=split)


def fixture():
    rows=[row(BEGIN+timedelta(days=i),100+i) for i in range(60)]
    future=[row(CUTOFF+timedelta(days=1),158),row(CUTOFF+timedelta(days=2),200)]
    return rows,future


class BlindCalibrationTests(unittest.TestCase):
    def test_frozen_prior_first_observed_close_and_no_later_leak(self):
        rows,future=fixture()
        model=prepare(rows,CUTOFF,DIGEST)
        self.assertEqual(model["state"],"ready")
        self.assertEqual(model["training_count"],59)
        self.assertEqual(model["classification"],"higher")
        self.assertEqual(model["training_last"],CUTOFF.isoformat())
        self.assertEqual(model["training_sha256"],canonical(model["training_observations"])[1])
        before=deepcopy(model)
        a=evaluate(model,rows+future[:1],CUTOFF+timedelta(days=1),"fixture",DIGEST)
        b=evaluate(model,rows+future,CUTOFF+timedelta(days=2),"fixture",DIGEST)
        self.assertEqual(a,b);self.assertEqual(model,before)
        self.assertEqual(a["test_day"],future[0]["day"])
        self.assertEqual(a["actual_direction"],"lower")
        self.assertFalse(a["correct"]);self.assertFalse(a["execution_eligible"])
        self.assertFalse(a["point_in_time_verified"])
        self.assertEqual(a["evaluation_sha256"],canonical({k:v for k,v in a.items() if k!="evaluation_sha256"})[1])
        with self.assertRaises(ValueError):prepare(rows+future,CUTOFF,DIGEST)

    def test_abstention_tamper_repeat_samples_calibration(self):
        rows,future=fixture()
        bad=deepcopy(rows);bad[0]["price_basis"]="unknown"
        model=prepare(bad,CUTOFF,DIGEST)
        self.assertEqual(model["reason"],"price_basis_unavailable")
        x=evaluate(model,bad+future,CUTOFF+timedelta(days=2),"unknown",DIGEST)
        self.assertEqual(x["state"],"abstained");self.assertIsNone(x["brier"])
        good=prepare(rows,CUTOFF,DIGEST)
        a=evaluate(good,rows+future,CUTOFF+timedelta(days=2),"fixture",DIGEST)
        b=evaluate(good,rows+future[1:],CUTOFF+timedelta(days=2),"fixture",DIGEST)
        self.assertEqual(a["sample_key"],b["sample_key"])
        r=summarize_evaluations([a,b,x])
        self.assertEqual((r["unique_samples"],r["scored"],r["abstained"],r["repeated_samples_excluded"]),(2,1,1,1))
        self.assertEqual(r["accuracy_pct"],"0.00000000")
        self.assertEqual(r["by_regime"][0]["errors"],1)
        self.assertEqual(r["calibration"][0]["count"],1)
        tampered=deepcopy(good);tampered["counts"]["higher"]=0
        with self.assertRaises(ValueError):evaluate(tampered,rows+future,CUTOFF+timedelta(days=2),"fixture",DIGEST)
        altered=deepcopy(a);altered["correct"]=True
        with self.assertRaises(ValueError):summarize_evaluations([altered])
        self.assertEqual(prepare(rows[:10],CUTOFF,DIGEST)["reason"],"insufficient_training_returns")
        split=deepcopy(future);split[0]["stock_splits"]="2"
        self.assertEqual(evaluate(good,rows+split,CUTOFF+timedelta(days=2),"fixture",DIGEST)["reason"],"heldout_observed_stock_split")

    def test_desk_records_first_score_only_and_owner_scope(self):
        rows,future=fixture();owner=uuid4();turns={}
        auth=Mock()
        conn=Mock()
        auth.workspace.return_value=nullcontext((conn,owner))
        auth.me.return_value={"role":"owner"}
        context={"exchange":"NSE","symbol":"FIXTURE"}
        def execute(sql,params):
            sql=str(sql);result=Mock()
            if "question='blind_lock'" in sql:
                hit=turns.get(params["receipt"])
                result.scalar_one_or_none.return_value=hit["answer"] if hit and hit["question"]=="blind_lock" else None
            elif "question='blind_evaluation'" in sql and "turn_id=:turn" in sql:
                hit=turns.get(params["turn"])
                result.scalar_one_or_none.return_value=hit["answer"] if hit and hit["question"]=="blind_evaluation" else None
            elif "question='blind_evaluation'" in sql:
                result.scalars.return_value.all.return_value=[x["answer"] for x in turns.values() if x["question"]=="blind_evaluation"]
            return result
        conn.execute.side_effect=execute
        class Memory:
            def __init__(self,c,o): self.owner=o;assert o==owner
            def record_turn(self,chat,turn,**fields):
                old=turns.get(turn)
                if old: assert old["answer"]==fields["answer"]
                else: turns[turn]={"turn_id":str(turn),"created_at":"fixture",**fields}
            def read_chat(self,chat,limit,before):
                return {"items":list(turns.values()),"next":None}
        def distilled(a,scope,through,include_bars=False):
            data=[r for r in rows+future if r["day"]<=through.isoformat()]
            digest=canonical(data)[1]
            result={"source":"stored_yahoo_daily","as_of":data[-1]["day"],"evidence_sha256":digest,
                    "evidence":[{"value":data[-1]["close"]}]}
            return result,"fixture",data
        with patch("gb_backend.ai.gb_ai_memory.AIMemory",Memory),patch("gb_backend.web.desk_gb_ai._distilled_blind_data",side_effect=distilled),patch("gb_backend.web.desk_gb_ai._lock_desk_history"),patch("gb_backend.web.desk_gb_ai._check_receipt_count"):
            locked=desk_blind_request(auth,"owner","blind-lock",{"context":context,"through_day":CUTOFF.isoformat()})
            self.assertEqual(locked["blind_calibration"]["state"],"ready")
            a=desk_blind_request(auth,"owner","blind-reveal",{"receipt_id":locked["receipt_id"],"through_day":future[0]["day"]})
            b=desk_blind_request(auth,"owner","blind-reveal",{"receipt_id":locked["receipt_id"],"through_day":future[1]["day"]})
            self.assertNotEqual(a["as_of"],b["as_of"])
            self.assertEqual(a["blind_calibration"],b["blind_calibration"])
            self.assertEqual(sum(x["question"]=="blind_evaluation" for x in turns.values()),1)
            result=desk_blind_request(auth,"owner","blind-audit",{"before":None})
            self.assertEqual(result["calibration"]["unique_samples"],1)
            auth.me.return_value={"role":"trader"}
            with self.assertRaises(Denied):desk_blind_request(auth,"trader","blind-audit",{"before":None})
