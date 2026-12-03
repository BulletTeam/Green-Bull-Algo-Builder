"""Nominal weekday cash/F&O observation window; not an exchange calendar."""
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))
MAX_MARKET_SECONDS = 22500


def market_window_seconds(now, expires_at):
    """Return a conservative whole-second budget or reject an unusable window."""
    if any(not isinstance(t, datetime) or t.utcoffset() is None for t in (now, expires_at)):
        raise ValueError('aware_timestamp_required')
    local = now.astimezone(IST)
    start = local.replace(hour=9, minute=15, second=0, microsecond=0)
    end = local.replace(hour=15, minute=30, second=0, microsecond=0)
    if local.weekday() >= 5 or not start <= local < end:
        raise ValueError('outside_nominal_market_window')
    seconds = int((min(end, expires_at) - local).total_seconds())
    if not 5 <= seconds <= MAX_MARKET_SECONDS:
        raise ValueError('market_window_too_short')
    return seconds
