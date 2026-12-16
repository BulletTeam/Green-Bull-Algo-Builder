"""Offline fixtures for proven historic result serialization; no auth/DB."""
import json
from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

from gb_backend.database import private_replay_result as adapter
from gb_backend.database.continuous_replay_input import Session

FIRST = date(2024,10,7)
LAST = FIRST+timedelta(days=2)
OPEN = FIRST.isoformat()
SECOND = LAST.isoformat()
UUID = "12345678-abcd-ffff-aaaa-123456789abc"
STRATEGY = {"strategy_id":UUID,"snapshot_hash":"a"*64,"instrument":"BN",
            "internal_owner_id":"never leak","settings":{"not":"needed"}}
CLAIM = "c"*64
SPOT = ((555,930),)
OPTION = ((555,929),)
SYMBOL = "d"*64
SESSIONS = (Session(FIRST,SPOT,((SYMBOL,OPTION),)),
            Session(FIRST+timedelta(days=1),(),()),
            Session(LAST,SPOT,(),True))
RESULT = {"meta":{"days":1,"from":OPEN,"to":OPEN},
          "stats":{"all":{"n":1,"net":18}},
          "trades":[{"date":OPEN,"net":18}]}


def pack(*, saved=STRATEGY, result=RESULT, dates=SESSIONS, count=1, claim=CLAIM):
    return adapter.seal_private_result(saved,FIRST,LAST,dates,count,claim,result)


class PrivateReplayResultTests(TestCase):
    def test_receipt_preserves_scope_non_dense_option_clock_and_private_provenance(self):
        x=pack()
        d=x["dataset"]
        self.assertEqual(x["normal_dates"],{"first":OPEN,"last":SECOND})
        self.assertEqual(x["archive_source"],"private_upstox")
        self.assertEqual(d["scope"]["spot_source"],"owner_private_upstox")
        self.assertEqual(d["option_family"],"private_provider_exact")
        self.assertEqual(d["dataset_hash_kind"],"owner_private_attested_input_v2")
        self.assertEqual(x["input_sha256"],CLAIM)
        self.assertTrue(x["backtest_performed"])
        self.assertIs(x["result"],RESULT)
        self.assertEqual(d["reviewed_open_dates"],[OPEN,SECOND])
        self.assertEqual(d["reviewed_spot_only_days"],1)
        self.assertEqual((d["spot_rows"],d["option_rows"],d["option_contracts"]),(750,374,1))
        self.assertFalse(x["coverage_verified"])
        self.assertFalse(x["execution_eligible"])
        self.assertFalse(x["live_orders_enabled"])
        self.assertFalse(d["live"])
        self.assertNotIn("internal_owner_id",json.dumps(x))
        self.assertNotIn("settings",x)
        self.assertNotIn(SYMBOL,json.dumps(x))
    def test_spot_only_day_is_observed_not_synthesized(self):
        s=(Session(FIRST,SPOT,(),True),Session(FIRST+timedelta(days=1),(),()),Session(LAST,SPOT,(),True))
        empty={"meta":{"days":0,"from":None,"to":None},"stats":{"all":{"n":0}},"trades":[]}
        x=pack(result=empty,dates=s,count=0)
        self.assertTrue(x["backtest_performed"])
        self.assertEqual(x["dataset"]["reviewed_open_dates"],[OPEN,SECOND])
        self.assertEqual(x["dataset"]["option_rows"],0)
        self.assertEqual(x["result"]["trades"],[])
    def test_large_result_never_leaks_partial_table_or_clips_dates(self):
        with patch.object(adapter,"MAX_RESPONSE_BYTES",2_000):
            x=pack(result=dict(RESULT,large="ম"*1000))
        self.assertEqual(x["normal_dates"],{"first":OPEN,"last":SECOND})
        self.assertEqual(x["dataset"]["state"],"whole_backtest_resource_limit")
        self.assertEqual(x["dataset"]["reviewed_open_dates"],[OPEN,SECOND])
        self.assertFalse(x["backtest_performed"])
        self.assertIsNone(x["result"])
        self.assertNotIn("large",json.dumps(x))
    def test_nonfinite_or_non_json_result_is_not_returned(self):
        for n in (float("nan"), float("inf"), object()):
            with self.subTest(n=n), self.assertRaisesRegex(ValueError,"invalid internal"):
                pack(result=dict(RESULT,unsupported=n))
    def test_trades_and_result_dates_are_scoped(self):
        invalid=[
            dict(RESULT,stats={"all":{"n":2}}),
            dict(RESULT,trades=[{"date":"2024-10-08"}]),
            dict(RESULT,trades=[{"date":SECOND}]),  # outside reported run evaluation
            dict(RESULT,meta={"days":3,"from":OPEN,"to":SECOND}),
            dict(RESULT,meta={"days":0,"from":None,"to":None}),
            dict(RESULT,meta={"days":1,"from":"2024-10-08","to":SECOND}),
            dict(RESULT,meta={"days":1,"from":SECOND,"to":OPEN}),
        ]
        for row in invalid:
            with self.subTest(row=row),self.assertRaisesRegex(ValueError,"invalid internal"):
                pack(result=row)
    def test_reject_clipped_ranges_duplicate_series_and_fabricated_spot_only(self):
        invalid=[
            SESSIONS[:2],
            (Session(FIRST,SPOT,()), *SESSIONS[1:]),
            (Session(FIRST,SPOT,((SYMBOL,OPTION),(SYMBOL,OPTION))), *SESSIONS[1:]),
            (*SESSIONS[:2], Session(LAST,(),(),True)),
        ]
        for dates in invalid:
            with self.subTest(dates=dates),self.assertRaisesRegex(ValueError,"invalid internal"):
                pack(dates=dates)
        with self.assertRaisesRegex(ValueError,"invalid internal"):pack(count=2)
    def test_require_internal_exact_saved_identity_and_claim(self):
        for changed in (dict(STRATEGY,instrument="MAPPED"),
                        dict(STRATEGY,strategy_id="fake"),
                        dict(STRATEGY,snapshot_hash=True)):
            with self.subTest(changed=changed),self.assertRaisesRegex(ValueError,"invalid internal"):
                pack(saved=changed)
        with self.assertRaisesRegex(ValueError,"invalid internal"):pack(claim="unsealed")

