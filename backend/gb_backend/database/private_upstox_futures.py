"""Exact, private Upstox expired index futures evidence (never a rolling proxy)."""
from datetime import date
import re

from .derivative_identity import INDICES, SAFE_SYMBOL, count, integer
from .reference_plans import canonical, checked_day, digest


def contract_key(code, key, expiry):
    expiry = checked_day(expiry)
    segment = INDICES.get(code)
    prefix = {"NSE_FNO": "NSE_FO", "BSE_FNO": "BSE_FO"}.get(segment)
    if (prefix is None or not isinstance(key,str) or
            not re.fullmatch(prefix+r"\|[0-9]{1,20}\|"+date.fromisoformat(expiry).strftime("%d-%m-%Y"),key)):
        raise ValueError("invalid exact future key")
    return segment, expiry


def contract(code, key, expiry, lot, symbol):
    segment, expiry = contract_key(code,key,expiry)
    integer(lot,1,1_000_000)
    if not isinstance(symbol,str) or not SAFE_SYMBOL.fullmatch(symbol):
        raise ValueError("invalid future symbol")
    value = dict(archive="private_upstox_future", identity_kind="expired_future",
                 series_id=digest(["private_upstox_future",key]), source_key=key,
                 underlying=code, segment=segment, instrument_kind="FUTIDX",
                 interval_minutes=1, expiry=expiry, lot_size=lot, trading_symbol=symbol,
                 metadata=dict(price_unit="inr", selection="private_provider_exact"))
    return dict(value, metadata_digest=digest(value))


def verify_future(value):
    try:
        matched=contract(value["underlying"],value["source_key"],value["expiry"],
                         value["lot_size"],value["trading_symbol"])
    except (KeyError,TypeError):
        raise ValueError("invalid future identity") from None
    if canonical(matched)!=canonical(value):
        raise ValueError("future evidence mismatch")
    return matched


def volume_receipt(rows):
    """Actual Upstox contract volume only; an explicit zero is valid."""
    volumes = [count(row[5]) for row in rows]
    if not volumes or any(value is None for value in volumes):
        raise ValueError("provider futures volume unavailable")
    return sum(volumes)
