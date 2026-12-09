"""Upstox HTTP ক্লায়েন্ট। টোকেন কখনো ছাপা হয় না।"""
import datetime as dt
import time
from urllib.parse import quote

import requests

from config import TOKEN_FILE, V2, V3


class TokenError(Exception):
    """Configured provider token unavailable or rejected."""


class SpotFetchError(ValueError):
    """A provider failure is not an empty successful candle response."""


_session = None


def _session_obj():
    global _session
    if _session is None:
        if not TOKEN_FILE.exists():
            raise TokenError("টোকেন ফাইল নেই: %s" % TOKEN_FILE)
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if not token:
            raise TokenError("টোকেন ফাইল খালি")
        _session = requests.Session()
        _session.headers.update({"Accept": "application/json", "Authorization": "Bearer " + token})
    return _session


def get(url):
    """(status, json). 429 বা সার্ভার এরর হলে কয়েকবার আবার চেষ্টা করে।"""
    s = _session_obj()
    for attempt in range(5):
        try:
            r = s.get(url, timeout=40, allow_redirects=False)
        except requests.RequestException:
            time.sleep(3)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(3 * (attempt + 1))
            continue
        try:
            body = r.json()
        except ValueError:
            body = {}
        time.sleep(0.5)
        return r.status_code, body
    return 0, {}


def fetch_spot_1m(key, d0, d1, *, check=lambda:None):
    """d0..d1 (date) এর ১-মিনিট ক্যান্ডেল, Upstox-এর কাঁচা সারি। 401 হলে TokenError।"""
    q = quote(key, safe="")
    rows = []
    cur = d0
    while cur <= d1:
        check()
        nxt = min(cur + dt.timedelta(days=28 - 1), d1)
        url = "%s/%s/minutes/1/%s/%s" % (V3, q, nxt.isoformat(), cur.isoformat())
        status, body = get(url)
        if status == 401:
            raise TokenError("401: টোকেন কাজ করছে না বা মেয়াদ শেষ")
        if status != 200:
            raise SpotFetchError("historical candle request failed")
        data = body.get("data") if isinstance(body, dict) else None
        if (not isinstance(data,dict) or not isinstance(data.get("candles"),list) or body.get("status")!="success"):
            raise SpotFetchError("invalid historical candle response")
        if isinstance(data, dict):
            rows += data.get("candles", []) or []
        cur = nxt + dt.timedelta(days=1)
    check()
    return rows



class IntradayRateLimit(SpotFetchError):
    rate_limited = True


class IntradayUnavailable(SpotFetchError):
    source_unavailable = True


def fetch_intraday_1m(key, day, *, request=None, now=None):
    """Current IST session only; the caller validates closed requested minutes.

    One bounded HTTP attempt; retry/backoff is owned by the durable repair queue.
    Do not silently convert transport/auth failures into empty candles.
    """
    import re
    from decimal import Decimal
    from zoneinfo import ZoneInfo
    ist = ZoneInfo('Asia/Kolkata')
    now = now or dt.datetime.now(ist)
    if not isinstance(now,dt.datetime) or now.utcoffset() is None or type(day) is not dt.date or day != now.astimezone(ist).date():
        raise ValueError('intraday request must target the current IST day')
    if not isinstance(key,str) or not re.fullmatch(r'(?:NSE|BSE)_(?:EQ|FO|INDEX)\|[^|\r\n]{1,128}',key):
        raise ValueError('invalid instrument key')
    url = 'https://api.upstox.com/v3/historical-candle/intraday/'+quote(key,safe='')+'/minutes/1'
    request = request or _session_obj().get
    try:
        response = request(url,timeout=(3,8),allow_redirects=False)
    except requests.RequestException:
        raise SpotFetchError('intraday transport failed') from None
    if response.status_code == 429:
        raise IntradayRateLimit('intraday rate limited')
    if response.status_code in (401,403):
        global _session
        _session = None
        raise IntradayUnavailable('intraday authorization unavailable')
    if response.status_code != 200:
        raise SpotFetchError('intraday request failed')
    try:
        body = response.json(parse_float=Decimal)
    except ValueError:
        raise SpotFetchError('invalid intraday JSON') from None
    data = body.get('data') if isinstance(body,dict) and body.get('status')=='success' else None
    rows = data.get('candles') if isinstance(data,dict) else None
    if not isinstance(rows,list) or len(rows)>1440 or any(not isinstance(row,list) or len(row) not in (6,7) for row in rows):
        raise SpotFetchError('invalid intraday candles')
    return rows


def _list(body):
    if not isinstance(body,dict) or body.get('status')!='success':return None
    data=body.get('data')
    return data if isinstance(data,list) else None


def _contract_result(status,body):
    if status!=200:return status,[]
    rows=_list(body)
    if rows is None or any(not isinstance(r,dict) for r in rows):return 0,[]
    return status,rows


def get_expiries(key):
    """এক্সপায়ারি তালিকা (date-এর sorted তালিকা)। ব্যর্থ হলে None।"""
    st, body = get("%s/expiries?instrument_key=%s" % (V2, quote(key, safe="")))
    if st == 401:
        raise TokenError("401: টোকেন কাজ করছে না বা মেয়াদ শেষ")
    if st != 200:
        return None
    rows=_list(body)
    if rows is None:return None
    out=set()
    for x in rows:
        if not isinstance(x,str):return None
        try:
            day=dt.date.fromisoformat(x)
        except ValueError:return None
        if day.isoformat()!=x:return None
        out.add(day)
    return sorted(out)


def get_contracts(key, expiry):
    """(status, কন্ট্র্যাক্টের তালিকা) — একটি এক্সপায়ারির সব CE/PE।"""
    url = "%s/option/contract?instrument_key=%s&expiry_date=%s" % (V2, quote(key, safe=""), expiry.isoformat())
    st, body = get(url)
    if st == 401:
        raise TokenError("401: টোকেন কাজ করছে না বা মেয়াদ শেষ")
    return _contract_result(st,body)


def fetch_option_1m(ikey, d0, d1):
    """একটি অপশন কন্ট্র্যাক্টের ১-মিনিট ক্যান্ডেল d0..d1। (সব ঠিক কি না, কাঁচা সারি)।"""
    q = quote(ikey, safe="")
    rows = []
    ok = True
    cur = d0
    while cur <= d1:
        nxt = min(cur + dt.timedelta(days=27), d1)     # একবারে সর্বোচ্চ ~১ মাস
        url = "%s/historical-candle/%s/1minute/%s/%s" % (V2, q, nxt.isoformat(), cur.isoformat())
        st, body = get(url)
        if st == 401:
            raise TokenError("401: টোকেন কাজ করছে না বা মেয়াদ শেষ")
        data=body.get('data') if isinstance(body,dict) else None
        candles=data.get('candles') if isinstance(data,dict) else None
        if (st!=200 or not isinstance(body,dict) or body.get('status')!='success'
                or not isinstance(candles,list) or any(not isinstance(row,list) or len(row)<6 for row in candles)):
            ok=False
        else:
            # Retain only successful windows. Failed or malformed responses
            # must not certify an empty archive or contaminate partial data.
            rows.extend(candles)
        cur = nxt + dt.timedelta(days=1)
    return ok, rows


def get_futures(key, expiry):
    """(status, ফিউচার কন্ট্র্যাক্টের তালিকা) — একটি মাসিক এক্সপায়ারির।"""
    url = "%s/future/contract?instrument_key=%s&expiry_date=%s" % (V2, quote(key, safe=""), expiry.isoformat())
    st, body = get(url)
    if st == 401:
        raise TokenError("401: টোকেন কাজ করছে না বা মেয়াদ শেষ")
    return _contract_result(st,body)
