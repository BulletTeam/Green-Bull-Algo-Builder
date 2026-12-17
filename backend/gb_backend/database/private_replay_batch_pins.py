"""Pin stored candle batches for independently reviewed private replay inputs.

Internal, read-only adapter. A pinned batch is storage evidence, never
evidence that a contract was listed or that its session hours were correct.
The calling server must supply an independently reviewed catalog and clocks.
"""
from dataclasses import replace
from datetime import date, timedelta
import json

from sqlalchemy import text

from .private_saved_replay import Attestation, AttestedDay, ContractWindow, OPTION_FAMILIES, _binding
from .reference_plans import hash_text
from desk_auth import Denied

_PAGE_DAYS = 8
_MAX_DAYS = 1827
_MAX_OPTIONS_PER_DAY = 32
_BATCH_INDEX = text("""
    SELECT b.owner_id,b.account_id,b.instrument,b.trade_day,b.kind,b.series_key,b.digest
    FROM jsonb_to_recordset(CAST(:requested AS jsonb)) AS want(trade_day date,kind text,series_key text)
    JOIN gb_private.upstox_minute_batches b USING(trade_day,kind,series_key)
    WHERE b.owner_id=:owner AND b.account_id=:account AND b.instrument=:instrument
      AND (b.kind='spot' OR (b.kind='expired_option'
            AND b.payload->'identity'->'metadata'->>'selection'=:option_family))
    LIMIT :cap
""")


def pin_stored_batches(conn, expected):
    """Resolve hashes in the authenticated workspace transaction.

    `expected` is a server-built Attestation with trusted non-storage evidence.
    Existing digest pins must match; an absent pin is populated from storage.
    The replay worker must still check all evidence and full candle contents.
    No data is committed here; no fallback to shared or alternate accounts.
    """
    if (type(expected) is not Attestation or type(expected.first) is not date
            or type(expected.last) is not date or type(expected.option_family) is not str or expected.option_family not in OPTION_FAMILIES
            or type(expected.days) is not tuple
            or not 1 <= len(expected.days) <= _MAX_DAYS
            or len(expected.days) != (expected.last - expected.first).days + 1):
        raise Denied("exact_backtest_attestation_unavailable")
    for offset, day in enumerate(expected.days):
        if (type(day) is not AttestedDay or day.day != expected.first + timedelta(days=offset)
                or type(day.options) is not tuple or len(day.options) > _MAX_OPTIONS_PER_DAY
                or any(type(option) is not ContractWindow for option in day.options)
                or (not day.spot_spans and (day.options or day.spot_batch_sha256 is not None))):
            raise Denied("exact_backtest_attestation_unavailable")

    scope = (expected.owner, expected.account, expected.instrument)
    result = []
    for offset in range(0, len(expected.days), _PAGE_DAYS):
        days = expected.days[offset:offset + _PAGE_DAYS]
        wanted = {}
        for day in days:
            if day.spot_spans:
                wanted[day.day, "spot", expected.instrument] = day.spot_batch_sha256
            for option in day.options:
                if not isinstance(option.series_id, str) or not 1 <= len(option.series_id) <= 256:
                    raise Denied("exact_backtest_attestation_unavailable")
                key = day.day, "expired_option", option.series_id
                if key in wanted:
                    raise Denied("exact_backtest_attestation_unavailable")
                wanted[key] = option.batch_sha256

        found = {}
        if wanted:
            params = dict(owner=scope[0], account=scope[1], instrument=scope[2],
                          cap=len(wanted)+1, option_family=expected.option_family, requested=json.dumps([
                              dict(trade_day=d.isoformat(), kind=k, series_key=s)
                              for d, k, s in wanted]))
            for row in conn.execute(_BATCH_INDEX, params).mappings():
                key = row["trade_day"], row["kind"], row["series_key"]
                if ((row["owner_id"], row["account_id"], row["instrument"]) != scope
                        or key not in wanted or key in found):
                    raise Denied("archive_coverage_changed")
                observed = row["digest"]
                try:
                    hash_text(observed)
                except (TypeError, ValueError) as exc:
                    raise Denied("archive_coverage_changed") from exc
                if wanted[key] is not None and wanted[key] != observed:
                    raise Denied("archive_coverage_changed")
                found[key] = observed
            if len(found) != len(wanted):
                raise Denied("private_backtest_candles_unavailable")
        for day in days:
            result.append(replace(
                day, spot_batch_sha256=found.get((day.day, "spot", scope[2])),
                options=tuple(replace(option, batch_sha256=found[day.day, "expired_option", option.series_id])
                              for option in day.options)))
    return replace(expected, days=tuple(result))


def workspace_pin_resolver(service, token, trusted_review_resolver):
    """Compose server-reviewed evidence with an authenticated storage lookup.

    The underlying worker authenticates before calling this resolver and
    separately rechecks scope and binding at every page. This closure is not
    an HTTP input type and must never wrap untrusted client evidence.
    """
    def resolve(owner, account, revision, saved, first, last):
        candidate = trusted_review_resolver(owner, account, revision, saved, first, last)
        if candidate is None:
            return None
        if (type(candidate) is not Attestation or
                (candidate.owner, candidate.account, candidate.route_revision, candidate.instrument,
                 candidate.strategy_id, candidate.revision_hash, candidate.first, candidate.last)
                != (owner, account, revision, saved["instrument"], saved["strategy_id"],
                    saved["snapshot_hash"], first, last)):
            raise Denied("archive_coverage_changed")
        with service.workspace(token) as (connection, principal):
            if principal != owner or _binding(connection, owner)[:2] != (account, revision):
                raise Denied("archive_coverage_changed")
            return pin_stored_batches(connection, candidate)

    return resolve
