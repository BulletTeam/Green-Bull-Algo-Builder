"""Create a bounded, provenance-separated result for verified private replay.

Only call after the internal owner-private worker validated its attestation,
read exact archive pages, ran the historical engine once, and rechecked owner,
saved revision, route and calendar. This module neither authenticates a
browser nor accepts a supplied attestation or archive lookup.
"""
from datetime import date, timedelta
import json
import re

from .continuous_replay_input import (
    MAX_CONTRACTS, MAX_OPTION_ROWS, MAX_SPOT_ROWS, Session, _count,
)

MAX_RESPONSE_BYTES = 4_000_000
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
_NAMES = {"BN", "FIN", "N50", "SEN"}
_MAX_DAYS = 1827


def _invalid():
    raise ValueError("invalid internal private replay receipt")


def _scoped_evidence(first, last, sessions, contract_count):
    if (type(first) is not date or type(last) is not date
            or not date(1990, 1, 1) <= first <= last
            or (last-first).days >= _MAX_DAYS or type(sessions) is not tuple
            or len(sessions) != (last-first).days+1
            or type(contract_count) is not int or not 0 <= contract_count <= MAX_CONTRACTS):
        _invalid()
    seen = set()
    open_dates = []
    no_trade_dates = 0
    spot_rows = option_rows = 0
    for i, s in enumerate(sessions):
        day = first + timedelta(days=i)
        if (type(s) is not Session or s.day != day or type(s.option_spans) is not tuple
                or type(s.reviewed_spot_only) is not bool):
            _invalid()
        count = _count(day,s.spot_spans)
        if not count:
            if s.option_spans or s.reviewed_spot_only:
                _invalid()
            continue
        if bool(s.option_spans) == s.reviewed_spot_only:
            _invalid()
        open_dates.append(day.isoformat())
        no_trade_dates += int(s.reviewed_spot_only)
        spot_rows += count
        day_series = set()
        for item in s.option_spans:
            if (type(item) is not tuple or len(item) != 2 or type(item[0]) is not str
                    or not _HASH.fullmatch(item[0]) or item[0] in day_series):
                _invalid()
            series, spans = item
            n = _count(day,spans)
            if not n:
                _invalid()
            option_rows += n
            seen.add(series)
            day_series.add(series)
    if (not open_dates or len(seen) != contract_count
            or spot_rows > MAX_SPOT_ROWS or option_rows > MAX_OPTION_ROWS):
        _invalid()
    return open_dates, no_trade_dates, spot_rows, option_rows


def _check_result(result, open_dates):
    if (type(result) is not dict or not isinstance(result.get("trades"),list)
            or not isinstance(result.get("stats"),dict)
            or not isinstance(result["stats"].get("all"),dict)
            or not isinstance(result.get("meta"),dict)):
        _invalid()
    rows = result["trades"]
    days = set(open_dates)
    total = result["stats"]["all"].get("n")
    if type(total) is not int or total != len(rows):
        _invalid()
    meta = result["meta"]
    n = meta.get("days")
    if (type(n) is not int or not 0 <= n <= len(days)
            or (not n and (meta.get("from") is not None or meta.get("to") is not None or rows))
            or (n and (type(meta.get("from")) is not str or type(meta.get("to")) is not str
                       or meta["from"] not in days or meta["to"] not in days
                       or meta["from"] > meta["to"]))):
        _invalid()
    if any(type(row) is not dict or type(row.get("date")) is not str or row["date"] not in days
           or not meta["from"] <= row["date"] <= meta["to"] for row in rows):
        _invalid()


def _fits(response):
    """Bound the entire serialized response, not just the nested engine result."""
    length = 0
    try:
        # Escape non-ASCII so the byte budget is safe for either JSON encoding
        # convention at the later HTTP boundary.
        enc = json.JSONEncoder(ensure_ascii=True,allow_nan=False)
        for part in enc.iterencode(response):
            length += len(part)
            if length > MAX_RESPONSE_BYTES:
                return False
    except (ValueError,TypeError,RecursionError):
        _invalid()
    return True


def seal_private_result(saved, first, last, sessions, contract_count, claim, result, *,
                        option_family="private_provider_exact"):
    """Adapt a successfully revalidated worker result; never claims live or global coverage."""
    if type(saved) is not dict or option_family not in ("private_provider_exact", "private_legacy_sqlite_paise"):
        _invalid()
    sid = saved.get("strategy_id")
    revision = saved.get("snapshot_hash")
    symbol = saved.get("instrument")
    if (type(sid) is not str or not _ID.fullmatch(sid) or type(revision) is not str
            or not _HASH.fullmatch(revision) or type(symbol) is not str or symbol not in _NAMES
            or type(claim) is not str or not _HASH.fullmatch(claim)):
        _invalid()
    opened, n_spot_only, n_spot, n_opt = _scoped_evidence(first,last,sessions,contract_count)
    _check_result(result,opened)
    normal = dict(first=first.isoformat(),last=last.isoformat())
    dataset = dict(scope=dict(instrument=symbol,**normal,spot_source="owner_private_upstox",
                              option_archive="upstox_option"),
                   source_policy="owner_private_upstox",option_family=option_family,
                   dataset_sha256=claim,dataset_hash_kind="owner_private_attested_input_v2",
                   replay_mode="one_continuous_run",state="stored_history",
                   reviewed_open_dates=opened,reviewed_spot_only_days=n_spot_only,
                   spot_rows=n_spot,option_rows=n_opt,option_contracts=contract_count,
                   gaps=[],calendar_verified=True,coverage_verified=False,
                   live=False,execution_eligible=False)
    response = dict(strategy_id=sid,snapshot_hash=revision,instrument=symbol,input_sha256=claim,
                    archive_source="private_legacy" if option_family=="private_legacy_sqlite_paise" else "private_upstox",
                    normal_dates=normal,dataset=dataset,
                    result=result,backtest_performed=True,coverage_verified=False,
                    execution_eligible=False,live_orders_enabled=False,
                    limitations=["Historical simulation only. The owner-private input identity is not a guarantee of full market coverage.",
                                 "No broker order or live readiness is inferred."])
    if not _fits(response):
        # Do not return a shortened range or a partial table after budget failure.
        return dict(response,result=None,backtest_performed=False,
                    dataset=dict(dataset,state="whole_backtest_resource_limit"))
    return response

