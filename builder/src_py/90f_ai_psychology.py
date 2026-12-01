# =====================================================================
#  GB-QAI v4 · ট্রেডার-মনস্তত্ত্ব ও ঝুঁকি-আচরণ বিশ্লেষণ
#  উৎস: ম্যানুয়াল পেপার ট্রেড (mp_trades) + অ্যালগো/পেপার সেশন (STORE) + প্রোফাইল।
#  ছয়টি ডিটেক্টর; ৫টির কম ট্রেডে "insufficient_data"। সব সংখ্যা আসল ট্রেড-রেকর্ড থেকে।
# =====================================================================

PSY_MIN_TRADES = 5


def _psy_dt(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("T", " ")[:19])
    except (ValueError, TypeError):
        return None


def _psy_manual_trades(uid):
    """মনস্তাত্ত্বিক বিশ্লেষণের জন্য ম্যানুয়াল পেপার ট্রেডের সাধারণ রূপ"""
    if not PM.get("db"):
        return []
    out = []
    for r in _q("SELECT * FROM mp_trades WHERE user_id=? AND COALESCE(demo,0)=0 ORDER BY exit_ts", (uid,)):
        a, b = _psy_dt(r["entry_ts"]), _psy_dt(r["exit_ts"])
        if not b:
            continue
        a = a or b
        out.append({"src": "manual", "sym": r["sym"], "tin": a, "tout": b, "hold_min": max((b - a).total_seconds() / 60.0, 0.0), "net": float(r["pnl"] or 0.0),
                    "qty": float(r["qty"] or 0), "notional": float((r["entry"] or 0) * (r["qty"] or 0)), "mfe": None, "mae": None, "dte": None, "side": r["side"], "margin": None})
    return out


def _psy_algo_trades(uid, limit=20):
    out = []
    try:
        sess = STORE.list_sessions(uid, limit)
    except Exception:
        return out
    for s in sess:
        full = STORE.get_session(uid, s["id"])
        if not full:
            continue
        for t in full.get("closed") or []:
            try:
                d = dt.date.fromisoformat(str(t.get("date"))[:10])
                a = dt.datetime.combine(d, dt.time(*divmod(hm(t.get("in") or "09:15"), 60)))
                b = dt.datetime.combine(d, dt.time(*divmod(hm(t.get("out") or "15:15"), 60)))
            except (ValueError, TypeError):
                continue
            out.append({"src": "algo:" + str(full.get("name") or s["id"]), "mode": full.get("mode"), "sym": full.get("inst") or "", "tin": a, "tout": b,
                        "hold_min": max((b - a).total_seconds() / 60.0, 0.0), "net": float(t.get("net") or 0.0), "qty": float(t.get("lots") or t.get("qty") or 0),
                        "notional": float(t.get("margin") or 0.0), "mfe": t.get("mfe"), "mae": t.get("mae"), "dte": t.get("dte"), "side": t.get("side"),
                        "margin": float(t.get("margin") or 0.0) or None, "ret": t.get("ret")})
    out.sort(key=lambda x: x["tout"])
    return out


def psy_disposition(trs):
    """Disposition effect: লোকসানি ট্রেড বেশি সময় ধরে রাখা, লাভ আগে কেটে ফেলা"""
    if len(trs) < PSY_MIN_TRADES:
        return {"status": "insufficient_data", "n": len(trs)}
    w = [t for t in trs if t["net"] > 0]
    l = [t for t in trs if t["net"] < 0]
    if not w or not l:
        return {"status": "insufficient_data", "n": len(trs), "reason": "লাভ ও লোকসান উভয় ধরনের ট্রেড দরকার"}
    hw, hl = float(np.mean([t["hold_min"] for t in w])), float(np.mean([t["hold_min"] for t in l]))
    ratio = hl / hw if hw > 0 else None
    cap = []
    for t in w:
        if t.get("mfe") and t.get("ret") is not None and float(t["mfe"]) > 0:
            cap.append(float(t["ret"]) / float(t["mfe"]))
    capture = float(np.median(cap)) if len(cap) >= 5 else None
    flag = bool((ratio is not None and ratio > 1.5) or (capture is not None and capture < 0.35))
    why = []
    if ratio is not None and ratio > 1.5:
        why.append("লোকসানি ট্রেড গড়ে %.0f মিনিট, লাভের ট্রেড %.0f মিনিট (%.1f গুণ)" % (hl, hw, ratio))
    if capture is not None and capture < 0.35:
        why.append("লাভের ট্রেডে সম্ভাব্য সর্বোচ্চ লাভের মাত্র %.0f%% ধরা হয়েছে" % (capture * 100))
    return {"status": "flag" if flag else "ok", "n": len(trs), "hold_loss_min": _f(hl, 1), "hold_win_min": _f(hw, 1), "hold_ratio": _f(ratio, 2),
            "mfe_capture": _f(capture, 3), "reasons": why}


def psy_revenge(trs, now=None, uid=None, cooldown_min=10):
    """Revenge/tilt: লোকসানের ১০ মিনিটের মধ্যে পুনঃপ্রবেশ বা লোকসানের পর সাইজ বাড়ানো"""
    if len(trs) < PSY_MIN_TRADES:
        return {"status": "insufficient_data", "n": len(trs)}
    s = sorted(trs, key=lambda t: t["tin"])
    quick, esc, losses, either = 0, 0, 0, 0
    for a, b in zip(s[:-1], s[1:]):
        if a["net"] < 0:
            losses += 1
            gap = (b["tin"] - a["tout"]).total_seconds() / 60.0
            q_ = 0 <= gap < cooldown_min
            e_ = a["qty"] > 0 and b["qty"] > 1.5 * a["qty"]
            quick += int(q_)
            esc += int(e_)
            either += int(q_ or e_)
    rate = either / losses if losses else 0.0
    last = max(trs, key=lambda t: t["tout"])
    now = now or dt.datetime.now()
    left = 0.0
    active = False
    if last["net"] < 0:
        gap = (now - last["tout"]).total_seconds() / 60.0
        if 0 <= gap < cooldown_min:
            active, left = True, cooldown_min - gap
    flag = bool(losses >= 3 and rate >= 0.30)
    res = {"status": "flag" if flag else "ok", "n": len(trs), "losses": losses, "quick_reentries": quick, "size_escalations": esc, "tilt_rate": _f(rate, 3),
           "cooldown_active": active, "cooldown_left_min": _f(left, 1)}
    if active and uid and ALERTS.get("db"):
        try:
            log_event(uid, "psychology", "warn", "কুলডাউন সক্রিয়", "শেষ ট্রেডে লোকসান; %.0f মিনিট অপেক্ষা করুন। লোকসানের পর তাড়াহুড়োর এন্ট্রির পরিসংখ্যান: %d/%d।" % (left, quick, losses), "psy_cooldown")
            res["alert_logged"] = True
        except Exception:
            res["alert_logged"] = False
    return res


def psy_ruin(trs, capital, prefs=None):
    """ছোট মূলধনে অতি-লিভারেজ: মূলধন বনাম cap20/P95 DD, মার্জিন-অনুপাত, Quarter-Kelly নিরাপদ লট"""
    if len(trs) < PSY_MIN_TRADES:
        return {"status": "insufficient_data", "n": len(trs)}
    capital = float(capital or 0)
    if capital <= 0:
        return {"status": "insufficient_data", "n": len(trs), "reason": "প্রোফাইলে মূলধন নেই"}
    recs = [{"date": t["tout"].date().isoformat(), "net": t["net"]} for t in trs]
    mc = block_mc_fan(recs, capital)
    if mc is None:                                     # দিন কম: ট্রেড-স্তরে সরল বুটস্ট্র্যাপ
        x = np.array([t["net"] for t in trs], float)
        rng = np.random.default_rng(11)
        idx = rng.integers(0, len(x), (1000, len(x)))
        eq = np.cumsum(x[idx], axis=1)
        dd = (eq - np.maximum.accumulate(np.maximum(eq, 0), axis=1)).min(axis=1)
        mc = {"dd_p95": float(np.percentile(dd, 5)), "cap20": float(abs(np.percentile(dd, 5)) / 0.20), "p_ruin": float((dd <= -0.5 * capital).mean() * 100), "basis": "trade-bootstrap"}
    mg = [t["margin"] for t in trs if t.get("margin")]
    max_mg = max(mg) if mg else None
    stt = calc_stats([{"net": t["net"], "gross": t["net"], "costs": 0.0, "date": t["tout"].date().isoformat(), "ret": 0.0, "in": "09:15"} for t in trs], capital)
    kq = float(stt.get("kelly_q") or 0.0)
    losses = [t for t in trs if t["net"] < 0]
    avg_loss = abs(float(np.mean([t["net"] for t in losses]))) if losses else 0.0
    avg_q = float(np.mean([t["qty"] for t in trs if t["qty"] > 0])) if any(t["qty"] > 0 for t in trs) else 1.0
    safe_lots = int(math.floor(kq * capital / (avg_loss / max(avg_q, 1e-9)))) if (kq > 0 and avg_loss > 0) else 0
    under = bool(mc["cap20"] > capital)
    over_mg = bool(max_mg and max_mg > capital)
    flag = under or over_mg or mc.get("p_ruin", 0) >= 5
    why = []
    if under:
        why.append("৯৫%% পরিস্থিতিতে ড্রডাউন ২০%%-এর মধ্যে রাখতে মূলধন ₹%s লাগে; আপনার ₹%s" % ("{:,.0f}".format(mc["cap20"]), "{:,.0f}".format(capital)))
    if over_mg:
        why.append("একটি ট্রেডেই প্রয়োজনীয় মার্জিন ₹%s, মূলধনের চেয়ে বেশি" % "{:,.0f}".format(max_mg))
    if mc.get("p_ruin", 0) >= 5:
        why.append("মূলধনের ৫০%% ক্ষয়ের সম্ভাবনা %.1f%%" % mc["p_ruin"])
    return {"status": "flag" if flag else "ok", "n": len(trs), "capital": _f(capital, 0), "cap20": _f(mc["cap20"], 0), "p95_drawdown": _f(mc["dd_p95"], 0), "p_ruin_pct": _f(mc.get("p_ruin"), 2),
            "max_trade_margin": _f(max_mg, 0), "quarter_kelly_pct": _f(100 * kq, 2), "safe_lots": safe_lots, "reasons": why}


def psy_hero_zero(trs, fno_state=None):
    """এক্সপায়ারি-দিনে (dte=0) সস্তা অপশন কেনা: ঐতিহাসিক ফল + (রেজিম দেওয়া থাকলে) থিটা-ক্ষয় ₹/১৫ মিনিট"""
    z = [t for t in trs if t.get("dte") == 0 and str(t.get("side") or "").upper().startswith("BUY")]
    hist = None
    if len(z) >= PSY_MIN_TRADES:
        hist = {"n": len(z), "win_pct": _f(100 * float(np.mean([t["net"] > 0 for t in z])), 1), "net": _f(sum(t["net"] for t in z), 0),
                "share_of_trades_pct": _f(100 * len(z) / max(len(trs), 1), 1)}
    live = None
    st = fno_state or {}
    surf = st.get("vol_surface") or {}
    if st.get("ok") and st.get("dte") == 0 and surf.get("available"):
        mins = max(float(st.get("T_years") or 0) * 525600.0, 1.0)
        prem = float(surf["straddle_prem"]) / 2.0
        decay = prem * (1.0 - math.sqrt(max(mins - 15.0, 0.0) / mins))
        lot = int(st.get("lot") or 0)
        bad = st.get("regime") in ("DEAD_CHOP", "MEAN_REVERT_RANGE")
        live = {"regime": st.get("regime"), "atm_premium": _f(prem, 2), "theta_15min_per_unit": _f(decay, 2), "theta_15min_per_lot": _f(decay * lot, 0), "unfavourable": bool(bad),
                "basis": "ATM প্রিমিয়াম ∝ √(অবশিষ্ট সময়) ধরে আনুমানিক"}
    if hist is None and live is None:
        return {"status": "insufficient_data", "n": len(z)}
    flag = bool((hist and hist["net"] < 0 and hist["win_pct"] < 40) or (live and live["unfavourable"]))
    return {"status": "flag" if flag else "ok", "history": hist, "live": live}


def psy_hopping(uid, trs, hist_dd=None):
    """স্ট্র্যাটেজি-হপিং: ১৪ দিনে ভিন্ন সেশন/স্ট্র্যাটেজি সংখ্যা এবং লাইভ DD বনাম ঐতিহাসিক সর্বোচ্চ DD (১.২×)"""
    algo = [t for t in trs if str(t["src"]).startswith("algo:")]
    if len(algo) < PSY_MIN_TRADES:
        return {"status": "insufficient_data", "n": len(algo)}
    cutoff = max(t["tout"] for t in algo) - dt.timedelta(days=14)
    names = sorted({t["src"][5:] for t in algo if t["tout"] >= cutoff})
    live = [t for t in algo if t.get("mode") in ("paper", "live", "forward")] or algo
    eq = np.cumsum([t["net"] for t in sorted(live, key=lambda t: t["tout"])])
    pk = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    live_dd = float((eq - pk).min())
    base = hist_dd
    if base is None:
        bt = [t for t in algo if t.get("mode") in ("backtest", "replay")]
        if len(bt) >= PSY_MIN_TRADES:
            e2 = np.cumsum([t["net"] for t in sorted(bt, key=lambda t: t["tout"])])
            base = float((e2 - np.maximum.accumulate(np.r_[0.0, e2])[1:]).min())
    hop = len(names) >= 4
    verdict = None
    if base is not None and base < 0:
        verdict = "PAUSE_AND_AUDIT" if abs(live_dd) > 1.2 * abs(base) else "STAY_THE_COURSE"
    flag = hop or verdict == "PAUSE_AND_AUDIT"
    return {"status": "flag" if flag else "ok", "strategies_14d": names, "n_strategies": len(names), "hopping": hop, "live_drawdown": _f(live_dd, 0), "historical_max_drawdown": _f(base, 0),
            "ratio": _f(abs(live_dd) / abs(base), 2) if base else None, "verdict": verdict or "INSUFFICIENT_BASELINE"}


def _psy_coaching(det, score):
    L = []
    d = det
    if d["disposition"]["status"] == "flag":
        L.append("লোকসানি ট্রেড দীর্ঘক্ষণ ধরে রাখা হচ্ছে। প্রবেশের আগেই SL ও টাইম-স্টপ নির্ধারণ করে নিয়ম মানুন।")
    if d["revenge"]["status"] == "flag":
        L.append("লোকসানের পরপরই পুনঃপ্রবেশের প্রবণতা দেখা যাচ্ছে। প্রতিটি লোকসানের পর অন্তত ১০ মিনিট বিরতি এবং সাইজ অপরিবর্তিত রাখুন।")
    if d["revenge"].get("cooldown_active"):
        L.append("এই মুহূর্তে কুলডাউন চলছে (আর %s মিনিট)। নতুন অর্ডার দেওয়ার আগে অপেক্ষা করুন।" % d["revenge"]["cooldown_left_min"])
    r = d["ruin"]
    if r["status"] == "flag":
        if r["safe_lots"] > 0:
            L.append("মূলধন ঝুঁকির তুলনায় ছোট। প্রস্তাবিত সর্বোচ্চ %s লট (Quarter-Kelly), এবং ড্রডাউন ২০%%-এর মধ্যে রাখতে ₹%s মূলধন প্রয়োজন।" % (r["safe_lots"], "{:,.0f}".format(r["cap20"] or 0)))
        else:
            L.append("নমুনায় ধনাত্মক Kelly-এজ নেই, তাই নিরাপদ লট ০। এজ প্রমাণিত না হওয়া পর্যন্ত পেপার-ট্রেডিং চালান; ড্রডাউন ২০%%-এর মধ্যে রাখতে ₹%s মূলধন প্রয়োজন হতো।" % "{:,.0f}".format(r["cap20"] or 0))
    if d["hero_zero"]["status"] == "flag":
        L.append("এক্সপায়ারি-দিনে সস্তা অপশন কেনার ফল ঋণাত্মক বা রেজিম প্রতিকূল। থিটা-ক্ষয় দ্রুত; এই ধরনের এন্ট্রি এড়ান।")
    h = d["hopping"]
    if h["status"] == "flag":
        L.append("স্ট্র্যাটেজি পরিবর্তনের হার বেশি বা লাইভ ড্রডাউন ঐতিহাসিকের ১.২ গুণ ছাড়িয়েছে। পরিবর্তনের আগে অডিট করুন।" if h.get("verdict") == "PAUSE_AND_AUDIT" else "১৪ দিনে একাধিক স্ট্র্যাটেজি বদলানো হয়েছে। অন্তত ২০ ট্রেডের নমুনা না পাওয়া পর্যন্ত একটিতে স্থির থাকুন।")
    if not L:
        L.append("বিশ্লেষিত নমুনায় উল্লেখযোগ্য আচরণগত ঝুঁকি পাওয়া যায়নি।")
    return L


def analyze_psychology(uid, now=None, fno_state=None, trades=None, capital=None, hist_dd=None, log_alert=True):
    """ছয়টি ডিটেক্টর + আচরণগত স্কোর (০–১০০) + বাংলা কোচিং। trades পাস করলে (পরীক্ষা) সেটাই ব্যবহৃত হয়।"""
    trs = trades if trades is not None else (_psy_manual_trades(uid) + _psy_algo_trades(uid))
    trs = sorted(trs, key=lambda t: t["tout"])
    if capital is None:
        try:
            capital = float(((STORE.get_profile(uid).get("prefs") or {}).get("default_capital")) or 0)
        except Exception:
            capital = 0.0
    det = {"disposition": psy_disposition(trs), "revenge": psy_revenge(trs, now, uid if log_alert else None), "ruin": psy_ruin(trs, capital),
           "hero_zero": psy_hero_zero(trs, fno_state), "hopping": psy_hopping(uid, trs, hist_dd)}
    wt = {"disposition": 15.0, "revenge": 25.0, "ruin": 25.0, "hero_zero": 15.0, "hopping": 20.0}
    pen, used = 0.0, 0.0
    for k, w in wt.items():
        st = det[k]["status"]
        if st == "insufficient_data":
            continue
        used += w
        if st == "flag":
            pen += w
    score = None if used == 0 else round(100.0 * (1.0 - pen / used), 0)
    det_all = det
    res = {"ok": True, "n_trades": len(trs), "detectors": det_all, "behavioral_score": score, "confidence": "পর্যাপ্ত" if used >= 60 else ("সীমিত" if used > 0 else "নেই"),
           "coverage_pct": _f(100.0 * used / sum(wt.values()), 0), "cooldown_active": bool(det["revenge"].get("cooldown_active"))}
    if len(trs) < PSY_MIN_TRADES:
        res["status"] = "insufficient_data"
        res["coaching"] = ["বিশ্লেষণের জন্য অন্তত %d টি সম্পন্ন ট্রেড দরকার (এখন %d)।" % (PSY_MIN_TRADES, len(trs))]
        res["behavioral_score"] = None
    else:
        res["status"] = "ok"
        res["coaching"] = _psy_coaching(det_all, score)
    return res


def auto_postmortem_to_memory(uid, session_or_bt, regime_tag=""):
    """সেশন/ব্যাকটেস্ট শেষে স্বয়ংক্রিয় পোস্ট-মর্টেম → AI মেমরি। ফেরত: {mem_id, summary}"""
    src = session_or_bt or {}
    trs = src.get("closed") or src.get("trades") or []
    if len(trs) < PSY_MIN_TRADES:
        return {"ok": False, "reason": "পোস্ট-মর্টেমের জন্য অন্তত %d টি ট্রেড দরকার" % PSY_MIN_TRADES}
    net = np.array([float(t.get("net") or 0.0) for t in trs])
    w, l = net[net > 0], net[net < 0]
    reasons = {}
    for t in trs:
        if (t.get("net") or 0) < 0:
            r = str(t.get("reason") or "অজানা")
            reasons[r] = reasons.get(r, 0) + 1
    dows = {}
    for t in trs:
        k = str(t.get("dow") or "")
        if k:
            dows[k] = dows.get(k, 0.0) + float(t.get("net") or 0.0)
    worst_dow = min(dows, key=dows.get) if dows else None
    top_reason = max(reasons, key=reasons.get) if reasons else None
    pf = float(w.sum() / abs(l.sum())) if len(l) and l.sum() != 0 else None
    summ = {"n": int(len(net)), "net": _f(net.sum(), 0), "win_pct": _f(100 * float((net > 0).mean()), 1), "profit_factor": _f(pf, 2), "worst_trade": _f(net.min(), 0),
            "top_loss_reason": top_reason, "loss_reason_counts": reasons, "worst_weekday": worst_dow, "name": src.get("name") or src.get("id") or "", "mode": src.get("mode")}
    lesson = []
    if top_reason:
        lesson.append("লোকসানের প্রধান কারণ: %s (%d বার)" % (top_reason, reasons[top_reason]))
    if worst_dow and dows[worst_dow] < 0:
        lesson.append("সবচেয়ে দুর্বল বার: %s (₹%s)" % (worst_dow, "{:,.0f}".format(dows[worst_dow])))
    if pf is not None and pf < 1:
        lesson.append("প্রফিট-ফ্যাক্টর %.2f < 1: নেট ক্ষতি" % pf)
    summ["lesson"] = "; ".join(lesson) or "উল্লেখযোগ্য পুনরাবৃত্ত ত্রুটি নেই"
    kw = " ".join(filter(None, [top_reason, worst_dow, src.get("name"), src.get("mode"), regime_tag]))
    sym = str(src.get("inst") or src.get("symbol") or "")
    mid = STORE.save_ai_memory(uid, "postmortem", sym, regime_tag, summ, kw)
    return {"ok": True, "mem_id": mid, "summary": summ}
