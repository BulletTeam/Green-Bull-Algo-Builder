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

def refresh_universe(c):
    import requests
    r = requests.get(NSE_URL, headers={"User-Agent": "GreenBull/1.0"}, timeout=45)
    r.raise_for_status()
    rows = []
    seen = set()
    stamp = now()
    for raw in csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))):
        x = {str(k).strip().upper(): (v or "").strip() for k,v in raw.items()}
        if x.get("SERIES") not in ("EQ", "BE", "BZ"):
            continue
        isin, symbol = x.get("ISIN NUMBER"), x.get("SYMBOL")
        if not isin or not symbol or isin in seen:
            continue
        seen.add(isin)
        listed = x.get("DATE OF LISTING")
        if listed:
            try:
                listed = dt.datetime.strptime(listed,"%d-%b-%Y").date().isoformat()
            except ValueError:
                listed = None
        rows.append((isin,symbol,x.get("NAME OF COMPANY"),x["SERIES"],
                     listed,1,stamp,json.dumps(x,ensure_ascii=False)))
    previous = c.execute("SELECT count(*) FROM universe WHERE active=1").fetchone()[0]
    if len(rows) < 100 or (previous and len(rows) < previous * .8):
        raise ValueError("NSE universe suspiciously small; old universe preserved")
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

def save_prices(c, isin, ticker, full=False):
    last = c.execute("SELECT max(day) FROM daily_bars WHERE isin=? AND source='yahoo'",(isin,)).fetchone()[0]
    # Re-fetch an overlapping range for corrections. A weekly max-history
    # reconciliation also recovers older holes; official session auditing is separate.
    opts = {"period":"max"} if full or not last else {
        "start":(dt.date.fromisoformat(last)-dt.timedelta(days=14)).isoformat()}
    frame = ticker.history(interval="1d",auto_adjust=False,actions=True,
                           raise_errors=True,**opts)
    if frame.empty:
        raise ValueError("provider returned no price rows")
    stamp = now()
    rows = []
    for index, r in frame.iterrows():
        day = index.date().isoformat()
        if day >= stamp[:10] and dt.datetime.now(IST).hour < 18:
            continue
        o,h,l,cl = (number(r.get(k)) for k in ("Open","High","Low","Close"))
        if None in (o,h,l,cl) or min(o,h,l,cl)<=0 or h<max(o,cl,l) or l>min(o,cl):
            continue
        v = number(r.get("Volume"))
        if v is not None and v < 0:
            continue
        rows.append((isin,day,"yahoo",o,h,l,cl,v,number(r.get("Adj Close")),
                     number(r.get("Dividends")),number(r.get("Stock Splits")),stamp))
    if not rows:
        raise ValueError("no valid completed candles")
    with c:
        c.executemany("INSERT OR REPLACE INTO daily_bars VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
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

def sync_equities(c, full=False, limit=0, fundamentals=True, delay=1.0):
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
                    count = save_prices(c,isin,ticker,full)
                    mark(c,isin,task,"ok",str(count))
                else:
                    available = save_snapshot(c,isin,ticker,task)
                    mark(c,isin,task,"ok" if available else "unavailable")
            except Exception as exc:
                # Do not persist exception strings that can contain credentials or URLs.
                mark(c,isin,task,"error",type(exc).__name__)
                if "ratelimit" in type(exc).__name__.lower():
                    print("Yahoo rate limit; stopping, rerun later",flush=True)
                    return
            time.sleep(max(.2,delay))
        print(symbol, "processed",flush=True)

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
            print("Universe",refresh_universe(c))
            if a.command != "universe":
                sync_equities(c,a.command in ("backfill","reconcile"),a.limit,not a.prices_only,a.delay)
        finally:
            c.close()

if __name__ == "__main__":
    main()
