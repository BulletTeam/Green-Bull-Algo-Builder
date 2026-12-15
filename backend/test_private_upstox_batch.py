from datetime import date
import unittest

from private_upstox_batch import execute, plan


class BatchTests(unittest.TestCase):
    def test_limits(self):
        today = date(2026, 12, 16)
        for start, end, options in [(date(2026,12,1), date(2026,12,15), []),
                                    (date(2026,12,1), today, []),
                                    (date(2026,12,1), date(2026,12,14), [(date(2026,12,15), str(i)) for i in range(16)])]:
            with self.assertRaises(ValueError):
                plan(start,end,True,options,today=today)
        self.assertEqual(len(plan(date(2026,12,1),date(2026,12,14),True,[],today=today)),14)

    def test_resume_and_rejection(self):
        calls = []
        def intake(day, option):
            calls.append((day, option))
            return ({"state":"already_stored","last_success_at":"2026-12-15T06:00:00+00:00"} if len(calls)==1
                    else {"state":"upstox_token_rejected","last_success_at":"not-a-date","secret":"never"})
        r = execute([("a",None),("b",None),("c",None)],intake)
        self.assertEqual(r,dict(counts={"already_stored":1,"upstox_token_rejected":1},
                               planned=3,pending=1,coverage_verified=False,
                               last_success_at="2026-12-15T06:00:00+00:00"))
