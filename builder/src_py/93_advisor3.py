# =====================================================================
#  Advisor v3 — জিরো-লিকেজ কোয়ান্ট বিশেষজ্ঞ (BUY/SELL সচেতন)
#   * সব বাছাই/র‍্যাংকিং শুধু TRAIN-এ; TEST কেবল শেষে রিপোর্টে
#   * Walk-Forward-এর পুল অনির্দেশিত (র‍্যান্ডম + বর্তমানের প্রতিবেশী) — ভবিষ্যৎ দেখে বাছা নয়
#   * এন্ট্রি + এক্সিট রুল অ্যাব্লেশন, ফিল্টার মাইনিং (বৈচিত্র্যসহ), ইন্ডিকেটর/থ্রেশহোল্ড সার্চ
#   * ডায়াগনসিস, পারটারবেশন টেস্ট, ৩ প্রোফাইল (Safe/Balanced/Aggressive), হেলথ স্কোর
# =====================================================================
ADV3_IND_MAP = {"ma1": [("ind.ma1.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma2": [("ind.ma2.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma3": [("ind.ma3.len", [10, 20, 21, 34, 50, 100])],
                "rsi": [("ind.rsi.len", [7, 9, 14, 21])], "adx": [("ind.adx.len", [7, 10, 14, 20])], "dip": [("ind.adx.len", [7, 10, 14, 20])], "dim": [("ind.adx.len", [7, 10, 14, 20])],
                "atr": [("ind.atr.len", [7, 10, 14, 20])], "bodyatr": [("ind.atr.len", [7, 10, 14, 20])],
                "st1": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])], "st1dir": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])],
                "st2": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])], "st2dir": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])],
                "bbup": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])], "bblow": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
                "bbmid": [("ind.bb.len", [14, 20, 30])], "bbw": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
                "donhi": [("ind.don.n", [10, 15, 20, 30])], "donlo": [("ind.don.n", [10, 15, 20, 30])], "orbh": [("ind.orb.mins", [5, 15, 30])], "orbl": [("ind.orb.mins", [5, 15, 30])]}


def _fmt_leg_val(v):
    if v is None:
        return "নেই"
    if isinstance(v, tuple):
        return "RR %g" % v[1] if v[0] == "rr" else ("ট্রেইল %g%% (চালু %g%%)" % (v[1], v[2]) if v[0] == "pct" else "স্টেপ %g%% → %g%%" % (v[1], v[2]))
    return "%g" % v if isinstance(v, (int, float)) else str(v)


def advise3(D, raw, opts, progress=None):
    t0 = time.time()
    base = norm_settings(raw)
    G = base["general"]
    cap = float(G["capital"])
    on_cases = [i for i, c in enumerate(base["cases"]) if c["on"]]
    if not on_cases:
        raise ValueError("কোনো Case চালু নেই")
    ci = int((opts or {}).get("case", on_cases[0]))
    if ci not in on_cases:
        ci = on_cases[0]
    for i, c in enumerate(base["cases"]):
        c["on"] = (i == ci)
    if G["split"] <= 0:
        G["split"] = 70
    cp = "cases.%d." % ci
    c0 = base["cases"][ci]
    multi = len(c0["legs"]) > 1
    sell_side = (c0["legs"][0]["action"] == "SELL") if not multi else any(l["action"] == "SELL" and l["role"] == "main" for l in c0["legs"])
    runs = [0]
    if ADV_CACHE.get("D") is not D:
        ADV_CACHE.clear()
        ADV_CACHE["D"] = D
    cache = ADV_CACHE.setdefault("t3", {})
    if len(cache) > 1800:
        cache.clear()
    lite = multi                       # মাল্টি-লেগ ব্যাকটেস্ট ভারী — সার্চের বাজেট ছোট
    EST = 150 if lite else 300

    def run(s):
        k = _ck(s)
        if k not in cache:
            cache[k] = backtest(D, s, light="trades")
            runs[0] += 1
            if progress:
                progress(min(0.97, runs[0] / EST))
        return cache[k]

    b = run(base)
    bt = b["trades"]
    if len(bt) < 40:
        raise ValueError("মোট ট্রেড মাত্র %d — Advisor-এর জন্য অন্তত ৫০+ ট্রেড দরকার। তারিখ-সীমা বাড়ান বা শর্ত শিথিল করুন।" % len(bt))
    split_date = b["meta"].get("split_date") or "9999-12-31"
    lo_d, hi_d = (b["meta"].get("from") or ""), (b["meta"].get("to") or "9999")
    all_days = sorted({day_str(d) for d in D.du.tolist() if lo_d <= day_str(d) <= hi_d})
    train_days = [d for d in all_days if d < split_date]
    TR = lambda trs: [t for t in trs if t["date"] < split_date]
    TE = lambda trs: [t for t in trs if t["date"] >= split_date]
    bt_tr = TR(bt)
    if len(bt_tr) < 25:
        raise ValueError("TRAIN অংশে মাত্র %d ট্রেড — Train/Test স্প্লিট বদলান বা ডেটা বাড়ান।" % len(bt_tr))
    Ktr = int(min(6, max(3, len(bt_tr) // 20)))
    ed_tr = _seg_edges(train_days, Ktr)
    K = int(min(8, max(4, len(bt) // 25)))
    ed_all = _seg_edges(all_days, K)

    def seg_pos_tr(trs):
        pos = 0
        for i in range(Ktr):
            sl_ = _slice(trs, ed_tr[i], ed_tr[i + 1])
            if sl_ and sum(t["net"] for t in sl_) > 0:
                pos += 1
        return pos / float(Ktr)

    def seg_pos_all(trs):
        pos = 0
        for i in range(K):
            sl_ = _slice(trs, ed_all[i], ed_all[i + 1])
            if sl_ and sum(t["net"] for t in sl_) > 0:
                pos += 1
        return pos / float(K)

    def tscore(trs):
        """শুধু TRAIN-ভিত্তিক স্কোর: নেট÷(DD+২%মূলধন) × (০.৫+০.৫×ট্রেন-সাব-সেগমেন্টে লাভের হার)"""
        tr = TR(trs)
        if len(tr) < max(10, int(0.55 * len(bt_tr))):
            return None
        st = calc_stats(tr, cap)
        return float(st["net"] / (abs(st["dd"]) + 0.02 * cap)) * (0.5 + 0.5 * seg_pos_tr(tr))

    st_b = lambda trs: calc_stats(trs, cap)
    base_ts = tscore(bt)
    out = {"case": c0["name"], "case_idx": ci, "K": K, "n_base": len(bt), "split_date": split_date, "multi": multi,
           "side": "SELL" if sell_side else "BUY", "n_train": len(bt_tr), "n_test": len(TE(bt))}

    # ============ নব (knob) সংজ্ঞা — BUY/SELL সচেতন ============
    knobs = []

    def knob(key, label, vals, setter, getter):
        knobs.append({"key": key, "label": label, "vals": vals, "set": setter, "get": getter})

    if not multi:
        def g_strike(s):
            c = s["cases"][ci]
            return c["strike"]["off"] if c["strike"]["mode"] == "offset" else c["strike"]["prem"] if c["strike"]["mode"] == "prem" else None

        def s_strike(s, v):
            c = s["cases"][ci]
            if c["strike"]["mode"] == "offset":
                c["strike"]["off"] = int(v)
            elif c["strike"]["mode"] == "prem":
                c["strike"]["prem"] = float(v)
        if c0["strike"]["mode"] == "offset":
            knob("strike", "স্ট্রাইক (ATM-অফসেট)", list(range(0, 11)) if sell_side else list(range(-2, 4)), s_strike, g_strike)
        elif c0["strike"]["mode"] == "prem":
            knob("strike", "প্রিমিয়াম-স্ট্রাইক ₹", [20, 40, 60, 90, 130, 180, 250] if sell_side else [100, 150, 200, 300, 400, 500], s_strike, g_strike)

        def s_sl(s, v):
            c = s["cases"][ci]
            c["sl"] = {"mode": "none", "val": c["sl"]["val"]} if v is None else {"mode": "pct", "val": float(v)}
        knob("sl", "স্টপ-লস %", [None, 15, 25, 35, 50, 70, 100] if sell_side else [None, 8, 10, 12, 15, 20, 25, 30, 40], s_sl,
             lambda s: None if s["cases"][ci]["sl"]["mode"] == "none" else (s["cases"][ci]["sl"]["val"] if s["cases"][ci]["sl"]["mode"] == "pct" else "x"))

        def s_tp(s, v):
            c = s["cases"][ci]
            if v is None:
                c["tp"] = {"mode": "none", "val": c["tp"]["val"]}
            elif isinstance(v, tuple):
                c["tp"] = {"mode": "rr", "val": float(v[1])}
            else:
                c["tp"] = {"mode": "pct", "val": float(v)}

        def g_tp(s):
            t = s["cases"][ci]["tp"]
            return None if t["mode"] == "none" else (t["val"] if t["mode"] == "pct" else ("rr", t["val"]) if t["mode"] == "rr" else "x")
        knob("tp", "টার্গেট", [None, 20, 30, 40, 50, 65, 85] if sell_side else [None, 20, 30, 50, 80, 120, 150, ("rr", 1.5), ("rr", 2.0), ("rr", 3.0)], s_tp, g_tp)

        def s_trail(s, v):
            c = s["cases"][ci]
            if v is None:
                c["trail"]["mode"] = "none"
            elif v[0] == "pct":
                c["trail"].update(mode="pct", val=float(v[1]), act=float(v[2]))
            else:
                c["trail"].update(mode="step", unit="pct", trig=float(v[1]), move=float(v[2]))

        def g_trail(s):
            t = s["cases"][ci]["trail"]
            return None if t["mode"] == "none" else (("pct", t["val"], t["act"]) if t["mode"] == "pct" else ("step", t["trig"], t["move"]) if t.get("unit", "pct") == "pct" else "x")
        knob("trail", "ট্রেইলিং", [None] + [("pct", v, a) for v in (8, 10, 15, 20) for a in (0, 10, 20)] + [("step", 10, 5), ("step", 15, 10), ("step", 20, 10), ("step", 30, 15)], s_trail, g_trail)

        def s_be(s, v):
            c = s["cases"][ci]
            c["be"]["on"] = v is not None
            if v is not None:
                c["be"]["val"] = float(v)
        knob("be", "ব্রেকইভেন", [None, 10, 15, 20, 30], s_be, lambda s: s["cases"][ci]["be"]["val"] if s["cases"][ci]["be"]["on"] else None)
    else:
        mains = [k for k, l in enumerate(c0["legs"]) if l["role"] == "main"]
        lp = lambda k: "legs"

        def s_lsl(s, v):
            for k in mains:
                l = s["cases"][ci]["legs"][k]
                l["sl"] = {"mode": "none", "val": l["sl"]["val"]} if v is None else {"mode": "pct", "val": float(v)}
        knob("sl", "মেইন-লেগ SL %", [None, 25, 35, 50, 70, 100] if sell_side else [None, 10, 15, 20, 30, 40], s_lsl,
             lambda s: None if s["cases"][ci]["legs"][mains[0]]["sl"]["mode"] == "none" else s["cases"][ci]["legs"][mains[0]]["sl"]["val"])

        def s_ltp(s, v):
            for k in mains:
                l = s["cases"][ci]["legs"][k]
                l["tp"] = {"mode": "none", "val": l["tp"]["val"]} if v is None else {"mode": "pct", "val": float(v)}
        knob("tp", "মেইন-লেগ TP %", [None, 20, 35, 50, 70, 85] if sell_side else [None, 30, 50, 80, 120], s_ltp,
             lambda s: None if s["cases"][ci]["legs"][mains[0]]["tp"]["mode"] == "none" else s["cases"][ci]["legs"][mains[0]]["tp"]["val"])

        def s_ols(s, v):
            s["cases"][ci]["basket"]["on_leg_sl"] = v
        knob("ols", "লেগ-SL হলে", ["none", "cost", "exit_all"], s_ols, lambda s: s["cases"][ci]["basket"]["on_leg_sl"])

        def s_msl(s, v):
            s["cases"][ci]["basket"]["mtm_sl"] = float(v) * cap / 100.0
        knob("msl", "বাস্কেট MTM-SL (মূলধনের %)", [0, 1, 2, 3, 5], s_msl, lambda s: round(100.0 * s["cases"][ci]["basket"]["mtm_sl"] / cap, 2))

        def s_mtp(s, v):
            s["cases"][ci]["basket"]["mtm_tp"] = float(v) * cap / 100.0
        knob("mtp", "বাস্কেট MTM-TP (মূলধনের %)", [0, 1, 2, 3, 5], s_mtp, lambda s: round(100.0 * s["cases"][ci]["basket"]["mtm_tp"] / cap, 2))
        m0 = c0["legs"][mains[0]]["strike"]
        if m0["mode"] == "delta":
            def s_d(s, v):
                for k in mains:
                    s["cases"][ci]["legs"][k]["strike"]["delta"] = float(v)
            knob("strike", "মেইন-লেগ ডেল্টা", [0.12, 0.16, 0.20, 0.25, 0.30, 0.35], s_d, lambda s: s["cases"][ci]["legs"][mains[0]]["strike"]["delta"])
        elif m0["mode"] == "offset":
            offs0 = {k: c0["legs"][k]["strike"]["off"] for k in mains}

            def s_o(s, v):
                for k in mains:
                    s["cases"][ci]["legs"][k]["strike"]["off"] = int(offs0[k] + v)
            knob("strike", "মেইন-লেগ স্ট্রাইক-শিফট", [-2, -1, 0, 1, 2, 3, 4], s_o, lambda s: 0)

    def s_ts(s, v):
        s["cases"][ci]["time_stop"] = int(v)
    knob("ts", "টাইম-স্টপ (মিনিট)", [0, 15, 30, 45, 60, 90, 120], s_ts, lambda s: int(s["cases"][ci].get("time_stop", 0) or 0))

    order = [k["key"] for k in knobs]
    kmap = {k["key"]: k for k in knobs}

    def cur_idx_for(settings):
        ix = {}
        for k in knobs:
            v = k["get"](settings)
            j = None
            for i, g in enumerate(k["vals"]):
                if g == v or (isinstance(g, (int, float)) and isinstance(v, (int, float)) and not isinstance(g, bool) and abs(float(g) - float(v)) < 1e-9):
                    j = i
                    break
            ix[k["key"]] = j
        return ix

    def build(ix, from_s=None):
        s = copy.deepcopy(from_s or base)
        for k in knobs:
            j = ix.get(k["key"])
            if j is not None:
                k["set"](s, k["vals"][j])
        return s

    cur_ix = cur_idx_for(base)

    # ============ ১) পুল ০: অনির্দেশিত (Walk-Forward-এর জন্য) ============
    pool = {}
    unguided = set()

    def ev(ix, tag=None):
        kk = json.dumps({k: ix.get(k) for k in order}, sort_keys=True)
        if kk not in pool:
            pool[kk] = (dict(ix), run(build(ix))["trades"])
        if tag == "u":
            unguided.add(kk)
        return kk

    ev(dict(cur_ix), "u")
    for k in order:                       # বর্তমানের এক-ধাপ প্রতিবেশী (কোনো স্কোর না দেখে)
        j0 = cur_ix[k] if cur_ix[k] is not None else 0
        for dl in (-1, 1):
            j = j0 + dl
            if 0 <= j < len(kmap[k]["vals"]):
                ni = dict(cur_ix)
                ni[k] = j
                ev(ni, "u")
    rng = np.random.default_rng(11)
    for _ in range(16 if lite else 42):
        ev({k: int(rng.integers(0, len(kmap[k]["vals"]))) for k in order}, "u")

    # ============ ২) নির্দেশিত হিল-ক্লাইম্ব (শুধু TRAIN স্কোর) ============
    def top_train(n):
        sc = [(tscore(tr), kk) for kk, (ix, tr) in pool.items()]
        sc = [(a, kk) for a, kk in sc if a is not None]
        sc.sort(reverse=True)
        return [kk for a, kk in sc[:n]]
    for rnd in range(2):
        for kk in top_train(2 if lite else 4):
            ix = dict(pool[kk][0])
            for k in order:
                for dl in (-1, 1):
                    j = (ix[k] if ix[k] is not None else 0) + dl
                    if 0 <= j < len(kmap[k]["vals"]):
                        ni = dict(ix)
                        ni[k] = j
                        ev(ni)
        if runs[0] > (80 if lite else 190):
            break

    # ============ ৩) এন্ট্রি + এক্সিট রুল অ্যাব্লেশন (সিদ্ধান্ত TRAIN-এ, TEST শুধু দেখানো) ============
    def slot_name(sl_):
        return "%s %s %s" % (sl_["l"], sl_["op"], (sl_.get("num") if sl_["r"] == "number" else sl_["r"]))

    def ablate(kind):
        rows = []
        sl_list = c0[kind]
        live = [i for i, x in enumerate(sl_list) if x.get("on", True)]
        if kind == "entry" and len(live) < 2:
            return rows
        for i in live:
            s = copy.deepcopy(base)
            s["cases"][ci][kind][i]["on"] = False
            try:
                r = run(s)["trades"]
            except Exception:
                continue
            a_tr, a_te, b_tr, b_te = TR(r), TE(r), TR(bt), TE(bt)
            sa, sb = tscore(r), base_ts
            rows.append({"kind": kind, "idx": i, "rule": slot_name(sl_list[i]), "n": len(r),
                         "d_net": float(sum(t["net"] for t in r) - sum(t["net"] for t in bt)),
                         "d_train": float(st_b(a_tr)["net"] - st_b(b_tr)["net"]), "d_test": float(st_b(a_te)["net"] - st_b(b_te)["net"]),
                         "pf": float(st_b(r)["pf"]), "pf_base": float(st_b(bt)["pf"]), "dd": float(st_b(r)["dd"]), "dd_base": float(st_b(bt)["dd"]),
                         "pick": bool(sa is not None and sb is not None and sa > sb * 1.08 and len(a_tr) >= 0.55 * len(b_tr)), "sc": sa})
        return rows
    abl_e, abl_x = ablate("entry"), ablate("exit")
    out["ablation"] = abl_e
    out["ablation_exit"] = abl_x

    # ============ ৪) ফিল্টার মাইনিং (বৈচিত্র্য: ফিচার-প্রতি শীর্ষ ২; শুধু TRAIN) ============
    Sx = None
    try:
        if SRC_CACHE.get("D") is not D:
            backtest(D, base, light="trades")
        Sx = SRC_CACHE["v"][0]
    except Exception:
        Sx = None
    filt = []
    entry_set = copy.deepcopy(c0["entry"])
    if Sx is not None:
        tr_b = bt_tr

        def val(name, t):
            a = Sx.get(name)
            if a is None:
                return None
            try:
                v = a[t["ib"]]
            except Exception:
                return None
            return None if v is None or not np.isfinite(v) else float(v)
        per_feat = {}
        for f in ("adx", "rsi", "bodyatr", "cprw", "gap", "bbw", "minsopen", "atr"):
            vals = np.array([val(f, t) if val(f, t) is not None else np.nan for t in tr_b], float)
            ok = np.isfinite(vals)
            if ok.sum() < 30:
                continue
            lst = []
            for q in (20, 30, 40, 50, 60, 70, 80):
                thr = float(np.round(np.percentile(vals[ok], q), 2))
                for op in ("above", "below"):
                    keep = ok & ((vals > thr) if op == "above" else (vals < thr))
                    if keep.sum() < max(20, 0.4 * len(tr_b)):
                        continue
                    kt = [t for t, k in zip(tr_b, keep) if k]
                    st = calc_stats(kt, cap)
                    lst.append((float(st["net"] / (abs(st["dd"]) + 0.02 * cap)), {"l": f, "op": op, "r": "number", "num": thr}))
            lst.sort(key=lambda x: -x[0])
            per_feat[f] = lst[:2]
        for desc, l_, op_, r_, mul in (("vol>volsma", "volume", "above", "volsma", 1.0), ("vol>1.5volsma", "volume", "above", "volsma", 1.5),
                                       ("DI+>DI-", "dip", "above", "dim", 1.0), ("DI->DI+", "dim", "above", "dip", 1.0),
                                       ("close>vwap", "close", "above", "vwap", 1.0), ("close<vwap", "close", "below", "vwap", 1.0)):
            kt = []
            for t in tr_b:
                a, c_ = val(l_, t), val(r_, t)
                if a is None or c_ is None:
                    continue
                if (a > c_ * mul) if op_ == "above" else (a < c_ * mul):
                    kt.append(t)
            if len(kt) >= max(20, 0.4 * len(tr_b)):
                st = calc_stats(kt, cap)
                per_feat.setdefault(l_ + ":" + r_, []).append((float(st["net"] / (abs(st["dd"]) + 0.02 * cap)), {"l": l_, "op": op_, "r": r_, "mul": mul, "num": 0.0}))
        for k_ in per_feat:
            per_feat[k_] = sorted(per_feat[k_], key=lambda x: -x[0])[:2]
        cands = sorted([x for v in per_feat.values() for x in v], key=lambda x: -x[0])[:12]
        cur_s, cur_trades, seen = copy.deepcopy(base), bt, set()
        for rnd in range(2):
            best = None
            cur_sc = tscore(cur_trades)
            for sc0, sl_ in cands:
                key = json.dumps(sl_, sort_keys=True)
                if key in seen:
                    continue
                s = copy.deepcopy(cur_s)
                s["cases"][ci]["entry"].append(slot(sl_["l"], sl_["op"], sl_["r"], sl_.get("num", 0.0), mul=sl_.get("mul", 1.0), join="AND"))
                try:
                    r = run(s)["trades"]
                except Exception:
                    continue
                sa = tscore(r)
                a_te, p_te = TE(r), TE(cur_trades)
                rec = {"rule": "%s %s %s" % (sl_["l"], sl_["op"], sl_["num"] if sl_["r"] == "number" else (sl_["r"] if sl_.get("mul", 1.0) == 1.0 else "%s×%s" % (sl_["mul"], sl_["r"]))),
                       "n": len(r), "n_tr": len(TR(r)), "d_train": float(st_b(TR(r))["net"] - st_b(TR(cur_trades))["net"]),
                       "d_test": float(st_b(a_te)["net"] - st_b(p_te)["net"]), "round": rnd + 1, "slot": sl_, "sc": sa, "sc_prev": cur_sc}
                rec["ok"] = bool(sa is not None and cur_sc is not None and sa > cur_sc * 1.03 and rec["d_train"] > 0)     # TEST ব্যবহৃত নয়
                seen.add(key)
                filt.append(rec)
                if rec["ok"] and (best is None or sa > best[0]):
                    best = (sa, rec, s, r)
            if best is None:
                break
            cur_s, cur_trades = best[2], best[3]
            best[1]["chosen"] = True
        entry_set = cur_s["cases"][ci]["entry"]
    out["filters"] = filt

    # ============ ৫) এন্ট্রি/এক্সিট থ্রেশহোল্ড ও ইন্ডিকেটর-প্যারামিটার (শুধু TRAIN) ============
    # অ্যাব্লেশন-পিক এবং ফিল্টার প্রয়োগ করে "এন্ট্রি-বেস" তৈরি
    ent_base = copy.deepcopy(base)
    ent_base["cases"][ci]["entry"] = copy.deepcopy(entry_set)
    for rr in abl_x + abl_e:
        if rr["pick"] and rr["kind"] == "exit":
            ent_base["cases"][ci]["exit"][rr["idx"]]["on"] = False
    ent_tr = run(ent_base)["trades"]
    cands_i, seen_p = [], set()
    for kind in ("entry", "exit"):
        for si, sl_ in enumerate(ent_base["cases"][ci][kind]):
            if not sl_.get("on", True):
                continue
            for k_ in ("l", "r"):
                for pth, gv in ADV3_IND_MAP.get(sl_[k_], []):
                    if pth not in seen_p:
                        seen_p.add(pth)
                        cands_i.append(("ind", pth, gv))
            if sl_["r"] == "number":
                v0 = float(sl_.get("num", 0))
                if sl_["l"] == "rsi":
                    gv = [round(v0 + d, 2) for d in (-10, -5, 5, 10)]
                elif v0 != 0:
                    gv = [round(v0 * f, 2) for f in (0.7, 0.85, 1.15, 1.3)]
                else:
                    gv = []
                if gv:
                    cands_i.append(("slot", "cases.%d.%s.%d.num" % (ci, kind, si), gv))
    ind_rows = []
    cur_s, cur_tr = ent_base, ent_tr
    n_ind = 0
    for kind_, pth, gv in cands_i:
        if n_ind >= (10 if lite else 30):
            break
        try:
            o_ = cur_s
            for kk in pth.split("."):
                o_ = o_[int(kk)] if isinstance(o_, list) else o_[kk]
            base_v = o_
        except Exception:
            continue
        r0 = tscore(cur_tr)
        best = None
        for v in gv:
            if v == base_v:
                continue
            s2 = copy.deepcopy(cur_s)
            set_path(s2, pth, v)
            try:
                tr2 = run(s2)["trades"]
            except Exception:
                continue
            n_ind += 1
            rb = tscore(tr2)
            if rb is None or r0 is None:
                continue
            rec = {"param": pth, "from": base_v, "to": v, "d_train": float(st_b(TR(tr2))["net"] - st_b(TR(cur_tr))["net"]),
                   "d_test": float(st_b(TE(tr2))["net"] - st_b(TE(cur_tr))["net"]), "n": len(tr2), "sc": rb, "sc_prev": r0}
            rec["ok"] = bool(rb > r0 * 1.05 and len(TR(tr2)) >= 0.6 * len(TR(cur_tr)))       # TEST ব্যবহৃত নয়
            ind_rows.append(rec)
            if rec["ok"] and (best is None or rb > best[0]):
                best = (rb, v, s2, tr2, rec)
        if best:
            gl = sorted(set(list(gv) + [base_v]), key=lambda z: float(z))
            ix = gl.index(best[1])
            okp = True
            for v in [gl[j] for j in (ix - 1, ix + 1) if 0 <= j < len(gl)]:
                s3 = copy.deepcopy(cur_s)
                set_path(s3, pth, v)
                try:
                    r3 = tscore(run(s3)["trades"])
                except Exception:
                    r3 = None
                if r3 is None or r3 < best[0] * 0.85:
                    okp = False
            best[4]["plateau"] = bool(okp)
            if okp:
                best[4]["chosen"] = True
                cur_s, cur_tr = best[2], best[3]
    out["ind_search"] = ind_rows
    entry_final_s = cur_s            # এন্ট্রি/এক্সিট-রুল/ইন্ডিকেটর বদলানো সেটিং (এক্সিট-নব এখনও বেস)

    # ============ ৬) ৩ প্রোফাইল (TRAIN-ভিত্তিক Pareto) ============
    elig = []
    for kk, (ix, tr) in pool.items():
        s_ = tscore(tr)
        if s_ is None:
            continue
        a_tr = TR(tr)
        st = calc_stats(a_tr, cap)
        elig.append({"kk": kk, "ix": ix, "sc": s_, "net": st["net"], "dd": st["dd"], "pf": st["pf"], "n": len(a_tr)})
    if not elig:
        raise ValueError("কোনো বৈধ সেটিং-সংযোগ পাওয়া যায়নি (ট্রেড খুব কমে যাচ্ছে)")
    elig.sort(key=lambda x: -x["sc"])
    top_q = elig[:max(5, len(elig) // 4)]
    bal = elig[0]
    safe_pool = [e for e in top_q if e["net"] > 0] or top_q
    safe = max(safe_pool, key=lambda e: (e["dd"], e["sc"]))                   # dd ঋণাত্মক: বড় = ছোট ড্রডাউন
    agg_pool = [e for e in elig if e["pf"] >= 1.1 and e["net"] > 0] or elig
    agg = max(agg_pool, key=lambda e: e["net"])

    def apply_entry_to(s_exit):
        """বাছাইকৃত এক্সিট-নব + এন্ট্রি-স্তরের পরিবর্তন একত্র"""
        s = copy.deepcopy(entry_final_s)
        for k in knobs:
            j = s_exit.get(k["key"])
            if j is not None:
                k["set"](s, k["vals"][j])
        return s

    def pack(trs):
        a, b2 = TR(trs), TE(trs)
        return {"all": _tr(calc_stats(trs, cap)), "train": _tr(calc_stats(a, cap)), "test": _tr(calc_stats(b2, cap)), "seg_pos": seg_pos_all(trs), "sc": tscore(trs)}

    def diff_vs_base(s_new):
        chg = []

        def add(label, a, b2, muts):
            if a != b2:
                chg.append({"label": label, "from": a, "to": b2, "muts": muts})
        cb, cn = c0, s_new["cases"][ci]
        if not multi:
            def sk(c):
                return c["strike"]["off"] if c["strike"]["mode"] == "offset" else c["strike"]["prem"]
            skp = "strike.off" if cb["strike"]["mode"] == "offset" else "strike.prem"
            add("স্ট্রাইক", sk(cb), sk(cn), [(cp + skp, sk(cn))])
            add("স্টপ-লস", ("pct", cb["sl"]["val"]) if cb["sl"]["mode"] == "pct" else None, ("pct", cn["sl"]["val"]) if cn["sl"]["mode"] == "pct" else None, [(cp + "sl.mode", cn["sl"]["mode"]), (cp + "sl.val", cn["sl"]["val"])])
            tpv = lambda c: None if c["tp"]["mode"] == "none" else (("rr", c["tp"]["val"]) if c["tp"]["mode"] == "rr" else c["tp"]["val"])
            add("টার্গেট", tpv(cb), tpv(cn), [(cp + "tp.mode", cn["tp"]["mode"]), (cp + "tp.val", cn["tp"]["val"])])
            tk = lambda c: None if c["trail"]["mode"] == "none" else (("pct", c["trail"].get("val"), c["trail"].get("act")) if c["trail"]["mode"] == "pct" else ("step", c["trail"].get("trig"), c["trail"].get("move")))
            add("ট্রেইলিং", tk(cb), tk(cn), [(cp + "trail." + k_, cn["trail"].get(k_)) for k_ in ("mode", "val", "act", "unit", "trig", "move") if k_ in cn["trail"]])
            add("ব্রেকইভেন", cb["be"]["val"] if cb["be"]["on"] else None, cn["be"]["val"] if cn["be"]["on"] else None, [(cp + "be.on", cn["be"]["on"]), (cp + "be.val", cn["be"]["val"])])
        else:
            for k in knobs:
                if k["key"] in ("ts",):
                    continue
                a_, b_ = k["get"](base), k["get"](s_new)
                if a_ != b_:
                    muts = []
                    for li, (lo_, ln_) in enumerate(zip(cb["legs"], cn["legs"])):
                        if lo_ != ln_:
                            muts.append((cp + "legs.%d" % li, ln_))
                    if k["key"] in ("ols", "msl", "mtp"):
                        muts = [(cp + "basket", cn["basket"])]
                    add(k["label"], a_, b_, muts)
        add("টাইম-স্টপ (মিনিট)", cb.get("time_stop", 0), cn.get("time_stop", 0), [(cp + "time_stop", cn.get("time_stop", 0))])
        for kind in ("entry", "exit"):
            for i, (xo, xn) in enumerate(zip(cb[kind], cn[kind][:len(cb[kind])])):
                if xo.get("on", True) and not xn.get("on", True):
                    add(("এন্ট্রি" if kind == "entry" else "এক্সিট") + "-রুল বন্ধ: " + slot_name(xo), "চালু", "বন্ধ", [(cp + "%s.%d.on" % (kind, i), False)])
                elif xo.get("num") != xn.get("num") and xn["r"] == "number":
                    add(("এন্ট্রি" if kind == "entry" else "এক্সিট") + "-থ্রেশহোল্ড: " + str(xo["l"]), xo.get("num"), xn.get("num"), [(cp + "%s.%d.num" % (kind, i), xn.get("num"))])
        if len(cn["entry"]) > len(cb["entry"]):
            add("অতিরিক্ত এন্ট্রি-ফিল্টার", len(cb["entry"]), len(cn["entry"]), [(cp + "entry", cn["entry"])])
        for kk_ in ("len", "mult", "n", "mins"):
            pass
        for grp in ("ma1", "ma2", "ma3", "rsi", "adx", "atr", "st1", "st2", "bb", "don", "orb"):
            for pr in ("len", "mult", "n", "mins"):
                try:
                    a_, b_ = base["ind"][grp][pr], s_new["ind"][grp][pr]
                except Exception:
                    continue
                if a_ != b_:
                    add("ইন্ডিকেটর %s.%s" % (grp.upper(), pr), a_, b_, [("ind.%s.%s" % (grp, pr), b_)])
        return chg

    profiles = []
    for key, label, e in (("safe", "🛡️ Safe (কম DD)", safe), ("bal", "⚖️ Balanced (এক্সপার্ট পিক)", bal), ("agg", "🚀 Aggressive (সর্বোচ্চ রিটার্ন)", agg)):
        s_ = apply_entry_to(e["ix"])
        tr_ = run(s_)["trades"]
        ch = diff_vs_base(s_)
        profiles.append({"key": key, "label": label, "pack": pack(tr_), "changes": ch,
                         "apply": [{"path": p, "value": v} for c in ch for p, v in c["muts"]], "_s": s_, "_tr": tr_})
    out["base"] = pack(bt)
    P_bal = profiles[1]
    out["final"] = P_bal["pack"]
    out["changes"] = P_bal["changes"]
    out["apply"] = P_bal["apply"]
    alld = sorted({t["date"] for t in bt} | {t["date"] for t in P_bal["_tr"]})
    out["curves"] = {"dates": alld, "base": _daily_curve(bt, alld), "final": _daily_curve(P_bal["_tr"], alld), "split": split_date if split_date != "9999-12-31" else None}
    out["mc"] = {"base": mc_fan(bt, cap), "final": mc_fan(P_bal["_tr"], cap)}

    # ============ ৭) Rolling Walk-Forward (অনির্দেশিত পুল; প্রতিটি উইন্ডোর [lo,mid] দেখেই বাছাই) ============
    items = [(kk, pool[kk]) for kk in unguided]
    base_kk = json.dumps({k: cur_ix.get(k) for k in order}, sort_keys=True)
    wfo, oos_all, oos_base = [], [], []
    tr_len = max(2, K - 2)
    for w in range(0, K - tr_len):
        lo, mid, hi = ed_all[w], ed_all[w + tr_len], ed_all[w + tr_len + 1]
        best_kk, best_sc = None, None
        for kk, (ix, tr) in items:
            r_ = _sc_basic(_slice(tr, lo, mid), cap, 8)
            if r_ and (best_sc is None or r_[0] > best_sc):
                best_kk, best_sc = kk, r_[0]
        if best_kk is None:
            continue
        o, ob = _slice(pool[best_kk][1], mid, hi), _slice(pool[base_kk][1], mid, hi)
        oos_all += o
        oos_base += ob
        wfo.append({"train": "%s→%s" % (lo[:7], mid[:7]), "test": "%s→%s" % (mid[:7], hi[:7] if hi != "9999-12-31" else "শেষ"),
                    "net_oos": float(sum(t["net"] for t in o)), "net_base": float(sum(t["net"] for t in ob)), "n_oos": len(o),
                    "net_is": float(sum(t["net"] for t in _slice(pool[best_kk][1], lo, mid)))})
    so, sb2 = calc_stats(oos_all, cap), calc_stats(oos_base, cap)
    is_net = sum(w["net_is"] for w in wfo)
    oos_net = sum(w["net_oos"] for w in wfo)
    wfe = (oos_net / is_net) * float(tr_len) if is_net > 0 else 0.0
    out["wfo"] = {"windows": wfo, "oos": {k: so[k] for k in ("n", "net", "pf", "dd", "win")}, "base": {k: sb2[k] for k in ("n", "net", "pf", "dd", "win")},
                  "wfe": float(wfe), "tr_len": tr_len}

    # ============ ৮) Quant Doctor ডায়াগনসিস (বর্তমান সেটিংয়ের) ============
    diag = []
    mfe = np.array([abs(t["mfe"]) for t in bt], float)
    mae = np.array([abs(t["mae"]) for t in bt], float)
    er = float(mfe.mean() / mae.mean()) if mae.mean() > 0 else 0.0
    diag.append({"k": "এন্ট্রি এজ (E-ratio)", "val": round(er, 2), "flag": "good" if er >= 1.3 else ("warn" if er >= 1.0 else "bad"),
                 "txt": "গড় MFE ÷ গড় MAE। ১-এর নিচে মানে এন্ট্রিতে নিজস্ব ধার নেই — লাভ কেবল এক্সিট-কৌশল থেকে আসছে।"})
    gb = [max(0.0, (t["mfe"] - t["ret"]) / t["mfe"]) for t in bt if t["mfe"] > 1]
    gbp = float(100 * np.mean(gb)) if gb else 0.0
    diag.append({"k": "প্রফিট গিভব্যাক", "val": "%.0f%%" % gbp, "flag": "good" if gbp < 40 else ("warn" if gbp < 65 else "bad"),
                 "txt": "ট্রেডে পাওয়া সর্বোচ্চ লাভের কত অংশ ফেরত গেছে। বেশি হলে ট্রেইলিং/টার্গেট/BE শক্ত করার জায়গা আছে।"})
    nets = np.array(sorted([t["net"] for t in bt], reverse=True), float)
    k5 = max(1, int(round(0.05 * len(nets))))
    tot = float(nets.sum())
    ex_top = float(nets[k5:].sum())
    diag.append({"k": "আউটলায়ার নির্ভরতা", "val": "%s → %s" % (inr_(tot), inr_(ex_top)), "flag": "good" if ex_top > 0.5 * tot > 0 else ("warn" if ex_top > 0 else "bad"),
                 "txt": "সেরা ৫%% (%d) ট্রেড বাদ দিলে নেট ₹%s হয়। ঋণাত্মক হলে পুরো লাভ কয়েকটা ভাগ্যের ট্রেডে।" % (k5, "{:,.0f}".format(ex_top))})
    dts = sorted({t["date"] for t in bt})
    cutd = dts[int(len(dts) * 0.7)] if len(dts) > 5 else dts[-1]
    old, new = [t for t in bt if t["date"] < cutd], [t for t in bt if t["date"] >= cutd]
    e_old = float(np.mean([t["net"] for t in old])) if old else 0.0
    e_new = float(np.mean([t["net"] for t in new])) if new else 0.0
    decay = (e_new / e_old) if e_old > 0 else (0.0 if e_new <= 0 else 1.0)
    diag.append({"k": "অ্যালফা ডিকে (শেষ ৩০% বনাম আগের ৭০%)", "val": "%s → %s /ট্রেড" % (inr_(e_old), inr_(e_new)), "flag": "good" if decay >= 0.8 else ("warn" if decay >= 0.3 else "bad"),
                 "txt": "সাম্প্রতিক সময়ে ট্রেড-প্রতি গড় লাভ আগের তুলনায় কত টিকেছে। কমে যাওয়া মানে এজ ক্ষয়ে যাচ্ছে।"})
    sl2 = copy.deepcopy(base)
    sl2["general"]["slip"] = float(G["slip"]) * 2
    n2 = float(sum(t["net"] for t in run(sl2)["trades"]))
    diag.append({"k": "২× স্লিপেজে ভঙ্গুরতা", "val": "%s → %s" % (inr_(tot), inr_(n2)), "flag": "good" if n2 > 0.6 * tot > 0 else ("warn" if n2 > 0 else "bad"),
                 "txt": "স্লিপেজ দ্বিগুণ হলে নেট কতটা থাকে। বাস্তব ফিল খারাপ হলে স্ট্র্যাটেজি টিকবে কি না তার ইঙ্গিত।"})
    out["diagnosis"] = diag

    # ============ ৯) Perturbation Acid Test (Balanced-এর ওপর) ============
    s_fin = P_bal["_s"]
    num_paths = []
    cf = s_fin["cases"][ci]
    if not multi:
        for key_ in ("sl", "tp"):
            if cf[key_]["mode"] in ("pct", "pts", "rr"):
                num_paths.append(cp + key_ + ".val")
        if cf["trail"]["mode"] == "pct":
            num_paths += [cp + "trail.val", cp + "trail.act"]
        elif cf["trail"]["mode"] == "step":
            num_paths += [cp + "trail.trig", cp + "trail.move"]
        if cf["be"]["on"]:
            num_paths.append(cp + "be.val")
        if cf["strike"]["mode"] == "prem":
            num_paths.append(cp + "strike.prem")
    else:
        for li in range(len(cf["legs"])):
            for key_ in ("sl", "tp"):
                if cf["legs"][li][key_]["mode"] == "pct":
                    num_paths.append(cp + "legs.%d.%s.val" % (li, key_))
    for kind in ("entry", "exit"):
        for i, x in enumerate(cf[kind]):
            if x.get("on", True) and x["r"] == "number" and float(x.get("num", 0)) != 0:
                num_paths.append(cp + "%s.%d.num" % (kind, i))
    if cf.get("time_stop"):
        num_paths.append(cp + "time_stop")
    pr_rows, rng2 = [], np.random.default_rng(23)
    fin_net = float(sum(t["net"] for t in P_bal["_tr"]))
    if num_paths:
        for _ in range(8 if lite else 14):
            s = copy.deepcopy(s_fin)
            for pth in num_paths:
                o_ = s
                ks = pth.split(".")
                for kk in ks[:-1]:
                    o_ = o_[int(kk)] if isinstance(o_, list) else o_[kk]
                v0 = o_[int(ks[-1])] if isinstance(o_, list) else o_[ks[-1]]
                if not isinstance(v0, (int, float)) or v0 == 0:
                    continue
                f = float(rng2.uniform(0.10, 0.15)) * (1 if rng2.random() < 0.5 else -1)
                v1 = v0 * (1 + f)
                v1 = int(max(1, round(v1))) if isinstance(v0, int) else round(v1, 2)
                set_path(s, pth, v1)
            try:
                tr_ = run(s)["trades"]
            except Exception:
                continue
            pr_rows.append(float(sum(t["net"] for t in tr_)))
    if pr_rows:
        prof = 100.0 * sum(1 for x in pr_rows if x > 0) / len(pr_rows)
        keep50 = 100.0 * sum(1 for x in pr_rows if x >= 0.5 * fin_net > 0) / len(pr_rows)
        out["perturb"] = {"runs": len(pr_rows), "profitable_pct": prof, "keep50_pct": keep50, "median": float(np.median(pr_rows)), "worst": float(min(pr_rows)),
                          "verdict": "rock" if prof >= 85 and keep50 >= 60 else ("ok" if prof >= 65 else "fragile"), "params": len(num_paths)}
    else:
        out["perturb"] = {"runs": 0, "profitable_pct": 0.0, "keep50_pct": 0.0, "median": 0.0, "worst": 0.0, "verdict": "na", "params": 0}

    # ============ ১০) হেলথ স্কোরকার্ড (০–১০০) ============
    fin = P_bal["pack"]
    cl = lambda x: float(max(0.0, min(100.0, x)))
    n_all = len(P_bal["_tr"])
    c_sample = cl(100.0 * n_all / 300.0)
    te_ok = fin["test"]["net"] > 0 and fin["test"]["pf"] > 1.0
    c_oos = cl((50 if te_ok else 10) + (30 if out["wfo"]["oos"]["net"] > 0 else 0) + (20 if out["wfo"]["oos"]["net"] >= out["wfo"]["base"]["net"] else 0))
    dp = {}
    for t in P_bal["_tr"]:
        dp[t["date"]] = dp.get(t["date"], 0.0) + t["net"]
    dpa = np.array([dp.get(d, 0.0) for d in all_days], float)
    shp = float(dpa.mean() / dpa.std(ddof=1) * np.sqrt(252)) if len(dpa) > 2 and dpa.std(ddof=1) > 0 else 0.0
    c_risk = cl(100.0 * shp / 2.5)
    pv = out["perturb"]
    c_pert = cl(pv["profitable_pct"]) if pv["runs"] else 40.0
    s2x = copy.deepcopy(s_fin)
    s2x["general"]["slip"] = float(G["slip"]) * 2
    n2f = float(sum(t["net"] for t in run(s2x)["trades"]))
    c_cost = cl(100.0 * n2f / fin_net) if fin_net > 0 else 0.0
    nf = np.array(sorted([t["net"] for t in P_bal["_tr"]], reverse=True), float)
    kf = max(1, int(round(0.05 * len(nf))))
    c_out = cl(100.0 * float(nf[kf:].sum()) / fin_net) if fin_net > 0 else 0.0
    comps = [("নমুনার আকার", c_sample, 15), ("OOS / Walk-Forward টিকে থাকা", c_oos, 25), ("ঝুঁকি-সমন্বিত রিটার্ন (Sharpe)", c_risk, 20),
             ("প্যারামিটার স্থিতিশীলতা", c_pert, 20), ("খরচ-সহনশীলতা (২× স্লিপেজ)", c_cost, 10), ("আউটলায়ার-মুক্ততা", c_out, 10)]
    score = sum(v * w for _, v, w in comps) / 100.0
    out["health"] = {"score": round(score, 1), "grade": "A" if score >= 75 else "B" if score >= 60 else "C" if score >= 45 else "D",
                     "parts": [{"k": k, "v": round(v, 0), "w": w} for k, v, w in comps]}

    # ============ ১১) রায় ============
    msgs, level = [], "pass"
    w = out["wfo"]
    if not wfo:
        level = "warn"
        msgs.append("Walk-Forward চালানোর মতো পর্যাপ্ত সময়-ভাগ নেই — যাচাই দুর্বল।")
    elif w["oos"]["net"] <= 0:
        level = "fail"
        msgs.append("Walk-Forward: অদেখা সময়ে (OOS) টিউনিং-প্রক্রিয়ার মোট নেট ঋণাত্মক — এই স্ট্র্যাটেজিতে টিউনিং ভরসাযোগ্য নয়।")
    elif w["oos"]["net"] < w["base"]["net"]:
        level = "warn"
        msgs.append("Walk-Forward: টিউনিং অদেখা সময়ে বর্তমানের চেয়ে ভালো করেনি (OOS ₹%s বনাম ₹%s)।" % ("{:,.0f}".format(w["oos"]["net"]), "{:,.0f}".format(w["base"]["net"])))
    else:
        msgs.append("Walk-Forward: অদেখা সময়ে টিউনিং বর্তমানের চেয়ে ভালো (OOS ₹%s বনাম ₹%s)।" % ("{:,.0f}".format(w["oos"]["net"]), "{:,.0f}".format(w["base"]["net"])))
    if fin["test"]["net"] < out["base"]["test"]["net"]:
        level = "warn" if level == "pass" else level
        msgs.append("Balanced সাজেশন TEST-অংশে (₹%s) বর্তমানের (₹%s) চেয়ে খারাপ — TEST বাছাইয়ে ব্যবহৃত হয়নি, তাই এটা সৎ সতর্কবার্তা।" % ("{:,.0f}".format(fin["test"]["net"]), "{:,.0f}".format(out["base"]["test"]["net"])))
    if pv["verdict"] == "fragile":
        level = "warn" if level == "pass" else level
        msgs.append("প্যারামিটার ±১০–১৫%% নাড়ালে মাত্র %.0f%% রান লাভে — ওভারফিট/ভঙ্গুর হওয়ার ঝুঁকি।" % pv["profitable_pct"])
    if not P_bal["changes"]:
        level = "keep"
        msgs.append("বর্তমান সেটিংই TRAIN-এ সেরা — বদলানোর স্পষ্ট কারণ পাওয়া যায়নি।")
    out["validation"] = {"level": level, "msgs": msgs}
    out["profiles"] = [{k: v for k, v in p.items() if not k.startswith("_")} for p in profiles]
    out["runs"] = runs[0]
    out["secs"] = time.time() - t0
    out["pool"] = len(pool)
    out["leakage_note"] = "সব বাছাই (সার্চ, ফিল্টার, থ্রেশহোল্ড, প্রোফাইল) কেবল TRAIN (%s-এর আগে) ডেটায়; TEST শুধু শেষে রিপোর্টে।" % split_date
    out["warnings"] = ["সব ফল ঐতিহাসিক ডেটার ওপর; ট্রেড-সংখ্যা কম হলে (১০০-র নিচে) যেকোনো সাজেশন অস্থির।",
                       "সার্চে ~%d সেটিং-সংযোগ চালানো হয়েছে; বেশি চেষ্টা = বেশি ভাগ্যের ঝুঁকি — রায় Walk-Forward, TEST ও পারটারবেশন দেখে নিন।" % len(pool)]
    return out

