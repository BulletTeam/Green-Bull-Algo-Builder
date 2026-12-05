import unittest
from unittest.mock import Mock
from market_data_autorun import jobs_for, advance


class AutoSweepTests(unittest.TestCase):
    def test_recent_and_full(self):
        rows = [("A", "1991-01-02", "2026-12-04"),
                ("B", "2026-01-01", "2026-12-04")]
        jobs = jobs_for("daily", rows, "2026-12-05", False)
        self.assertEqual(jobs, [
            ["daily", ["A","B"], "2026-01-01", "2026-12-05"],
            ["daily", ["A"], "2025-01-01", "2025-12-31"]])
        self.assertEqual(jobs_for("daily", rows, "2026-12-05", True)[-1][2], "1991-01-01")

    def test_bounded_groups(self):
        rows = [(str(i), "2026-01-01", "2026-12-04") for i in range(51)]
        self.assertEqual([len(j[1]) for j in jobs_for("daily", rows, "2026-12-05")], [25,25,1])
        self.assertTrue(all(len(j[1]) <= 5 for j in jobs_for("financial", rows, "2026-12-05")))

    def test_resume_and_failure(self):
        state = dict(jobs=[["daily",1],["daily",2],["daily",3]], cursor=0, failures=[], verified_rows=0)
        run = Mock(side_effect=[4, ValueError(), 8])
        save = Mock()
        advance(state, run, lambda:True, save, 1)
        self.assertEqual(state["cursor"], 1)
        advance(state, run, lambda:False, save, 3)
        self.assertEqual(state["cursor"], 1)
        advance(state, run, lambda:True, save, 3)
        self.assertEqual(state["cursor"], 3)
        self.assertEqual(state["verified_rows"], 12)
        self.assertEqual(state["failures"], [{"position":1,"error":"ValueError"}])
        self.assertEqual(save.call_count, 3)


if __name__ == "__main__":
    unittest.main()
