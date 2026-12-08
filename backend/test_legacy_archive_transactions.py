"""Real SQLite transaction checks on the existing legacy archive, no new schema."""
import sqlite3
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch
import store
from test_legacy_archive_projection import DAY,MINUTE,option


class LegacyArchiveTransactionTests(TestCase):
    def test_futures_data_and_state_rollback_together(self):
        with patch.object(store,"DB_FILE",":memory:"), closing(store.conn()) as db:
            db.execute("""CREATE TRIGGER reject_state BEFORE INSERT ON fstate
                          BEGIN SELECT RAISE(ABORT,'fixture'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                store.fut_save(db,"N50",DAY.isoformat(),[(MINUTE,9007199254740993,None)],True)
            self.assertEqual(db.execute("SELECT count(*) FROM fvol").fetchone()[0],0)
            db.execute("DROP TRIGGER reject_state")
            store.fut_save(db,"N50",DAY.isoformat(),[(MINUTE,9007199254740993,None)],True)
            self.assertEqual(db.execute("SELECT v,oi FROM fvol").fetchone(),(9007199254740993,None))

    def test_option_identity_and_atomic_state(self):
        with patch.object(store,"OPT_DB_FILE",":memory:"), closing(store.opt_conn()) as db:
            cid=store.opt_contract(db,"N50",option());db.commit()
            self.assertEqual(store.opt_contract(db,"N50",option()),cid)
            with self.assertRaisesRegex(ValueError,"identity conflicts"):
                store.opt_contract(db,"N50",option(strike_price=26000))
            db.execute("""CREATE TRIGGER reject_state BEFORE INSERT ON ostate
                          BEGIN SELECT RAISE(ABORT,'fixture'); END""")
            rows=[(MINUTE,10005,10215,9905,10110,None,0)]
            with self.assertRaises(sqlite3.IntegrityError):
                store.opt_save(db,cid,rows,True)
            self.assertEqual(db.execute("SELECT count(*) FROM obars").fetchone()[0],0)
            db.execute("DROP TRIGGER reject_state")
            store.opt_save(db,cid,rows,True)
            self.assertEqual(db.execute("SELECT v,oi FROM obars").fetchone(),(None,0))

    def test_invalid_or_empty_complete_batch_never_mutates_storage(self):
        with patch.object(store,"DB_FILE",":memory:"), closing(store.conn()) as db:
            for rows,done in (([],True),([(MINUTE,True,0)],False),
                              ([(MINUTE,0,-1)],False),
                              ([(MINUTE,0,0),(MINUTE,1,1)],False)):
                with self.subTest(rows=rows,done=done),self.assertRaises(ValueError):
                    store.fut_save(db,"N50",DAY.isoformat(),rows,done)
            self.assertEqual(db.execute("SELECT count(*) FROM fvol").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM fstate").fetchone()[0],0)
