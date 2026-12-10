"""Persistent NSE/Yahoo equity ingestion. Run separately from the legacy builder.
Data and credentials remain in GB_HOME. No synthetic data is stored.
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import sqlite3
import time
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
NSE_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
HOME = Path(os.environ.get("GB_HOME", str(Path.home() / "greenbull-data")))
SCHEMA = """
CREATE TABLE IF NOT EXISTS universe (
 isin TEXT PRIMARY KEY, symbol TEXT NOT NULL, name TEXT, series TEXT,
 listed_on TEXT, active INTEGER NOT NULL, seen_at TEXT NOT NULL, raw_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS universe_history (
 isin TEXT NOT NULL, observed_on TEXT NOT NULL, symbol TEXT NOT NULL,
 series TEXT, active INTEGER NOT NULL, PRIMARY KEY(isin,observed_on)
);
CREATE TABLE IF NOT EXISTS daily_bars (
 isin TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL,
 open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
 volume REAL, adjusted_close REAL, dividend REAL, split REAL,
 fetched_at TEXT NOT NULL, PRIMARY KEY(isin,day,source)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS daily_price_basis (
 isin TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL CHECK(source='yahoo'),
 fetched_at TEXT NOT NULL, basis TEXT NOT NULL CHECK(basis='auto_adjust_false'),
 PRIMARY KEY(isin,day,source)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS daily_fetch_requests (
 isin TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL CHECK(source='yahoo'),
 fetched_at TEXT NOT NULL, request_json TEXT NOT NULL,
 PRIMARY KEY(isin,day,source,fetched_at)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS snapshots (
 isin TEXT NOT NULL, dataset TEXT NOT NULL, observed_on TEXT NOT NULL,
 source TEXT NOT NULL, payload TEXT NOT NULL, fetched_at TEXT NOT NULL,
 PRIMARY KEY(isin,dataset,observed_on,source)
);
CREATE TABLE IF NOT EXISTS sync_state (
 isin TEXT NOT NULL, dataset TEXT NOT NULL, last_success TEXT, last_attempt TEXT,
 status TEXT NOT NULL, detail TEXT, PRIMARY KEY(isin,dataset)
);
"""
DATASETS = (
    "info", "income_stmt", "quarterly_income_stmt", "balance_sheet",
    "quarterly_balance_sheet", "cashflow", "quarterly_cashflow",
    "major_holders", "institutional_holders", "mutualfund_holders",
    "insider_transactions", "insider_purchases", "insider_roster_holders",
    "earnings_history", "earnings_estimate", "revenue_estimate",
    "recommendations", "upgrades_downgrades", "calendar",
)

def now():
    return dt.datetime.now(IST).isoformat(timespec="seconds")

def connect():
    HOME.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(HOME / "gb_equity.db", timeout=60)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=60000")
    c.executescript(SCHEMA)
    return c

def refresh_universe(c, *, pool=None):
    import requests
    from hashlib import sha256
    from gb_backend.database.reference_plans import universe_row
    r = requests.get(NSE_URL, headers={"User-Agent": "GreenBull/1.0",
                    "Accept-Encoding": "identity"}, timeout=45)
    r.raise_for_status()
    payload = r.content
    length = r.headers.get("Content-Length")
    if (length is not None and r.headers.get("Content-Encoding", "identity").lower() == "identity"
            and int(length) != len(payload)):
        raise ValueError("incomplete NSE universe response")
    if not payload.endswith(b"\n"):
        raise ValueError("incomplete NSE universe final record")
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
    required = {"SYMBOL","NAME OF COMPANY","SERIES","DATE OF LISTING",
                "PAID UP VALUE","MARKET LOT","ISIN NUMBER","FACE VALUE"}
    fields = [k.strip().upper() for k in (reader.fieldnames or [])]
    if len(set(fields)) != len(fields) or not required.issubset(fields):
        raise ValueError("invalid NSE universe header")
    rows, snapshot = [], []
    seen = set()
    stamp = now()
    for raw in reader:
        if None in raw or any(v is None for v in raw.values()):
            raise ValueError("incomplete NSE universe record")
        x = {k.strip().upper(): v.strip() for k,v in raw.items()}
        if not x["SERIES"]:
            raise ValueError("missing NSE series")
        if x["SERIES"] not in ("EQ", "BE", "BZ"):
            continue
        isin, symbol = x["ISIN NUMBER"], x["SYMBOL"]
        if not isin or not symbol or isin in seen:
            raise ValueError("invalid or duplicate NSE universe identity")
        seen.add(isin)
        listed = x["DATE OF LISTING"]
        if listed:
            listed = dt.datetime.strptime(listed,"%d-%b-%Y").date().isoformat()
        else:
            listed = None
        name = x["NAME OF COMPANY"] or None
        metadata = dict(paid_up_value=x["PAID UP VALUE"],market_lot=x["MARKET LOT"],
                        face_value=x["FACE VALUE"])
        normalized = universe_row(isin,symbol,name,x["SERIES"],listed,1,stamp,**metadata)
        metadata = {k:normalized[k] for k in metadata}
        snapshot.append((isin,symbol,name,x["SERIES"],listed,metadata))
        rows.append((isin,symbol,name,x["SERIES"],listed,1,stamp,
                     json.dumps(x,ensure_ascii=False)))
    previous = c.execute("SELECT count(*) FROM universe WHERE active=1").fetchone()[0]
    if len(rows) < 100 or (previous and len(rows) < previous * .8):
        raise ValueError("NSE universe suspiciously small; old universe preserved")
    # The central transaction must succeed before the local cache is changed.
    if pool is not None:
        from gb_backend.database.reference_store import publish_universe_snapshot
        publish_universe_snapshot(pool,snapshot,stamp,sha256(payload).hexdigest())
    with c:
        c.execute("UPDATE universe SET active=0")
        c.executemany("""INSERT INTO universe VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(isin) DO UPDATE SET symbol=excluded.symbol,name=excluded.name,
            series=excluded.series,listed_on=excluded.listed_on,active=1,
            seen_at=excluded.seen_at,raw_json=excluded.raw_json""", rows)
        c.execute("""INSERT OR REPLACE INTO universe_history
            SELECT isin,?,symbol,series,active FROM universe""",(stamp[:10],))
    return len(rows)


def mark(c, isin, dataset, status, detail=""):
    stamp = now()
    with c:
        c.execute("""INSERT INTO sync_state VALUES (?,?,?,?,?,?)
          ON CONFLICT(isin,dataset) DO UPDATE SET last_attempt=excluded.last_attempt,
          last_success=coalesce(excluded.last_success,sync_state.last_success),
          status=excluded.status,detail=excluded.detail""",
          (isin,dataset,stamp if status=="ok" else None,stamp,status,detail[:250]))

def number(x):
    import math
    try:
        f = float(x)
        return f if math.isfinite(f) else None
    except (TypeError,ValueError):
        return None

def retry_history(ticker, options, check, *, attempts=3, sleep=time.sleep):
    """Bounded retries for transport failures only; rate limits propagate."""
    import requests
    if type(attempts) is not int or not 1<=attempts<=3:raise ValueError("invalid retry attempts")
    for attempt in range(attempts):
        check()
        try:
            return ticker.history(interval="1d",auto_adjust=False,actions=True,raise_errors=True,timeout=30,**options)
        except (TimeoutError,ConnectionError,requests.exceptions.Timeout,requests.exceptions.ConnectionError):
            if attempt+1==attempts:raise
            check();sleep(2**attempt)


class EmptyPriceResponse(ValueError):
    """Provider returned no usable completed observation; never zero-fill."""


class InvalidCompletedPriceResponse(ValueError):
    """Distinguish a rejected maximum-history frame from a bounded rejection."""
    def __init__(self, *, maximum_scope):
        super().__init__("invalid completed provider candles")
        self.maximum_scope=maximum_scope


def save_prices(c, isin, ticker, full=False, *, repair_day=None, recent_only=False,
                can_continue=None, sleep=time.sleep, pool=None, reserve_bytes=1_000_000_000, volumes=()):
    from gb_backend.reliability.guardian import ingestion_guard
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day
    from gb_backend.market_data.observation_gaps import classify_reviewed_gap
    db_path=c.execute("PRAGMA database_list").fetchone()[2]
    home=Path(db_path).parent if db_path else HOME
    def check():
        reason=ingestion_guard(home,reserve_bytes,volumes=volumes) if can_continue is None else (None if can_continue() else "paused")
        if reason:
            print("Equity acquisition stopped:",reason,flush=True)
            raise InterruptedError(reason)
    today=dt.datetime.now(IST).date()
    symbol=None;central=None
    if pool is not None:
        from gb_backend.database import pg_market
        symbol=c.execute("SELECT symbol FROM universe WHERE isin=? AND active=1",(isin,)).fetchone()
        if not symbol:raise ValueError("active acquisition identity unavailable")
        symbol=symbol[0]
        central=pg_market.yahoo_acquisition_state(pool,isin,symbol,today)
        last=central["last"] if central["full"] else None
    else:
        last=c.execute("SELECT max(day) FROM daily_bars WHERE isin=? AND source='yahoo'",(isin,)).fetchone()[0]
    # An imported legacy bar is not proof of a completed maximum-history request.
    opts = {"period":"max"} if full or not last else {
        "start":(dt.date.fromisoformat(last)-dt.timedelta(days=14)).isoformat()}
    if "start" in opts:opts["end"]=today.isoformat()
    if recent_only:
        if full or repair_day is not None:raise ValueError("recent scope cannot replace explicit history or exact repair")
        opts={"start":(today-dt.timedelta(days=14)).isoformat(),"end":today.isoformat()}
    if repair_day is not None:
        day=dt.date.fromisoformat(repair_day)
        if full or day>=today or day.isoformat()!=repair_day:raise ValueError("invalid repair date")
        opts={"start":repair_day,"end":(day+dt.timedelta(days=1)).isoformat()}
    started=dt.datetime.now(dt.timezone.utc);imported=0
    request_scope=dict(opts,interval="1d",auto_adjust=False)
    def receipt(state,error=None):
        if pool is not None:
            pg_market.record_yahoo_attempt(pool,isin,symbol,request_scope,repair_day,started,state,imported,error)
    try:
        check()
        frame=retry_history(ticker,opts,check,sleep=sleep)
        if frame.empty:
            raise EmptyPriceResponse("provider returned no price rows")
        stamp=dt.datetime.now(IST).isoformat(timespec="microseconds")
        rows=[];seen=set();invalid=0
        for index,r in frame.iterrows():
            day = index.date().isoformat()
            if day>=today.isoformat() or ("start" in opts and not opts["start"]<=day<opts["end"]):continue
            if day in seen:raise ValueError("duplicate provider day")
            seen.add(day)
            o,h,l,cl = (number(r.get(k)) for k in ("Open","High","Low","Close"))
            if None in (o,h,l,cl) or min(o,h,l,cl)<=0 or h<max(o,cl,l) or l>min(o,cl):
                invalid+=1;continue
            v=number(r.get("Volume"))
            if v is not None and (v<0 or not v.is_integer() or v>9223372036854775807):invalid+=1;continue
            adjusted=number(r.get("Adj Close"));dividends=number(r.get("Dividends"));splits=number(r.get("Stock Splits"))
            if adjusted is not None and adjusted<=0:invalid+=1;continue
            if any(x is not None and x<0 for x in (dividends,splits)):invalid+=1;continue
            rows.append((isin,day,"yahoo",o,h,l,cl,v,adjusted,dividends,splits,stamp))
        if invalid and pool is not None:
            raise InvalidCompletedPriceResponse(maximum_scope=opts.get("period")=="max")
        if not rows:
            raise ValueError("no valid completed candles")
        check()
        request=json.dumps(dict(opts,interval="1d",auto_adjust=False),sort_keys=True,separators=(",",":"))
        if pool is not None:
            for committed in pg_market.publish_yahoo_rows(pool,isin,symbol,rows,request,check):
                imported+=committed
            check()
        with c:
            c.executemany("INSERT OR REPLACE INTO daily_bars VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",rows)
            c.executemany("INSERT OR REPLACE INTO daily_price_basis VALUES (?,?,?,?,?)",
                          [(r[0],r[1],r[2],r[-1],"auto_adjust_false") for r in rows])
            c.executemany("INSERT OR IGNORE INTO daily_fetch_requests VALUES (?,?,?,?,?)",
                          [(r[0],r[1],r[2],r[-1],request) for r in rows])
    except InterruptedError as exc:
        receipt("low_storage" if str(exc)=="low_storage" else "paused")
        raise
    except EmptyPriceResponse:
        receipt("source_empty","empty_price_response")
        raise
    except Exception as exc:
        receipt("failed",type(exc).__name__[:80])
        raise
    receipt("imported")
    if central is not None:
        # Central-only exact-day repair; no SQLite candidate or watermark overrides it.
        if repair_day is None and not full and not recent_only and central["repair"]:
            day=central["repair"]
            # A normal fetch may already have repaired the candidate.
            current=pg_market.yahoo_acquisition_state(pool,isin,symbol,today)
            if current["repair"]==day:
                try:
                    save_prices(c,isin,ticker,repair_day=day,can_continue=can_continue,sleep=sleep,
                                pool=pool,reserve_bytes=reserve_bytes,volumes=volumes)
                except InterruptedError:raise
                except Exception as exc:
                    if "ratelimit" in type(exc).__name__.lower():raise
        return len(rows)
    # The existing daily scheduler reaches this path. Repair at most one
    # audited, still-missing day per ordinary successful request.
    gap_path=home/"gb_gaps.db"
    if repair_day is None and not full and db_path and gap_path.is_file() and not gap_path.is_symlink():
        from contextlib import closing
        from gb_backend.database.reference_plans import calendar_plan
        with closing(sqlite3.connect(gap_path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as gaps:
            reviewed_table=gaps.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviewed_days'").fetchone()
            candidates=gaps.execute("SELECT day FROM gaps WHERE provider='yahoo' AND identity=? AND status='candidate' ORDER BY checked,day LIMIT 64",(isin,)).fetchall() if reviewed_table else []
        for (day,) in candidates:
            if day>=today.isoformat() or c.execute("SELECT 1 FROM daily_bars WHERE isin=? AND day=? AND source='yahoo'",(isin,day)).fetchone():continue
            member=c.execute("""SELECT 1 FROM universe_history h JOIN universe u USING(isin)
                WHERE h.isin=? AND h.observed_on=? AND h.active=1 AND u.active=1 AND h.symbol=u.symbol""",(isin,day)).fetchone()
            if not member:continue
            task="repair:"+day
            previous=c.execute("SELECT last_attempt FROM sync_state WHERE isin=? AND dataset=?",(isin,task)).fetchone()
            if previous and (dt.datetime.now(IST)-dt.datetime.fromisoformat(previous[0])).total_seconds()<3600:continue
            plan=calendar_plan(gap_path,day,day,today=today)
            calendar={(r["segment"],r["trade_day"]):r for r in plan["observations"]}
            reviewed=reviewed_calendar_day(calendar,"NSE_EQ",day)
            if classify_reviewed_gap(reviewed,[],unit="session")["kind"]!="missing":continue
            check()
            try:
                count=save_prices(c,isin,ticker,repair_day=day,can_continue=can_continue,sleep=sleep)
                mark(c,isin,task,"ok",str(count))
            except InterruptedError:raise
            except Exception as exc:
                mark(c,isin,task,"error",type(exc).__name__)
                if "ratelimit" in type(exc).__name__.lower():raise
            break
    return len(rows)

def save_snapshot(c, isin, ticker, dataset):
    value = getattr(ticker,dataset)
    if value is None or (hasattr(value,"empty") and value.empty) or (isinstance(value,dict) and not value):
        return False
    if hasattr(value,"to_json"):
        payload = value.to_json(orient="split",date_format="iso")
    else:
        payload = json.dumps(value,default=str,ensure_ascii=False)
    stamp = now()
    with c:
        c.execute("INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?,?)",
                  (isin,dataset,stamp[:10],"yahoo",payload,stamp))
    return True

def sync_equities(c, full=False, limit=0, fundamentals=True, delay=1.0, *, pool=None, reserve_bytes=1_000_000_000, volumes=()):
    import yfinance as yf
    universe = c.execute("SELECT isin,symbol FROM universe WHERE active=1 ORDER BY symbol").fetchall()
    if limit:
        universe = universe[:limit]
    for isin,symbol in universe:
        ticker = yf.Ticker(symbol+".NS")
        tasks = ("daily_bars",) + (DATASETS if fundamentals else ())
        for task in tasks:
            if task != "daily_bars" and not full:
                state = c.execute("SELECT last_success FROM sync_state WHERE isin=? AND dataset=?",
                                  (isin,task)).fetchone()
                if state and state[0] and (dt.date.today()-dt.date.fromisoformat(state[0][:10])).days < 7:
                    continue
            try:
                if task == "daily_bars":
                    count = save_prices(c,isin,ticker,full,pool=pool,reserve_bytes=reserve_bytes,volumes=volumes)
                    mark(c,isin,task,"ok",str(count))
                else:
                    available = save_snapshot(c,isin,ticker,task)
                    mark(c,isin,task,"ok" if available else "unavailable")
            except InterruptedError:
                return
            except Exception as exc:
                # Do not persist exception strings that can contain credentials or URLs.
                mark(c,isin,task,"error",type(exc).__name__)
                if "ratelimit" in type(exc).__name__.lower():
                    print("Yahoo rate limit; stopping, rerun later",flush=True)
                    return
            time.sleep(max(.2,delay))
        print(symbol, "processed",flush=True)

from contextlib import contextmanager


@contextmanager
def configured_price_runtime(home,*,lanes=("daily_recent","daily_history"),include_first=False):
    """Use the already enabled central archive's runtime identity and reserve."""
    marker=home/".pg_archive_sync.enabled"
    if not marker.exists() and not marker.is_symlink():
        yield {};return
    from central_archive_sync import read_private,config
    from pg_provision import DEFAULT_DIR,credentials
    from credential_vault import LocalVault
    from pg_runtime import RuntimePool
    settings=config(read_private(marker),dt.datetime.now(IST).date())
    if not set(lanes).intersection(settings["datasets"]):
        raise ValueError("requested central acquisition lane is not enabled")
    port=int(os.environ.get("GB_PG_PORT","5433"))
    directory=Path(os.environ.get("GB_RUNTIME_DIR",str(DEFAULT_DIR)))
    pool=RuntimePool("ingest",credentials(LocalVault(directory),port)["ingest"],port=port,pool_size=1)
    try:
        runtime=dict(pool=pool,reserve_bytes=settings["reserve_bytes"],
                     volumes=(Path(os.environ.get("GB_PG_DATA",str(Path.home()/"greenbull-pg/data"))),))
        if include_first:runtime["first"]=settings["first"]
        yield runtime
    finally:pool.dispose()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command",choices=["universe","backfill","daily","reconcile","status"])
    p.add_argument("--limit",type=int,default=0)
    p.add_argument("--prices-only",action="store_true")
    p.add_argument("--delay",type=float,default=1)
    a = p.parse_args()
    if a.limit < 0:
        p.error("--limit must be nonnegative")
    # Lock the whole run across cron/manual invocations (Termux/Linux).
    import fcntl
    HOME.mkdir(parents=True,exist_ok=True)
    with open(HOME / ".equity_sync.lock","a") as lock:
        if a.command != "status":
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        c = connect()
        try:
            if a.command == "status":
                print("Universe",c.execute("SELECT count(*) FROM universe WHERE active=1").fetchone()[0])
                print("Daily bars",c.execute("SELECT count(*) FROM daily_bars").fetchone()[0])
                print("Sync",c.execute("SELECT dataset,status,count(*) FROM sync_state GROUP BY dataset,status").fetchall())
                return
            lanes=("universe","catalog") if a.command=="universe" else ("daily_recent","daily_history")
            with configured_price_runtime(HOME,lanes=lanes) as runtime:
                print("Universe",refresh_universe(c,pool=runtime.get("pool")))
                if a.command != "universe":
                    sync_equities(c,a.command in ("backfill","reconcile"),a.limit,not a.prices_only,a.delay,**runtime)
        finally:
            c.close()

if __name__ == "__main__":
    main()
