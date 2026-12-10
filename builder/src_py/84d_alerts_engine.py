# ============================================================
# Alerts Center ইঞ্জিন: নিয়ম (rules) + ইভেন্ট-লগ (SQLite: gb_alerts.db) + ব্যাকগ্রাউন্ড মূল্যায়ক
# * DEMO ডেটায় কখনো ট্রিগার হয় না (নকল দামে অ্যালার্ট বিপজ্জনক) — নিয়ম "paused_demo" দেখায়
# * শর্ত ঠিক false→true হওয়ার মুহূর্তে একবার ফায়ার করে (কুলডাউনসহ), 'once' হলে ফায়ারের পর বন্ধ
# ============================================================
import sqlite3 as _sq3

ALERTS = {"db": None, "lock": threading.Lock(), "thread": None, "last_run": None, "last_err": None}
ALERT_KINDS = {
    "price": "দাম", "ema_cross": "EMA ক্রসওভার", "rsi": "RSI", "macd": "MACD ক্রস", "breakout": "ব্রেকআউট/ব্রেকডাউন",
    "volume": "ভলিউম স্পাইক", "portfolio": "পোর্টফোলিও", "sl_target": "স্টপ-লস / টার্গেট", "algo": "অ্যালগো", "data": "ডেটা সংযোগ", "system": "সিস্টেম"}
_RULE_KINDS = ("price", "ema_cross", "rsi", "macd", "breakout", "volume", "portfolio", "sl_target")


def init_alerts(app_dir):
    os.makedirs(app_dir, exist_ok=True)
    p = os.path.join(app_dir, "gb_alerts.db")
    db = _sq3.connect(p, check_same_thread=False, timeout=15)
    db.row_factory = _sq3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS alert_rules(id TEXT PRIMARY KEY, user_id TEXT, name TEXT, kind TEXT, symbol TEXT, tf TEXT, cond TEXT, severity TEXT,
        enabled INTEGER, notify INTEGER, once INTEGER, created TEXT, last_fired TEXT, state TEXT, status TEXT);
    CREATE TABLE IF NOT EXISTS alert_events(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, rule_id TEXT, ts TEXT, kind TEXT, severity TEXT, title TEXT, body TEXT, read INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS ix_ev ON alert_events(user_id, ts);
    """)
    if "evidence" not in {r[1] for r in db.execute("PRAGMA table_info(alert_events)")}:
        db.execute("ALTER TABLE alert_events ADD COLUMN evidence TEXT")
    db.commit()
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass
    ALERTS["db"] = db
    if ALERTS["thread"] is None:
        t = threading.Thread(target=_alert_loop, daemon=True)
        ALERTS["thread"] = t
        t.start()


def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def _insert_alert_event(db, uid, kind, severity, title, body, rule_id, evidence):
    db.execute("INSERT INTO alert_events(user_id,rule_id,ts,kind,severity,title,body,read,evidence) VALUES(?,?,?,?,?,?,?,0,?)", (uid, rule_id, _now(), kind, severity, title, body, None if evidence is None else json.dumps(evidence, sort_keys=True, default=str)))
    db.execute("DELETE FROM alert_events WHERE user_id=? AND id NOT IN (SELECT id FROM alert_events WHERE user_id=? ORDER BY id DESC LIMIT 1000)", (uid, uid))


def log_event(uid, kind, severity, title, body="", rule_id="", evidence=None):
    db=ALERTS["db"]
    if db is None:
        return
    with ALERTS["lock"], db:
        _insert_alert_event(db, uid, kind, severity, title, body, rule_id, evidence)


def _rows(q, a=()):
    with ALERTS["lock"]:
        return [dict(r) for r in ALERTS["db"].execute(q, a)]


def _weekly(rows):
    out, cur = [], None
    for r in rows:
        wk = dt.datetime.fromtimestamp(r[0], dt.timezone.utc).isocalendar()[:2]
        if cur is None or cur[0] != wk:
            if cur:
                out.append(cur[1])
            cur = [wk, list(r)]
        else:
            b = cur[1]
            b[2] = max(b[2], r[2]); b[3] = min(b[3], r[3]); b[4] = r[4]; b[5] += r[5]
    if cur:
        out.append(cur[1])
    return out


def _cmp(op, a, b):
    return a > b if op == ">" else a < b if op == "<" else a >= b if op == ">=" else a <= b


def eval_rule(rule, uid, *, daily):
    """→ (state: True/False/None, msg, demo). state=None = मूल्यায়ন সম্ভব নয়"""
    k, c, sym = rule["kind"], rule["cond"], rule.get("symbol") or ""
    if k == "portfolio":
        pa = mkt_portfolio_analytics(uid)
        if pa.get("empty"):
            return None, "হোল্ডিং নেই", False
        v = pa["pnl_pct"] if c.get("metric", "pnl_pct") == "pnl_pct" else (pa["day"] / pa["value"] * 100 if pa["value"] else 0)
        return _cmp(c.get("op", "<"), v, float(c.get("value", 0))), "পোর্টফোলিও %s = %.2f%%" % ("P&L" if c.get("metric", "pnl_pct") == "pnl_pct" else "আজকের পরিবর্তন", v), pa["demo"]
    if k == "sl_target":
        hs = [h_ for h_ in STORE.list_holdings(uid) if (h_.get("status") or "OPEN") == "OPEN" and (not sym or h_["symbol"] == sym)]
        for h_ in hs:
            rr, dm, _e = daily(h_["symbol"])
            if dm: return None, "DEMO data not evaluated", True
            ltp = rr[-1][4]
            if h_.get("sl") and ltp <= h_["sl"]:
                return True, "%s স্টপ-লস ছুঁয়েছে: %.2f ≤ %.2f" % (h_["symbol"], ltp, h_["sl"]), dm
            if h_.get("target") and ltp >= h_["target"]:
                return True, "%s টার্গেট ছুঁয়েছে: %.2f ≥ %.2f" % (h_["symbol"], ltp, h_["target"]), dm
        return False, "SL/টার্গেট ছোঁয়নি", False
    rr, demo, _e = daily(sym)
    if demo: return None, "DEMO data not evaluated", True
    if rule.get("tf") == "W":
        rr = _weekly(rr)
    t, o, h, l, cl, v = _arr(rr)
    if len(cl) < (30 if rule.get("tf") == "W" else 60):
        return None, "ডেটা কম", demo
    if k == "price":
        return _cmp(c.get("op", ">"), cl[-1], float(c["value"])), "%s = %.2f (%s %s)" % (sym, cl[-1], c.get("op", ">"), c["value"]), demo
    if k == "rsi":
        r = rsi_calc(cl, int(c.get("n", 14)))[-1]
        return _cmp(c.get("op", ">"), r, float(c["value"])), "%s RSI = %.1f" % (sym, r), demo
    if k == "ema_cross":
        f, s_ = _ema(cl, int(c.get("fast", 20))), _ema(cl, int(c.get("slow", 50)))
        up = f[-2] <= s_[-2] and f[-1] > s_[-1]
        dn = f[-2] >= s_[-2] and f[-1] < s_[-1]
        d = c.get("dir", "up")
        return (up if d == "up" else dn), "%s EMA%s/%s %s-ক্রস" % (sym, c.get("fast", 20), c.get("slow", 50), "ঊর্ধ্বমুখী" if d == "up" else "নিম্নমুখী"), demo
    if k == "macd":
        m, sg, _h = macd_calc(cl)
        up = m[-2] <= sg[-2] and m[-1] > sg[-1]
        dn = m[-2] >= sg[-2] and m[-1] < sg[-1]
        d = c.get("dir", "bull")
        return (up if d == "bull" else dn), "%s MACD %s ক্রস" % (sym, "বুলিশ" if d == "bull" else "বেয়ারিশ"), demo
    if k == "breakout":
        n = int(c.get("lookback", 20))
        hi, lo = h[-n - 1:-1].max(), l[-n - 1:-1].min()
        d = c.get("dir", "up")
        return (cl[-1] > hi if d == "up" else cl[-1] < lo), "%s %d-দিনের %s %s" % (sym, n, "হাই" if d == "up" else "লো", "ভেঙেছে" if True else ""), demo
    if k == "volume":
        avg = v[-21:-1].mean()
        if not np.isfinite(avg) or not np.isfinite(v[-1]) or avg <= 0:
            return None, "observed volume unavailable", False
        return (avg > 0 and v[-1] > float(c.get("mult", 2)) * avg), "%s ভলিউম %.1f× গড়" % (sym, v[-1] / avg if avg else 0), demo
    return None, "অজানা ধরন", demo


ALERT_MAX_BAR_AGE_DAYS = 7


def _alert_observed_day(stamp):
    if type(stamp) is not int or not 0 <= stamp < 2**40:
        raise ValueError("invalid alert observation time")
    return dt.date(1970,1,1) + dt.timedelta(days=stamp//86400)


def alert_evidence(rule, msg, prev_state, rows, today):
    """Persist evidence from the same observations used for this trigger."""
    out = {"rule": {"kind": rule["kind"], "symbol": rule.get("symbol") or None, "tf": rule.get("tf") or None, "cond": rule["cond"]},
           "observation": msg, "demo": False, "evaluated_at": _now(), "state_before": prev_state,
           "bar_date": None, "bar_age_days": None, "bar_close": None, "bars": None, "source": None}
    sym=rule.get("symbol") or ""
    if rule["kind"] in ("portfolio","sl_target") or not sym or not rows:
        out["bar_note"]="no single price bar; derived from holdings/stored daily quotes"
        return out
    if rule.get("tf")=="W":
        rows=_weekly(rows)
    day=_alert_observed_day(rows[-1][0])
    out.update(bar_date=day.isoformat(),bar_age_days=(today-day).days,bars=len(rows),
               bar_close=str(rows[-1][4]),source="stored_daily")
    return out


def run_rules(uid=None):
    """Record one event per observed transition; an outage cannot rearm it."""
    q = "SELECT * FROM alert_rules WHERE enabled=1" + (" AND user_id=?" if uid else "")
    res = []
    today=dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))).date()
    db=ALERTS["db"]
    for r in _rows(q, (uid,) if uid else ()):
        raw_condition=r["cond"]
        r["cond"] = json.loads(raw_condition or "{}")
        snapshots={}
        def daily(sym):
            if sym not in snapshots:
                rows,demo,error=md_daily(sym)
                if not demo:
                    if error or not rows:
                        raise ValueError("price history unavailable")
                    age=(today-_alert_observed_day(rows[-1][0])).days
                    if not 0<=age<=ALERT_MAX_BAR_AGE_DAYS:
                        raise ValueError("stale or future price observation")
                    if not math.isfinite(rows[-1][4]) or rows[-1][4]<=0:
                        raise ValueError("invalid price observation")
                snapshots[sym]=(tuple(tuple(row) for row in rows),demo,error)
            return snapshots[sym]
        try:
            st, msg, demo = eval_rule(r, r["user_id"],daily=daily)
        except Exception as e:
            st, msg, demo = None, "ত্রুটি: %s" % str(e)[:80], False
        status = "paused_demo" if demo else ("error" if st is None else "watching")
        fire=False
        with ALERTS["lock"], db:
            current=db.execute("SELECT * FROM alert_rules WHERE id=? AND user_id=?",
                               (r["id"],r["user_id"])).fetchone()
            if current is None or not current["enabled"] or current["cond"]!=raw_condition or any(
                    current[k]!=r[k] for k in ("kind","symbol","tf","name","severity","notify","once")):
                continue  # Deleted, disabled or edited while the data was fetched.
            prev=current["state"]=="1"
            observed=st is not None and not demo
            fire=observed and bool(st) and not prev
            state=("1" if st else "0") if observed else current["state"]
            db.execute("UPDATE alert_rules SET state=?, status=? WHERE id=? AND user_id=?",
                       (state,status,r["id"],r["user_id"]))
            if fire:
                title = "%s — %s" % (r["name"] or ALERT_KINDS.get(r["kind"], r["kind"]), msg)
                rows=snapshots.get(r["symbol"],((),))[0]
                evidence=alert_evidence(r,msg,prev,rows,today)
                _insert_alert_event(db,r["user_id"],r["kind"],r["severity"],title,
                                    "শর্ত পূর্ণ হয়েছে (দৈনিক ডেটা)",r["id"],evidence)
                db.execute("UPDATE alert_rules SET last_fired=?, enabled=? WHERE id=? AND user_id=?",
                           (_now(),0 if r["once"] else 1,r["id"],r["user_id"]))
        if fire and r["notify"]:
            try:
                send_alert(r["user_id"], "alert_rule", "🔔 " + title)
            except Exception:
                pass
        res.append({"id": r["id"], "status": status, "state": st, "msg": msg, "fired": fire})
    ALERTS["last_run"] = _now()
    return res

def _alert_loop():
    time.sleep(20)
    while True:
        try:
            run_rules()
        except Exception as e:
            ALERTS["last_err"] = str(e)[:150]
        time.sleep(120)


def alerts_api(path, b, uid):
    if not ALERTS["db"]:
        raise ValueError("অ্যালার্ট স্টোর চালু নেই")
    if path == "rules":
        rs = _rows("SELECT * FROM alert_rules WHERE user_id=? ORDER BY created DESC", (uid,))
        for r in rs:
            r["cond"] = json.loads(r["cond"] or "{}")
        return {"items": rs, "kinds": ALERT_KINDS, "last_run": ALERTS["last_run"], "last_err": ALERTS["last_err"], "source": mdata_status()}
    if path == "save":
        k = b.get("kind")
        if k not in _RULE_KINDS:
            raise ValueError("অজানা ধরন")
        sym = str(b.get("symbol", "")).upper().strip()
        if k not in ("portfolio", "sl_target") and sym not in SECTOR_OF:
            raise ValueError("সিম্বল NIFTY-50 ইউনিভার্সে নেই")
        c = b.get("cond") or {}
        if k in ("price", "rsi") and c.get("value") in (None, ""):
            raise ValueError("মান দিন")
        rid = b.get("id") or ("al_" + uuid.uuid4().hex[:8])
        sev = b.get("severity") if b.get("severity") in ("info", "warning", "critical") else "info"
        with ALERTS["lock"]:
            ex = ALERTS["db"].execute("SELECT 1 FROM alert_rules WHERE id=? AND user_id=?", (rid, uid)).fetchone()
            vals = (b.get("name") or "", k, sym, b.get("tf") if b.get("tf") in ("D", "W") else "D", json.dumps(c), sev, 1 if b.get("enabled", True) else 0, 1 if b.get("notify") else 0, 1 if b.get("once") else 0)
            if ex:
                ALERTS["db"].execute("UPDATE alert_rules SET name=?,kind=?,symbol=?,tf=?,cond=?,severity=?,enabled=?,notify=?,once=?,state='0' WHERE id=? AND user_id=?", vals + (rid, uid))
            else:
                ALERTS["db"].execute("INSERT INTO alert_rules VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rid, uid) + vals + (_now(), "", "0", "new"))
            ALERTS["db"].commit()
        return {"ok": True, "id": rid}
    if path == "delete":
        with ALERTS["lock"]:
            ALERTS["db"].execute("DELETE FROM alert_rules WHERE id=? AND user_id=?", (b.get("id"), uid)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "toggle":
        with ALERTS["lock"]:
            ALERTS["db"].execute("UPDATE alert_rules SET enabled=?, state='0' WHERE id=? AND user_id=?", (1 if b.get("enabled") else 0, b.get("id"), uid)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "events":
        lim = max(1, min(int(b.get("limit") or 50), 500))
        q, a = "SELECT * FROM alert_events WHERE user_id=?", [uid]
        if b.get("kind"):
            q += " AND kind=?"; a.append(b["kind"])
        items = _rows(q + " ORDER BY id DESC LIMIT ?", tuple(a) + (lim,))
        for it in items:
            it["evidence"] = json.loads(it["evidence"]) if it.get("evidence") else None
        un = _rows("SELECT COUNT(*) n FROM alert_events WHERE user_id=? AND read=0", (uid,))[0]["n"]
        return {"items": items, "unread": un}
    if path == "ack":
        with ALERTS["lock"]:
            ALERTS["db"].execute("UPDATE alert_events SET read=1 WHERE user_id=?", (uid,)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "clear":
        with ALERTS["lock"]:
            ALERTS["db"].execute("DELETE FROM alert_events WHERE user_id=?", (uid,)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "run":
        return {"results": run_rules(uid)}
    raise ValueError("অজানা API: alerts/" + path)


def _q_pm_users():
    try:
        return [r["user_id"] for r in _q_pm("SELECT user_id FROM mp_account")]
    except Exception:
        return []


def _q_pm(q):
    with PM["lock"]:
        return [dict(r) for r in PM["db"].execute(q)]
