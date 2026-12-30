"""GB-08-10: run an older explicit Library revision, never a mutable draft."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb
import test_option_liquidity as fixture


def digest(settings):
    return hashlib.sha256(json.dumps(settings,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode()).hexdigest()


class PaperSavedRevision(unittest.TestCase):
    def test_a_after_b_and_receipt_survives_reopen(self):
        with tempfile.TemporaryDirectory() as home:
            D,_,stamp=fixture.Tests().fixture(home)
            day=gb.day_str(stamp//1440)
            a={"general":{"tf":1,"sqoff":"09:17","capital":110000},"ind":{},"cases":[]}
            b={"general":{"tf":1,"sqoff":"09:17","capital":220000},"ind":{},"cases":[]}
            store=gb.SQLiteStore(str(Path(home)/"app.db"))
            owner=store.active_user()
            other=store.create_user("Other")
            with patch.object(gb,"STORE",store),patch.object(gb,"DATA",{"D":D,"src":{"inst":"N50"}}):
                sid=gb.vault_api("save",{"name":"A","settings":a})["id"]
                gb.vault_api("update",{"id":sid,"name":"B","settings":b})
            foreign=store.save_strategy(other,"Private",a,inst="N50")
            legacy="legacy"
            store.import_strategy_raw(owner,dict(id=legacy,name="Old summary",settings=b,inst="N50",
                summary={"n":1,"net":10}))
            self.assertEqual(store.get_strategy(owner,sid)["settings"],b)
            request={"strategy_id":sid,"snapshot_hash":digest(a),"mode":"replay","from":day,"to":day,"step":1}
            with patch.object(gb,"STORE",store),patch.object(gb,"DATA",{"D":D,"src":{"inst":"N50"}}), \
                 patch.object(gb,"BASE_TF",1),patch.object(gb,"paper_eval",wraps=gb.paper_eval) as evaluate:
                gb.start_replay_supervisor(home)
                try:
                    # This was rejected by the predecessor (no revision contract).
                    rid=gb.paper_start(request)
                    slot=gb.REPLAY_SLOTS[(owner,rid)]
                    slot["thread"].join(10)
                    self.assertFalse(slot["thread"].is_alive())
                    self.assertEqual(slot["sess"]["status"],"done",slot["sess"].get("msg"))
                    self.assertTrue(evaluate.call_args_list)
                    self.assertTrue(all(c.args[1]["general"]["capital"]==110000 for c in evaluate.call_args_list))
                    receipt=store.get_session(owner,rid)
                    self.assertEqual(receipt["saved_strategy_revision"],digest(a))
                    self.assertEqual(receipt["saved_strategy_snapshot"],a)
                    self.assertEqual(receipt["settings"]["general"]["capital"],110000)
                    self.assertEqual(receipt["strategy_id"],sid)
                    self.assertEqual(gb.paper_status(rid)["sess"]["saved_strategy_revision"],digest(a))
                    listed=gb.vault_api("list",{})["items"]
                    revisions=next(x["paper_revisions"] for x in listed if x["id"]==sid)
                    self.assertEqual({(r["name"],r["snapshot_hash"]) for r in revisions},{("A",digest(a)),("B",digest(b))})
                    self.assertEqual(next(x["paper_revisions"] for x in listed if x["id"]==legacy),[])
                    before=store.list_sessions(owner)
                    for invalid in ({k:v for k,v in request.items() if k!="snapshot_hash"},
                        dict(request,snapshot_hash="f"*64),dict(request,snapshot_hash=[digest(a),digest(b)]),
                        dict(request,strategy_id=foreign),dict(request,strategy_id=legacy,snapshot_hash=digest(b)),
                        dict(request,settings=b)):
                        with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                            gb.paper_start(invalid)
                    self.assertEqual(store.list_sessions(owner),before)
                    self.assertIsNone(store.get_session(other,rid))
                finally:
                    gb.stop_replay_supervisor()
                    gb.REPLAY_SLOTS.clear()
            store.db.close()
            reopened=gb.SQLiteStore(str(Path(home)/"app.db"))
            try:
                self.assertEqual(reopened.get_session(owner,rid)["saved_strategy_snapshot"],a)
                self.assertEqual(reopened.get_session(owner,rid)["saved_strategy_revision"],digest(a))
            finally:reopened.db.close()
