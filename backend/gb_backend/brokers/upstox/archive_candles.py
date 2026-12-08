"""Strict read-only normalization for the existing Upstox legacy archive adapters.

The central PostgreSQL importer remains the authority for research evidence.
This module only converts provider JSON rows to the historical IST wall-minute
format. Unknown counts are retained as None; a missing row is never created.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext

IST = timezone(timedelta(hours=5, minutes=30))
EPOCH = date(1970, 1, 1)
MAX_COUNT = 2**63 - 1
MAX_SAFE_FLOAT_INT = 2**53 - 1


def wall_minute(value):
    if not isinstance(value, str) or not 20 <= len(value) <= 40:
        raise ValueError("invalid archive timestamp")
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is None or stamp.second or stamp.microsecond:
            raise ValueError("timestamp must be an aware exact minute")
        local = stamp.astimezone(IST)
        if local.second or local.microsecond:
            raise ValueError("timestamp not aligned to IST minute")
    except (ValueError, OverflowError) as exc:
        raise ValueError("invalid archive timestamp") from exc
    if not date(1990, 1, 1) <= local.date() < date(2100, 1, 1):
        raise ValueError("archive timestamp outside supported dates")
    return (local.date() - EPOCH).days * 1440 + local.hour * 60 + local.minute


def _decimal(value):
    if type(value) not in (str, int, float, Decimal) or len(str(value)) > 64:
        raise ValueError("invalid archive numeric value")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid archive numeric value") from exc
    if not number.is_finite() or number < 0:
        raise ValueError("invalid archive numeric value")
    return number


def archive_count(value):
    if value is None:
        return None
    number = _decimal(value)
    if number > MAX_COUNT or number != number.to_integral_value():
        raise ValueError("invalid archive count")
    if type(value) is float and number > MAX_SAFE_FLOAT_INT:
        raise ValueError("archive count precision unavailable")
    return int(number)


def exact_paise(value):
    number = _decimal(value)
    if number >= Decimal("1000000000000"):
        raise ValueError("archive price outside bounds")
    with localcontext() as ctx:
        ctx.prec = 80
        paise = number * 100
    if paise != paise.to_integral_value():
        raise ValueError("archive price not representable in paise")
    return int(paise)


def normalized_rows(raw, *, first=None, last=None, start_minute=555, end_minute=939):
    """Return sorted (wall minute, Decimal OHLC, volume, OI), within exact scope.

    Date and duplicate checks precede the explicit nominal-session filter.
    An excluded timestamp does not become evidence of exchange closure.
    """
    if (first is None) != (last is None):
        raise ValueError("both archive dates required")
    if first is not None and (type(first) is not date or type(last) is not date or first > last):
        raise ValueError("invalid archive date range")
    if not (type(start_minute) is int and type(end_minute) is int and
            0 <= start_minute <= end_minute < 1440):
        raise ValueError("invalid archive session filter")
    if not isinstance(raw, list):
        raise ValueError("invalid archive candle response")
    seen = set()
    result = []
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) not in (6, 7):
            raise ValueError("invalid archive candle shape")
        minute = wall_minute(row[0])
        day = EPOCH + timedelta(days=minute // 1440)
        if first is not None and not first <= day <= last:
            raise ValueError("archive candle outside requested dates")
        if minute in seen:
            raise ValueError("duplicate archive candle minute")
        seen.add(minute)
        o, h, l, c = (_decimal(value) for value in row[1:5])
        if not l <= min(o, c) <= max(o, c) <= h < Decimal("1000000000000"):
            raise ValueError("invalid archive OHLC")
        volume = archive_count(row[5])
        oi = archive_count(row[6]) if len(row) == 7 else None
        if start_minute <= minute % 1440 <= end_minute:
            result.append((minute, o, h, l, c, volume, oi))
    return sorted(result, key=lambda row: row[0])
