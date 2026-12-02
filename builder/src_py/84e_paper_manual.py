# ============================================================
# Paper Trading (ম্যানুয়াল ভার্চুয়াল অ্যাকাউন্ট) — সম্পূর্ণ সিমুলেটেড, কোনো ব্রোকার-কল নেই
# * MARKET / LIMIT / SL / SL-M, ইকুইটি (CNC) ও ইন্ট্রাডে (MIS, ২০% মার্জিন, শর্টসহ)
# * দাম: দৈনিক বন্ধ-দাম (Yahoo বিলম্বিত); পরের দিনের বার এলে তার হাই/লো দিয়ে পেন্ডিং অর্ডার/SL/টার্গেট ট্রিগার
# * DEMO দামে ফিল ডিফল্টে বন্ধ — "প্র্যাকটিস মোড" চালু করলে চলে, ট্রেডে demo=1 চিহ্ন থাকে
# ============================================================
PM = {"db": None, "lock": threading.RLock()}
PM_MARGIN = {"CNC": 1.0, "MIS": 0.2}


def init_manual_paper(app_dir):
    db = _sq3.connect(os.path.join(app_dir, "gb_paper.db"), check_same_thread=False, timeout=15)
    db.row_factory = _sq3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS mp_account(user_id TEXT PRIMARY KEY, cash REAL, capital REAL, allow_demo INTEGER DEFAULT 0, created TEXT);
    CREATE TABLE IF NOT EXISTS mp_orders(id TEXT PRIMARY KEY, user_id TEXT, ts TEXT, sym TEXT, side TEXT, otype TEXT, product TEXT, qty INTEGER, price REAL, trigger_p REAL, sl REAL, target REAL,
        status TEXT, fill_price REAL, fill_ts TEXT, note TEXT, demo INTEGER);
    CREATE TABLE IF NOT EXISTS mp_positions(user_id TEXT, sym TEXT, product TEXT, qty INTEGER, avg REAL, sl REAL, target REAL, opened TEXT, demo INTEGER, PRIMARY KEY(user_id,sym,product));
    CREATE TABLE IF NOT EXISTS mp_trades(id TEXT PRIMARY KEY, user_id TEXT, sym TEXT, side TEXT, qty INTEGER, entry REAL, exit_p REAL, entry_ts TEXT, exit_ts TEXT, pnl REAL, charges REAL, reason TEXT,
        product TEXT, note TEXT, tags TEXT, rating INTEGER, demo INTEGER);
    """)
    db.commit()
    PM["db"] = db


def _q(q, a=()):
    with PM["lock"]:
        return [dict(r) for r in PM["db"].execute(q, a)]


def _x(q, a=()):
    with PM["lock"]:
        PM["db"].execute(q, a)
        PM["db"].commit()


def _pm_acct(uid):
    r = _q("SELECT * FROM mp_account WHERE user_id=?", (uid,))
    if r:
        return r[0]
    cap = float(STORE.get_profile_secret(uid)["prefs"].get("default_capital") or 100000)
    _x("INSERT INTO mp_account VALUES(?,?,?,0,?)", (uid, cap, cap, _now()))
    return _pm_acct(uid)


def pm_last(sym):
    rr, demo, err = md_daily(sym)
    if not rr:
        raise ValueError("No verified stored price for "+sym)
    b = rr[-1]
    prices=[float(b[i]) for i in (4,2,3)]
    if not all(math.isfinite(x) and x>0 for x in prices) or not prices[2]<=prices[0]<=prices[1]:
        raise ValueError("Invalid stored quote for "+sym)
    return {"ltp": prices[0], "hi": prices[1], "lo": prices[2], "day": dt.datetime.fromtimestamp(b[0], dt.timezone.utc).date().isoformat(), "demo": demo,"source":"demo" if demo else "stored_daily","live":False}


def _charges(uid, turnover):
    p = STORE.get_profile_secret(uid)["prefs"]
    return float(p.get("default_brokerage") or 0) + turnover * float(p.get("default_charges_pct") or 0) / 100.0


def _slip(uid):
    return float(STORE.get_profile_secret(uid)["prefs"].get("default_slip") or 0)


def _margin_used(uid):
    return sum(abs(p["qty"]) * p["avg"] * PM_MARGIN.get(p["product"], 1) for p in _q("SELECT * FROM mp_positions WHERE user_id=?", (uid,)))


def _close_part(uid, pos, qty, px, reason, order_note=""):
    """পজিশনের qty অংশ px-এ বন্ধ → ট্রেড রেকর্ড + ক্যাশ"""
    long = pos["qty"] > 0
    pnl = (px - pos["avg"]) * qty if long else (pos["avg"] - px) * qty
    ch = _charges(uid, qty * px)
    _x("INSERT INTO mp_trades VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("tr_" + uuid.uuid4().hex[:8], uid, pos["sym"], "LONG" if long else "SHORT", qty, pos["avg"], px, pos["opened"], _now(), pnl - ch, ch, reason, pos["product"], order_note, "", 0, pos["demo"]))
    _x("UPDATE mp_account SET cash=cash+? WHERE user_id=?", (pnl - ch, uid))
    nq = pos["qty"] - qty if long else pos["qty"] + qty
    if nq == 0:
        _x("DELETE FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, pos["sym"], pos["product"]))
    else:
        _x("UPDATE mp_positions SET qty=? WHERE user_id=? AND sym=? AND product=?", (nq, uid, pos["sym"], pos["product"]))


def _fill(uid, o, px, demo):
    """অর্ডার px-এ ফিল; নেটিং + মার্জিন-চেক। ব্যর্থ হলে REJECTED"""
    sym, prod, qty = o["sym"], o["product"], int(o["qty"])
    sgn = 1 if o["side"] == "BUY" else -1
    pos = (_q("SELECT * FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, sym, prod)) or [None])[0]
    acct = _pm_acct(uid)
    if pos and (pos["qty"] > 0) != (sgn > 0):
        cq = min(qty, abs(pos["qty"]))
        _close_part(uid, pos, cq, px, "ORDER")
        rest = qty - cq
        if rest <= 0:
            _x("UPDATE mp_orders SET status='FILLED', fill_price=?, fill_ts=? WHERE id=?", (px, _now(), o["id"]))
            return
        qty = rest
        pos = None
    if sgn < 0 and prod == "CNC":
        _x("UPDATE mp_orders SET status='REJECTED', note=? WHERE id=?", ("CNC-তে শর্ট সেল নেই — MIS ব্যবহার করুন", o["id"]))
        return
    need = qty * px * PM_MARGIN.get(prod, 1)
    avail = acct["cash"] - _margin_used(uid)
    if need > avail + 1e-6:
        _x("UPDATE mp_orders SET status='REJECTED', note=? WHERE id=?", ("মার্জিন অপর্যাপ্ত: দরকার %.0f, আছে %.0f" % (need, avail), o["id"]))
        return
    ch = _charges(uid, qty * px)
    _x("UPDATE mp_account SET cash=cash-? WHERE user_id=?", (ch, uid))
    if pos:
        nq = pos["qty"] + sgn * qty
        avg = (abs(pos["qty"]) * pos["avg"] + qty * px) / abs(nq)
        _x("UPDATE mp_positions SET qty=?, avg=? WHERE user_id=? AND sym=? AND product=?", (nq, avg, uid, sym, prod))
    else:
        _x("INSERT INTO mp_positions VALUES(?,?,?,?,?,?,?,?,?)", (uid, sym, prod, sgn * qty, px, o["sl"], o["target"], _now(), 1 if demo else 0))
    if o["sl"] or o["target"]:
        _x("UPDATE mp_positions SET sl=COALESCE(?,sl), target=COALESCE(?,target) WHERE user_id=? AND sym=? AND product=?", (o["sl"], o["target"], uid, sym, prod))
    _x("UPDATE mp_orders SET status='FILLED', fill_price=?, fill_ts=? WHERE id=?", (px, _now(), o["id"]))


def pm_tick(uid):
    """পেন্ডিং অর্ডার + পজিশনের SL/টার্গেট মূল্যায়ন (পরের দিনের বারের হাই/লো, নইলে শুধু LTP)"""
    for o in _q("SELECT * FROM mp_orders WHERE user_id=? AND status='OPEN'", (uid,)):
        try:
            L = pm_last(o["sym"])
        except Exception:
            continue
        newbar = L["day"] > o["ts"][:10]
        hi, lo = (L["hi"], L["lo"]) if newbar else (L["ltp"], L["ltp"])
        buy, px_ = o["side"] == "BUY", o["price"]
        trg = o["trigger_p"]
        hit = None
        if o["otype"] == "LIMIT":
            if buy and lo <= px_:
                hit = min(px_, L["ltp"]) if not newbar else px_
            if not buy and hi >= px_:
                hit = max(px_, L["ltp"]) if not newbar else px_
        elif o["otype"] in ("SL", "SL-M"):
            if buy and hi >= trg:
                hit = max(trg, px_ or trg) if o["otype"] == "SL" else trg
            if not buy and lo <= trg:
                hit = min(trg, px_ or trg) if o["otype"] == "SL" else trg
        if hit is not None and (not L["demo"] or _pm_acct(uid)["allow_demo"]):
            _fill(uid, o, hit, L["demo"])
    for p in _q("SELECT * FROM mp_positions WHERE user_id=?", (uid,)):
        try:
            L = pm_last(p["sym"])
        except Exception:
            continue
        if L["demo"] and not _pm_acct(uid)["allow_demo"]:
            continue
        newbar = L["day"] > p["opened"][:10]
        hi, lo = (L["hi"], L["lo"]) if newbar else (L["ltp"], L["ltp"])
        long = p["qty"] > 0
        sl_hit = p["sl"] and ((lo <= p["sl"]) if long else (hi >= p["sl"]))
        tg_hit = p["target"] and ((hi >= p["target"]) if long else (lo <= p["target"]))
        if sl_hit:
            _close_part(uid, p, abs(p["qty"]), p["sl"], "STOP-LOSS")
        elif tg_hit:
            _close_part(uid, p, abs(p["qty"]), p["target"], "TARGET")


def pm_perf(trs):
    if not trs:
        return {"n": 0}
    pn = np.array([t["pnl"] for t in trs], dtype=float)
    eq = np.cumsum(pn)
    pk = np.maximum.accumulate(np.concatenate([[0], eq]))[1:]
    w, l_ = pn[pn > 0], pn[pn <= 0]
    return {"n": len(pn), "win": float((pn > 0).mean() * 100), "net": float(pn.sum()), "avg_win": float(w.mean()) if len(w) else 0, "avg_loss": float(l_.mean()) if len(l_) else 0,
            "pf": float(w.sum() / abs(l_.sum())) if len(l_) and l_.sum() != 0 else None, "maxdd": float((eq - pk).min()), "curve": [round(float(x), 2) for x in eq], "best": float(pn.max()), "worst": float(pn.min())}


def pm_status(uid):
    pm_tick(uid)
    a = _pm_acct(uid)
    pos = _q("SELECT * FROM mp_positions WHERE user_id=?", (uid,))
    unreal, exp = 0.0, {}
    for p in pos:
        try:
            L = pm_last(p["sym"])
            p["ltp"], p["demo_px"] = L["ltp"], L["demo"]
        except Exception:
            p["ltp"], p["demo_px"] = p["avg"], True
        p["upnl"] = (p["ltp"] - p["avg"]) * p["qty"]
        p["value"] = abs(p["qty"]) * p["ltp"]
        unreal += p["upnl"]
        sec = SECTOR_OF.get(p["sym"], "Other")
        exp[sec] = exp.get(sec, 0) + p["value"]
    trs = _q("SELECT * FROM mp_trades WHERE user_id=? ORDER BY exit_ts DESC", (uid,))
    mu = _margin_used(uid)
    return {"account": {"capital": a["capital"], "cash": a["cash"], "margin_used": mu, "available": a["cash"] - mu, "unrealized": unreal, "equity": a["cash"] + unreal, "realized": sum(t["pnl"] for t in trs), "allow_demo": bool(a["allow_demo"])},
            "positions": pos, "orders": _q("SELECT * FROM mp_orders WHERE user_id=? ORDER BY ts DESC LIMIT 60", (uid,)), "trades": trs[:200], "perf": pm_perf(list(reversed(trs))),
            "exposure": [{"name": k, "value": v, "pct": v / (sum(exp.values()) or 1) * 100} for k, v in sorted(exp.items(), key=lambda kv: -kv[1])], "src": mdata_status()}


def pm_api(path, b, uid):
    if not PM["db"]:
        raise ValueError("পেপার-স্টোর চালু নেই")
    if path == "status":
        return pm_status(uid)
    a = _pm_acct(uid)
    if path == "order":
        sym, side, ot, prod = str(b.get("sym", "")).upper(), b.get("side"), b.get("otype", "MARKET"), b.get("product", "MIS")
        if sym not in SECTOR_OF:
            raise ValueError("সিম্বল NIFTY-50 ইউনিভার্সে নেই")
        if side not in ("BUY", "SELL") or ot not in ("MARKET", "LIMIT", "SL", "SL-M") or prod not in PM_MARGIN:
            raise ValueError("অবৈধ অর্ডার-প্যারামিটার")
        qty = int(b.get("qty") or 0)
        if qty <= 0:
            raise ValueError("পরিমাণ ১ বা বেশি দিন")
        px = float(b["price"]) if b.get("price") not in (None, "") else None
        tr = float(b["trigger"]) if b.get("trigger") not in (None, "") else None
        if ot in ("LIMIT", "SL") and not px:
            raise ValueError("লিমিট দাম দিন")
        if ot in ("SL", "SL-M") and not tr:
            raise ValueError("ট্রিগার দাম দিন")
        sl = float(b["sl"]) if b.get("sl") not in (None, "", 0) else None
        tg = float(b["target"]) if b.get("target") not in (None, "", 0) else None
        if any(v is not None and (not math.isfinite(v) or v<=0) for v in (px,tr,sl,tg)):
            return {"ok":False,"error":"Order prices must be finite and positive"}
        try:
            L = pm_last(sym)
        except ValueError as exc:
            return {"ok":False,"error":str(exc)}
        if L["demo"] and not a["allow_demo"]:
            raise ValueError("বাজার-ডেটা DEMO — আসল দামে অর্ডার হয় না। Yahoo চালু করুন, নয়তো 'প্র্যাকটিস মোড' অন করুন।")
        oid = "od_" + uuid.uuid4().hex[:8]
        _x("INSERT INTO mp_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (oid, uid, _now(), sym, side, ot, prod, qty, px, tr, sl, tg, "OPEN", None, None, b.get("note") or "", 1 if L["demo"] else 0))
        o = _q("SELECT * FROM mp_orders WHERE id=?", (oid,))[0]
        if ot == "MARKET":
            sp = _slip(uid) / 100.0
            _fill(uid, o, L["ltp"] * (1 + sp if side == "BUY" else 1 - sp), L["demo"])
        order=_q("SELECT * FROM mp_orders WHERE id=?", (oid,))[0]
        if order["status"]=="REJECTED":
            return {"ok":False,"error":order["note"] or "Order rejected","order":order}
        return {"ok": True, "order": order}
    if path == "cancel":
        _x("UPDATE mp_orders SET status='CANCELLED' WHERE id=? AND user_id=? AND status='OPEN'", (b.get("id"), uid))
        return {"ok": True}
    if path == "close":
        p = (_q("SELECT * FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, b.get("sym"), b.get("product", "MIS"))) or [None])[0]
        if not p:
            raise ValueError("পজিশন নেই")
        try:
            L = pm_last(p["sym"])
        except ValueError as exc:
            return {"ok":False,"error":str(exc)}
        if L["demo"] and not a["allow_demo"]:
            return {"ok":False,"error":"Demo quote cannot close position without practice mode"}
        sp = _slip(uid) / 100.0
        _close_part(uid, p, abs(p["qty"]), L["ltp"] * (1 - sp if p["qty"] > 0 else 1 + sp), "MANUAL")
        return {"ok": True}
    if path == "setrisk":
        _x("UPDATE mp_positions SET sl=?, target=? WHERE user_id=? AND sym=? AND product=?", (float(b["sl"]) if b.get("sl") else None, float(b["target"]) if b.get("target") else None, uid, b.get("sym"), b.get("product", "MIS")))
        return {"ok": True}
    if path == "journal":
        _x("UPDATE mp_trades SET note=?, tags=?, rating=? WHERE id=? AND user_id=?", (str(b.get("note", ""))[:1000], str(b.get("tags", ""))[:200], int(b.get("rating") or 0), b.get("id"), uid))
        return {"ok": True}
    if path == "settings":
        _x("UPDATE mp_account SET allow_demo=? WHERE user_id=?", (1 if b.get("allow_demo") else 0, uid))
        return {"ok": True}
    if path == "reset":
        cap = float(b.get("capital") or a["capital"])
        for t in ("mp_orders", "mp_positions", "mp_trades"):
            _x("DELETE FROM %s WHERE user_id=?" % t, (uid,))
        _x("UPDATE mp_account SET cash=?, capital=? WHERE user_id=?", (cap, cap, uid))
        return {"ok": True}
    if path == "quote":
        try:
            return pm_last(str(b.get("sym", "")).upper())
        except ValueError as exc:
            return {"ok":False,"error":str(exc),"ltp":None,"live":False}
    raise ValueError("অজানা API: pm/" + path)
