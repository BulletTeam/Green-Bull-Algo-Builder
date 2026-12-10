"""Historical inputs must be attributable to the loaded archive, not a universe claim."""
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class HistoricalInput(unittest.TestCase):
    def fixture(self, root):
        start = gb.day_int("2026-12-03") * 1440 + 555
        with sqlite3.connect(Path(root) / "gb.db") as conn:
            conn.execute("CREATE TABLE bars(instr,t,o,h,l,c,v)")
            conn.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?)", [
                ("N50", start, 100, 102, 99, 101, 10),
                ("N50", start+1, 101, 103, 100, 102, 10)])
        return start

    def test_missing_option_archive_is_explicit(self):
        with tempfile.TemporaryDirectory() as root:
            self.fixture(root)
            data = gb.load_db(root, "N50", "2026-12-03", "2026-12-04", log=lambda _: None)
            self.assertEqual(data.historical_input["options"], "archive_missing")
            self.assertEqual(data.historical_input["requested_to"], "2026-12-04")
            self.assertEqual(data.historical_input["observed_to"], "2026-12-03")
            self.assertFalse(data.historical_input["point_in_time_universe_verified"])
            self.assertEqual(data.historical_input["source"], "sqlite_archive")

    def test_duplicate_economic_contract_does_not_silently_replace(self):
        with tempfile.TemporaryDirectory() as root:
            start = self.fixture(root)
            with sqlite3.connect(Path(root) / "gb_opt.db") as conn:
                conn.execute("CREATE TABLE contracts(cid,instr,expiry,otype,strike,lot)")
                conn.executemany("INSERT INTO contracts VALUES(?,?,?,?,?,?)", [
                    (1,"N50","2026-12-10","CE",100,10),
                    (2,"N50","2026-12-10","CE",100,20)])
                conn.execute("CREATE TABLE obars(cid,t,o,h,l,c)")
                conn.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?)", [
                    (1,start,1000,1000,1000,1000), (2,start,2000,2000,2000,2000)])
            with self.assertRaisesRegex(ValueError, "Ambiguous historical option identity"):
                gb.load_db(root, "N50", log=lambda _: None)

    def test_wal_commit_invalidates_snapshot_cache(self):
        with tempfile.TemporaryDirectory() as root:
            start = self.fixture(root)
            writer = sqlite3.connect(Path(root) / "gb.db")
            try:
                writer.execute("PRAGMA journal_mode=WAL")
                with writer:
                    writer.execute("UPDATE bars SET c=100 WHERE t=?", (start,))
                # The book can change while the main SQLite file remains untouched.
                before = gb.load_db(root, "N50", log=lambda _: None)
                with writer:
                    writer.execute("UPDATE bars SET c=102 WHERE t=?", (start,))
                after = gb.load_db(root, "N50", log=lambda _: None)
                self.assertEqual((before.c[0], after.c[0]), (100, 102))
            finally:
                writer.close()

    def test_empty_session_has_actionable_error(self):
        with tempfile.TemporaryDirectory() as root:
            self.fixture(root)
            with sqlite3.connect(Path(root) / "gb.db") as conn:
                conn.execute("UPDATE bars SET t=t-120")
            with self.assertRaisesRegex(ValueError, "No spot candles inside the trading session"):
                gb.load_db(root, "N50", log=lambda _: None)


if __name__ == "__main__":
    unittest.main()
