"""SQLite: সব ডেটা একটাই ফাইলে (gb.db)। প্রতিটি কাজে নতুন connection খোলা হয়, তাই থ্রেডের সমস্যা হয় না।"""
import datetime as dt
import sqlite3

from config import DB_FILE, OPT_DB_FILE

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS bars (
        instr TEXT NOT NULL,
        t INTEGER NOT NULL,            -- মিনিট (epoch থেকে, IST সময়)
        o REAL, h REAL, l REAL, c REAL, v REAL,
        PRIMARY KEY (instr, t)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS fvol (
        instr TEXT NOT NULL,
        t INTEGER NOT NULL,            -- মিনিট (স্পটের মতো)
        v INTEGER, oi INTEGER,         -- নিকটতম মাসিক ফিউচারের ভলিউম ও OI
        PRIMARY KEY (instr, t)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS fstate (
        instr TEXT NOT NULL, expiry TEXT NOT NULL, done INTEGER, rows INTEGER, updated_at TEXT,
        PRIMARY KEY (instr, expiry))""",
    """CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY,
        run_at TEXT, instr TEXT, action TEXT, ok INTEGER, detail TEXT)""",
]


def conn():
    c = sqlite3.connect(DB_FILE)
    for stmt in SCHEMA:
        c.execute(stmt)
    c.commit()
    return c


def last_minute(c, instr):
    row = c.execute("SELECT MAX(t) FROM bars WHERE instr=?", (instr,)).fetchone()
    return row[0]


def upsert(c, instr, rows):
    """rows: (t, o, h, l, c, v) এর তালিকা। একই মিনিট থাকলে নতুনটা জেতে।"""
    c.executemany(
        "INSERT OR REPLACE INTO bars(instr, t, o, h, l, c, v) VALUES (?,?,?,?,?,?,?)",
        [(instr,) + r for r in rows],
    )
    c.commit()


def summary(c, instr):
    """One consistent SQLite statement for candle counts and quality metrics."""
    n, t0, t1, days, bad, short = c.execute(
        """SELECT COALESCE(SUM(n),0), MIN(t0), MAX(t1), COUNT(*),
                  COALESCE(SUM(bad),0), COALESCE(SUM(n < 360),0)
           FROM (SELECT COUNT(*) n, MIN(t) t0, MAX(t) t1,
                        SUM(CASE WHEN h < MAX(o,c) - 1e-6 OR l > MIN(o,c) + 1e-6
                                 THEN 1 ELSE 0 END) bad
                 FROM bars WHERE instr=? GROUP BY t/1440)""",
        (instr,),
    ).fetchone()
    if not n:
        return {"bars": 0}
    epoch = dt.date(1970, 1, 1)
    return {
        "bars": n,
        "days": days,
        "first_day": (epoch + dt.timedelta(days=t0 // 1440)).isoformat(),
        "last_day": (epoch + dt.timedelta(days=t1 // 1440)).isoformat(),
        "bad_ohlc": bad,
        "short_days": short,
    }


def fut_is_done(c, instr, expiry):
    row = c.execute("SELECT done FROM fstate WHERE instr=? AND expiry=?", (instr, expiry)).fetchone()
    return bool(row and row[0])


def _archive_rows(rows, fields, done):
    """Validate the complete write set before mutating either data or state."""
    if type(done) is not bool or not isinstance(rows, list):
        raise ValueError("invalid archive write scope")
    previous = -1
    for row in rows:
        if not isinstance(row, tuple) or len(row) != fields:
            raise ValueError("invalid archive row shape")
        t = row[0]
        if type(t) is not int or not previous < t <= 2**63 - 1:
            raise ValueError("unordered or duplicate archive minute")
        previous = t
        for value in row[1:]:
            if value is not None and (type(value) is not int or not 0 <= value <= 2**63 - 1):
                raise ValueError("invalid exact archive value")
        if fields == 7:
            o, h, l, close = row[1:5]
            if None in (o, h, l, close) or not l <= min(o, close) <= max(o, close) <= h:
                raise ValueError("invalid option OHLC")
    if done and not rows:
        raise ValueError("empty archive cannot be marked complete")


def fut_save(c, instr, expiry, rows, done):
    """Commit validated futures proxy observations and acquisition state together."""
    _archive_rows(rows, 3, done)
    with c:
        c.executemany("INSERT OR REPLACE INTO fvol(instr, t, v, oi) VALUES (?,?,?,?)", [(instr,) + r for r in rows])
        c.execute("INSERT OR REPLACE INTO fstate(instr, expiry, done, rows, updated_at) VALUES (?,?,?,?,?)",
                  (instr, expiry, int(done), len(rows), dt.datetime.now().isoformat(timespec="seconds")))


def log(c, instr, action, ok, detail):
    c.execute(
        "INSERT INTO runs(run_at, instr, action, ok, detail) VALUES (?,?,?,?,?)",
        (dt.datetime.now().isoformat(timespec="seconds"), instr, action, int(ok), detail),
    )
    c.commit()


# ---------------------------------------------------------------- অপশন (gb_opt.db)
OPT_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS contracts (
        cid INTEGER PRIMARY KEY,
        ikey TEXT UNIQUE NOT NULL,
        instr TEXT NOT NULL,
        expiry TEXT NOT NULL,
        strike REAL NOT NULL,
        otype TEXT NOT NULL,           -- CE / PE
        weekly INTEGER,                -- 1 = সাপ্তাহিক, 0 = মাসিক
        lot INTEGER,
        symbol TEXT)""",
    """CREATE TABLE IF NOT EXISTS obars (
        cid INTEGER NOT NULL,
        t INTEGER NOT NULL,            -- মিনিট (epoch থেকে, IST)
        o INTEGER, h INTEGER, l INTEGER, c INTEGER,   -- দাম পয়সায় (×১০০), ছোট ফাইলের জন্য
        v INTEGER, oi INTEGER,
        PRIMARY KEY (cid, t)) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS ostate (
        cid INTEGER PRIMARY KEY,
        done INTEGER, rows INTEGER, updated_at TEXT)""",
]


def opt_conn():
    c = sqlite3.connect(OPT_DB_FILE)
    for stmt in OPT_SCHEMA:
        c.execute(stmt)
    c.commit()
    typ = c.execute("SELECT type FROM pragma_table_info('obars') WHERE name='o'").fetchone()
    if typ and typ[0].upper() != "INTEGER":
        c.close()
        raise RuntimeError("gb_opt.db পুরনো ফরম্যাটের। মুছে ফেলে আবার চালান: rm %s" % OPT_DB_FILE)
    return c


def opt_contract(c, instr, ct):
    """কন্ট্র্যাক্ট না থাকলে যোগ করে; cid ফেরত দেয়।"""
    identity = (instr, ct["expiry"], float(ct["strike_price"]), ct["instrument_type"],
                int(ct["weekly"]), ct.get("lot_size"), ct.get("trading_symbol"))
    row = c.execute("SELECT cid, instr, expiry, strike, otype, weekly, lot, symbol FROM contracts WHERE ikey=?",
                    (ct["instrument_key"],)).fetchone()
    if row:
        if row[1:] != identity:
            raise ValueError("stored option contract identity conflicts with listed catalog")
        return row[0]
    cur = c.execute(
        "INSERT INTO contracts(ikey, instr, expiry, strike, otype, weekly, lot, symbol) VALUES (?,?,?,?,?,?,?,?)",
        (ct["instrument_key"],) + identity,
    )
    return cur.lastrowid


def opt_expiry_complete(c, instr, ex):
    """এই এক্সপায়ারির সব কন্ট্র্যাক্ট আগেই সম্পূর্ণ নামলে True (তখন API কল ছাড়াই বাদ দেওয়া যায়)।"""
    n, d = c.execute(
        "SELECT COUNT(*), COALESCE(SUM(s.done),0) FROM contracts k LEFT JOIN ostate s ON s.cid=k.cid "
        "WHERE k.instr=? AND k.expiry=?", (instr, ex.isoformat())).fetchone()
    return n > 0 and n == d


def opt_is_done(c, cid):
    row = c.execute("SELECT done FROM ostate WHERE cid=?", (cid,)).fetchone()
    return bool(row and row[0])


def opt_save(c, cid, rows, done):
    """rows: (t, o, h, l, c, v, oi)। একসাথে সেভ + অবস্থা লেখা।"""
    _archive_rows(rows, 7, done)
    with c:
        if c.execute("SELECT 1 FROM contracts WHERE cid=?", (cid,)).fetchone() is None:
            raise ValueError("unknown option contract")
        c.executemany(
            "INSERT OR REPLACE INTO obars(cid, t, o, h, l, c, v, oi) VALUES (?,?,?,?,?,?,?,?)",
            [(cid,) + r for r in rows],
        )
        c.execute(
            "INSERT OR REPLACE INTO ostate(cid, done, rows, updated_at) VALUES (?,?,?,?)",
            (cid, int(done), len(rows), dt.datetime.now().isoformat(timespec="seconds")),
        )
