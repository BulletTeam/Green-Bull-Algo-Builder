"""Bounded provider-exact owner-private archive input for the shared Builder.

Internal prerequisite only: no public route, worker admission, data acquisition
or durable result publication. Active-option and legacy families are kept
separate until their own spot/identity source contracts can be admitted.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from desk_auth import Denied
from gb_backend.database import builder_history as history
from gb_backend.database import private_upstox_archive as archive
from gb_backend.database import private_upstox_manifest as source
from gb_backend.database.derivative_plans import IST
from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
from gb_backend.database.reference_plans import canonical, digest, hash_text
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from .backtest_long_input_policy import LongInputPolicy
from .backtest_partition_input import plan_history_windows
from .backtest_typed_series import TypedOptionSeriesSink

FAMILY = "private_provider_exact"
POLICY = "owner_private_upstox_manifest"


@dataclass(frozen=True, slots=True)
class PrivateTypedHistory:
    manifest: source.PrivateManifest
    calendar_sha256: str
    data: dict
    receipt: dict


def _calendar_scope(reader, manifest, windows):
    """Pin every selected date, not just dates already represented by rows."""
    if reader.service != "reader":
        raise ValueError("trusted market reader required")
    segment = INDEX_SEGMENTS[manifest.instrument]
    with reader.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        calendar = calendar_rows(c, manifest.first.isoformat(), manifest.last.isoformat())
    reviewed, witness, pins, full = set(), {}, {}, []
    for day, end in windows:
        if day != end:
            raise ValueError("exact private calendar partition required")
        stamp = day.isoformat()
        eq = reviewed_calendar_day(calendar, segment, stamp)
        fno = reviewed_calendar_day(calendar, segment.replace("_EQ", "_FNO"), stamp)
        states = (eq["status"], fno["status"])
        if not eq.get("source_review") or not fno.get("source_review"):
            raise ValueError("reviewed private calendar provenance unavailable")
        hashes = (hash_text(eq["evidence_digest"]), hash_text(fno["evidence_digest"]))
        review_hashes = (digest(eq), digest(fno))
        full.append([stamp, *states, *hashes, *review_hashes])
        witness[stamp] = list(hashes)
        if states == ("closed", "closed"):
            continue
        if states != ("open", "open") or not all(
                r["spans"] == [[555,930]] for r in (eq, fno)):
            raise ValueError("unsupported or missing reviewed private calendar session")
        reviewed.add(day)
        pins[(day, True)] = (hashes[0], review_hashes[0])
        pins[(day, False)] = (hashes[1], review_hashes[1])
    if not reviewed:
        raise ValueError("no reviewed private archive sessions")
    return reviewed, witness, pins, digest(full)


def _entry_groups(manifest, reviewed, pins, policy):
    groups = {}
    series = set()
    option_entries = 0
    for offset, entry in enumerate(manifest.entries):
        if (entry.day not in reviewed or entry.kind not in ("spot", "expired_option")
                or pins[(entry.day, entry.kind == "spot")] !=
                (entry.calendar_digest, entry.review_sha256)):
            raise Denied("archive_coverage_changed")
        group = groups.setdefault(entry.day, [offset, offset, 0, []])
        if group[1] != offset:
            raise ValueError("unordered private manifest partitions")
        group[1] += 1
        if entry.kind == "spot":
            group[2] += 1
        else:
            group[3].append(entry.series_key)
            series.add(entry.series_key)
            option_entries += 1
    if set(groups) != reviewed or any(
            spots != 1 or not ids or len(ids) != len(set(ids))
            for _, _, spots, ids in groups.values()):
        raise ValueError("private manifest missing complete spot or exact option session")
    if (option_entries * 375 > policy.max_raw_option_rows
            or len(series) > policy.max_series):
        raise ValueError("private manifest exceeds typed source capacity")
    return groups


def _minute(ts, day):
    at = datetime.fromtimestamp(ts, IST)
    if (type(ts) is not int or at.date() != day or at.second or at.microsecond
            or not 555 <= at.hour * 60 + at.minute < 930):
        raise ValueError("unexpected private archived minute")
    return (day-history.EPOCH).days * 1440 + at.hour * 60 + at.minute


def _prices(row):
    return dict(zip(("open", "high", "low", "close"), (Decimal(v) for v in row[1:5])))


def read_private_provider_manifest_history(pool, reader, owner, account, binding, manifest, policy):
    """Stream exact pinned daily payload pages into one full-range typed input.

    The manifest reader verifies actual stored bytes, reviewed calendar and
    selected owner/account on every page. Only one day's option iterator
    reaches the existing typed sink at a time; no archive-sized row list or
    alternate engine. All dates, including closed dates, are traversed.
    """
    if (type(manifest) is not source.PrivateManifest or manifest.family != FAMILY
            or type(policy) is not LongInputPolicy):
        raise ValueError("private provider-exact manifest and trusted long input policy required")
    pinned = source.PrivateManifestReader(pool, reader, owner, account, binding, manifest)
    scope = dict(instrument=manifest.instrument, first=manifest.first.isoformat(),
                 last=manifest.last.isoformat(), option_archive="upstox_option",
                 spot_source="owner_private_upstox", source_family=FAMILY)
    windows = plan_history_windows(
        {k:scope[k] for k in ("instrument", "first", "last")}, manifest.today,
        partition_days=1)
    if len(windows) > policy.calendar_days:
        raise ValueError("private source scope exceeds capacity profile")
    reviewed, witness, pins, calendar_sha = _calendar_scope(reader, manifest, windows)
    groups = _entry_groups(manifest, reviewed, pins, policy)
    sink = TypedOptionSeriesSink(
        windows, reviewed, max_rows=policy.max_raw_option_rows, max_series=policy.max_series,
        max_source_payload_bytes=policy.max_source_payload_bytes,
        max_typed_payload_bytes=policy.max_typed_payload_bytes,
        max_series_rows=policy.max_series_rows, source_family=FAMILY)
    spot, contracts, strike_ids = [], {}, {}
    try:
        for day, end in windows:
            if day not in reviewed:
                sink.append_partition(day, end, (), series_ids=())
                continue
            first, stop, _, ids = groups[day]
            spot_before = len(spot)

            def rows():
                for offset in range(first, stop, source.MAX_PAGE):
                    size = min(source.MAX_PAGE, stop-offset)
                    packets = pinned.read_page(offset=offset, size=size)
                    entries = manifest.entries[offset:offset+size]
                    if len(packets) != len(entries):
                        raise Denied("archive_coverage_changed")
                    for entry, packet in zip(entries, packets):
                        if (packet["trade_day"] != day.isoformat()
                                or packet["kind"] != entry.kind
                                or packet["series_key"] != entry.series_key
                                or digest(packet) != entry.content_digest
                                or packet["spans"] != [[555,930]]
                                or len(packet["rows"]) != 375):
                            raise Denied("archive_coverage_changed")
                        if entry.kind == "spot":
                            opening = (day-history.EPOCH).days * 1440 + 555
                            for index, candle in enumerate(packet["rows"]):
                                minute = _minute(candle[0], day)
                                if minute != opening+index:
                                    raise ValueError("incomplete private spot archive")
                                spot.append(history._canonical_row(dict(
                                    _prices(candle), minute=minute, volume=candle[5],
                                    batch_digest=entry.content_digest)))
                            continue
                        contract = archive._verified_option(packet["identity"])
                        sid = entry.series_key
                        key = (contract["expiry"], contract["option_type"], Decimal(contract["strike"]))
                        if (contract["metadata"]["selection"] != FAMILY
                                or contract["underlying"] != manifest.instrument
                                or contract["series_id"] != sid
                                or (sid in contracts and canonical(contracts[sid]) != canonical(contract))
                                or (key in strike_ids and strike_ids[key] != sid)):
                            raise ValueError("ambiguous private provider option identity")
                        contracts[sid], strike_ids[key] = contract, sid
                        opening = (day-history.EPOCH).days * 1440 + 555
                        for index, candle in enumerate(packet["rows"]):
                            if _minute(candle[0], day) != opening+index:
                                raise ValueError("incomplete private option archive")
                            yield dict(_prices(candle), series_id=sid, ts=candle[0],
                                trade_day=day, revision_epoch=0, volume=candle[5], oi=candle[6],
                                volume_zero_ambiguous=False, oi_zero_ambiguous=False,
                                batch_digest=entry.content_digest)

            sink.append_partition(day, end, rows(), series_ids=ids)
            if len(spot)-spot_before != 375:
                raise ValueError("incomplete private spot archive")
        if len(spot) != len(reviewed)*375:
            raise ValueError("incomplete private spot archive")
        ordered = sorted(contracts.values(), key=lambda r: (
            r["expiry"], r["option_type"], Decimal(r["strike"]), r["series_id"]))
        coverage = dict(calendar_verified=True, source_policy=POLICY,
            reviewed_open_dates=sorted(d.isoformat() for d in reviewed),
            reviewed_spot_minutes=len(spot), calendar_evidence=witness,
            private_manifest_sha256=manifest.source_sha256,
            full_calendar_sha256=calendar_sha, excluded_outside_reviewed_session={}, gaps=[])
        data = dict(scope=scope, spot=spot, contracts=ordered)
        sink.seal(dict(data, coverage=coverage))
        evidence = sink.evidence()
        if (evidence["raw_option_rows"] != sum(len(g[3])*375 for g in groups.values())
                or set(evidence["retained_series"]) != set(contracts)):
            raise ValueError("private typed archive evidence mismatch")
        data["_typed_series"] = sink
        receipt = dict(scope=scope, spot_rows=len(spot), option_contracts=len(ordered),
            option_rows=evidence["option_rows"], state="stored_history",
            dataset_sha256=evidence["dataset_sha256"],
            spot_volume_unknown=sum(row["volume"] is None for row in spot),
            **{k:evidence[k] for k in ("option_volume_unknown","option_oi_unknown",
               "option_volume_precision_limited","option_oi_precision_limited")},
            live=False, execution_eligible=False, coverage_verified=False, **coverage)
        return PrivateTypedHistory(manifest, calendar_sha, data, receipt)
    except BaseException:
        sink.abort_collection()
        raise


def assert_current_private_source_locked(pool, c, reader, owner, account, binding, prepared):
    """Revalidate manifest and complete calendar before a future result release.

    The supplied workspace transaction must own the saved-revision proof.
    No production result is persisted here; a future publisher also needs
    its normal account/revision/lease/quota and market-generation fences.
    """
    if (type(prepared) is not PrivateTypedHistory
            or prepared.manifest.family != FAMILY
            or prepared.receipt.get("private_manifest_sha256") != prepared.manifest.source_sha256
            or prepared.receipt.get("full_calendar_sha256") != prepared.calendar_sha256):
        raise ValueError("trusted private typed source required")
    manifest = prepared.manifest
    source.assert_current_manifest_locked(pool,c,reader,owner,account,binding,manifest)
    windows = plan_history_windows(
        dict(instrument=manifest.instrument, first=manifest.first.isoformat(),
             last=manifest.last.isoformat()), manifest.today, partition_days=1)
    try:
        _, _, _, current = _calendar_scope(reader, manifest, windows)
    except ValueError:
        raise Denied("archive_coverage_changed") from None
    if current != prepared.calendar_sha256:
        raise Denied("archive_coverage_changed")
    return True
