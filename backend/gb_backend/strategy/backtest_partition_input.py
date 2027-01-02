"""Read bounded partitions into ONE canonical historical engine input.

This is the retained, read-only input stage for central saved Backtest.
It is not a separate backtest engine. The public route retains its existing
window cap, and aggregate option-row/identity limits still apply. A caller must not
run each partition independently: recursive sources, selected expiry, sizing
and report statistics all depend on the full chronological input.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from gb_backend.database import builder_history as history
from gb_backend.database.derivative_identity import verify_identity
from gb_backend.database.derivative_plans import IST
from gb_backend.database.pg_index_minutes import EPOCH, INSTRUMENTS, SOURCE, UPSTOX_SOURCE
from gb_backend.database.reference_plans import canonical
from gb_backend.strategy.backtest_session_grid import NOMINAL_SPANS, reviewed_pair, wall_minutes


MAX_WINDOW_DAYS = history.MAX_PARTITIONED_CALENDAR_DAYS


def plan_history_windows(body, today, *, partition_days=history.MAX_DAYS):
    """Exact, adjacent, inclusive calendar partitions, independent of market holidays."""
    if (type(body) is not dict or set(body) != {"instrument", "first", "last"}
            or type(body["instrument"]) is not str or body["instrument"] not in INSTRUMENTS):
        raise ValueError("invalid historical dataset scope")
    if (type(today) is not date or type(partition_days) is not int
            or not 1 <= partition_days <= history.MAX_DAYS):
        raise ValueError("invalid historical partition bounds")
    if not all(type(body[k]) is str for k in ("first", "last")):
        raise ValueError("invalid archive date scope")
    first, last = (date.fromisoformat(body[k]) for k in ("first", "last"))
    if ((first.isoformat(), last.isoformat()) != (body["first"], body["last"])
            or not date(1990, 1, 1) <= first <= last < today
            or (last - first).days + 1 > MAX_WINDOW_DAYS):
        raise ValueError("choose a completed historical window within two years")
    windows = []
    start = first
    while start <= last:
        stop = min(last, start + timedelta(days=partition_days - 1))
        windows.append((start, stop))
        start = stop + timedelta(days=1)
    return tuple(windows)


def _partition_days(windows, reviewed):
    return [(a, b, {day for day in reviewed if a <= day <= b})
            for a, b in windows]


def _validate_excluded(excluded, days):
    if type(excluded) is not dict or any(
            key not in days or type(value) is not int or value <= 0
            for key, value in excluded.items()):
        raise ValueError("invalid excluded session evidence")


def _expected_minutes(days, model_grids=None):
    for day in sorted(days):
        # Long geometry was admitted by the exact paired-session plan.
        # The legacy path retains the nominal model grid.
        spans = NOMINAL_SPANS if model_grids is None else model_grids[day]
        yield from wall_minutes(day, spans)



def _consume_typed_partition(contracts, rows, *, scope, days, first, last,
                             contracts_by_id, key_ids, sink, excluded):
    """Private streaming trial; retain diagnostics, not raw observation dictionaries.

    Archive reader still owns raw SQL cap/invalid validation. This consumer
    drains after a sink failure to preserve missing-day and later raw evidence
    precedence. Global metadata is staged until the caller checks aggregate
    row/contract caps, so no partial model or digest is returned.
    """
    part_ids=set()
    staged_contracts=dict(contracts_by_id)
    staged_keys=dict(key_ids)
    contract_error=None
    try:
        for contract in contracts:
            verify_identity(contract)
            identity=contract["series_id"]
            key=(contract["expiry"],contract["option_type"],Decimal(contract["strike"]))
            if (contract["underlying"]!=scope["instrument"] or contract["archive"]!="upstox_option"
                    or identity in part_ids or (identity in staged_contracts and
                        canonical(staged_contracts[identity])!=canonical(contract))
                    or (key in staged_keys and staged_keys[key]!=identity)):
                raise ValueError("ambiguous retained option identity for Builder strike key")
            part_ids.add(identity)
            staged_contracts[identity]=contract
            staged_keys[key]=identity
    except (ValueError,KeyError,TypeError,ArithmeticError,OSError) as exc:
        contract_error=exc.with_traceback(None)
    count=0
    present=set()
    retained=set()
    previous=None
    row_error=None
    sink_error=None

    def checked_rows():
        nonlocal previous,row_error,count
        for row in rows:
            count+=1
            if contract_error is not None or row_error is not None:
                continue
            try:
                ts,day,identity=row["ts"],row["trade_day"],row["series_id"]
                if (type(ts) is not int or type(day) is not date or identity not in part_ids
                        or day not in days or type(row["revision_epoch"]) is not int
                        or row["revision_epoch"]!=0):
                    raise ValueError("unsupported exact archived option observation")
                at=datetime.fromtimestamp(ts,IST)
                pair=(identity,ts)
                if (at.date()!=day or at.second or at.microsecond
                        or not 555<=at.hour*60+at.minute<930
                        or (previous is not None and previous>=pair)):
                    raise ValueError("unsupported exact archived option observation")
                previous=pair
                present.add(day)
                retained.add(identity)
            except (ValueError,KeyError,TypeError,ArithmeticError,OSError) as exc:
                row_error=exc.with_traceback(None)
                continue
            yield row

    iterator=checked_rows()
    if sink is not None and contract_error is None:
        try:
            sink.append_partition(first,last,iterator,series_ids=part_ids,
                                  excluded=excluded,deferred_exclusions=True)
        except (ValueError,KeyError,TypeError,ArithmeticError,OSError) as exc:
            sink_error=exc.with_traceback(None)
    # A typed/canonical failure may have happened before a later missing day
    # or raw read overflow. Continue the exact same iterator, not another SQL
    # read; the SQL wrapper separately remembers and re-raises its own error.
    for _ in iterator:pass
    return dict(count=count,present=present,retained=retained,
                contracts=staged_contracts,keys=staged_keys,
                contract_error=contract_error,row_error=row_error,sink_error=sink_error)


def read_partitioned_saved_history(pool, body, *, today=None,
                                   partition_days=history.MAX_DAYS, typed_source=False, experimental_stream_typed=False, long_policy=None):
    """Assemble exact reviewed archive observations under ONE repeatable snapshot.

    Use the existing calendar/spot/option reader and canonical receipt. Every
    partition uses the global expiry horizon (not its local end date) and a
    single source is required across the entire window. We do not sum
    independent backtests or change the old route's 31-day cap.

    Default aggregate limits remain those of the existing in-memory reader.
    An explicit server-only long capacity profile is bounded independently
    from individual SQL queries and applies only to direct typed source.
    It is a benchmark prerequisite, not public historical admission.
    No provider request, local archive, private archive or production DB
    mutation is performed here. The exact receipt remains the same; no full
    option list is retained in the internal typed result.
    """
    from gb_backend.database.market_inspector import calendar_rows, INDEX_SEGMENTS
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day

    if type(typed_source) is not bool:
        raise ValueError("invalid internal typed source scope")
    if type(experimental_stream_typed) is not bool or (experimental_stream_typed and not typed_source):
        raise ValueError("direct stream experiment requires typed central source")
    from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
    if long_policy is not None and (type(long_policy) is not LongInputPolicy or
            not typed_source or not experimental_stream_typed or
            partition_days != long_policy.partition_days):
        raise ValueError("long policy requires direct typed source and exact partition width")
    aggregate_rows = history.MAX_OPTION_ROWS if long_policy is None else long_policy.max_raw_option_rows
    aggregate_series = history.MAX_CONTRACTS if long_policy is None else long_policy.max_series
    source_scratch = history.MAX_OPTION_ROWS * 1024 if long_policy is None else long_policy.max_source_payload_bytes
    typed_scratch = history.MAX_OPTION_ROWS * 128 if long_policy is None else long_policy.max_typed_payload_bytes
    series_rows = history.MAX_OPTION_ROWS if long_policy is None else long_policy.max_series_rows
    today = today or datetime.now(IST).date()
    windows = plan_history_windows(body, today, partition_days=partition_days)
    if pool is None or pool.service != "reader":
        raise ValueError("market reader required")
    first, last = windows[0][0], windows[-1][1]
    if long_policy is not None and (last-first).days+1 > long_policy.calendar_days:
        raise ValueError("long source scope exceeds capacity profile")
    scope = dict(body, spot_source=None, option_archive="upstox_option")
    witness, reviewed, gaps = {}, set(), []
    model_grids = {} if long_policy is not None else None
    projections = {}

    def unavailable(reason, *, details=None):
        return None, dict(scope=scope.copy(), state="history_unavailable",
                          reason=reason, gaps=gaps.copy(), spot_rows=0, option_rows=0,
                          source_policy="one_complete_spot_archive",
                          coverage_verified=False, calendar_verified=False,
                          execution_eligible=False, live=False,
                          **({"partition_detail": details} if details is not None else {}))

    with pool.transaction() as connection:
        connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        calendar = calendar_rows(connection, body["first"], body["last"])
        segment = INDEX_SEGMENTS[scope["instrument"]]
        for a, b in windows:
            day = a
            while day <= b:
                stamp = day.isoformat()
                if model_grids is not None:
                    grid = reviewed_pair(calendar, segment, stamp)
                    witness[stamp] = list(grid.calendar_evidence)
                    if grid.engine_supported:
                        reviewed.add(day)
                        model_grids[day] = grid.model_spans
                        if grid.has_projection:
                            projections[stamp] = grid.detail()
                    elif grid.state == "unavailable":
                        # Preserve the existing missing-calendar diagnostic.
                        gaps.append(dict(date=stamp, reason=grid.reason))
                    elif grid.state != "closed":
                        # Retain exact source geometry and digests. A real
                        # short/shifted/split session isn't missing candles
                        # or a holiday, but the current model cannot admit
                        # it without full engine/snapshot geometry support.
                        gaps.append(grid.detail())
                else:
                    eq = reviewed_calendar_day(calendar, segment, stamp)
                    fno = reviewed_calendar_day(calendar, segment.replace("_EQ", "_FNO"), stamp)
                    witness[stamp] = [eq.get("evidence_digest"), fno.get("evidence_digest")]
                    states = (eq["status"], fno["status"])
                    if states == ("closed", "closed"):
                        pass
                    elif "unknown" in states:
                        gaps.append(dict(date=stamp, reason="reviewed_calendar_unavailable"))
                    elif states != ("open", "open") or not all(
                            history._nominal_span(row["spans"]) for row in (eq, fno)):
                        gaps.append(dict(date=stamp, reason="unsupported_or_conflicting_session"))
                    else:
                        reviewed.add(day)
                day += timedelta(days=1)
        if gaps:
            # Do not read or stage a surviving prefix/suffix. The exact
            # requested scope includes the real reviewed special session.
            reason = ("unsupported_reviewed_session_geometry"
                      if all(g.get("geometry_state") == "engine_unsupported" for g in gaps)
                      else "calendar_unavailable")
            return unavailable(reason)
        if not reviewed:
            return unavailable("no_reviewed_open_sessions")
        partitions = _partition_days(windows, reviewed)

        # Select one complete source for the whole interval. Never take an
        # Upstox prefix and a different source's suffix.
        best_missing = None
        spot_excluded = {}
        for source in (UPSTOX_SOURCE, SOURCE):
            rows, excluded, missing = [], {}, []
            for a, b, days in partitions:
                if not days:
                    continue
                expected = list(_expected_minutes(days, model_grids))
                part_excluded = {}
                try:
                    part = history._spot_rows(
                        connection, dict(scope, spot_source=source), a, b,
                        reviewed_days=days, excluded=part_excluded)
                    _validate_excluded(part_excluded, {d.isoformat() for d in days})
                    seen = [r["minute"] for r in part]
                    if (any(type(m) is not int for m in seen)
                            or len(set(seen)) != len(seen) or seen != sorted(seen)
                            or not set(seen).issubset(expected)):
                        raise ValueError("invalid partition spot identity")
                    absent = sorted(set(expected) - set(seen))
                except (ValueError, KeyError, TypeError):
                    # The old whole-window reader rejected an invalid source
                    # altogether, not just the partition where it failed.
                    missing = list(_expected_minutes(reviewed, model_grids))
                    break
                if absent:
                    missing.extend(absent)
                else:
                    rows.extend(part)
                    excluded.update(part_excluded)
            if not missing:
                scope["spot_source"] = source
                spot, spot_excluded = rows, excluded
                break
            if best_missing is None or len(missing) < len(best_missing):
                best_missing = missing
        else:
            counts = {}
            for minute in best_missing:
                day = (EPOCH + timedelta(days=minute // 1440)).isoformat()
                counts[day] = counts.get(day, 0) + 1
            gaps.extend(dict(date=day, reason="missing_archived_spot_minutes", missing_minutes=n)
                        for day, n in sorted(counts.items()))
            return unavailable("history_unavailable")

        # Per-read cap and whole-window cap are distinct. The original SQL
        # limit counts raw rows, including audited out-of-session exclusions;
        # keep defaults unchanged; an explicit long profile bounds only aggregate totals.
        contracts_by_id, key_ids = {}, {}
        options, excluded, raw_option_rows = [], {}, 0
        missing_options = set()
        retained_ids = set()
        sink = None
        if typed_source:
            from gb_backend.strategy.backtest_typed_series import TypedOptionSeriesSink
            # Separate payload budgets within the unchanged aggregate row/
            # contract limits. These are internal scratch bytes, not a new
            # historical admission cap or a total process-memory claim.
            sink = TypedOptionSeriesSink(
                windows, reviewed, max_rows=aggregate_rows,
                max_series=aggregate_series,
                max_source_payload_bytes=source_scratch,
                max_typed_payload_bytes=typed_scratch,
                max_series_rows=series_rows)

        def invalid_options(reason):
            if experimental_stream_typed and sink is not None:
                sink.abort_collection()
            gaps.extend(dict(date=day.isoformat(), reason="unsupported_archived_option_evidence")
                        for day in sorted(reviewed))
            return unavailable(reason)

        for a, b, days in partitions:
            if not days:
                try:
                    if sink is not None:
                        sink.append_partition(a, b, (), series_ids=())
                except (ValueError, KeyError, TypeError, ArithmeticError, OSError):
                    return invalid_options("history_unavailable")
                continue
            part_excluded = {}
            try:
                # Apply local timestamp/day predicates to both SQL queries.
                # Independently retain the validated global expiry horizon so
                # the monolithic reader's exact contract selection is intact.
                if experimental_stream_typed:
                    def consume(contracts, rows):
                        return _consume_typed_partition(contracts,rows,scope=scope,days=days,
                            first=a,last=b,contracts_by_id=contracts_by_id,key_ids=key_ids,
                            sink=sink,excluded=part_excluded)
                    contracts, summary = history._option_rows(
                        connection,scope,a,b,reviewed_days=days,excluded=part_excluded,
                        expiry_scope=(first,last),typed_consumer=consume)
                    _validate_excluded(part_excluded,{d.isoformat() for d in days})
                    raw_option_rows+=summary["count"]+sum(part_excluded.values())
                    if raw_option_rows>aggregate_rows:
                        return invalid_options("partition_aggregate_option_budget_exceeded")
                    if len(contracts)>history.MAX_CONTRACTS:
                        return invalid_options("partition_contract_budget_exceeded")
                    if summary["contract_error"] is not None:
                        raise summary["contract_error"]
                    if len(summary["contracts"])>aggregate_series:
                        return invalid_options("partition_aggregate_contract_budget_exceeded")
                    if summary["row_error"] is not None:
                        raise summary["row_error"]
                    contracts_by_id=summary["contracts"]
                    key_ids=summary["keys"]
                    retained_ids.update(summary["retained"])
                    missing_options.update(days-summary["present"])
                    if missing_options:
                        if sink is not None:sink.abort_collection()
                        sink=None
                    elif summary["sink_error"] is not None:
                        raise summary["sink_error"]
                    excluded.update(part_excluded)
                    del summary
                    continue
                contracts, part = history._option_rows(
                    connection, scope, a, b,
                    reviewed_days=days, excluded=part_excluded,
                    expiry_scope=(first, last))
                _validate_excluded(part_excluded, {d.isoformat() for d in days})
                raw_option_rows += len(part) + sum(part_excluded.values())
                if raw_option_rows > aggregate_rows:
                    return invalid_options("partition_aggregate_option_budget_exceeded")
                if len(contracts) > history.MAX_CONTRACTS:
                    return invalid_options("partition_contract_budget_exceeded")
                part_ids = set()
                for contract in contracts:
                    verify_identity(contract)
                    identity = contract["series_id"]
                    key = (contract["expiry"], contract["option_type"], Decimal(contract["strike"]))
                    if (contract["underlying"] != scope["instrument"]
                            or contract["archive"] != "upstox_option"
                            or identity in part_ids
                            or (identity in contracts_by_id and
                                canonical(contracts_by_id[identity]) != canonical(contract))
                            or (key in key_ids and key_ids[key] != identity)):
                        raise ValueError("ambiguous retained option identity for Builder strike key")
                    part_ids.add(identity)
                    contracts_by_id[identity] = contract
                    key_ids[key] = identity
                if len(contracts_by_id) > aggregate_series:
                    return invalid_options("partition_aggregate_contract_budget_exceeded")

                seen, present = set(), set()
                previous = None
                for row in part:
                    ts, day, identity = row["ts"], row["trade_day"], row["series_id"]
                    if (type(ts) is not int or type(day) is not date or identity not in part_ids
                            or day not in days or type(row["revision_epoch"]) is not int
                            or row["revision_epoch"] != 0):
                        raise ValueError("unsupported exact archived option observation")
                    at = datetime.fromtimestamp(ts, IST)
                    pair = (identity, ts)
                    if (at.date() != day or at.second or at.microsecond
                            or not 555 <= at.hour * 60 + at.minute < 930
                            or pair in seen or (previous is not None and previous >= pair)):
                        raise ValueError("unsupported exact archived option observation")
                    seen.add(pair)
                    present.add(day)
                    if typed_source:
                        retained_ids.add(identity)
                    previous = pair
                missing_options.update(days - present)
                if typed_source:
                    if missing_options:
                        # Keep the existing full-window missing-day and
                        # later validation/aggregate-cap precedence. No
                        # partial typed source can be sealed after a gap.
                        sink = None
                    elif sink is not None:
                        sink.append_partition(a, b, part, series_ids=part_ids,
                                              excluded=part_excluded)
                else:
                    options.extend(part)
                # Drop the now-redundant transport list and validation set.
                # Only the ordinary reader owns accumulated row references.
                del part, seen
                excluded.update(part_excluded)
            except (ValueError, KeyError, TypeError, ArithmeticError, OSError):
                return invalid_options("history_unavailable")
            except BaseException:
                if experimental_stream_typed and sink is not None:
                    sink.abort_collection()
                raise

        if missing_options:
            gaps.extend(dict(date=day.isoformat(), reason="missing_exact_archived_options")
                        for day in sorted(missing_options))
            return unavailable("history_unavailable")

        retained = retained_ids if typed_source else {r["series_id"] for r in options}
        contracts = sorted((r for identity, r in contracts_by_id.items() if identity in retained),
                           key=lambda r: (r["expiry"], r["option_type"],
                                          Decimal(r["strike"]), r["series_id"]))
        coverage = dict(calendar_verified=True, source_policy="one_complete_spot_archive",
            reviewed_open_dates=sorted(d.isoformat() for d in reviewed),
            calendar_evidence=witness, reviewed_spot_minutes=len(spot),
            excluded_outside_reviewed_session=excluded,
            **({"excluded_spot_outside_reviewed_session": spot_excluded} if spot_excluded else {}),
            # Exact F&O continuation, if any, is explicit in the source
            # receipt instead of silently being called a full F&O grid.
            **({"reviewed_session_projections": projections} if projections else {}),
            gaps=[])
        if typed_source:
            try:
                if sink is None:
                    raise ValueError("incomplete typed archive")
                spot_unknown = sum(row["volume"] is None for row in spot)
                # The central spot list is our own accumulation. Preserve
                # external raw row objects, replacing only our references.
                for i,row in enumerate(spot):
                    spot[i] = history._canonical_row(row)
                data = dict(scope=scope, spot=spot, contracts=contracts)
                sink.seal(dict(data, coverage=coverage))
                evidence = sink.evidence()
                if (evidence["raw_option_rows"] != raw_option_rows or
                        set(evidence["retained_series"]) != retained):
                    raise ValueError("typed archive evidence mismatch")
                # Exactly the existing public receipt fields. Internal
                # backing sizes and typed-source object never enter it.
                receipt = dict(scope=scope, spot_rows=len(spot),
                    option_contracts=len(contracts), option_rows=evidence["option_rows"],
                    state="stored_history", dataset_sha256=evidence["dataset_sha256"],
                    spot_volume_unknown=spot_unknown,
                    **{key:evidence[key] for key in (
                        "option_volume_unknown","option_oi_unknown",
                        "option_volume_precision_limited","option_oi_precision_limited")},
                    live=False, execution_eligible=False,
                    coverage_verified=False, calendar_verified=False)
                receipt.update(coverage)
                data["_typed_series"] = sink
            except (ValueError, KeyError, TypeError, ArithmeticError, OSError):
                return invalid_options("history_unavailable")
        else:
            # SQL monolithic order is by series then timestamp/revision, not by
            # date partition. Canonicalize once so the whole-scope digest is
            # independent of partition layout. No changes to the input price math.
            options.sort(key=lambda r: (r["series_id"], r["ts"], r["revision_epoch"]))
            data, receipt = history._dataset_receipt(
                scope, spot, contracts, options, consume_rows=True, **coverage)
    return data, receipt
