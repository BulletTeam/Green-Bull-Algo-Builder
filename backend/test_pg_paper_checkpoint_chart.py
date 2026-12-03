"""Regression for checkpoint chart provenance; no broker I/O."""
import unittest
from uuid import uuid4
from datetime import date
from pg_paper_checkpoints import checkpoint_chart, IST_SHIFT_MS
from desk_auth import Denied

class Tests(unittest.TestCase):
    def test_model_markers_preserve_option_evidence_and_exact_ist_time(self):
        rid=uuid4()
        minute=(date(2026,12,3)-date(1970,1,1)).days*1440+555
        trade={"date":"2026-12-03","in":"09:15","side":"BUY CE 24000","qty":65,"entry":100.25,
               "exit_details":[{"minute":minute+1,"quantity":25,"price":102.5},
                               {"minute":minute+2,"quantity":40,"price":103.75}]}
        row={"execution_mode":"paper","instrument":"N50","status":"done","version":2,"route_binding":{},
             "snapshot":{"id":str(rid),"execution_mode":"paper","now":minute+3,"closed":[trade],
                         "chart_bars":[[minute+i,24000,24001,23999,24000] for i in range(3)]}}
        out=checkpoint_chart(row,rid)
        self.assertEqual([m["kind"] for m in out["markers"]],["entry","partial","exit"])
        self.assertEqual([m["quantity"] for m in out["markers"]],[65,25,40])
        self.assertEqual([m["premium"] for m in out["markers"]],[100.25,102.5,103.75])
        self.assertEqual(out["bars"][0]["start_ms"],minute*60000-IST_SHIFT_MS)
        self.assertEqual(out["markers"][0]["time_ms"],out["bars"][0]["start_ms"])
        self.assertTrue(all(m["source"]=="paper_model" for m in out["markers"]))
        self.assertEqual(len({m["id"] for m in out["markers"]}),3)
        self.assertFalse(out["live_orders_enabled"])
        row["snapshot"]["chart_bars"].append([minute+3,24000,24001,23999,24000])
        self.assertEqual(checkpoint_chart(row,rid)["bars"],[])
        with self.assertRaises(Denied):checkpoint_chart(row,uuid4())
        row["execution_mode"]="live"
        with self.assertRaises(Denied):checkpoint_chart(row,rid)


    def test_recovered_tick_reconciles_prior_ledger_before_any_commit(self):
        import copy
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import MagicMock,patch
        from pg_paper_checkpoints import PgPaperCheckpoints
        owner,account,rid=uuid4(),uuid4(),uuid4()
        route={"live_orders_enabled":False,"execution_account_id":str(account)}
        saved={"id":str(rid),"execution_mode":"paper","mode":"live","live_orders_enabled":False,
               "status":"running","now":100,"closed":[],"today":[],"open":None,
               "feed_binding":{"owner":str(owner),"route":route}}
        candidate=dict(copy.deepcopy(saved),_uid=str(owner),now=101)
        row=dict(snapshot=saved,stop_requested=False,status="running",version=8)
        c=MagicMock()
        c.execute.return_value.mappings.return_value.first.return_value=row
        c.execute.return_value.scalar.return_value=9
        outcomes=[]
        @contextmanager
        def transaction(u):
            self.assertEqual(u,owner)
            try:yield c
            except BaseException:
                outcomes.append("rollback")
                raise
            else:outcomes.append("commit")
        auth=SimpleNamespace(workspaces=SimpleNamespace(workspace=transaction))
        store=PgPaperCheckpoints(auth,owner,route)
        store.run_id=rid;store.version=8;store.recovery_pending=True
        module="gb_backend.execution.strategy_model_orders"
        summary={"source":"paper_model_ledger","open_legs":[]}
        with patch(module+".verify_model_checkpoint",side_effect=ValueError("missing evidence")) as verify, \
             patch(module+".commit_model_orders") as commit:
            with self.assertRaisesRegex(ValueError,"missing evidence"):
                store.save(candidate,model_contracts=[],exchange="NSE")
            verify.assert_called_once()
            commit.assert_not_called()
            self.assertEqual(store.version,8)
            self.assertTrue(store.recovery_pending)
            self.assertNotIn("execution_evidence",candidate)
        with patch(module+".verify_model_checkpoint") as verify, \
             patch(module+".commit_model_orders",return_value=summary) as commit:
            order=MagicMock()
            order.attach_mock(verify,"verify")
            order.attach_mock(commit,"commit")
            store.save(candidate,model_contracts=[],exchange="NSE")
            self.assertEqual([call[0] for call in order.mock_calls],["verify","commit"])
            self.assertEqual(candidate["execution_evidence"],summary)
            self.assertEqual(store.version,9)
            self.assertFalse(store.recovery_pending)
        self.assertEqual(outcomes,["rollback","commit"])
