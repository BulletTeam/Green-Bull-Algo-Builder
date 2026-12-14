"""Read-only Bank Nifty expired-premium confirmation, with no account or archive writes."""
from datetime import date, datetime, time
from urllib.parse import quote
from zoneinfo import ZoneInfo
import re

from kotak_readonly import NeoError, number, request, secret

_BASE = "https://api.upstox.com/v2/expired-instruments"
_INDEX = "NSE_INDEX|Nifty Bank"
_IST = ZoneInfo("Asia/Kolkata")
# NSE F&O bhavcopy, 29-Dec-2022, confirms this exact traded contract.
_OLD_EXPIRY = date(2022, 12, 29)
_OLD_STRIKE = 43000
_ERROR = {"authentication_denied": "access_rejected", "rate_limited": "rate_limited"}


def _get(session, headers, path, **kwargs):
    doc = request(session, "GET", _BASE + path, headers, **kwargs)
    if doc.get("status") != "success":
        raise NeoError("unverified")
    return doc.get("data")


def _recent_expiry(values, today):
    if not isinstance(values, list) or len(values) > 256:
        raise NeoError("unverified")
    try:
        if any(not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) for value in values):
            raise ValueError
        dates = [date.fromisoformat(value) for value in values]
    except ValueError:
        raise NeoError("unverified") from None
    return max((day for day in dates if 0 < (today - day).days <= 185), default=None)


def _call_contract(rows, day, strike):
    if not isinstance(rows, list) or len(rows) > 10000:
        raise NeoError("unverified")
    by_strike = {}
    for row in rows:
        if not isinstance(row, dict):
            raise NeoError("unverified")
        if (row.get("underlying_key"), row.get("expiry"), row.get("instrument_type")) != (_INDEX, day.isoformat(), "CE"):
            continue
        key = row.get("instrument_key")
        if (not isinstance(key, str) or not re.fullmatch(r"NSE_FO\|[0-9]{1,12}\|[0-9]{2}-[0-9]{2}-[0-9]{4}", key)
                or key.rsplit("|", 1)[1] != day.strftime("%d-%m-%Y")):
            continue
        try:
            value = number(row.get("strike_price"), integer=True, nonnegative=True)
        except NeoError:
            continue
        if value > 0 and (strike is None or value == strike):
            by_strike.setdefault(value, set()).add(key)
    keys = [value for value in sorted(by_strike) if len(by_strike[value]) == 1]
    if not keys:
        return None
    value = keys[len(keys) // 2]
    return value, next(iter(by_strike[value]))


def _candle_count(data, day):
    rows = data.get("candles") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) > 375:
        raise NeoError("unverified")
    minutes = set()
    for row in rows:
        if (not isinstance(row, list) or len(row) != 7 or not isinstance(row[0], str)
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00[+-][0-9]{2}:[0-9]{2}", row[0])):
            raise NeoError("unverified")
        try:
            stamp = datetime.fromisoformat(row[0]).astimezone(_IST)
        except ValueError:
            raise NeoError("unverified") from None
        minute = stamp.time()
        # Expiring NSE index contracts trade only in the regular expiry session here.
        if stamp.date() != day or not time(9, 15) <= minute < time(15, 30) or minute in minutes:
            raise NeoError("unverified")
        op, hi, lo, close = (float(number(value, nonnegative=True)) for value in row[1:5])
        if not 0 < lo <= min(op, close) <= max(op, close) <= hi:
            raise NeoError("unverified")
        number(row[5], integer=True, nonnegative=True)
        number(row[6], integer=True, nonnegative=True)
        minutes.add(minute)
    return len(minutes)


def _sample(session, headers, day, strike=None):
    result = {"date": day.isoformat()}
    try:
        rows = _get(session, headers, "/option/contract", params={"instrument_key": _INDEX, "expiry_date": day.isoformat()})
        choice = _call_contract(rows, day, strike)
        if not choice:
            return dict(result, state="contract_not_returned")
        chosen, key = choice
    except NeoError as exc:
        return dict(result, state=_ERROR.get(str(exc), "contract_unverified"))
    try:
        bars = _get(session, headers, "/historical-candle/" + quote(key, safe="") + "/1minute/" + day.isoformat() + "/" + day.isoformat())
        count = _candle_count(bars, day)
    except NeoError as exc:
        return dict(result, strike=chosen, state=_ERROR.get(str(exc), "candles_unverified"))
    return dict(result, strike=chosen, count=count, state="verified" if count else "no_candles")


def upstox_expired_samples(token, *, today=None):
    """Fetch up to five fixed-host GETs; return only status, date, strike and count."""
    import requests

    value = secret(token)
    headers = {"Accept": "application/json", "Authorization": "Bearer " + value}
    today = today or datetime.now(_IST).date()
    with requests.Session() as session:
        session.trust_env = False
        try:
            expiry = _recent_expiry(_get(session, headers, "/expiries", params={"instrument_key": _INDEX}), today)
        except NeoError as exc:
            return {"recent": {"state": _ERROR.get(str(exc), "expiry_unverified")}, "archive": {"state": "not_checked"}}
        recent = _sample(session, headers, expiry) if expiry else {"state": "no_recent_expiry"}
        # Avoid unnecessary requests when the provider has just denied/token-throttled the probe.
        old = {"state": "not_checked"} if recent["state"] in _ERROR.values() else _sample(session, headers, _OLD_EXPIRY, _OLD_STRIKE)
        return {"recent": recent, "archive": old}
