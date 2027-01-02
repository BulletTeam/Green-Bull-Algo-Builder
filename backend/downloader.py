"""১-মিনিট স্পট ডেটা নামিয়ে SQLite-এ রাখে।

চালানো (Termux-এ, backend ফোল্ডার থেকে):
  python downloader.py            সব ইনডেক্স, শুধু নতুন দিন যোগ হয়
  python downloader.py BN         একটি ইনডেক্স
  python downloader.py --since 2026-08-01     ওই দিন থেকে আবার নামায় (সব ইনডেক্স)
"""
import datetime as dt
from dataclasses import dataclass
from typing import Callable
import sys

from config import HOME, INSTR, START_DAY, SESSION_START, SESSION_END, CLOSE_AFTER
import store
import upstox

EPOCH = dt.datetime(1970, 1, 1)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def last_complete_day():
    now = dt.datetime.now(IST)
    if now.strftime("%H:%M") >= CLOSE_AFTER:
        return now.date()
    return now.date() - dt.timedelta(days=1)


def minute_of(ts):
    """'2024-01-02T09:15:00+05:30' -> IST মিনিট (epoch থেকে)। ওই সময়টা IST-এর ঘড়ির মান।"""
    d = dt.datetime.strptime(ts[:16], "%Y-%m-%dT%H:%M")
    return int((d - EPOCH).total_seconds() // 60)


def to_rows(candles):
    """Upstox সারি -> (t, o, h, l, c, v); শুধু সেশনের সময় রাখে। ক্রম নিয়ে চিন্তা নেই, SQLite নিজে ঠিক করে।"""
    out = []
    for r in candles:
        try:
            t = minute_of(r[0])
        except (ValueError, TypeError, IndexError):
            continue
        mod = t % 1440
        if not (SESSION_START <= mod <= SESSION_END):
            continue
        out.append((t, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])))
    return out


def update_legacy_spot(code, since=None):
    """একটি ইনডেক্সের স্পট ১-মিনিট আপডেট করে। ফেরত দেয় একটি বাংলা লাইন।
    since (date) দিলে ওই দিন থেকে আবার নামায় (পুরনো ডেটা শুধরাতে)।"""
    info = INSTR[code]
    c = store.conn()
    try:
        last = store.last_minute(c, code)
        if since is not None:
            start = since
        elif last is not None:
            start = (EPOCH + dt.timedelta(minutes=last)).date()   # শেষ দিনটা আবার, অসম্পূর্ণ দিন পূর্ণ হতে
        else:
            start = dt.date.fromisoformat(START_DAY)
        end = last_complete_day()
        if start > end:
            msg = "আপ-টু-ডেট (শেষ দিন %s)" % start
            store.log(c, code, "spot", True, msg)
            return msg

        raw = upstox.fetch_spot_1m(info["key"], start, end)
        rows = to_rows(raw)
        if not rows:
            msg = "নতুন কোনো ডেটা আসেনি (ছুটি বা ডেটা নেই)"
            store.log(c, code, "spot", True, msg)
            return msg

        store.upsert(c, code, rows)
        s = store.summary(c, code)
        msg = "%d বার যোগ/আপডেট | মোট %d বার, %d দিন, %s → %s | OHLC ভুল %d, অসম্পূর্ণ দিন %d" % (
            len(rows), s["bars"], s["days"], s["first_day"], s["last_day"], s["bad_ohlc"], s["short_days"])
        store.log(c, code, "spot", True, msg)
        return msg
    except upstox.TokenError as e:
        store.log(c, code, "spot", False, type(e).__name__)
        raise
    except Exception as e:
        store.log(c, code, "spot", False, type(e).__name__)
        raise
    finally:
        c.close()



def acquire_spot(code,*,pool,first,reserve_bytes=1_000_000_000,volumes=(),since=None,max_windows=12,fetch=None,guard=None):
    """Existing Upstox acquisition, with durable bounded PostgreSQL progress."""
    from gb_backend.database import pg_index_minutes as pg
    from gb_backend.reliability.guardian import ingestion_guard
    if code not in INSTR or type(max_windows) is not int or not 1<=max_windows<=64:
        raise ValueError("invalid spot acquisition scope")
    fetch=fetch or upstox.fetch_spot_1m
    today=dt.datetime.now(IST).date()
    first=max(dt.date.fromisoformat(first),pg.UPSTOX_FIRST)
    if first>=today:raise ValueError("no completed provider window")
    if since is not None and not first<=since<today:raise ValueError("invalid manual acquisition start")
    def check():
        reason=guard() if guard is not None else ingestion_guard(HOME,reserve_bytes,volumes=volumes)
        if reason:raise InterruptedError(reason)
    def run_window(a,b,repair):
        started=dt.datetime.now(dt.timezone.utc);a,b=a.isoformat(),b.isoformat();count=0;digest=None
        def receipt(state,error=None):
            pg.record_spot_attempt(pool,code,a,b,repair,started,state,count,digest,error)
        try:
            check()
            raw=fetch(INSTR[code]["key"],dt.date.fromisoformat(a),dt.date.fromisoformat(b),check=check)
            plan=pg.provider_plan(code,a,b,raw)
            check()
            if not plan['rows']:
                receipt('source_empty');return 0
            digest=pg.report(plan)['sha256']
            result=pg.apply_plan(pool,plan,digest,check=check)
            count=result['observations']
            error=result.get('error_code')
            if error is None:
                if result['calendar_unknown']:error='calendar_unavailable'
                elif result['outside_reviewed_session']:error='outside_reviewed_session'
            receipt(result['state'],error);return count
        except InterruptedError as exc:
            receipt('low_storage' if str(exc)=='low_storage' else 'paused');raise
        except Exception as exc:
            receipt('failed',type(exc).__name__[:80]);raise
    state=pg.spot_acquisition_state(pool,code,first,today)
    start=since if since is not None else state['last']+dt.timedelta(days=1) if state['last'] else first
    count=windows=0;last=today-dt.timedelta(days=1)
    while start<=last and windows<max_windows:
        end=min(last,start+dt.timedelta(days=27))
        count+=run_window(start,end,False);windows+=1;start=end+dt.timedelta(days=1)
    # Missing reviewed minutes are retried even if ordinary history has reached yesterday.
    if since is None:
        state=pg.spot_acquisition_state(pool,code,first,today)
        if state['repair'] is not None:
            count+=run_window(state['repair'],state['repair'],True);windows+=1
    return dict(source=pg.UPSTOX_SOURCE,observations=count,windows=windows,coverage_verified=False,
                next_day=start.isoformat() if start<=last else None)


@dataclass(frozen=True)
class SharedSpotRepairGrant:
    """Trusted server-only authorization supplied by the licensed shared data runtime.

    This is an integration contract, not a credential or a production factory.
    Only a trusted shared provider adapter may supply it. Its metered_get must
    debit the actual shared request budget before a single HTTP attempt; no
    owner-private provider session or default get() is accepted here.
    """
    provider: str
    principal_kind: str
    principal_sha256: str
    scope_sha256: str
    metered_get: Callable
    current: Callable


def spot_repair_scope_sha256(request,review):
    from hashlib import sha256
    import json
    return sha256(json.dumps(dict(request=request,review=review),sort_keys=True,
                            separators=(",",":"),allow_nan=False).encode()).hexdigest()


def repair_spot_day(code,day,*,pool,guard,shared_authority=None):
    """One explicit reviewed partial central day; never a private or legacy fallback.

    The server-owned shared_authority context manager is deliberately mandatory
    for fetching. No scheduler/CLI is wired until a licensed shared principal,
    its real budget and revalidation adapter are configured.
    """
    from gb_backend.database import pg_index_minutes as pg
    from copy import deepcopy
    import re
    if not callable(guard):raise ValueError("storage/pause guard required")
    if code not in pg.INSTRUMENTS or type(day) is not dt.date or pool.service!="ingest":
        raise ValueError("invalid central spot repair scope")
    label=day.isoformat()
    request=pg.spot_request(code,label,label)
    pg.validate_spot_scope(code,label,label,request)
    blocked=dict(state="shared_upstox_budget_unavailable",inserted_minutes=0,coverage_verified=False)
    if shared_authority is None:return blocked
    if not callable(shared_authority):raise ValueError("trusted shared authorization required")

    def check_guard():
        reason=guard()
        if reason:raise InterruptedError(reason)

    check_guard()
    preflight=pg.spot_repair_preflight(pool,code,label)
    if preflight["state"]!="partial":
        return dict(state=preflight["state"],inserted_minutes=0,coverage_verified=False,
                    expected_minutes=preflight["expected_minutes"],overlap_minutes=preflight["existing_minutes"])
    review=preflight["review"]
    scope_sha=spot_repair_scope_sha256(request,review)
    check_guard()
    # Neither a private account binding nor the old global Upstox request
    # function is a shared authority. A production adapter is not invented.
    with shared_authority(deepcopy(request),deepcopy(review)) as grant:
        if (type(grant) is not SharedSpotRepairGrant or grant.provider!="upstox"
                or grant.principal_kind!="licensed_shared_market_data"
                or not isinstance(grant.principal_sha256,str)
                or not re.fullmatch("[0-9a-f]{64}",grant.principal_sha256)
                or grant.principal_sha256=="0"*64 or grant.scope_sha256!=scope_sha
                or not callable(grant.metered_get) or grant.metered_get is upstox.get
                or not callable(grant.current)):
            return blocked
        def check():
            check_guard()
            if grant.current() is not True:raise InterruptedError("shared_upstox_budget_unavailable")
        # The exact one-day request can spend at most one budgeted candle
        # request; neither redirects nor retry attempts are delegated here.
        from urllib.parse import quote
        expected_url="%s/%s/minutes/1/%s/%s" % (upstox.V3,quote(request["instrument_key"],safe=""),label,label)
        requested=False
        def metered_request(url):
            nonlocal requested
            check()
            if requested or url!=expected_url:raise ValueError("spot repair request scope changed")
            requested=True
            return grant.metered_get(url)
        check()
        raw=upstox.fetch_spot_1m(request["instrument_key"],day,day,check=check,request=metered_request)
        plan=pg.provider_plan(code,label,label,raw)
        if not plan["rows"]:return dict(state="source_empty",inserted_minutes=0,coverage_verified=False)
        check()
        result=pg.apply_plan(pool,plan,pg.report(plan)["sha256"],check=check,repair_review=review)
    return dict(result,coverage_verified=False)


def update_spot(code,since=None):
    from equity_ingest import configured_price_runtime
    with configured_price_runtime(HOME,lanes=("index_minute",),include_first=True) as runtime:
        if not runtime:return update_legacy_spot(code,since)
        r=acquire_spot(code,since=since,**runtime)
        return ("PostgreSQL %s: %d observed bars in %d attempted windows; next: %s; coverage not certified" %
                (r['source'],r['observations'],r['windows'],r['next_day'] or 'incremental/repair'))


def recover_current_minutes(pool, *, guard=lambda:None, clock=lambda:dt.datetime.now(dt.timezone.utc)):
    """Use the canonical repair queue and current-day provider endpoint."""
    from gap_recovery import recover_live_once
    from options import fetch_current_option_minutes
    return recover_live_once(pool,'upstox',upstox.fetch_intraday_1m,option_fetch=fetch_current_option_minutes,guard=guard,clock=clock)


def guardian_recover_current_minutes(pool, identity, *, guard, clock=lambda:dt.datetime.now(dt.timezone.utc),
                                     fetch=None, option_fetch=None):
    """Fixed Upstox current-day queue, server-operator invocation only.

    The identity role can read the owner-enabled playbook, but no private
    account data enters the acquisition adapter. Market ingest writes are
    limited to the canonical mapped minute lease/receipt.
    """
    from gap_recovery import recover_live_once
    from options import fetch_current_option_minutes
    from gb_backend.reliability.playbooks import missing_data_permission
    if ((fetch is not None and not callable(fetch)) or (option_fetch is not None and not callable(option_fetch))
            or not callable(guard) or not callable(clock)):
        raise ValueError("invalid Guardian repair adapter")
    return recover_live_once(pool,'upstox',upstox.fetch_intraday_1m if fetch is None else fetch,
        option_fetch=fetch_current_option_minutes if option_fetch is None else option_fetch,guard=guard,clock=clock,
        permission=lambda:missing_data_permission(identity))


def main():
    args = sys.argv[1:]
    since = None
    if "--since" in args:
        i = args.index("--since")
        if i + 1 >= len(args):
            sys.exit("--since এর পরে তারিখ দিন, যেমন --since 2026-08-01")
        since = dt.date.fromisoformat(args[i + 1])
        args = args[:i] + args[i + 2:]
    codes = list(INSTR) if not args else [a.upper() for a in args]
    for code in codes:
        if code not in INSTR:
            sys.exit("অজানা ইনডেক্স: %s (বেছে নিন: %s)" % (code, ", ".join(INSTR)))
    failed=False
    for code in codes:
        print("[%s] %s" % (code, INSTR[code]["name"]))
        try:
            print("  ", update_spot(code, since))
        except InterruptedError:
            return 3
        except upstox.TokenError:
            return 2
        except Exception as e:
            print("   ত্রুটি:", type(e).__name__);failed=True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
