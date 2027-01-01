"""Canonical source bytes across partition boundaries, without raw row retention."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
import unittest

from gb_backend.database import builder_history as history
from gb_backend.database.derivative_identity import upstox_option_identity
from gb_backend.database.reference_plans import canonical, digest
from gb_backend.strategy.backtest_canonical_fragments import CanonicalOptionFragments


FIRST = date(2026, 12, 7)
DAYS = tuple(FIRST + timedelta(days=i) for i in range(3))
IST = ZoneInfo("Asia/Kolkata")
CONTRACTS = [upstox_option_identity("NSE_FO|fragment_" + side, "N50",
             "2026-12-16", "100", side, 1, 5, "FRAGMENT " + side)
             for side in ("CE", "PE")]
IDENTITIES = sorted(c["series_id"] for c in CONTRACTS)


def rows_for(days, ids=IDENTITIES, minutes=375):
    for identity in sorted(ids):
        for day in sorted(days):
            start = int(datetime(day.year, day.month, day.day, 9, 15,
                                 tzinfo=IST).timestamp())
            for offset in range(minutes):
                price = Decimal("20.00000000") + Decimal(offset % 17) / 100
                yield dict(series_id=identity, ts=start+60*offset, trade_day=day,
                    revision_epoch=0, open=price, high=price+1, low=price-1,
                    close=price, volume=None if offset % 19 == 0 else 2**53+1,
                    oi=0 if offset % 7 == 0 else 100, volume_zero_ambiguous=False,
                    oi_zero_ambiguous=offset % 7 == 0, batch_digest="b"*64)


def make(windows, days=DAYS, **kwargs):
    limits = dict(max_rows=10000, max_series=16, max_backing_bytes=2*1024*1024,
                  frame_bytes=1024)
    limits.update(kwargs)
    return CanonicalOptionFragments(windows, days, **limits)


class CanonicalOptionFragmentTests(unittest.TestCase):
    def test_exact_real_receipt_contract_and_partition_invariance(self):
        scope = dict(instrument="N50", first=DAYS[0].isoformat(),
                     last=DAYS[-1].isoformat(), spot_source="legacy_gb_spot",
                     option_archive="upstox_option")
        spot = [dict(minute=1, open=Decimal("100.125"), high=Decimal("102"),
                     low=Decimal("99"), close=Decimal("101.50"), volume=None)]
        coverage = dict(calendar_verified=True,
                        reviewed_open_dates=[d.isoformat() for d in DAYS],
                        calendar_evidence={d.isoformat(): ["a"*64, "b"*64] for d in DAYS},
                        gaps=[], source_policy="one_complete_spot_archive",
                        excluded_outside_reviewed_session={d.isoformat(): 1 for d in DAYS},
                        note='বাংলা "quoted" 🐂')
        ordered = list(rows_for(DAYS))
        original_data, receipt = history._dataset_receipt(
            scope, spot, CONTRACTS, ordered, **coverage)
        value = dict(original_data, coverage=coverage)
        expected_bytes = canonical(value).encode("utf-8")
        metadata = dict(value)
        del metadata["options"]
        for windows in (
                tuple((day, day) for day in DAYS),
                ((DAYS[0], DAYS[1]), (DAYS[2], DAYS[2])),
                ((DAYS[0], DAYS[-1]),)):
            with self.subTest(windows=windows):
                fragments = make(windows)
                for first, last in windows:
                    dates = [day for day in DAYS if first <= day <= last]
                    fragments.append_partition(first, last, rows_for(dates),
                        series_ids=IDENTITIES, excluded={day.isoformat(): 1 for day in dates})
                fragments.seal()
                actual = list(fragments.dataset_chunks(metadata))
                self.assertTrue(all(0 < len(chunk) <= 65536 for chunk in actual))
                self.assertEqual(b"".join(actual), expected_bytes)
                self.assertEqual(fragments.digest(metadata), receipt["dataset_sha256"])
                info = fragments.info()
                self.assertEqual(info["raw_option_rows"], len(ordered)+len(DAYS))
                self.assertEqual(info["option_rows"], len(ordered))
                self.assertEqual(info["retained_series"], tuple(IDENTITIES))
                for key in ("option_volume_unknown", "option_oi_unknown",
                            "option_volume_precision_limited", "option_oi_precision_limited"):
                    self.assertEqual(info[key], receipt[key])
                self.assertLess(info["compressed_payload_bytes"], len(expected_bytes))

    def test_canonical_metadata_without_coverage_and_row_ownership(self):
        windows = ((FIRST, FIRST),)
        fragments = make(windows, (FIRST,))
        source = next(rows_for([FIRST]))
        expected = history._canonical_row(source)
        def produce():
            yield source
            source["close"] = Decimal("123.456")
        fragments.append_partition(FIRST, FIRST, produce(), series_ids=IDENTITIES)
        fragments.seal()
        metadata = {"scope":{"instrument":"N50"}, "empty":[], "number":-0.0,
                    "secondary":{"rows":[{"unicode":"দাম", "nullable":None}]}}
        self.assertEqual(fragments.digest(metadata), digest(dict(metadata, options=[expected])))
        self.assertNotEqual(source["close"], Decimal(expected["close"]))
        with self.assertRaises(ValueError):
            fragments.append_partition(FIRST, FIRST, [], series_ids=[])
        with self.assertRaises(ValueError):
            fragments.digest(dict(metadata, options=[]))

    def test_missing_duplicate_inverted_or_unknown_never_publish(self):
        windows = tuple((day, day) for day in DAYS)
        good = list(rows_for([FIRST], minutes=2))
        wrong_day = dict(good[0], trade_day=DAYS[1])
        invalid = (
            good + [good[0]], list(reversed(good)), [dict(good[0], series_id="f"*64)],
            [wrong_day], [dict(good[0], revision_epoch=1)],
            [dict(good[0], ts=good[0]["ts"]+1)],
            [dict(good[0], open=Decimal("NaN"))],
            [dict(good[0], oi_zero_ambiguous=1)], [],
        )
        for rows in invalid:
            with self.subTest(rows=len(rows)):
                fragments = make(windows)
                with self.assertRaises(ValueError):
                    fragments.append_partition(FIRST, FIRST, rows, series_ids=IDENTITIES)
                with self.assertRaises(ValueError):
                    fragments.seal()
                with self.assertRaises(ValueError):
                    fragments.digest({})
                self.assertEqual(fragments._frames, {})
        fragments = make(windows)
        fragments.append_partition(FIRST, FIRST, good, series_ids=IDENTITIES)
        with self.assertRaises(ValueError):
            fragments.append_partition(DAYS[2], DAYS[2], rows_for([DAYS[2]]),
                                       series_ids=IDENTITIES)
        with self.assertRaises(ValueError):
            fragments.digest({})
        fragments = make(windows)
        fragments.append_partition(FIRST, FIRST, good, series_ids=IDENTITIES)
        with self.assertRaises(ValueError):
            fragments.seal()
        self.assertEqual(fragments._frames, {})

    def test_closed_partition_and_explicit_budgets(self):
        windows = tuple((day, day) for day in DAYS)
        # A reviewed-closed partition still has to be represented explicitly.
        fragments = make(windows, (DAYS[0], DAYS[2]))
        fragments.append_partition(FIRST, FIRST, rows_for([FIRST], minutes=1),
                                   series_ids=IDENTITIES)
        fragments.append_partition(DAYS[1], DAYS[1], (), series_ids=())
        fragments.append_partition(DAYS[2], DAYS[2], rows_for([DAYS[2]], minutes=1),
                                   series_ids=IDENTITIES)
        fragments.seal()
        self.assertEqual(fragments.info()["option_rows"], 4)
        rows = list(rows_for([FIRST], minutes=2))
        for kwargs, excluded, ids in (
            ({"max_rows":4}, {FIRST.isoformat():1}, IDENTITIES),
            ({"max_series":1}, {}, IDENTITIES),
            ({"max_backing_bytes":8}, {}, IDENTITIES),
            ({"frame_bytes":32}, {}, IDENTITIES),
            ({}, {DAYS[1].isoformat():1}, IDENTITIES),
            ({}, {}, IDENTITIES+IDENTITIES),
        ):
            with self.subTest(kwargs=kwargs):
                candidate = make(((FIRST,FIRST),), (FIRST,), **kwargs)
                with self.assertRaises(ValueError):
                    candidate.append_partition(FIRST, FIRST, rows,
                                               series_ids=ids, excluded=excluded)
                self.assertEqual(candidate._frames, {})
                with self.assertRaises(ValueError):
                    candidate.info()
        for kwargs in ({"frame_bytes":65537}, {"max_rows":True}, {"max_backing_bytes":0}):
            with self.assertRaises(ValueError):
                make(((FIRST,FIRST),), (FIRST,), **kwargs)

    def test_frame_decoding_fails_closed(self):
        fragments = make(((FIRST,FIRST),), (FIRST,))
        fragments.append_partition(FIRST,FIRST,rows_for([FIRST], minutes=1),
                                   series_ids=IDENTITIES)
        fragments.seal()
        identity = IDENTITIES[0]
        length, packed = fragments._frames[identity][0]
        for replacement in ((length,packed+b"x"), (length-1,packed), (length,packed[:-1]),
                            (65537,packed)):
            fragments._frames[identity][0] = replacement
            with self.assertRaises(ValueError):
                fragments.digest({})


if __name__ == "__main__":
    unittest.main()
