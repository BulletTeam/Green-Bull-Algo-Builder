"""ফিউচারের ১-মিনিট ভলিউম (ও OI) নামিয়ে gb.db-র fvol টেবিলে রাখে।
স্পট ইনডেক্সে ভলিউম থাকে না, তাই ভলিউম-নির্ভর স্ট্র্যাটেজির জন্য নিকটতম মাসিক ফিউচারের ভলিউম ব্যবহার হয়।
প্রতিটি মাসিক এক্সপায়ারির কন্ট্র্যাক্ট ওই এক্সপায়ারির আগের এক্সপায়ারির পরদিন থেকে মেয়াদ পর্যন্ত দিনগুলো ঢাকে।

চালানো (backend ফোল্ডার থেকে):
  python futures.py            চারটাই
  python futures.py N50 BN     নির্দিষ্ট ইনডেক্স
সীমা: Upstox-এর মেয়াদ-শেষ API-তে শুধু শেষ হওয়া কন্ট্র্যাক্ট; চলমান মাসের ভলিউম মেয়াদ শেষের পর আসে।
"""
import datetime as dt
from decimal import Decimal, InvalidOperation
from math import isfinite
from zoneinfo import ZoneInfo
import sys
import time

from config import INSTR, OPT_START, SESSION_START, OPT_SESSION_END
from downloader import last_complete_day, minute_of
import store
import upstox


def monthly_expiries(xs):
    by = {}
    for d in xs:
        by[(d.year, d.month)] = max(by.get((d.year, d.month), d), d)
    return sorted(by.values())


IST = ZoneInfo("Asia/Kolkata")


def select_expired_contract(records, underlying, expiry):
    """Match the documented Upstox expired-future identity, never list order."""
    exchange = underlying.split("_", 1)[0]
    segment = exchange + "_FO"
    stamp = expiry.strftime("%d-%m-%Y")
    keys = set()
    for item in records:
        if not isinstance(item, dict) or item.get("underlying_key") != underlying:
            continue
        if (item.get("expiry") != expiry.isoformat() or item.get("instrument_type") != "FUT"
                or item.get("segment") != segment):
            continue
        native = item.get("instrument_key")
        parts = native.split("|") if isinstance(native, str) else []
        if len(parts) == 3 and parts[0] == segment and parts[1].isascii() and parts[1].isdigit() and parts[2] == stamp:
            keys.add(native)
    return next(iter(keys)) if len(keys) == 1 else None


def _count(value):
    if value is None:
        return None
    try:
        n = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid futures count") from exc
    if not n.is_finite() or not 0 <= n <= 2**63 - 1 or n != n.to_integral_value():
        raise ValueError("invalid futures count")
    return int(n)


def parse_futures_candles(raw, first=None, last=None):
    """Validate timestamped OHLC, volume and OI; missing counts stay unknown."""
    if not isinstance(raw, list) or len(raw) > 100000:
        raise ValueError("invalid or oversized futures candle page")
    out = {}
    for r in raw:
        if not isinstance(r, (list, tuple)) or len(r) not in (6, 7) or not isinstance(r[0], str):
            raise ValueError("invalid futures candle")
        ts = dt.datetime.fromisoformat(r[0])
        if ts.utcoffset() is None or ts.second or ts.microsecond:
            raise ValueError("invalid futures candle timestamp")
        local = ts.astimezone(IST)
        day = local.date()
        if (first is not None and day < first) or (last is not None and day > last):
            continue
        t = minute_of(local.isoformat())
        if not SESSION_START <= t % 1440 <= OPT_SESSION_END:
            continue
        try:
            if any(type(v) not in (str, int, float, Decimal) for v in r[1:5]):
                raise ValueError("invalid futures price")
            o,h,l,c = (float(v) for v in r[1:5])
        except (TypeError, OverflowError) as exc:
            raise ValueError("invalid futures price") from exc
        if not all(isfinite(v) and v > 0 for v in (o,h,l,c)) or not l <= min(o,c) <= max(o,c) <= h:
            raise ValueError("invalid futures OHLC")
        point = (t,o,h,l,c,_count(r[5]),_count(r[6]) if len(r) == 7 else None)
        if t in out and out[t] != point:
            raise ValueError("conflicting futures observations in same minute")
        out[t] = point
    return [out[t] for t in sorted(out)]


def keep_rows(raw):
    """The legacy fvol table is only a volume/OI proxy, not a contract archive."""
    return [(t,v,oi) for t,_,_,_,_,v,oi in parse_futures_candles(raw)]


def run(code):
    key = INSTR[code]["key"]
    xs = upstox.get_expiries(key)
    if xs is None:
        print("[%s] এক্সপায়ারি তালিকা আনা যায়নি" % code)
        return False
    start = dt.date.fromisoformat(OPT_START)
    last_day = last_complete_day()
    monthly = [m for m in monthly_expiries(xs) if m >= start]
    if not any(expiry <= last_day for expiry in monthly):
        print("[%s] source_empty: no completed monthly expiry" % code)
        return False
    c = store.conn()
    t0 = time.time()
    prev = start - dt.timedelta(days=1)
    total = 0
    failed = False
    try:
        for n, ex in enumerate(monthly, 1):
            d0, d1 = prev + dt.timedelta(days=1), min(ex, last_day)
            prev = ex
            if ex > last_day:
                print("[%s] %d/%d %s: মেয়াদ শেষ হয়নি — বাদ (শেষ হলে আসবে)" % (code, n, len(monthly), ex))
                continue
            if store.fut_is_done(c, code, ex.isoformat()):
                continue
            st, cons = upstox.get_futures(key, ex)
            contract = select_expired_contract(cons,key,ex) if st == 200 else None
            if contract is None:
                failed = True
                print("[%s] %s: source_unavailable (future identity unverified, status %s)" % (code, ex, st))
                continue
            ok, raw = upstox.fetch_option_1m(contract,d0,d1)
            if not ok:
                failed = True
                print("[%s] %s: source_unavailable (partial provider response)" % (code,ex))
                continue
            try:
                observations = parse_futures_candles(raw,d0,d1)
            except (TypeError, ValueError) as exc:
                failed = True
                print("[%s] %s: invalid_source (%s)" % (code,ex,type(exc).__name__))
                continue
            rows = [(t,v,oi) for t,_,_,_,_,v,oi in observations if v is not None or oi is not None]
            if not rows:
                failed = True
                print("[%s] %s: source_empty (no observed volume or OI)" % (code,ex))
                continue
            store.fut_save(c,code,ex.isoformat(),rows,True)
            total += len(rows)
            print("[%s] %d/%d %s: %d proxy rows | %.0f min" % (code,n,len(monthly),ex,len(rows),(time.time()-t0)/60))
    finally:
        c.close()
    print("[%s] legacy_proxy_only: %d rows; exact contract OHLC not retained" % (code,total))
    return not failed


def main():
    codes = [a.upper() for a in sys.argv[1:]] or list(INSTR)
    for code in codes:
        if code not in INSTR:
            sys.exit("অজানা ইনডেক্স: %s (বেছে নিন: %s)" % (code, ", ".join(INSTR)))
    try:
        statuses = [run(code) for code in codes]
        return 0 if all(statuses) else 1
    except upstox.TokenError as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        print("\nবন্ধ করা হলো। আবার চালালে বাকিটা চলবে।")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
