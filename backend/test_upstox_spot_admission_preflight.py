"""Pure offline cash-index admission preflight; no provider/database access."""
import datetime as dt
from hashlib import sha256
import json
import unittest

from gb_backend.execution.upstox_spot_admission_preflight import (
    IST, KEYS, REST_ENDPOINT, SOURCE_FIELDS, assess, main,
)


def raw(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":")).encode()


def digest(v):
    return sha256(v).hexdigest()


DAY = dt.date(2026, 12, 29)
NOW = dt.datetime(2026, 12, 29, 8, 45, tzinfo=IST)


def complete_inputs():
    # Synthetic byte fixtures only. They are not actual provider authority.
    day = DAY.isoformat()
    sources = {k: digest(("synthetic separate source: " + k).encode()) for k in SOURCE_FIELDS}
    ids = {}
    sessions = {}
    tokens = dict(zip(KEYS, ("26009", "26000")))
    for k in KEYS:
        sessions[k] = dict(day=day, underlying_key=k, status="open", spot_segment="NSE_EQ",
                           spot_span=[555, 930], spot_evidence_digest=sources["official_eq_calendar_digest"],
                           index_clock_verified=True)
        ids[k] = dict(day=day, underlying_key=k, exchange="NSE", segment="NSE_INDEX",
                      spot_exchange_token=tokens[k], source_sha256=sources["nse_index_identity_sha256"],
                      provider_catalog_sha256=sources["active_provider_index_catalog_sha256"],
                      review_digest=digest(("synthetic identity review " + k).encode()),
                      provider_key_verified=True, index_identity_verified=True)
    review = raw(dict(kind="reviewed_cash_observer_day_v1", trade_day=day, source_evidence=sources,
                      sessions=sessions, indices=ids))
    manifest = raw(dict(kind="reviewed_cash_observer_day_manifest_v1", trade_day=day,
                        review_sha256=digest(review)))
    source = b"SYNTHETIC test bytes, not an official provider document or a verified price series"
    basis = raw(dict(kind="reviewed_upstox_rest_actual_index_basis_v1", trade_day=day, provider="upstox",
                     endpoint=REST_ENDPOINT, basis="actual_index_ohlc", session_span=[555, 930],
                     indicative_values_excluded=True, source_kind="official_provider_contract",
                     source_sha256=digest(source), instrument_tokens=tokens,
                     reviewed_at="2026-12-29T08:00:00+05:30"))
    return dict(review_manifest=manifest, review=review, basis_receipt=basis,
                expected_basis_sha256=digest(basis), basis_source=source)


def change_review(inputs, update):
    review = json.loads(inputs["review"])
    update(review)
    inputs["review"] = raw(review)
    manifest = json.loads(inputs["review_manifest"])
    manifest["review_sha256"] = digest(inputs["review"])
    inputs["review_manifest"] = raw(manifest)


def change_basis(inputs, update):
    review = json.loads(inputs["basis_receipt"])
    update(review)
    inputs["basis_receipt"] = raw(review)
    inputs["expected_basis_sha256"] = digest(inputs["basis_receipt"])


class AdmissionPreflightTests(unittest.TestCase):
    def assess(self, items):
        report = assess(trade_day=DAY, as_of=NOW, **items)
        for k in ("index_clock_certified", "admission_ready", "execution_eligible",
                  "live_orders_enabled", "published"):
            self.assertIs(report[k], False)
        return report

    def assert_block(self, items, code):
        value = self.assess(items)
        self.assertEqual(value["state"], "review_inputs_incomplete", value)
        self.assertIn(code, value["blockers"], value)
        self.assertFalse(value["structural_review_complete"])

    def test_absent_before_open_reports_exact_missing_proof(self):
        value = self.assess({})
        self.assertEqual(value["state"], "review_inputs_incomplete")
        self.assertEqual(value["blockers"], sorted([
            "basis_receipt_missing", "basis_source_missing",
            "independent_basis_receipt_pin_missing_or_invalid",
            "independent_rest_actual_index_basis_unverified", "review_manifest_missing", "review_missing"]))

    def test_synthetic_complete_inputs_are_not_admitted(self):
        value = self.assess(complete_inputs())
        self.assertEqual(value["state"], "review_inputs_complete")
        self.assertEqual(value["blockers"], [])
        self.assertTrue(value["structural_review_complete"])
        self.assertIn("fresh_current_NSE_EQ_status_during_normal_session", value["pending_runtime_checks"])

    def test_review_pointer_tampering(self):
        i = complete_inputs()
        i["review"] += b" "
        self.assert_block(i, "review_digest_mismatch")

    def test_stale_day_and_wrong_session_geometry(self):
        i = complete_inputs()
        change_review(i, lambda r: r.update(trade_day="2026-12-28"))
        self.assert_block(i, "review_day_mismatch")
        i = complete_inputs()
        change_review(i, lambda r: r["sessions"][KEYS[0]].update(spot_span=[555, 915]))
        self.assert_block(i, "session_review_scope_mismatch:" + KEYS[0])

    def test_clock_boolean_is_insufficient_without_distinct_basis(self):
        i = complete_inputs()
        del i["basis_receipt"]
        self.assert_block(i, "independent_rest_actual_index_basis_unverified")
        i = complete_inputs()
        change_review(i, lambda r: r["sessions"][KEYS[0]].update(index_clock_verified=False))
        self.assert_block(i, "reviewed_index_clock_unset:" + KEYS[0])

    def test_identity_pin_mismatch_and_missing_other_index(self):
        i = complete_inputs()
        change_review(i, lambda r: r["indices"][KEYS[0]].update(provider_catalog_sha256="a"*64))
        self.assert_block(i, "identity_source_pin_mismatch:" + KEYS[0])
        i = complete_inputs()
        change_review(i, lambda r: r["indices"].pop(KEYS[1]))
        self.assert_block(i, "both_reviewed_index_scopes_required")

    def test_receipt_and_source_hash_tampering(self):
        i = complete_inputs()
        i["basis_receipt"] += b" "
        self.assert_block(i, "independent_basis_receipt_digest_mismatch")
        i = complete_inputs()
        i["basis_source"] += b"changed"
        self.assert_block(i, "independent_basis_source_digest_mismatch")

    def test_wrong_basis_endpoint_or_partial_window(self):
        for fields in ({"basis":"indicative_cts_vwap"}, {"endpoint":"/v3/market-data-feed"},
                       {"session_span":[555, 900]}, {"indicative_values_excluded":False}):
            with self.subTest(fields=fields):
                i = complete_inputs()
                change_basis(i, lambda b: b.update(fields))
                self.assert_block(i, "independent_rest_index_basis_scope_invalid")

    def test_basis_stale_day_future_or_yesterday_review(self):
        i = complete_inputs()
        change_basis(i, lambda b: b.update(trade_day="2026-12-28"))
        self.assert_block(i, "independent_basis_day_mismatch")
        for stamp in ("2026-12-28T08:00:00+05:30", "2026-12-29T09:00:00+05:30",
                      "2026-12-29T08:00:00"):
            with self.subTest(stamp=stamp):
                i = complete_inputs()
                change_basis(i, lambda b: b.update(reviewed_at=stamp))
                self.assert_block(i, "independent_basis_review_time_invalid")

    def test_same_session_crosscheck_cannot_be_complete_before_open(self):
        i = complete_inputs()
        change_basis(i, lambda b: b.update(source_kind="independent_exact_exchange_reconciliation"))
        self.assert_block(i, "same_session_reconciliation_not_completed")

    def test_basis_must_bind_exact_reviewed_identity_and_independent_pin(self):
        i = complete_inputs()
        change_basis(i, lambda b: b["instrument_tokens"].update({KEYS[0]:"1"}))
        self.assert_block(i, "independent_basis_identity_mismatch")
        i = complete_inputs()
        # Pin a source also already used as the official calendar: not independent.
        change_review(i, lambda r: r["source_evidence"].update(
            official_eq_schedule_sha256=digest(i["basis_source"])))
        self.assert_block(i, "independent_basis_pins_not_distinct")

    def test_duplicate_key_and_invalid_types_fail_closed(self):
        i = complete_inputs()
        i["basis_receipt"] = b'{"kind":"one","kind":"two"}'
        self.assert_block(i, "basis_receipt_invalid")
        i = complete_inputs()
        change_review(i, lambda r: r["indices"][KEYS[0]].update(review_digest=[]))
        self.assert_block(i, "identity_source_pin_mismatch:" + KEYS[0])

    def test_oversized_and_nonbyte_inputs_fail_closed(self):
        i = complete_inputs()
        i["basis_source"] = b"x" * (4 * 1024 * 1024 + 1)
        self.assert_block(i, "basis_source_invalid")
        i = complete_inputs()
        i["review"] = {"not": "bytes"}
        self.assert_block(i, "review_invalid")

    def test_missing_cli_inputs_exit_nonzero_without_writes(self):
        from contextlib import redirect_stdout
        from io import StringIO
        out = StringIO()
        with redirect_stdout(out):
            result = main(["--trade-day", DAY.isoformat(), "--as-of", NOW.isoformat()])
        self.assertEqual(result, 2)
        self.assertIn("independent_rest_actual_index_basis_unverified", json.loads(out.getvalue())["blockers"])


if __name__ == "__main__":
    unittest.main()
