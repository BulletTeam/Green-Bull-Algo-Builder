import unittest
from gb_backend.ai.gb_ai_data_status import dataset_status

NOW = "2026-12-08T10:00:00+05:30"


def row(name, exp, act, last="2026-12-08T06:00:00+05:30"):
    return dict(name=name, expected=exp, actual=act, last_ok_iso=last)


class Status(unittest.TestCase):
    def test_complete_partial_missing(self):
        r = dataset_status([row("equity", 2000, 2000), row("options", 1000, 987), row("futures", 50, 0)], NOW)
        s = {d["name"]: d for d in r["datasets"]}
        self.assertEqual((s["equity"]["state"], s["equity"]["coverage_pct"]), ("complete", 100.0))
        self.assertEqual((s["options"]["state"], s["options"]["coverage_pct"], s["options"]["missing"]), ("partial", 98.7, 13))
        self.assertEqual(s["futures"]["state"], "missing")
        self.assertEqual(r["overall"], "missing")

    def test_stale_even_if_count_full(self):
        r = dataset_status([row("equity", 10, 10, last="2026-12-05T10:00:00+05:30")], NOW)
        self.assertEqual(r["datasets"][0]["state"], "stale")

    def test_unknown_expected_never_becomes_complete(self):
        r = dataset_status([row("x", None, 5), row("y", 0, 0), row("z", 10, True)], NOW)
        self.assertEqual({d["state"] for d in r["datasets"]}, {"unknown"})
        self.assertEqual(r["overall"], "unknown")

    def test_missing_timestamp_is_stale_not_complete(self):
        self.assertEqual(dataset_status([row("e", 5, 5, last=None)], NOW)["datasets"][0]["state"], "stale")
        self.assertEqual(dataset_status([row("e", 5, 5, last="2026-12-08T06:00:00")], NOW)["datasets"][0]["state"], "stale")

    def test_overall_is_worst_and_empty_unknown(self):
        self.assertEqual(dataset_status([row("a", 5, 5), row("b", 5, 3)], NOW)["overall"], "partial")
        self.assertEqual(dataset_status([], NOW)["overall"], "unknown")

    def test_never_round_partial_up_to_complete(self):
        data=dataset_status([row("almost",1000000,999999),row("excess",100,101),
                             row("unknown",None,1)],NOW)["datasets"]
        self.assertEqual((data[0]["state"],data[0]["coverage_pct"],data[0]["missing"]),
                         ("partial",99.99,1))
        self.assertEqual(data[1]["reason"],"actual_exceeds_expected")
        self.assertIsNone(data[1]["coverage_pct"])
        self.assertIsNone(data[2]["missing"])

    def test_future_acquisition_and_inventory_identity(self):
        item=dataset_status([row("x",10,10,last="2026-12-08T11:00:00+05:30")],NOW)["datasets"][0]
        self.assertEqual(item["state"],"stale")
        self.assertEqual(item["reason"],"missing_or_future_acquisition")
        for bad in (None,{},[None],[row("x",1,1),row("x",2,2)]):
            with self.assertRaises(ValueError):dataset_status(bad,NOW)
        for limit in (True,float("nan"),float("inf")):
            with self.assertRaises(ValueError):dataset_status([],NOW,limit)

    def test_bad_now_raises(self):
        with self.assertRaises(ValueError):
            dataset_status([], "2026-12-08T10:00:00")
        with self.assertRaises(ValueError):
            dataset_status([], NOW, stale_after_hours=0)


if __name__ == "__main__":
    unittest.main()
