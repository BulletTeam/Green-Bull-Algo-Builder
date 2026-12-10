# =====================================================================
#  লাইভ চার্ট: ফিড-অ্যাডাপ্টার + Server-Sent Events (SSE)
#   * চার্ট-কোড (UI) শুধু এই ইভেন্ট-ফরম্যাট চেনে — ফিড বদলালে (Flattrade/Kotak/Dhan/WebSocket) UI বদলাতে হয় না
#   * নতুন ফিড যোগ: register_chart_feed("নাম", factory)   factory(symbol, ctx) -> ChartFeed-সদৃশ অবজেক্ট
#   * সময় IST-শিফট করা সেকেন্ডে পাঠানো হয় (D.t = IST-মিনিট), তাই চার্ট-অক্ষে সরাসরি IST দেখায়
# =====================================================================
import select
import socket
import sqlite3 as _chart_sql
from pathlib import Path as _ChartPath
from contextlib import closing as _chart_close

CHART_FEEDS = {}
CHART_CFG = {}                      # cfg-id -> settings (UI-র বর্তমান স্ট্র্যাটেজি; সিগন্যাল/ইন্ডিকেটরের জন্য)
CHART_SIG_CACHE = {}
STREAM_SEM = threading.BoundedSemaphore(4)
STREAM_STATS = {"open": 0, "total": 0}
CHART_MAX_SECS = 8 * 3600
OV_COLORS = ["#f5c542", "#4f9cff", "#c77dff", "#ff9f43"]


def register_chart_feed(name, factory):
    CHART_FEEDS[name] = factory


def _symbol_inst(sym):
    s = str(sym or "").upper().replace(" ", "")
    alias = {"BANKNIFTY": "BN", "NIFTYBANK": "BN", "NIFTY": "N50", "NIFTY50": "N50", "FINNIFTY": "FIN", "SENSEX": "SEN"}
    return alias.get(s, s)


class ChartFeed:
    """অ্যাডাপ্টার ইন্টারফেস।  history(days) → বেস-রেজোলিউশনের সারি (t_min, o, h, l, c, v);
    poll() → আজকের সারির পুরো তালিকা (বদলায়নি হলে None); interval = পোল-ব্যবধান (সেকেন্ড); note = UI-তে দেখানোর বার্তা"""
    name = "base"
    interval = 5.0
    note = ""

    def __init__(self, symbol, ctx):
        self.symbol, self.ctx = symbol, ctx

    def history(self, days):
        return []

    def poll(self):
        return None


def _d_rows(D, lo_day, hi_day):
    m = (D.day >= lo_day) & (D.day <= hi_day)
    return list(zip(D.t[m].tolist(), D.o[m].tolist(), D.h[m].tolist(), D.l[m].tolist(), D.c[m].tolist(), D.v[m].tolist()))


def _chart_clock(now=None):
    return now or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))


def _chart_session(now=None):
    now = _chart_clock(now)
    m = now.hour * 60 + now.minute
    return now.weekday() < 5 and 555 <= m < 930


def _chart_meta(source, ts, tf, now=None):
    now = _chart_clock(now)
    epoch = dt.datetime(1970, 1, 1)
    latest = epoch + dt.timedelta(minutes=int(ts[-1])) if ts else None
    age = (now.replace(tzinfo=None) - latest).total_seconds() / 60 if latest else None
    stale = age is None or age < 0 or (_chart_session(now) and age > max(15, tf * 3)) or age > 1440 * 4
    return {"source": source, "asof": latest.strftime("%Y-%m-%d %H:%M") if latest else None,
            "market_status": "REGULAR HOURS (calendar unverified)" if _chart_session(now) else "MARKET CLOSED (regular hours)",
            "stale": stale, "data_state": "missing" if latest is None else ("stale" if stale else "available"),
            "source_age_ms": int(age * 60000) if age is not None and age >= 0 else None,
            "execution_eligible": False}


def _chart_db_rows(symbol, days):
    src = DATA.get("src") or {}
    if src.get("mode") != "db" or not src.get("db_dir"):
        return None
    inst = _symbol_inst(symbol)
    if inst not in ("BN", "N50", "FIN", "SEN"):
        return []
    path = _ChartPath(src["db_dir"]).resolve() / "gb.db"
    with _chart_close(_chart_sql.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)) as c:
        hi = c.execute("SELECT max(t) FROM bars WHERE instr=?", (inst,)).fetchone()[0]
        if hi is None:
            return []
        lo = (hi // 1440 - max(10, days * 2 + 10)) * 1440
        rows = c.execute("SELECT t,o,h,l,c,v FROM bars WHERE instr=? AND t>=? ORDER BY t", (inst,lo)).fetchall()
    rows = [r for r in rows if 555 <= r[0] % 1440 < 930]
    keep = set(sorted({r[0] // 1440 for r in rows})[-days:])
    return [r for r in rows if r[0] // 1440 in keep]


class DBChartFeed(ChartFeed):
    name = "db"

    def _ok(self):
        D = DATA.get("D")
        inst = (DATA.get("src") or {}).get("inst")
        return D is not None and (not inst or _symbol_inst(self.symbol) == inst)

    def _last_days(self, n):
        D = DATA["D"]
        du = [int(x) for x in D.du]
        return du[-max(1, n):]

    def history(self, days):
        try:
            rows = _chart_db_rows(self.symbol, days)
            if rows is not None:
                if not rows:
                    self.note = "No stored candles for this index"
                return rows
        except (_chart_sql.Error, OSError, ValueError):
            self.note = "Local chart database unavailable"
            return []
        if not self._ok():
            self.note = "No stored candles for this index"
            return []
        ds = self._last_days(days)
        return _d_rows(DATA["D"], ds[0], ds[-1]) if ds else []


class ReplayChartFeed(DBChartFeed):
    """বাজার বন্ধ/ডেমো: শেষ দিনের বার একটা একটা করে 'লাইভ'-এর মতো আসে (speed = সারি/সেকেন্ড)"""
    name = "replay"
    interval = 1.0

    def __init__(self, symbol, ctx):
        super().__init__(symbol, ctx)
        self.speed = float(ctx.get("speed") or 1)
        self.t0 = time.time()
        self.day_rows = []

    def history(self, days):
        if not self._ok():
            self.note = "এই সিম্বলের ইতিহাস ডেটাবেসে নেই"
            return []
        ds = self._last_days(days)
        D = DATA["D"]
        self.day_rows = _d_rows(D, ds[-1], ds[-1])
        self.note = "রিপ্লে মোড (ডেমো): %s-এর বার একটা একটা করে আসছে" % day_str(ds[-1])
        return _d_rows(D, ds[0], ds[-2]) if len(ds) > 1 else []

    def poll(self):
        n = min(len(self.day_rows), int((time.time() - self.t0) * self.speed) + 1)
        return self.day_rows[:n]


class UpstoxChartFeed(DBChartFeed):
    """ইতিহাস ডেটাবেস থেকে + আজকের ১-মিনিট ক্যান্ডেল Upstox পোলিংয়ে (ব্রোকার-WebSocket বসালে শুধু এই ক্লাস বদলায়)"""
    name = "upstox"
    interval = 4.0

    def __init__(self, symbol, ctx):
        super().__init__(symbol, ctx)
        self.feed = make_feed("upstox")
        self.key = LIVE_KEYS.get(_symbol_inst(symbol))
        self.err = ""
        self.sig = None
        if not self.key:
            raise ValueError("লাইভের জন্য সিম্বল অজানা: %s (BN, N50, FIN, SEN)" % symbol)

    def history(self, days):
        return super().history(days)

    def poll(self):
        try:
            st, rows = self.feed.spot_today(self.key)
        except ValueError as e:
            self.err = str(e)
            self.note = "⚠ " + self.err
            return None
        if st != 200:
            self.note = "⚠ Upstox status %s %s" % (st, UpstoxFeed.why(self.feed.last_body))
            return None
        self.note = ""
        # Revisions to earlier minutes must invalidate the snapshot too.
        if len(rows)>1000:
            self.note="Upstox candle snapshot exceeds the session budget"
            return None
        sig = tuple(tuple(row) for row in rows)
        if sig == self.sig:
            return None
        self.sig = sig
        return rows


register_chart_feed("db", DBChartFeed)
register_chart_feed("replay", ReplayChartFeed)
register_chart_feed("upstox", UpstoxChartFeed)


# ---------------- বার-সংযোজন ও ইন্ডিকেটর ----------------
def _bucket(tmin, tf):
    day, m = divmod(int(tmin), 1440)
    return day * 1440 + OPEN_MIN + max(0, (m - OPEN_MIN) // tf) * tf


def _agg(rows, tf, into=None):
    """বেস-সারি → tf-মিনিটের বার; ফেরত: {bucket: [o,h,l,c,v]}"""
    if type(tf) is not int or not 1<=tf<=1440:
        raise ValueError("invalid chart timeframe")
    out = {} if into is None else into
    # Normalize exact minute identities before OHLC aggregation. A conflicting
    # duplicate is an unavailable observation, not an invented revision.
    by_time,conflicts={},set()
    for row in rows:
        if not isinstance(row,(list,tuple)) or len(row)!=6:
            continue
        t=row[0]
        if type(t) is not int or not OPEN_MIN<=t%1440<OPEN_MIN+375 or t in conflicts:
            continue
        current=tuple(row)
        if t in by_time and by_time[t]!=current:
            conflicts.add(t)
            del by_time[t]
        elif t not in by_time:
            by_time[t]=current
    for t, o, h_, l, c, v in (by_time[t] for t in sorted(by_time)):
        if any(type(x) not in (int,float) or not math.isfinite(x) or x <= 0 for x in (o,h_,l,c)) or h_ < max(o,l,c) or l > min(o,c):
            continue
        if type(v) not in (int,float) or not math.isfinite(v) or v < 0:
            v = None  # Missing index volume must not discard a valid price candle.
        b = _bucket(t, tf)
        x = out.get(b)
        if x is None:
            out[b] = [o, h_, l, c, v]
        else:
            x[1] = max(x[1], h_)
            x[2] = min(x[2], l)
            x[3] = c
            x[4] = x[4] + v if x[4] is not None and v is not None else None
    return out


def parse_overlays(spec):
    res = []
    for p in str(spec or "ema:20,ema:50,st:10:3").split(","):
        a = p.strip().lower().split(":")
        try:
            if a[0] in ("ema", "sma") and len(a) >= 2:
                res.append((a[0], int(a[1])))
            elif a[0] == "st":
                res.append(("st", int(a[1]) if len(a) > 1 else 10, float(a[2]) if len(a) > 2 else 3.0))
        except Exception:
            pass
    return res[:5]


def calc_overlays(ts, o, h_, l, c, ovs):
    """ফেরত: [(id, color, {t: value|None})]  — ts বারের সময়-তালিকা"""
    out = []
    cs = pd.Series(c)
    for i, ov in enumerate(ovs):
        col = OV_COLORS[i % len(OV_COLORS)]
        if ov[0] == "ema":
            v = cs.ewm(span=ov[1], adjust=False).mean().to_numpy().copy()
            v[:ov[1] - 1] = np.nan
            out.append(("ema%d" % ov[1], col, v))
        elif ov[0] == "sma":
            out.append(("sma%d" % ov[1], col, cs.rolling(ov[1]).mean().to_numpy()))
        elif ov[0] == "st" and len(c) > ov[1] + 1:
            st, di = supertrend_calc(np.asarray(h_, float), np.asarray(l, float), np.asarray(c, float), ov[1], ov[2])
            out.append(("st_up", "#2ee27d", np.where(di == 1, st, np.nan)))
            out.append(("st_dn", "#ff5a67", np.where(di == -1, st, np.nan)))
    res = []
    for oid, col, v in out:
        res.append((oid, col, {int(t): (None if (x != x) else round(float(x), 2)) for t, x in zip(ts, v)}))
    return res


def _ist_sec(tmin):
    return int(tmin) * 60


def _marker(tmin, tf, kind, text, net=None):
    b = _bucket(tmin, tf)
    if kind == "BUY":
        return {"time": _ist_sec(b), "position": "belowBar", "color": "#2ee27d", "shape": "arrowUp", "text": text}
    if kind == "SELL":
        return {"time": _ist_sec(b), "position": "aboveBar", "color": "#ff5a67", "shape": "arrowDown", "text": text}
    col = "#7f948a" if net is None else ("#2ee27d" if net >= 0 else "#ff5a67")
    return {"time": _ist_sec(b), "position": "inBar", "color": col, "shape": "circle", "text": text}


def backtest_markers(D, settings, tf, lo_day, hi_day):
    """ব্যাকটেস্ট ইঞ্জিন থেকে এন্ট্রি/এক্সিট মার্কার (জানালার দিনগুলোর জন্য); ফলাফল ক্যাশড"""
    st = norm_settings(settings)
    ck = (id(D), json.dumps(st, sort_keys=True, default=str), lo_day, hi_day, tf)
    if ck in CHART_SIG_CACHE:
        return CHART_SIG_CACHE[ck]
    with RUN_LOCK:
        res = backtest(D, st, light="trades")
    mk = []
    for t in res.get("trades", []):
        d = day_int(t["date"])
        if d < lo_day or d > hi_day:
            continue
        side = str(t["side"]).split()
        act = side[0] if side else "BUY"
        te = d * 1440 + hm(t["in"])
        tx = d * 1440 + hm(t["out"])
        mk.append(_marker(te, tf, "BUY" if act == "BUY" else "SELL", "%s %s" % (act, " ".join(side[1:])) if len(side) > 1 else act))
        mk.append(_marker(tx, tf, "EXIT", "%+.0f" % t["net"], t["net"]))
    CHART_SIG_CACHE.clear()
    CHART_SIG_CACHE[ck] = mk
    return mk


def session_markers(sess, tf, seen):
    """চলমান পেপার/লাইভ সেশনের নতুন ইভেন্ট → মার্কার (seen = ইতিমধ্যে পাঠানো ইভেন্টের কী)"""
    out = []
    if not sess:
        return out
    with PLOCK:
        evs = list(sess.get("events") or [])
    for e in evs:
        key = (e.get("day"), e.get("t"), e.get("k"), e.get("msg"))
        if key in seen or e.get("k") not in ("ENTRY", "EXIT", "KILL"):
            continue
        seen.add(key)
        try:
            tm = day_int(e["day"]) * 1440 + hm(e["t"])
        except Exception:
            continue
        msg = str(e.get("msg", ""))
        if e["k"] == "ENTRY":
            import re as _re
            m = _re.search(r"\b(BUY|SELL)\b", msg)
            act = m.group(1) if m else "BUY"
            out.append(_marker(tm, tf, act, msg.split("|")[0].strip()[:24]))
        elif e["k"] == "EXIT":
            import re as _re
            m = _re.search(r"নেট\s*([+-]?\d+)", msg)
            net = float(m.group(1)) if m else None
            out.append(_marker(tm, tf, "EXIT", ("%+.0f" % net) if net is not None else "EXIT", net))
        else:
            out.append(_marker(tm, tf, "EXIT", "⛔", -1))
    return out


# ---------------- SSE ----------------
def _sse(wf, event, data):
    wf.write(("event: %s\ndata: %s\n\n" % (event, json.dumps(clean(data), ensure_ascii=False, separators=(",", ":")))).encode("utf-8"))
    wf.flush()


def _peer_closed(conn):
    try:
        r, _, _ = select.select([conn], [], [], 0)
        if r:
            return conn.recv(1, socket.MSG_PEEK) == b""
    except Exception:
        return True
    return False


def _pick_feed(name):
    if name in ("", "auto", None):
        try:
            if _chart_session() and profile_token(get_current_user(), "upstox"):
                return "upstox"
        except Exception:
            pass
        return "db"
    return name


def chart_stream(h, q):
    """GET /api/chart/stream?symbol=BN&tf=5&feed=auto|upstox|replay|db&ov=ema:20,st:10:3&days=5&cfg=<id>&signals=1"""
    g = lambda k, d="": (q.get(k) or [d])[0]
    D = DATA.get("D")
    if D is None:
        return h._json({"error": "ডেটা লোড হয়নি"}, 400)
    if not STREAM_SEM.acquire(blocking=False):
        return h._json({"error": "একসাথে সর্বোচ্চ ৪টি চার্ট-স্ট্রিম চলে — আগেরটা বন্ধ করুন"}, 429)
    STREAM_STATS["open"] += 1
    STREAM_STATS["total"] += 1
    wf = h.wfile
    try:
        base = int(BASE_TF or 5)
        tf = int(g("tf", "5") or 5)
        if tf % base:
            tf = base * max(1, round(tf / base))
        days = max(1, min(30, int(g("days", "5") or 5)))
        symbol = g("symbol", (DATA.get("src") or {}).get("inst", "BN"))
        fname = _pick_feed(g("feed", "auto"))
        fac = CHART_FEEDS.get(fname)
        if fac is None:
            return h._json({"error": "অজানা ফিড: %s (আছে: %s)" % (fname, ", ".join(CHART_FEEDS))}, 400)
        ctx = {"speed": g("speed", "1")}
        try:
            feed = fac(symbol, ctx)
        except Exception as e:
            return h._json({"error": str(e)}, 400)
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream; charset=utf-8")
        h.send_header("Cache-Control", "no-store")
        h.send_header("X-Accel-Buffering", "no")
        h.send_header("Connection", "close")
        h.end_headers()
        try:
            h.connection.settimeout(15)
        except Exception:
            pass
        ovs = parse_overlays(g("ov", "ema:20,ema:50,st:10:3"))
        bars = _agg(feed.history(days), tf)
        live = {}
        prev_snap = {}

        def arrays():
            ts = sorted(bars)
            return ts, [bars[t][0] for t in ts], [bars[t][1] for t in ts], [bars[t][2] for t in ts], [bars[t][3] for t in ts]

        def prev_close(ts, c):
            if not ts:
                return None
            d0 = ts[-1] // 1440
            for t, x in zip(reversed(ts), reversed(c)):
                if t // 1440 < d0:
                    return x
            return None
        ts, o_, h_, l_, c_ = arrays()
        pc = prev_close(ts, c_)
        inds = calc_overlays(ts, o_, h_, l_, c_, ovs) if ts else []
        _sse(wf, "history", {"symbol": symbol, "tf": tf, "feed": feed.name, "feeds": list(CHART_FEEDS), "note": feed.note,
                             "bars": [{"time": _ist_sec(t), "open": bars[t][0], "high": bars[t][1], "low": bars[t][2], "close": bars[t][3], "volume": bars[t][4]} for t in ts],
                             "ind": [{"id": i, "color": col, "data": [{"time": _ist_sec(t), "value": v} for t, v in dd.items() if v is not None]} for i, col, dd in inds],
                             "ltp": c_[-1] if c_ else None, "prev_close": pc, "tz": "IST",
                             **_chart_meta('replay' if feed.name == 'replay' else 'db', ts, tf)})
        if feed.name == "db" and g("signals", "1") == "0":
            return  # Stored history is a finite snapshot, not an idle stream.
        prev_snap = {t: tuple(bars[t]) for t in bars}
        lo_day, hi_day = (ts[0] // 1440, ts[-1] // 1440) if ts else (0, 0)
        want_sig = g("signals", "1") != "0"
        sig_done = not want_sig
        seen = set()
        sess_sent = False
        t0 = time.time()
        last_ping = time.time()
        next_poll = 0.0
        last_note = feed.note
        while time.time() - t0 < CHART_MAX_SECS:
            now = time.time()
            if _peer_closed(h.connection):
                break
            if not sig_done:
                sig_done = True
                cfgid = g("cfg")
                cs = CHART_CFG.get(cfgid) or default_settings()
                try:
                    cs = json.loads(json.dumps(cs))
                    cs.setdefault("general", {})["tf"] = tf
                    mk = backtest_markers(D, cs, tf, lo_day, hi_day) if ts else []
                    _sse(wf, "signals", {"markers": mk, "source": "backtest"})
                except Exception as e:
                    _sse(wf, "status", {"msg": "সিগন্যাল তৈরি হয়নি: %s" % e})
            if now >= next_poll:
                next_poll = now + max(0.5, feed.interval)
                try:
                    rows = feed.poll()
                except Exception as e:
                    rows = None
                    feed.note = "⚠ ফিড ত্রুটি: %s" % e
                if rows:
                    lt = {}
                    _agg(rows, tf, lt)
                    for b in lt:
                        bars[b] = lt[b]
                    chg = [b for b in sorted(bars) if prev_snap.get(b) != tuple(bars[b])]
                    if chg:
                        ts, o_, h_, l_, c_ = arrays()
                        inds = calc_overlays(ts, o_, h_, l_, c_, ovs)
                        cset = set(chg)
                        _sse(wf, "bar", {"bars": [{"time": _ist_sec(b), "open": bars[b][0], "high": bars[b][1], "low": bars[b][2], "close": bars[b][3], "volume": bars[b][4]} for b in chg],
                                         "ind": [{"id": i, "color": col, "points": [{"time": _ist_sec(t), "value": v} for t, v in dd.items() if t in cset]} for i, col, dd in inds],
                                         "ltp": c_[-1], "prev_close": prev_close(ts, c_), **_chart_meta(feed.name, ts, tf)})
                        for b in chg:
                            prev_snap[b] = tuple(bars[b])
                if feed.note != last_note:
                    last_note = feed.note
                    _sse(wf, "status", {"msg": feed.note})
                sess = PAPER.get("sess")
                if sess and _symbol_inst(sess.get("inst")) == _symbol_inst(symbol):
                    mk = session_markers(sess, tf, seen)
                    if mk:
                        _sse(wf, "signals", {"markers": mk, "source": "session", "append": True})
                last_ping = time.time()
            if time.time() - last_ping > 15:
                wf.write(b": ping\n\n")
                wf.flush()
                last_ping = time.time()
            time.sleep(0.4)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout, OSError):
        pass
    except Exception:
        traceback.print_exc()
    finally:
        STREAM_STATS["open"] -= 1
        STREAM_SEM.release()
        try:
            h.close_connection = True
        except Exception:
            pass


# ---------------- হেডার-টিকার (/api/ticker) ----------------
TICK_CACHE = {"t": 0.0, "v": None, "key": None}
_TICK_LOCK = threading.Lock()
TICK_NAMES = [("N50", "NIFTY 50"), ("BN", "BANK NIFTY"), ("FIN", "FIN NIFTY"), ("SEN", "SENSEX")]


def _ticker_db_items():
    src=DATA.get("src") or {}
    if src.get("mode")!="db" or not src.get("db_dir"):
        return {}
    path=_ChartPath(src["db_dir"]).resolve()/"gb.db"
    out={}
    with _chart_close(_chart_sql.connect(path.as_uri()+"?mode=ro",uri=True,timeout=1)) as c:
        deadline=time.monotonic()+5
        c.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
        for k,nm in TICK_NAMES:
            last=c.execute("SELECT t,c FROM bars WHERE instr=? AND t%1440 BETWEEN 555 AND 929 AND c>0 ORDER BY t DESC LIMIT 1",(k,)).fetchone()
            if not last or not math.isfinite(last[1]):
                continue
            prev=c.execute("SELECT c FROM bars WHERE instr=? AND t<? AND t%1440 BETWEEN 555 AND 929 AND c>0 ORDER BY t DESC LIMIT 1",(k,last[0]//1440*1440)).fetchone()
            pc=prev[0] if prev and math.isfinite(prev[0]) else None
            out[k]={"ltp":last[1],"chg":last[1]-pc if pc else None,"pct":(last[1]/pc-1)*100 if pc else None,"src":"db",**_chart_meta("db",[last[0]],1)}
    return out


def ticker_data():
    src=DATA.get("src") or {}
    key=(src.get("db_dir"),src.get("inst"),src.get("market_only"))
    with _TICK_LOCK:
        if TICK_CACHE.get("key")==key and TICK_CACHE["v"] is not None and time.monotonic()-TICK_CACHE["t"]<15:
            return TICK_CACHE["v"]
        result=_ticker_uncached()
        TICK_CACHE.update(t=time.monotonic(),v=result,key=key)
        return result


def _ticker_uncached():
    """Upstox টোকেন থাকলে লাইভ (আজকের ওপেনের তুলনায়), না থাকলে ডেটাবেসের শেষ ক্লোজ (আগের দিনের ক্লোজের তুলনায়) — শুধু লোড করা সিম্বলের জন্য। ১৫ সেকেন্ড ক্যাশ"""
    try:
        local=_ticker_db_items()
    except (_chart_sql.Error, OSError, ValueError):
        local={}
    D = DATA.get("D")
    inst = (DATA.get("src") or {}).get("inst")
    try:
        tok = profile_token(get_current_user(), "upstox") if _chart_session() and not (DATA.get("src") or {}).get("market_only") else ""
    except Exception:
        tok = ""
    items, live_n = [], 0
    for k, nm in TICK_NAMES:
        it = {"sym": k, "name": nm, "ltp": None, "chg": None, "pct": None, "src": None}
        if tok and k in LIVE_KEYS and _chart_session():
            try:
                st, rows = make_feed("upstox").spot_today(LIVE_KEYS[k])
                if st == 200 and rows:
                    ltp, ref = rows[-1][4], rows[0][1]
                    it.update(ltp=ltp, chg=None, pct=None, src="upstox", **_chart_meta('upstox',[rows[-1][0]],1))
                    live_n += 1
            except Exception:
                pass
        if it['ltp'] is None and k in local:
            it.update(local[k])
        if it["ltp"] is None and D is not None and ((inst or "BN") == k):
            days = np.unique(D.day)
            if len(days) >= 2:
                last_d, prev_d = days[-1], days[-2]
                ltp = float(D.c[D.day == last_d][-1])
                pc = float(D.c[D.day == prev_d][-1])
                it.update(ltp=ltp, chg=ltp - pc, pct=(ltp - pc) / pc * 100 if pc else 0, src="db")
        items.append(it)
    out = {"items": items, "live": live_n > 0, "t": dt.datetime.now().strftime("%H:%M:%S")}
    return out
