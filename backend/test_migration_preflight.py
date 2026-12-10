from contextlib import closing
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest
import uuid

from migration_preflight import preflight, apply, prepare
from legacy_history import read_history, plan_history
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

    def test_duplicate_verified_backup_bytes_are_refused_across_roles(self):
        from shutil import copytree
        clone=self.root/"same-content-different-folder"
        copytree(self.ab,clone)
        self.assertEqual(verify(clone),verify(self.ab))
        with self.assertRaisesRegex(ValueError,"Separate source snapshots required"):
            preflight(self.ab,clone,"old_a",self.sid,"alice")

    def test_cli_checks_confirmed_digest_before_opening_runtime_vault(self):
        import io
        from contextlib import redirect_stderr
        from unittest.mock import patch
        from migration_preflight import main
        argv=["--apply","--confirm-dev","--expected-sha256","0"*64,
              "--app-backup",str(self.ab),"--paper-backup",str(self.pb),
              "--legacy-user","old_a","--source-id",self.sid,"--target-username","alice"]
        with patch("pg_identity.from_vault") as vault,redirect_stderr(io.StringIO()):
            self.assertEqual(main(argv),1)
        vault.assert_not_called()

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

    def test_full_auxiliary_archive_and_owner_filter(self):
        # Older sources are not silently treated as complete empty tables.
        original=self.run_plan()
        self.assertEqual(original["alerts_source"],"not_supplied")
        self.assertEqual(original["plans"]["paper_auxiliary"]["reconciliation"]["state"],"source_schema_incomplete")
        with closing(sqlite3.connect(self.app)) as c:
            c.execute("INSERT INTO trade_sessions(session_id,user_id) VALUES('s1','old_a')")
            c.execute("INSERT INTO paper_archive_state VALUES('old_a','s1','{}')")
            c.commit()
        with closing(sqlite3.connect(self.paper)) as c:
            c.executescript("""CREATE TABLE mp_risk(user_id TEXT PRIMARY KEY,paused INTEGER,daily_loss_limit REAL);
                CREATE TABLE mp_cost_schedule(user_id TEXT PRIMARY KEY,schedule_json TEXT,updated TEXT);
                CREATE TABLE mp_exec_quality(order_id TEXT PRIMARY KEY,user_id TEXT,ts TEXT,sym TEXT,side TEXT,
                    qty INTEGER,ref_price REAL,fill_price REAL,slippage_bps REAL,slippage_amount REAL,explicit_cost REAL,cost_json TEXT);
                CREATE TABLE mp_requests(user_id TEXT,request_id TEXT,fingerprint TEXT,response TEXT);
                INSERT INTO mp_risk VALUES('old_a',1,200),('old_b',0,999);
                INSERT INTO mp_cost_schedule VALUES('old_a','{}','2026-01-01');
                INSERT INTO mp_exec_quality VALUES('o1','old_a','2026-01-01','TEST','BUY',2,10,11,100,2,1,'{}');
                INSERT INTO mp_requests VALUES('old_a','req','fingerprint','NEVER_REPLAY');""")
            c.commit()
        alerts=self.root/"alerts.db";alerts_backup=self.root/"alerts-backup"
        with closing(sqlite3.connect(alerts)) as c:
            c.executescript(ddl("84d_alerts_engine.py"))
            c.execute("ALTER TABLE alert_events ADD COLUMN evidence TEXT")
            c.execute("INSERT INTO alert_rules(id,user_id,cond,enabled,notify,once) VALUES('rule','old_a','{}',1,0,1)")
            c.execute("INSERT INTO alert_events(user_id,rule_id,read,evidence) VALUES('old_a','rule',0,'{}'),('old_b','other',1,'{}')")
            c.commit()
        ab=self.root/"app-full";pb=self.root/"paper-full"
        create(self.app,ab);create(self.paper,pb);create(alerts,alerts_backup)
        report,(_,archives,_)=prepare(ab,pb,"old_a",self.sid,"alice",alerts_backup=alerts_backup)
        self.assertEqual(report["alerts_source"],"supplied")
        self.assertEqual(report["plans"]["app_auxiliary"]["counts"],{"paper_archive_state":1})
        self.assertEqual(report["plans"]["paper_auxiliary"]["counts"],{"mp_risk":1,"mp_cost_schedule":1,"mp_exec_quality":1})
        self.assertEqual(report["plans"]["alerts_history"]["counts"],{"alert_rules":1,"alert_events":1})
        self.assertEqual(archives["paper_auxiliary"]["records"]["mp_risk"],[{"paused":1,"daily_loss_limit":200.0}])
        self.assertNotIn("NEVER_REPLAY",str(archives))
        self.assertNotIn("other",str(archives["alerts_history"]))
        self.assertFalse(archives["alerts_history"]["reconciliation"]["runtime_reactivation"])
        self.assertNotEqual(report["sha256"],preflight(ab,pb,"old_a",self.sid,"alice")["sha256"])
        with self.assertRaises(ValueError):
            preflight(ab,pb,"old_a",self.sid,"alice",alerts_backup=ab)
        self.assertEqual(report,preflight(ab,pb,"old_a",self.sid,"alice",alerts_backup=alerts_backup))
        # Bad source data is rejected before an immutable archive can be written.
        with closing(sqlite3.connect(self.paper)) as c:
            c.execute("UPDATE mp_risk SET paused=2 WHERE user_id='old_a'");c.commit()
        with self.assertRaisesRegex(ValueError,"archived flag"):
            read_history(self.paper,"old_a",self.sid,"alice","paper_auxiliary")

    def test_tampered_snapshot_refused(self):
        with (self.pb / "snapshot.db").open("ab") as f:
            f.write(b"tampered")
        with self.assertRaises(ValueError):
            self.run_plan()

    def test_apply_rechecks_reviewed_backup_before_opening_transaction(self):
        from copy import deepcopy
        from unittest.mock import Mock, patch

        inputs=(self.ab,self.pb,"old_a",self.sid,"alice")
        report=self.run_plan()
        checked=report["snapshot_manifests"]
        changed=deepcopy(checked)
        changed["paper"]["sha256"]="f"*64
        auth=Mock()
        auth.identity.transaction.side_effect=AssertionError("opened a transaction against changed evidence")
        with patch("migration_preflight.verify_sources",side_effect=[checked,checked,changed]) as verify_all:
            with self.assertRaisesRegex(ValueError,"Snapshot changed before coordinated apply"):
                apply(auth,*inputs,report["sha256"],confirm_dev=True)
        self.assertEqual(verify_all.call_count,3)
        auth.identity.transaction.assert_not_called()
