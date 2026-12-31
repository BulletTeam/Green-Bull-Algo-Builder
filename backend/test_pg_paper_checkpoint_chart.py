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
        from hashlib import sha256
        sid=str(uuid4())
        digest=sha256(b"{}").hexdigest()
        saved.update(settings={},strategy_revision=digest,saved_strategy_revision="a"*64,
                     replay_data_sha256="b"*64,strategy_id=sid,inst="N50")
        candidate=dict(copy.deepcopy(saved),_uid=str(owner),now=101)
        row=dict(snapshot=saved,stop_requested=False,status="running",version=8,
                 route_binding=route,execution_mode="paper",strategy_id=sid,
                 strategy_revision=digest,instrument="N50",dataset_digest="b"*64)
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
        store.run_id=rid;store.version=8;store.recovery_pending=True;store.saved_revision="a"*64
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


    def test_explicit_guarded_claim_never_falls_back_on_denial(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import Mock
        from pg_paper_checkpoints import PgPaperCheckpoints
        owner,rid=uuid4(),uuid4()
        ordinary=Mock()
        auth=SimpleNamespace(paper_worker_workspace=ordinary)
        route={"live_orders_enabled":False}
        calls=[]
        @contextmanager
        def guard(actual):
            calls.append(actual)
            raise Denied("forbidden")
            yield
        store=PgPaperCheckpoints(auth,owner,route,claim_workspace=guard)
        sess=dict(id=str(rid),_uid=str(owner),execution_mode="paper",mode="live",live_orders_enabled=False,
                  feed_binding={"owner":str(owner),"route":route})
        for _ in range(2):
            with self.assertRaises(Denied):store.claim_recovery(sess,1)
        self.assertEqual(calls,[owner])
        ordinary.assert_not_called()
        self.assertIsNone(store.claim_workspace)
        self.assertIsNone(store.run_id)

    def test_recovery_binding_rejects_corrupt_or_changed_snapshot(self):
        from copy import deepcopy
        from pg_paper_checkpoints import validate_recovery_binding
        owner,rid=uuid4(),uuid4()
        route={"live_orders_enabled":False,"execution_account_id":str(uuid4())}
        old=dict(id=str(rid),execution_mode="paper",mode="live",status="running",
                 live_orders_enabled=False,feed_binding={"owner":str(owner),"route":route},
                 saved_strategy_revision="a"*64,strategy_id=str(uuid4()),
                 strategy_revision="b"*64,inst="N50",replay_data_sha256="c"*64,
                 now=100,execution_started_minute=99,feed_day=1)
        row={"snapshot":old}
        self.assertEqual(validate_recovery_binding(row,deepcopy(old),owner,rid,route),"a"*64)
        for field,value in (("saved_strategy_revision","b"*64),("now",101),("feed_day",2),
                            ("replay_data_sha256","d"*64),("execution_started_minute",98)):
            with self.subTest(field=field),self.assertRaises(Denied):
                validate_recovery_binding(row,dict(old,**{field:value}),owner,rid,route)
        for field,value in (("id",str(uuid4())),("live_orders_enabled",True),("feed_binding",{}),
                            ("saved_strategy_revision",None)):
            with self.subTest(field=field),self.assertRaises(Denied):
                validate_recovery_binding({"snapshot":dict(old,**{field:value})},old,owner,rid,route)

    def test_stale_worker_cannot_cancel_reclaimed_checkpoint(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from pg_paper_checkpoints import PgPaperCheckpoints
        owner,rid=uuid4(),uuid4()
        connection=MagicMock()
        connection.execute.return_value.rowcount=0
        @contextmanager
        def workspace(u):
            self.assertEqual(u,owner)
            yield connection
        store=PgPaperCheckpoints(SimpleNamespace(workspaces=SimpleNamespace(workspace=workspace)),
                                 owner,{"live_orders_enabled":False})
        store.run_id=rid
        store.version=4
        with self.assertRaisesRegex(RuntimeError,"paper stop conflict"):
            store.cancel(str(owner),str(rid))
        sql,params=connection.execute.call_args.args
        self.assertIn("version=:v",str(sql))
        self.assertEqual(params["v"],4)


    def test_corrupt_committed_markers_do_not_fall_back_to_model_trades(self):
        rid=uuid4()
        minute=(date(2026,12,3)-date(1970,1,1)).days*1440+555
        row=dict(execution_mode="paper",instrument="N50",status="running",version=4,route_binding={},
                 snapshot=dict(id=str(rid),execution_mode="paper",now=minute+2,
                    closed=[dict(date="2026-12-03",**{"in":"09:15"},side="BUY CE",qty=1,entry=100)],
                    chart_bars=[[minute,100,101,99,100]]))
        marker=dict(id=str(uuid4()),kind="entry",minute=minute,quantity=1,
                    contract_label="BUY CE",premium=100,source="paper_model_ledger")
        evidence=dict(source="paper_model_ledger",synthetic_only=True,live_orders_enabled=False,
                      committed_markers=[marker],committed_orders=1)
        row["snapshot"]["execution_evidence"]=evidence
        valid=checkpoint_chart(row,rid)
        self.assertEqual(valid["marker_source"],"paper_model_ledger")
        self.assertEqual(len(valid["markers"]),1)
        for invalid in (dict(evidence,committed_markers=[marker,marker],committed_orders=2),
                        dict(evidence,synthetic_only=False),
                        dict(evidence,committed_markers=[dict(marker,minute=minute+2)])):
            row["snapshot"]["execution_evidence"]=invalid
            out=checkpoint_chart(row,rid)
            self.assertEqual(out["marker_source"],"unavailable")
            self.assertEqual(out["markers"],[])
            self.assertFalse(out["live_orders_enabled"])

    def test_recovery_scope_fences_run_mode_and_owner_before_database(self):
        from unittest.mock import Mock
        from pg_paper_checkpoints import PgPaperCheckpoints
        owner,rid=uuid4(),uuid4()
        route={"live_orders_enabled":False}
        auth=Mock()
        store=PgPaperCheckpoints(auth,owner,route)
        sess=dict(_uid=str(owner),id=str(rid),mode="live",execution_mode="paper",
                  live_orders_enabled=False,feed_binding={"owner":str(owner),"route":route})
        self.assertEqual(store._scope(sess),rid)
        for invalid in (dict(sess,_uid=str(uuid4())),dict(sess,execution_mode="live"),
                        dict(sess,live_orders_enabled=True),dict(sess,feed_binding={})):
            with self.assertRaises(ValueError):store._scope(invalid)
        store.run_id=uuid4()
        with self.assertRaises(ValueError):store._scope(sess)
        self.assertEqual(auth.mock_calls,[])


class RecoveryStopFence(unittest.TestCase):
    def test_owner_stop_does_not_requalify_recovery_candidate(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch
        from uuid import uuid4
        from desk_auth import Denied
        from gb_backend.strategy import pg_paper_checkpoints as checkpoint
        owner,run=uuid4(),uuid4()
        row=dict(snapshot={},route_binding={},instrument="N50",strategy_id=uuid4(),strategy_revision="1"*64,
                 dataset_digest="2"*64,execution_mode="paper",status="running",stop_requested=True,
                 version=3,expired=True)
        with patch.object(checkpoint,"q") as query:
            query.return_value.mappings.return_value.first.return_value=row
            with self.assertRaisesRegex(Denied,"recovery_not_available"):
                checkpoint.recovery_candidate(None,owner,run,3)
            self.assertEqual(checkpoint.recovery_candidate(None,owner,run,3,allow_owner_interrupt=True),row)

    def test_shutdown_uses_total_deadline_and_does_not_claim_worker_exit(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        import sys
        from gb_backend.strategy import pg_paper_checkpoints as checkpoint
        owner_service=object()
        woke=Mock()
        thread=Mock()
        thread.is_alive.return_value=True
        slot=dict(thread=thread,sess=dict(_checkpoint_store=SimpleNamespace(auth=owner_service),_wake=woke))
        engine=SimpleNamespace(PAPER_CONTROL=nullcontext(),REPLAY_SLOTS={"fixture":slot})
        with patch.dict(sys.modules,{"algo_builder":engine}):
            state=checkpoint.shutdown_bound_paper_workers(owner_service,timeout=0)
        self.assertEqual((state["state"],state["pending_workers"]),("shutdown_pending",1))
        thread.join.assert_called_once_with(0)
        woke.set.assert_called_once()
        self.assertTrue(slot["stop"])
