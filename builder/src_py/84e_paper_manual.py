# ============================================================
# Paper Trading (ম্যানুয়াল ভার্চুয়াল অ্যাকাউন্ট) — সম্পূর্ণ সিমুলেটেড, কোনো ব্রোকার-কল নেই
# * MARKET / LIMIT / SL / SL-M, ইকুইটি (CNC) ও ইন্ট্রাডে (MIS, ২০% মার্জিন, শর্টসহ)
# * দাম: দৈনিক বন্ধ-দাম (Yahoo বিলম্বিত); পরের দিনের বার এলে তার হাই/লো দিয়ে পেন্ডিং অর্ডার/SL/টার্গেট ট্রিগার
# * DEMO দামে ফিল ডিফল্টে বন্ধ — "প্র্যাকটিস মোড" চালু করলে চলে, ট্রেডে demo=1 চিহ্ন থাকে
# ============================================================
PM = {"db": None, "lock": threading.RLock(), "worker": None, "stop": None, "last_cycle": None, "cycle_failures": 0}
# All public paper operations are serialized in one SQLite transaction.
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
    db.execute("CREATE TABLE IF NOT EXISTS mp_cost_schedule(user_id TEXT PRIMARY KEY, schedule_json TEXT NOT NULL, updated TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS mp_exec_quality(order_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, ts TEXT NOT NULL, sym TEXT NOT NULL, side TEXT NOT NULL, qty INTEGER NOT NULL, ref_price REAL NOT NULL, fill_price REAL NOT NULL, slippage_bps REAL NOT NULL, slippage_amount REAL NOT NULL, explicit_cost REAL, cost_json TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS mp_requests(user_id TEXT, request_id TEXT, fingerprint TEXT NOT NULL, response TEXT NOT NULL, PRIMARY KEY(user_id,request_id))")
    db.execute("CREATE TABLE IF NOT EXISTS mp_risk(user_id TEXT PRIMARY KEY, paused INTEGER NOT NULL DEFAULT 0 CHECK(paused IN (0,1)), daily_loss_limit REAL CHECK(daily_loss_limit>0))")
    db.execute("CREATE INDEX IF NOT EXISTS mp_trades_risk_day ON mp_trades(user_id,exit_ts)")
    # NULL means legacy fee basis is unknown. Never invent old entry fees.
    for table in ("mp_positions","mp_trades"):
        if "entry_fee" not in {r[1] for r in db.execute("PRAGMA table_info("+table+")")}:
            db.execute("ALTER TABLE "+table+" ADD COLUMN entry_fee REAL")
    db.commit()
    PM["db"] = db


def _q(q, a=()):
    with PM["lock"]:
        return [dict(r) for r in PM["db"].execute(q, a)]


def _x(q, a=()):
    with PM["lock"]:
        PM["db"].execute(q, a)


def _pm_acct(uid):
    r = _q("SELECT * FROM mp_account WHERE user_id=?", (uid,))
    if r:
        return r[0]
    cap = float(STORE.get_profile_secret(uid)["prefs"].get("default_capital") or 100000)
    if not math.isfinite(cap) or cap<=0:
        raise ValueError("Invalid paper capital")
    _x("INSERT INTO mp_account VALUES(?,?,?,0,?)", (uid, cap, cap, _now()))
    return _pm_acct(uid)


def _pm_risk(uid):
    row = (_q("SELECT paused,daily_loss_limit FROM mp_risk WHERE user_id=?", (uid,)) or
           [{"paused":0,"daily_loss_limit":None}])[0]
    day = _now()[:10]
    start = dt.date.fromisoformat(day)
    end = (start + dt.timedelta(days=1)).isoformat()
    closed = _q("SELECT pnl,entry_fee FROM mp_trades WHERE user_id=? AND exit_ts>=? AND exit_ts<?", (uid,day,end))
    known = all(t["entry_fee"] is not None and isinstance(t["pnl"],(int,float)) and
                math.isfinite(t["pnl"]) for t in closed)
    net = math.fsum(t["pnl"] for t in closed) if known else None
    limit = row["daily_loss_limit"]
    reason = ("emergency_pause" if row["paused"] else
              "daily_pnl_unknown" if limit is not None and net is None else
              "daily_loss_limit" if limit is not None and net <= -limit else None)
    return {"paused":bool(row["paused"]),"daily_loss_limit":limit,"realized_today":net,
            "day":day,"block_new_orders":reason is not None,"reason":reason}


def pm_last(sym):
    rr, demo, err = md_daily(sym)
    if not rr:
        raise ValueError("No verified stored price for "+sym)
    b = rr[-1]
    prices=[float(b[i]) for i in (4,2,3)]
    if not all(math.isfinite(x) and x>0 for x in prices) or not prices[2]<=prices[0]<=prices[1]:
        raise ValueError("Invalid stored quote for "+sym)
    return {"ltp": prices[0], "hi": prices[1], "lo": prices[2], "day": dt.datetime.fromtimestamp(b[0], dt.timezone.utc).date().isoformat(), "demo": demo,"source":"demo" if demo else "stored_daily","live":False}


def _cost_schedule(uid):
    r = _q("SELECT schedule_json FROM mp_cost_schedule WHERE user_id=?", (uid,))
    if not r:
        return None
    sch = json.loads(r[0]["schedule_json"])
    return sch if sch.get("rules") else None


def _cost_detail(uid, side, qty, px):
    """Schedule-based breakdown for one fill, or None when the user has no schedule."""
    sch = _cost_schedule(uid)
    return tc_fill_cost(sch, side, qty, px) if sch else None


def _charges(uid, turnover, side=None, qty=None, px=None):
    if side and qty and px:
        d = _cost_detail(uid, side, qty, px)
        if d is not None:
            return float(d["total"])
    p = STORE.get_profile_secret(uid)["prefs"]
    fee=float(p.get("default_brokerage") or 0)
    rate=float(p.get("default_charges_pct") or 0)
    if not all(math.isfinite(v) and v>=0 for v in (fee,rate,turnover)):
        raise ValueError("Invalid simulated charges")
    return fee+turnover*rate/100.0


def _slip(uid):
    v=float(STORE.get_profile_secret(uid)["prefs"].get("default_slip") or 0)
    if not math.isfinite(v) or not 0<=v<100:
        raise ValueError("Invalid simulated slippage")
    return v


def _margin_used(uid):
    return sum(abs(p["qty"]) * p["avg"] * PM_MARGIN.get(p["product"], 1) for p in _q("SELECT * FROM mp_positions WHERE user_id=?", (uid,)))


def _close_part(uid, pos, qty, px, reason, order_note="", demo=False):
    """পজিশনের qty অংশ px-এ বন্ধ → ট্রেড রেকর্ড + ক্যাশ"""
    long = pos["qty"] > 0
    pnl = (px - pos["avg"]) * qty if long else (pos["avg"] - px) * qty
    ch = _charges(uid, qty * px, "SELL" if long else "BUY", qty, px)
    basis=pos.get("entry_fee")
    allocated=basis*qty/abs(pos["qty"]) if basis is not None else None
    # Entry fee was already debited at open; attribute it to closed P&L,
    # but do not debit cash a second time.
    _x("INSERT INTO mp_trades(id,user_id,sym,side,qty,entry,exit_p,entry_ts,exit_ts,pnl,charges,reason,product,note,tags,rating,demo,entry_fee) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("tr_" + uuid.uuid4().hex[:8], uid, pos["sym"], "LONG" if long else "SHORT", qty, pos["avg"], px, pos["opened"], _now(), pnl - ch - (allocated or 0), ch+(allocated or 0), reason, pos["product"], order_note, "", 0, int(bool(pos["demo"] or demo)),allocated))
    _x("UPDATE mp_account SET cash=cash+? WHERE user_id=?", (pnl - ch, uid))
    nq = pos["qty"] - qty if long else pos["qty"] + qty
    if nq == 0:
        _x("DELETE FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, pos["sym"], pos["product"]))
    else:
        _x("UPDATE mp_positions SET qty=?,entry_fee=? WHERE user_id=? AND sym=? AND product=?", (nq, None if basis is None else max(0,basis-allocated), uid, pos["sym"], pos["product"]))
    return ch


def _record_execq(uid, o, px, ref, cost):
    """Execution-quality row for one filled market order; reference price must be observed."""
    if ref is None or not math.isfinite(ref) or ref<=0:
        return
    side=o["side"]; qty=int(o["qty"])
    bps=float(tc_slippage_bps(side,ref,px))
    amt=float((1 if side=="BUY" else -1)*(tc_d(px,"px")-tc_d(ref,"ref"))*qty)
    sch=_cost_schedule(uid)
    detail=None
    if sch:
        d=tc_fill_cost(sch,side,qty,px)
        detail=json.dumps({"components":{k:str(v) for k,v in d["components"].items()},"unknown":d["unknown"],"source":d["source"],"effective_from":d["effective_from"],"basis":"single fill of full order qty"})
    _x("INSERT OR REPLACE INTO mp_exec_quality VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(o["id"],uid,_now(),o["sym"],side,qty,float(ref),float(px),bps,amt,float(cost),detail))


def _fill(uid, o, px, demo, ref=None):
    """অর্ডার px-এ ফিল; নেটিং + মার্জিন-চেক। ব্যর্থ হলে REJECTED"""
    sym, prod, qty = o["sym"], o["product"], int(o["qty"])
    sgn = 1 if o["side"] == "BUY" else -1
    pos = (_q("SELECT * FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, sym, prod)) or [None])[0]
    if not math.isfinite(px) or px<=0:
        raise ValueError("Invalid fill price")
    # Recheck the row inside the transaction, including retries and pending fills.
    current=_q("SELECT status FROM mp_orders WHERE id=? AND user_id=?",(o["id"],uid))
    if not current or current[0]["status"]!="OPEN":
        return
    if _pm_risk(uid)["block_new_orders"]:
        _x("UPDATE mp_orders SET status='REJECTED',note=? WHERE id=? AND user_id=?",
           ("Paper risk guard blocks order fill",o["id"],uid))
        return
    acct = _pm_acct(uid)
    close_qty=min(qty,abs(pos["qty"])) if pos and (pos["qty"]>0)!=(sgn>0) else 0
    opening=qty-close_qty
    # Preflight the whole order; never partially close and then label it rejected.
    projected_cash=acct["cash"]
    projected_margin=_margin_used(uid)
    if close_qty:
        projected_cash+=(px-pos["avg"])*close_qty*(1 if pos["qty"]>0 else -1)-_charges(uid,close_qty*px,"SELL" if pos["qty"]>0 else "BUY",close_qty,px)
        projected_margin-=close_qty*pos["avg"]*PM_MARGIN[prod]
    if opening and sgn<0 and prod=="CNC":
        _x("UPDATE mp_orders SET status='REJECTED',note=? WHERE id=?",("CNC short sale not allowed",o["id"]))
        return
    ch=_charges(uid,opening*px,o["side"],opening,px) if opening else 0
    need=opening*px*PM_MARGIN[prod]+ch
    avail=projected_cash-projected_margin
    if opening and need>avail+1e-6:
        _x("UPDATE mp_orders SET status='REJECTED',note=? WHERE id=?",("Insufficient simulated margin including charges",o["id"]))
        return
    paid=0.0
    if close_qty:
        paid+=_close_part(uid,pos,close_qty,px,"ORDER",demo=demo)
        if not opening:
            _x("UPDATE mp_orders SET status='FILLED',fill_price=?,fill_ts=?,demo=? WHERE id=?",(px,_now(),int(bool(demo)),o["id"]))
            _record_execq(uid,o,px,ref,paid)
            return
        pos=None
    qty=opening
    _x("UPDATE mp_account SET cash=cash-? WHERE user_id=?", (ch, uid))
    if pos:
        nq = pos["qty"] + sgn * qty
        avg = (abs(pos["qty"]) * pos["avg"] + qty * px) / abs(nq)
        basis=pos.get("entry_fee")
        _x("UPDATE mp_positions SET qty=?, avg=?,entry_fee=?,demo=? WHERE user_id=? AND sym=? AND product=?", (nq, avg, None if basis is None else basis+ch, int(bool(pos["demo"] or demo)),uid, sym, prod))
    else:
        _x("INSERT INTO mp_positions(user_id,sym,product,qty,avg,sl,target,opened,demo,entry_fee) VALUES(?,?,?,?,?,?,?,?,?,?)", (uid, sym, prod, sgn * qty, px, o["sl"], o["target"], _now(), 1 if demo else 0,ch))
    if o["sl"] or o["target"]:
        _x("UPDATE mp_positions SET sl=COALESCE(?,sl), target=COALESCE(?,target) WHERE user_id=? AND sym=? AND product=?", (o["sl"], o["target"], uid, sym, prod))
    _x("UPDATE mp_orders SET status='FILLED', fill_price=?, fill_ts=?,demo=? WHERE id=?", (px, _now(),int(bool(demo)), o["id"]))
    _record_execq(uid,o,px,ref,paid+ch)


def pm_tick(uid):
    """পেন্ডিং অর্ডার + পজিশনের SL/টার্গেট মূল্যায়ন (পরের দিনের বারের হাই/লো, নইলে শুধু LTP)"""
    for o in _q("SELECT * FROM mp_orders WHERE user_id=? AND status='OPEN'", (uid,)):
        if _pm_risk(uid)["block_new_orders"]:
            _x("UPDATE mp_orders SET status='CANCELLED',note=? WHERE id=? AND user_id=?",
               ("Paper risk guard cancelled pending order",o["id"],uid))
            continue
        try:
            L = pm_last(o["sym"])
        except Exception:
            continue
        # Daily-only simulation must not execute against a bar that predates the ticket.
        if L["day"]<=o["ts"][:10]:
            continue
        newbar=True
        hi,lo=L["hi"],L["lo"]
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
        if L["day"]<=p["opened"][:10]:
            continue
        hi,lo=L["hi"],L["lo"]
        long = p["qty"] > 0
        sl_hit = p["sl"] and ((lo <= p["sl"]) if long else (hi >= p["sl"]))
        tg_hit = p["target"] and ((hi >= p["target"]) if long else (lo <= p["target"]))
        if sl_hit:
            _close_part(uid, p, abs(p["qty"]), p["sl"], "STOP-LOSS",demo=L["demo"])
        elif tg_hit:
            _close_part(uid, p, abs(p["qty"]), p["target"], "TARGET",demo=L["demo"])


def pm_worker_cycle():
    """Evaluate stored paper exposure even without any HTTP client.
    Each owner is an independent atomic transaction, serialized with UI
    writes. No real broker orders or dependence on the active UI profile.
    """
    owners=_q("""SELECT user_id FROM mp_positions
        UNION SELECT user_id FROM mp_orders WHERE status='OPEN'
        ORDER BY user_id""")
    failures=0
    for row in owners:
        with PM["lock"]:
            c=PM["db"]
            c.execute("BEGIN IMMEDIATE")
            try:
                pm_tick(row["user_id"])
                c.commit()
            except Exception:
                c.rollback()
                failures+=1
    with PM["lock"]:
        PM["last_cycle"]=_now()
        PM["cycle_failures"]=failures
    return {"owners":len(owners),"failures":failures}

def start_paper_worker(interval=120):
    if PM["db"] is None:raise ValueError("Paper store unavailable")
    if type(interval) is not int or not 10<=interval<=3600:
        raise ValueError("Invalid paper worker interval")
    with PM["lock"]:
        if PM["worker"] is not None and PM["worker"].is_alive():return False
        stop=threading.Event()
        PM["stop"]=stop
        def run():
            while not stop.is_set():
                try:pm_worker_cycle()
                except Exception:
                    with PM["lock"]:PM["cycle_failures"]+=1
                stop.wait(interval)
        worker=threading.Thread(target=run,name="greenbull-paper-worker",daemon=True)
        PM["worker"]=worker
        worker.start()
        return True

def stop_paper_worker():
    with PM["lock"]:
        worker,stop=PM["worker"],PM["stop"]
        if stop is not None:stop.set()
    if worker is not None:worker.join(timeout=5)
    return worker is None or not worker.is_alive()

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
    missing=[]
    for p in pos:
        try:
            L = pm_last(p["sym"])
            p["ltp"], p["demo_px"] = L["ltp"], L["demo"]
        except Exception:
            p["ltp"], p["demo_px"] = None, False
        if p["ltp"] is None or (p["demo_px"] and not a["allow_demo"]):
            p["ltp"]=None
            p["upnl"]=None
            p["value"]=None
            missing.append(p["sym"])
            continue
        p["upnl"] = (p["ltp"] - p["avg"]) * p["qty"]
        p["value"] = abs(p["qty"]) * p["ltp"]
        unreal += p["upnl"]
        sec = SECTOR_OF.get(p["sym"], "Other")
        exp[sec] = exp.get(sec, 0) + p["value"]
    trs = _q("SELECT * FROM mp_trades WHERE user_id=? ORDER BY exit_ts DESC", (uid,))
    mu = _margin_used(uid)
    basis_known=all(p["entry_fee"] is not None for p in pos) and all(t["entry_fee"] is not None for t in trs)
    open_fees=sum(p["entry_fee"] or 0 for p in pos) if basis_known else None
    realized=sum(t["pnl"] for t in trs) if basis_known else None
    delta=a["cash"]-a["capital"]-realized+open_fees if basis_known else None
    reconciled=basis_known and abs(delta)<0.005
    return {"account": {"capital": a["capital"], "cash": a["cash"], "margin_used": mu, "available": a["cash"] - mu, "unrealized": None if missing else unreal, "equity": None if missing else a["cash"] + unreal, "realized": realized if reconciled else None, "allow_demo": bool(a["allow_demo"]),"open_entry_fees":open_fees},
            "accounting":{"complete":bool(reconciled),"legacy_fee_basis":not basis_known,"difference":delta,"simulation":"stored daily; not live"},
            "risk":_pm_risk(uid), "worker":{"running":bool(PM["worker"] and PM["worker"].is_alive()),"last_cycle":PM["last_cycle"]}, "valuation_complete":not missing,"missing_prices":sorted(set(missing)),
            "positions": pos, "orders": _q("SELECT * FROM mp_orders WHERE user_id=? ORDER BY ts DESC LIMIT 60", (uid,)), "trades": trs[:200], "perf": pm_perf(list(reversed(trs))) if reconciled else {"n":0,"unavailable":True},
            "exposure": [] if missing else [{"name": k, "value": v, "pct": v / (sum(exp.values()) or 1) * 100} for k, v in sorted(exp.items(), key=lambda kv: -kv[1])], "src": mdata_status()}


def pm_api(path,b,uid):
    if not PM["db"]:
        raise ValueError("Paper store unavailable")
    if not isinstance(b,dict):
        return {"ok":False,"error":"Invalid request"}
    with PM["lock"]:
        c=PM["db"]
        c.execute("BEGIN IMMEDIATE")
        try:
            rid=b.get("request_id") if path=="order" else None
            if rid is not None:
                if not isinstance(rid,str) or not 16<=len(rid)<=80 or not all(ch.isascii() and (ch.isalnum() or ch in "-_") for ch in rid):
                    raise ValueError("Invalid request identifier")
                fingerprint=json.dumps(b,sort_keys=True,separators=(",",":"),allow_nan=False)
                saved=_q("SELECT fingerprint,response FROM mp_requests WHERE user_id=? AND request_id=?",(uid,rid))
                if saved:
                    if saved[0]["fingerprint"]!=fingerprint:
                        raise ValueError("Request identifier already used for another order")
                    result=json.loads(saved[0]["response"])
                    c.commit()
                    return result
            result=_pm_api(path,b,uid)
            if rid is not None:
                _x("INSERT INTO mp_requests VALUES(?,?,?,?)",(uid,rid,fingerprint,json.dumps(result,allow_nan=False)))
            c.commit()
            return result
        except (ValueError,TypeError,OverflowError) as exc:
            c.rollback()
            return {"ok":False,"error":str(exc)}
        except Exception:
            c.rollback()
            raise


def _pm_api(path, b, uid):
    if path == "status":
        return pm_status(uid)
    a = _pm_acct(uid)
    if path == "risk":
        if set(b)=={"paused"} and type(b["paused"]) is bool:
            _x("INSERT INTO mp_risk(user_id,paused) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET paused=excluded.paused",(uid,int(b["paused"])))
            if b["paused"]:
                _x("UPDATE mp_orders SET status='CANCELLED',note=? WHERE user_id=? AND status='OPEN'",
                   ("Emergency paper pause",uid))
        elif set(b)=={"daily_loss_limit"}:
            limit=b["daily_loss_limit"]
            if limit is not None and (type(limit) not in (int,float) or not math.isfinite(limit) or not 0<limit<=1e12):
                raise ValueError("Invalid daily realized loss limit")
            _x("INSERT INTO mp_risk(user_id,daily_loss_limit) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET daily_loss_limit=excluded.daily_loss_limit",(uid,limit))
        else:
            raise ValueError("Invalid paper risk settings")
        return {"ok":True,"risk":_pm_risk(uid)}
    if path == "order":
        if _pm_risk(uid)["block_new_orders"]:
            raise ValueError("Paper risk guard blocks new orders; use Close for existing positions")
        sym, side, ot, prod = str(b.get("sym", "")).upper(), b.get("side"), b.get("otype", "MARKET"), b.get("product", "MIS")
        if sym not in SECTOR_OF:
            raise ValueError("সিম্বল NIFTY-50 ইউনিভার্সে নেই")
        if side not in ("BUY", "SELL") or ot not in ("MARKET", "LIMIT", "SL", "SL-M") or prod not in PM_MARGIN:
            raise ValueError("অবৈধ অর্ডার-প্যারামিটার")
        raw_qty=b.get("qty")
        if isinstance(raw_qty,bool) or float(raw_qty or 0)!=int(float(raw_qty or 0)):
            raise ValueError("Quantity must be a whole number")
        qty = int(float(raw_qty or 0))
        if qty <= 0 or qty>10000000:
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
            _fill(uid, o, L["ltp"] * (1 + sp if side == "BUY" else 1 - sp), L["demo"], ref=L["ltp"])
        order=_q("SELECT * FROM mp_orders WHERE id=?", (oid,))[0]
        if order["status"]=="REJECTED":
            return {"ok":False,"error":order["note"] or "Order rejected","order":order}
        return {"ok": True, "order": order}
    if path == "cancel":
        rows = _q("SELECT status FROM mp_orders WHERE id=? AND user_id=?", (b.get("id"), uid))
        if not rows:
            raise ValueError("Order not found")
        status = rows[0]["status"]
        if status == "OPEN":
            _x("UPDATE mp_orders SET status='CANCELLED' WHERE id=? AND user_id=? AND status='OPEN'", (b.get("id"), uid))
        elif status != "CANCELLED":
            raise ValueError("Only open orders can be cancelled")
        return {"ok": True, "status": "CANCELLED"}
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
        _close_part(uid, p, abs(p["qty"]), L["ltp"] * (1 - sp if p["qty"] > 0 else 1 + sp), "MANUAL",demo=L["demo"])
        return {"ok": True}
    if path == "setrisk":
        sl,tg=(float(b[k]) if b.get(k) not in (None,"",0) else None for k in ("sl","target"))
        if any(v is not None and (not math.isfinite(v) or v<=0) for v in (sl,tg)):
            raise ValueError("Invalid risk price")
        _x("UPDATE mp_positions SET sl=?, target=? WHERE user_id=? AND sym=? AND product=?", (sl,tg,uid,b.get("sym"),b.get("product","MIS")))
        return {"ok": True}
    if path == "journal":
        _x("UPDATE mp_trades SET note=?, tags=?, rating=? WHERE id=? AND user_id=?", (str(b.get("note", ""))[:1000], str(b.get("tags", ""))[:200], int(b.get("rating") or 0), b.get("id"), uid))
        return {"ok": True}
    if path == "costsched":
        if "schedule" in b:
            sch=b["schedule"]
            if sch in (None,{}):
                _x("DELETE FROM mp_cost_schedule WHERE user_id=?",(uid,))
            else:
                tc_validate_schedule(sch)
                _x("INSERT OR REPLACE INTO mp_cost_schedule VALUES(?,?,?)",(uid,json.dumps(sch,sort_keys=True),_now()))
        return {"ok":True,"schedule":_cost_schedule(uid),"basis":"user-supplied schedule; no statutory rate is built in"}
    if path == "execq":
        rows=_q("SELECT * FROM mp_exec_quality WHERE user_id=? ORDER BY ts DESC LIMIT 200",(uid,))
        n=len(rows); tq=sum(r["qty"] for r in rows)
        wavg=(sum(r["slippage_bps"]*r["qty"] for r in rows)/tq) if tq else None
        return {"ok":True,"orders":n,"qty_weighted_slippage_bps":wavg,"total_slippage_amount":sum(r["slippage_amount"] for r in rows) if n else None,
                "total_explicit_cost":sum(r["explicit_cost"] or 0 for r in rows) if n else None,
                "schedule":bool(_cost_schedule(uid)),"rows":rows,
                "scope":"market orders with an observed stored-quote reference only; limit/stop fills have no reference and are not included"}
    if path == "settings":
        _x("UPDATE mp_account SET allow_demo=? WHERE user_id=?", (1 if b.get("allow_demo") else 0, uid))
        return {"ok": True}
    if path == "reset":
        risk=_pm_risk(uid)
        if risk["paused"] or risk["daily_loss_limit"] is not None:
            raise ValueError("Disable paper risk controls explicitly before resetting virtual history")
        cap = float(b.get("capital") or a["capital"])
        if not math.isfinite(cap) or cap<=0:
            raise ValueError("Invalid paper capital")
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
