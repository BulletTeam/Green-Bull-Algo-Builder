"""Private replay batch-index regression tests. No provider or database calls."""
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import patch
from datetime import date, timedelta
import json
import unittest
from uuid import UUID

from desk_auth import Denied
from gb_backend.database import private_saved_replay as work, private_replay_batch_pins as pins
from gb_backend.database.private_replay_batch_pins import pin_stored_batches, workspace_pin_resolver


DAY = date(2025, 1, 1)
OWNER, ACCOUNT = UUID(int=1), UUID(int=2)
SPOT_HASH, OPTION_HASH = "a" * 64, "b" * 64


def candidate(days=1):
    clock = ((555, 930),)
    return work.Attestation(OWNER, ACCOUNT, 7, "strategy", "c" * 64, "BN", DAY,
        DAY + timedelta(days=days-1), "d" * 64, (), tuple(
            work.AttestedDay(DAY+timedelta(days=i), "e"*64, "f"*64, clock, None,
                (work.ContractWindow("exact-CE", clock, "1"*64, None),),
                (DAY+timedelta(days=30),), "2"*64)
            for i in range(days)))


class Rows(list):
    def mappings(self):
        return self


class Stub:
    def __init__(self, modify=lambda rows: rows):
        self.modify, self.reads = modify, []

    def execute(self, query, args):
        self.reads.append((str(query), args))
        return Rows(self.modify([
            dict(owner_id=args["owner"], account_id=args["account"], instrument=args["instrument"],
                 trade_day=date.fromisoformat(k["trade_day"]), kind=k["kind"], series_key=k["series_key"],
                 digest=SPOT_HASH if k["kind"]=="spot" else OPTION_HASH)
            for k in json.loads(args["requested"])]))


class BatchPinsTest(unittest.TestCase):
    def test_reads_only_exact_scoped_days_in_bounded_pages(self):
        db = Stub()
        initial = candidate(17)
        actual = pin_stored_batches(db, initial)
        self.assertEqual([x[1]["cap"] for x in db.reads], [17, 17, 3])
        self.assertEqual(actual.catalog_sha256, initial.catalog_sha256)
        for sql, args in db.reads:
            self.assertIn("b.owner_id=:owner AND b.account_id=:account", sql)
            self.assertIn(":option_family", sql)
            self.assertEqual(args["option_family"], "private_provider_exact")
            self.assertEqual((args["owner"], args["account"], args["instrument"]), (OWNER, ACCOUNT, "BN"))
        for old, new in zip(initial.days, actual.days):
            self.assertIsNone(old.spot_batch_sha256)
            self.assertEqual(new.listing_sha256, old.listing_sha256)
            self.assertEqual(new.options[0].exact_clock_sha256, old.options[0].exact_clock_sha256)
            self.assertEqual((new.spot_batch_sha256, new.options[0].batch_sha256), (SPOT_HASH, OPTION_HASH))

    def test_missing_does_not_become_no_trade(self):
        with self.assertRaisesRegex(Denied, "private_backtest_candles_unavailable"):
            pin_stored_batches(Stub(lambda rows: rows[:1]), candidate())

    def test_invalid_or_other_owner_account_cannot_supply_evidence(self):
        for fields in ({"owner_id": UUID(int=9)}, {"account_id": UUID(int=9)},
                       {"instrument": "N50"}, {"digest": "invalid"}, {"series_key": "other"}):
            with self.subTest(fields=fields), self.assertRaisesRegex(Denied, "archive_coverage_changed"):
                pin_stored_batches(Stub(lambda rows: [dict(rows[0], **fields), rows[1]]), candidate())

    def test_duplicate_and_changed_pinned_digest_denied(self):
        with self.assertRaisesRegex(Denied, "archive_coverage_changed"):
            pin_stored_batches(Stub(lambda rows: rows+[rows[0]]), candidate())
        attest = candidate()
        stale = replace(attest, days=(replace(attest.days[0], spot_batch_sha256="9"*64),))
        with self.assertRaisesRegex(Denied, "archive_coverage_changed"):
            pin_stored_batches(Stub(), stale)

    def test_resolver_checks_authenticated_principal_and_route_again(self):
        attest = candidate()
        db = Stub()
        state = {"principal": OWNER}
        service = type("FixtureService", (), {"workspace": lambda self, token:
            nullcontext((db, state["principal"]))})()
        resolver = workspace_pin_resolver(service, "fixture", lambda *args: attest)
        saved = {"instrument":"BN","strategy_id":"strategy","snapshot_hash":"c"*64}
        with patch.object(pins, "_binding", return_value=(ACCOUNT, 7, None)):
            args = OWNER, ACCOUNT, 7, saved, DAY, DAY
            self.assertEqual(resolver(*args).days[0].spot_batch_sha256, SPOT_HASH)
            state["principal"] = UUID(int=9)
            with self.assertRaisesRegex(Denied, "archive_coverage_changed"):
                resolver(*args)
            self.assertEqual(len(db.reads),1)
        state["principal"] = OWNER
        with patch.object(pins, "_binding", return_value=(ACCOUNT, 8, None)):
            with self.assertRaisesRegex(Denied, "archive_coverage_changed"):
                resolver(*args)

    def test_closed_day_stays_closed_and_does_not_read_candles(self):
        attest = candidate()
        closed = replace(attest, days=(replace(attest.days[0], spot_spans=(), options=(),
                              listed_expiries=(), listing_sha256=None),))
        db = Stub()
        self.assertEqual(pin_stored_batches(db, closed), closed)
        self.assertFalse(db.reads)
        invalid = replace(closed, days=(replace(closed.days[0], options=attest.days[0].options),))
        with self.assertRaisesRegex(Denied, "exact_backtest_attestation_unavailable"):
            pin_stored_batches(db, invalid)


if __name__ == "__main__":
    unittest.main()
