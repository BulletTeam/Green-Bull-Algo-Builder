"""Upstox HTTP ক্লায়েন্ট। টোকেন কখনো ছাপা হয় না।"""
import datetime as dt
import time
from urllib.parse import quote, urlsplit
from hashlib import sha256

import requests

from config import TOKEN_FILE, V2, V3


class TokenError(Exception):
    """Configured provider token unavailable or rejected."""


class SpotFetchError(ValueError):
    """A provider failure is not an empty successful candle response."""


_session = None
_session_revision = None


def _session_obj():
    global _session,_session_revision
    from gb_backend.security.credential_vault import read_private
    try:
        token=read_private(TOKEN_FILE).decode("ascii").strip()
        if not 1<=len(token)<=16384 or any(not 33<=ord(x)<=126 for x in token):raise ValueError()
    except (OSError,ValueError):
        if _session is not None:_session.close()
        _session=None;_session_revision=None
        raise TokenError("Configured Upstox token unavailable") from None
    revision=sha256(token.encode()).digest()
    if _session is None or revision!=_session_revision:
        if _session is not None:_session.close()
        _session=requests.Session()
        _session.trust_env=False
        _session.headers.update({"Accept":"application/json","Authorization":"Bearer "+token})
        _session_revision=revision
    return _session


def get(url, *, session=None):
    """(status, json). 429 বা সার্ভার এরর হলে কয়েকবার আবার চেষ্টা করে।"""
    try:target=urlsplit(url)
    except (TypeError,ValueError):raise SpotFetchError("invalid provider URL") from None
    if target.scheme!="https" or target.netloc!="api.upstox.com" or target.fragment:
        raise SpotFetchError("invalid provider URL")
    s = _session_obj() if session is None else session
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


def fetch_spot_1m(key, d0, d1, *, check=lambda:None, request=None):
    """d0..d1 (date) এর ১-মিনিট ক্যান্ডেল, Upstox-এর কাঁচা সারি। 401 হলে TokenError।"""
    request = request or get
    q = quote(key, safe="")
    rows = []
    cur = d0
    while cur <= d1:
        check()
        nxt = min(cur + dt.timedelta(days=28 - 1), d1)
        url = "%s/%s/minutes/1/%s/%s" % (V3, q, nxt.isoformat(), cur.isoformat())
        status, body = request(url)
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
        global _session,_session_revision
        if _session is not None:_session.close()
        _session = None;_session_revision=None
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


def get_expiries(key, *, request=None):
    """এক্সপায়ারি তালিকা (date-এর sorted তালিকা)। ব্যর্থ হলে None।"""
    st, body = (request or get)("%s/expiries?instrument_key=%s" % (V2, quote(key, safe="")))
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


def get_contracts(key, expiry, *, request=None):
    """(status, কন্ট্র্যাক্টের তালিকা) — একটি এক্সপায়ারির সব CE/PE।"""
    url = "%s/option/contract?instrument_key=%s&expiry_date=%s" % (V2, quote(key, safe=""), expiry.isoformat())
    st, body = (request or get)(url)
    if st == 401:
        raise TokenError("401: টোকেন কাজ করছে না বা মেয়াদ শেষ")
    return _contract_result(st,body)


def fetch_option_1m(ikey, d0, d1, *, request=None):
    """একটি অপশন কন্ট্র্যাক্টের ১-মিনিট ক্যান্ডেল d0..d1। (সব ঠিক কি না, কাঁচা সারি)।"""
    q = quote(ikey, safe="")
    rows = []
    ok = True
    cur = d0
    while cur <= d1:
        nxt = min(cur + dt.timedelta(days=27), d1)     # একবারে সর্বোচ্চ ~১ মাস
        url = "%s/historical-candle/%s/1minute/%s/%s" % (V2, q, nxt.isoformat(), cur.isoformat())
        st, body = (request or get)(url)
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


def account_snapshot(session,owner,account_id,canonical,token,*,clock=None):
    """Read-only account-scoped books with independent profile recheck."""
    from uuid import UUID
    from gb_backend.brokers.common.native_execution import NativeExecution
    from kotak_readonly import request,NeoError
    if not isinstance(owner,UUID) or not isinstance(account_id,UUID):raise ValueError("invalid account scope")
    adapter=NativeExecution("upstox",session,canonical,token=token)
    adapter.verify()
    paths={"holdings":"/v2/portfolio/long-term-holdings","positions":"/v2/portfolio/short-term-positions",
           "orders":"/v2/order/book","trades":"/v2/order/trades/get-trades-for-day","limits":"/v2/user/get-funds-and-margin"}
    reports={};stopped=False
    identities={"holdings":("isin","instrument_token"),"positions":("instrument_token","product"),
                "orders":("order_id",),"trades":("trade_id",)}
    fields={"holdings":("isin","instrument_token","trading_symbol","quantity","average_price"),
            "positions":("instrument_token","trading_symbol","product","quantity"),
            "orders":("order_id","instrument_token","status","quantity","filled_quantity"),
            "trades":("trade_id","order_id","instrument_token","quantity","average_price")}
    from kotak_readonly import number,text_field
    for kind,path in paths.items():
        if stopped:
            reports[kind]=dict(state="unavailable",complete=False,data=None,reason="skipped_after_broker_failure")
            continue
        try:
            raw=request(session,"GET","https://api.upstox.com"+path,adapter.headers)
            if raw.get("status")!="success":raise NeoError("invalid_report")
            data=raw.get("data")
            if kind=="limits":
                if not isinstance(data,dict) or not data:raise NeoError("invalid_report")
                out={}
                for segment in ("equity","commodity"):
                    if segment not in data:continue
                    row=data[segment]
                    if not isinstance(row,dict) or row.get("available_margin") is None:raise NeoError("invalid_report")
                    out[segment]={k:number(row[k]) for k in ("available_margin","used_margin","payin_amount") if row.get(k) is not None}
                if not out:raise NeoError("invalid_report")
            else:
                if not isinstance(data,list) or len(data)>10000:raise NeoError("invalid_report")
                out=[];seen=set()
                for row in data:
                    if not isinstance(row,dict):raise NeoError("invalid_report")
                    if row.get("user_id",canonical)!=canonical:raise NeoError("account_mismatch")
                    item={}
                    for k in fields[kind]:
                        v=row.get(k)
                        item[k]=number(v,integer=k!="average_price",nonnegative=kind!="positions") if k in ("quantity","filled_quantity","average_price") else text_field(v)
                    key=tuple(item[k] for k in identities[kind])
                    if key in seen or kind=="orders" and item["filled_quantity"]>item["quantity"]:raise NeoError("invalid_report")
                    seen.add(key);out.append(item)
            reports[kind]=dict(state="observed",complete=True,data=out)
        except NeoError as e:
            if str(e)=="account_mismatch":raise
            stopped=str(e) in ("authentication_denied","rate_limited","transport_or_response_failure","response_timeout","broker_http_failure")
            reports[kind]=dict(state="unavailable",complete=False,data=None,reason=str(e) if stopped else "invalid_or_unavailable_report")
    adapter.verify()
    stamp=(clock or (lambda:dt.datetime.now(dt.timezone.utc)))()
    if not isinstance(stamp,dt.datetime) or stamp.utcoffset() is None:raise ValueError("invalid clock")
    return dict(provider="upstox",source="upstox_account_observation",account_id=str(account_id),
                account_ucc_matched=True,observed_at=stamp.isoformat(),reports=reports,
                complete=all(x["complete"] for x in reports.values()),atomic_snapshot=False,
                execution_eligible=False,live_orders_enabled=False)
