from contextlib import closing
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest
import uuid

from migration_preflight import preflight, apply
from sqlite_snapshot import create, verify

ROOT = Path(__file__).resolve().parents[1]


def ddl(fragment):
    source = (ROOT / "builder" / "src_py" / fragment).read_text(encoding="utf-8")
    return re.search(r'executescript\("""(.*?)"""\)', source, re.S).group(1)


class MigrationPreflightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = self.root / "app.db"
        self.paper = self.root / "paper.db"
        self.ab = self.root / "app-backup"
        self.pb = self.root / "paper-backup"
        self.sid = str(uuid.uuid4())
        with closing(sqlite3.connect(self.app)) as c:
            c.executescript(ddl("97b_store_sqlite.py"))
            c.execute("INSERT INTO users(user_id,name) VALUES('old_a','A'),('old_b','B')")
            c.execute("INSERT INTO portfolios(holding_id,user_id,symbol,qty,avg_price,target,sl,tags_json) VALUES('h1','old_a','TEST',1,10,12,8,'[]')")
            c.execute("INSERT INTO ai_chat_log(msg_id,user_id,content,meta_json) VALUES('m1','old_a','PRIVATE_PAYLOAD','{}'),('m2','old_b','FOREIGN_PAYLOAD','{}')")
            c.commit()
        with closing(sqlite3.connect(self.paper)) as c:
            c.executescript(ddl("84e_paper_manual.py"))
            c.execute("INSERT INTO mp_account VALUES('old_a',1000,1000,0,'2026-01-01')")
            c.commit()
        create(self.app, self.ab)
        create(self.paper, self.pb)

    def run_plan(self, user="old_a"):
        return preflight(self.ab, self.pb, user, self.sid, "alice")

    def test_coordinated_plan_is_repeatable_and_contains_no_records(self):
        before = [verify(self.ab), verify(self.pb)]
        report = self.run_plan()
        self.assertEqual(report, self.run_plan())
        self.assertEqual(report["plans"]["portfolio_watchlist"]["counts"]["portfolios"], 1)
        self.assertEqual(report["plans"]["app_history"]["counts"]["ai_chat_log"], 1)
        self.assertEqual(report["plans"]["paper_history"]["counts"]["mp_account"], 1)
        self.assertFalse(report["applied"])
        self.assertFalse(report["postgres_target_checked"])
        self.assertFalse(report["live_orders_enabled"])
        self.assertNotIn("PRIVATE_PAYLOAD", str(report))
        self.assertNotIn("FOREIGN_PAYLOAD", str(report))
        self.assertNotIn("records", report)
        self.assertEqual(before, [verify(self.ab), verify(self.pb)])

    def test_unknown_mapping_and_same_backup_refused(self):
        with self.assertRaises(ValueError):
            self.run_plan("missing")
        with self.assertRaises(ValueError):
            preflight(self.ab, self.ab, "old_a", self.sid, "alice")

    def test_reviewed_digest_binds_exact_owner_and_source(self):
        inputs=(self.ab,self.pb,"old_a",self.sid,"alice")
        report=self.run_plan()
        self.assertEqual(len(report["sha256"]),64)
        different=preflight(self.ab,self.pb,"old_a",self.sid,"bob")
        self.assertNotEqual(report["sha256"],different["sha256"])
        from unittest.mock import MagicMock
        auth=MagicMock()
        with self.assertRaisesRegex(ValueError,"Explicit development confirmation"):
            apply(auth,*inputs,report["sha256"])
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            apply(auth,*inputs,different["sha256"],confirm_dev=True)
        auth.identity.transaction.assert_not_called()

    def test_tampered_snapshot_refused(self):
        with (self.pb / "snapshot.db").open("ab") as f:
            f.write(b"tampered")
        with self.assertRaises(ValueError):
            self.run_plan()
