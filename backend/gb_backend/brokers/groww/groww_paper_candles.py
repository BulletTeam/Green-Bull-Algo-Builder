"""Read-only Groww completed-minute candle probe; not a strategy feed."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re

IST = timezone(timedelta(hours=5, minutes=30))
EPOCH = datetime(1970, 1, 1)


def bounds(now):
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError('aware_clock_required')
    local = now.astimezone(IST).replace(tzinfo=None)
    start = local.replace(hour=9, minute=15, second=0, microsecond=0)
    end = min(local.replace(second=0, microsecond=0), start + timedelta(minutes=375))
    if local.weekday() >= 5 or end <= start:
        raise ValueError('no_completed_nominal_session_minute')
    return start, end


def normalize(body, start, end, *, segment, include_oi=False):
    if segment not in ('CASH', 'FNO') or type(include_oi) is not bool:
        raise ValueError('invalid_segment_or_oi_scope')
    if (not isinstance(start,datetime) or not isinstance(end,datetime) or
            start.tzinfo is not None or end.tzinfo is not None or
            start.second or start.microsecond or end.second or end.microsecond or
            start.date()!=end.date() or start.weekday()>=5 or
            not start.replace(hour=9,minute=15)<=start<end<=start.replace(hour=15,minute=30)):
        raise ValueError('invalid_completed_candle_window')
    if not isinstance(body, dict) or type(body.get('interval_in_minutes')) is not int or body['interval_in_minutes'] != 1:
        raise ValueError('unexpected_candle_interval')
    rows = body.get('candles')
    expected = (end-start) // timedelta(minutes=1)
    if not isinstance(rows, list) or len(rows) > expected+1:
        raise ValueError('invalid_candle_rows')
    result = []
    previous = None
    for row in rows:
        if not isinstance(row, list) or len(row) not in (6, 7) or not isinstance(row[0], str):
            raise ValueError('invalid_candle_row')
        try:
            stamp = datetime.fromisoformat(row[0])
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone(IST).replace(tzinfo=None)
        except (ValueError, OverflowError):
            raise ValueError('invalid_candle_timestamp') from None
        if stamp.second or stamp.microsecond or not start <= stamp <= end or (previous is not None and stamp <= previous):
            raise ValueError('unexpected_candle_timestamp')
        previous = stamp
        if any(type(x) not in (int, float) for x in row[1:5]):
            raise ValueError('invalid_ohlc')
        o, h, l, c = (Decimal(str(x)) for x in row[1:5])
        if any(not x.is_finite() or not 0 < x <= Decimal('1e12') for x in (o,h,l,c)) or not l <= min(o,c) <= max(o,c) <= h:
            raise ValueError('invalid_ohlc')
        volume = row[5]
        if volume is None and segment == 'CASH':
            pass  # Index volume may be unavailable; never invent zero.
        elif type(volume) is not int or not 0 <= volume <= 10**15:
            raise ValueError('invalid_volume')
        if stamp == end:
            continue  # API may include the requested boundary candle; not completed.
        minute = (stamp - EPOCH) // timedelta(minutes=1)
        normalized=(minute, float(o), float(h), float(l), float(c), volume)
        if include_oi:
            # Groww historical/backtesting candle column seven is FNO open
            # interest; six-column or null observations stay unavailable.
            oi=row[6] if len(row)==7 and segment=='FNO' else None
            if oi is not None and (type(oi) is not int or not 0<=oi<=10**15):
                raise ValueError('invalid_open_interest')
            normalized=(*normalized,oi)
        result.append(normalized)
    return {'rows': result, 'expected_minutes': expected, 'missing_minutes': expected-len(result),
            'execution_eligible': False, 'continuity_verified': False}


def fetch(session, token, ucc, *, exchange, segment, groww_symbol, now):
    """Standalone probe: always authenticate the exact account before reading."""
    from groww_sdk_probe import verify_account
    # Validate request locally before any broker I/O.
    _request_bounds(exchange,segment,groww_symbol,now)
    token = verify_account(session, token, ucc)
    return _fetch_verified(session, token, exchange=exchange, segment=segment,
                           groww_symbol=groww_symbol, now=now)


def _request_bounds(exchange,segment,groww_symbol,now):
    if exchange not in ('NSE','BSE') or segment not in ('CASH','FNO') or not isinstance(groww_symbol,str) or not re.fullmatch(exchange+r'-[A-Za-z0-9&._-]{1,120}',groww_symbol):
        raise ValueError('invalid_instrument')
    return bounds(now)


def _fetch_verified(session, token, *, exchange, segment, groww_symbol, now, include_oi=False):
    """Internal transport only; caller must establish the account for this sample."""
    from groww_readonly import payload
    start,end = _request_bounds(exchange,segment,groww_symbol,now)
    headers = {'Authorization':'Bearer '+token, 'Accept':'application/json', 'X-API-VERSION':'1.0'}
    data = payload(session, headers, '/historical/candles', {
        'exchange':exchange,'segment':segment,'groww_symbol':groww_symbol,
        'start_time':start.strftime('%Y-%m-%d %H:%M:%S'),
        'end_time':end.strftime('%Y-%m-%d %H:%M:%S'),'candle_interval':'1minute'})
    return normalize(data,start,end,segment=segment,include_oi=include_oi)
