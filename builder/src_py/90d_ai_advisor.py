# =====================================================================
#  AI Advisor — গণিত-ভিত্তিক সাজেশন ইঞ্জিন
#  কোনো অনুমান-সূত্র নয়: প্রতিটি প্রার্থী মান আসল ব্যাকটেস্ট ইঞ্জিনে চালিয়ে মাপা হয় (ট্রেইলিং, ব্রেকইভেন,
#  আংশিক বুকিং, খরচ, স্লিপেজ সহ)। বাছাই হয় শুধু TRAIN অংশে, TEST অংশ আলাদা রেখে যাচাই হয়।
# =====================================================================

def inr_(x):
    return "₹{:,}".format(int(round(x)))


def _canon(o):
    """৩.০ ও ৩ একই ধরতে: পূর্ণসংখ্যার মতো ফ্লোট → int (তুলনার চাবির জন্য)"""
    if isinstance(o, dict):
        return {k: _canon(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_canon(v) for v in o]
    if isinstance(o, float) and o == int(o):
        return int(o)
    return o


def _ck(s):
    return json.dumps(_canon(s), sort_keys=True)


_BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def parse_request(text):
    """ইউজারের লেখা অনুরোধ (বাংলা/English/Banglish) → লক্ষ্য ও শর্ত। কীওয়ার্ড-নিয়মভিত্তিক, কোনো LLM নয়।
    ফেরত: dict(goal, cut, dd_cap_pct, dd_cap_abs, freeze, disable, sl_max, sl_min, strike_rule, keep_trades,
              understood[], ignored[])"""
    import re
    R = {"goal": "balanced", "cut": None, "dd_cap_pct": None, "dd_cap_abs": None, "freeze": set(), "disable": set(),
         "sl_max": None, "sl_min": None, "strike_rule": None, "keep_trades": None, "understood": [], "ignored": []}
    raw = (text or "").translate(_BN).lower()
    clauses = [c.strip() for c in re.split(r"[।\.\n;]+|\s+আর\s+|\s+and\s+|,", raw) if c.strip()]
    P = {"sl": ["stop loss", "stoploss", " sl", "sl ", "এসএল", "স্টপ"], "tp": ["target", "টার্গেট", " tp", "ফাইনাল"],
         "trail": ["trail", "ট্রেইল", "ট্রেল", "ট্রেলিং"], "be": ["breakeven", "break even", "ব্রেকইভেন", "ব্রেক ইভেন"],
         "tg": ["t1", "t2", "tg", "partial", "আংশিক", "প্রফিট বুক"], "strike": ["strike", "স্ট্রাইক"],
         "ts": ["time stop", "timestop", "টাইম স্টপ", "টাইম-স্টপ", "টাইমস্টপ"],
         "window": ["entry time", "এন্ট্রি সময়", "এন্ট্রির সময়", "window", "উইন্ডো"],
         "mt": ["max trade", "দিনে ট্রেড", "ডেইলি ট্রেড"]}
    NAME = {"sl": "SL", "tp": "টার্গেট", "trail": "ট্রেইলিং", "be": "ব্রেকইভেন", "tg": "T1/T2", "strike": "স্ট্রাইক",
            "ts": "টাইম-স্টপ", "window": "এন্ট্রি সময়", "mt": "দিনে ট্রেড-সংখ্যা"}
    NEG = ["বদলিও না", "বদলাবি না", "বদলাবে না", "বদলাস না", "ছুঁস না", "ছুঁয়ো না", "ছুয়ো না", "বদল করো না", "বদল করিস না", "ফিক্সড",
           "fixed", "যেমন আছে", "don't change", "dont change", "do not change", "unchanged", "keep as", "থাকুক", "লক"]
    OFF = ["চাই না", "চাই-না", "লাগবে না", "লাগবেনা", "বাদ", "নেই", "বন্ধ", "off", "remove", "disable", "without", "ছাড়া"]
    DDW = ["drawdown", "ড্রডাউন", "ড্র-ডাউন", "dd", "ঝুঁকি", "risk", "লস কম", "ক্ষতি কম"]
    LESS = ["কম", "reduce", "lower", "less", "ছোট", "নামা", "কমা", "কমিয়ে", "decrease", "minimi"]
    for c in clauses:
        hit = False
        num = re.findall(r"(\d+(?:\.\d+)?)\s*(%|শতাংশ|percent|টাকা|rs|₹)?", c)
        nums = [(float(a), b) for a, b in num]
        # --- ট্রেড সংখ্যা কমিও না ---
        if ("ট্রেড" in c or "trade" in c) and any(k in c for k in ["কমিও না", "কমাস না", "কমাবি না", "কমাবে না", "কম করো না", "কম করিস না", "don't reduce", "not reduce", "same number"]):
            R["keep_trades"] = 0.9
            R["understood"].append("ট্রেড সংখ্যা প্রায় একই রাখা (অন্তত ৯০%)")
            continue
        # --- লক্ষ্য ---
        if any(k in c for k in DDW) and any(k in c for k in LESS + ["মধ্যে", "within", "under", "limit", "সীমা", "max", "বেশি না", "নিচে"]):
            R["goal"] = "dd"
            capw = any(k in c for k in ["মধ্যে", "within", "under", "limit", "সীমা", "max", "বেশি না", "নিচে", "এর বেশি", "cap"])
            if nums:
                v, u = nums[0]
                if u in ("টাকা", "rs", "₹") or v > 100:
                    R["dd_cap_abs"] = v
                    R["understood"].append("ড্রডাউন ₹%d-এর মধ্যে রাখার চেষ্টা" % v)
                elif capw:
                    R["dd_cap_pct"] = v
                    R["understood"].append("ড্রডাউন মূলধনের %g%%-এর মধ্যে রাখার চেষ্টা" % v)
                else:
                    R["cut"] = min(v, 90.0)
                    R["understood"].append("ড্রডাউন প্রায় %g%% কমানো" % R["cut"])
            else:
                R["cut"] = 15.0 if any(k in c for k in ["একটু", "slightly", "little", "bit"]) else 40.0 if any(k in c for k in ["অনেক", "much", "significant", "বেশ"]) else 25.0
                R["understood"].append("ড্রডাউন কমানো (প্রায় %g%%, আপনি সংখ্যা দেননি)" % R["cut"])
            hit = True
        elif any(k in c for k in ["win rate", "winrate", "উইন রেট", "জেতার হার", "win%", "win %", "উইনরেট", "জেতা ট্রেড"]):
            R["goal"] = "win"; R["understood"].append("Win% বাড়ানো (প্রফিট-ফ্যাক্টর ১-এর ওপরে রেখে)"); hit = True
        elif any(k in c for k in ["profit factor", "প্রফিট ফ্যাক্টর", " pf", "pf "]):
            R["goal"] = "pf"; R["understood"].append("Profit Factor বাড়ানো"); hit = True
        elif any(k in c for k in ["লাভ বাড়", "profit বাড়", "বেশি লাভ", "more profit", "increase profit", "maximize", "মুনাফা", "net বাড়", "রিটার্ন বাড়", "return", "বেশি আয়"]):
            R["goal"] = "profit"; R["understood"].append("নেট লাভ বাড়ানো (ড্রডাউন বর্তমানের ~১.৩ গুণের মধ্যে রেখে)"); hit = True
        # --- SL সীমা ---
        if any(k in c for k in P["sl"]) and nums and not any(k in c for k in P["tp"]):
            v = nums[0][0]
            if any(k in c for k in ["বেশি না", "বেশি হবে না", "এর নিচে", "max", "maximum", "সর্বোচ্চ", "মধ্যে", "within", "under", "above না"]):
                R["sl_max"] = v; R["understood"].append("SL ≤ %g%%" % v); hit = True
            elif any(k in c for k in ["কম না", "কম হবে না", "min", "minimum", "অন্তত", "কমপক্ষে", "at least"]):
                R["sl_min"] = v; R["understood"].append("SL ≥ %g%%" % v); hit = True
        # --- স্ট্রাইক নিয়ম ---
        if any(k in c for k in P["strike"]) or "itm" in c or "otm" in c or "atm" in c:
            if "itm" in c and any(k in c for k in OFF):
                R["strike_rule"] = "no_itm"; R["understood"].append("ITM স্ট্রাইক বাদ"); hit = True
            elif "otm" in c and any(k in c for k in OFF):
                R["strike_rule"] = "no_otm"; R["understood"].append("OTM স্ট্রাইক বাদ"); hit = True
            elif ("atm" in c and any(k in c for k in ["only", "শুধু", "ই রাখ", "fixed", "ফিক্সড"])):
                R["strike_rule"] = "atm"; R["understood"].append("স্ট্রাইক শুধু ATM"); hit = True
        # --- বদলিও না / চাই না (প্যারামিটার ধরে) ---
        _hw = lambda w, t: (re.search(r"(?<![a-z0-9])" + re.escape(w.strip()) + r"(?![a-z0-9])", t) is not None) if (w.strip().isascii() and len(w.strip()) <= 3) else (w in t)
        for k, words in P.items():
            if any(_hw(w, c) for w in words):
                if any(n in c for n in NEG) and k not in R["freeze"]:
                    R["freeze"].add(k); R["understood"].append("%s যেমন আছে তেমনই থাকবে" % NAME[k]); hit = True
                elif any(o in c for o in OFF) and k in ("trail", "tp", "be", "tg", "ts"):
                    R["disable"].add(k); R["freeze"].add(k); R["understood"].append("%s ব্যবহার হবে না" % NAME[k]); hit = True
        if not hit:
            R["ignored"].append(c)
    return R


def _goal_score(R, a, cap, min_n, base_dd, base_win):
    """লক্ষ্য অনুযায়ী স্কোর। ড্রডাউন লক্ষ্য/সীমা থাকলে সীমা ছাড়ালে শাস্তি।"""
    if a["n"] < min_n:
        return None
    dd = abs(a["dd"])
    net = a["net"]
    g = R["goal"]
    if g == "dd":
        sc = net / (dd * 3.0 + 0.02 * cap)
    elif g == "profit":
        sc = net / (dd * 0.5 + 0.02 * cap)
    elif g == "win":
        sc = (net / (dd + 0.02 * cap)) * (a["win"] / 50.0) if a["pf"] >= 1 else (net / (dd + 0.02 * cap)) - 1
    elif g == "pf":
        sc = (a["pf"] - 1.0) * math.sqrt(a["n"]) / 10.0
    else:
        sc = net / (dd + 0.02 * cap)
    lim = None
    if R.get("dd_cap_abs"):
        lim = R["dd_cap_abs"]
    elif R.get("dd_cap_pct"):
        lim = cap * R["dd_cap_pct"] / 100.0
    elif g == "dd" and R.get("cut") and base_dd:
        lim = base_dd * (1 - R["cut"] / 100.0)
    elif g == "profit" and base_dd:
        lim = base_dd * 1.3
    if lim and dd > lim:
        f = (lim / dd) ** 2
        sc = sc * f if sc > 0 else sc / f
    return float(sc)


def _tr(a):
    return {k: float(a[k]) for k in ("n", "net", "pf", "dd", "win", "exp", "rec")}


def _score(a, cap, min_n):
    """লাভ ÷ (সর্বোচ্চ ড্রডাউন + ২% মূলধন)। ট্রেড খুব কম হলে বাতিল।"""
    if a["n"] < min_n:
        return None
    return float(a["net"] / (abs(a["dd"]) + 0.02 * cap))


def _smooth(sc):
    out = []
    for i, x in enumerate(sc):
        if x is None:
            out.append(None)
            continue
        l = sc[i - 1] if i > 0 and sc[i - 1] is not None else x
        r = sc[i + 1] if i + 1 < len(sc) and sc[i + 1] is not None else x
        out.append((l + 2 * x + r) / 4.0)
    return out


def _boot(nets, cap, seed=7):
    n = len(nets)
    if n < 8:
        return None
    rng = np.random.default_rng(seed)
    N = int(max(300, min(3000, 4_000_000 // n)))
    idx = rng.integers(0, n, (N, n))
    M = nets[idx]
    exp = M.mean(axis=1)
    tot = M.sum(axis=1)
    eq = np.cumsum(M, axis=1)
    pk = np.maximum.accumulate(np.maximum(eq, 0.0), axis=1)
    dd = (eq - pk).min(axis=1)
    sd = float(nets.std(ddof=1)) if n > 1 else 0.0
    return {"n": n, "N": N, "exp": float(nets.mean()), "exp_lo": float(np.percentile(exp, 2.5)),
            "exp_hi": float(np.percentile(exp, 97.5)), "p_pos": float((exp > 0).mean() * 100),
            "tot_lo": float(np.percentile(tot, 2.5)), "tot_hi": float(np.percentile(tot, 97.5)),
            "dd_p50": float(np.percentile(dd, 50)), "dd_p95": float(np.percentile(dd, 5)),
            "dd_worst": float(dd.min()), "t": float(nets.mean() / (sd / math.sqrt(n))) if sd > 0 else 0.0,
            "cap20": float(abs(np.percentile(dd, 5)) / 0.20)}


def _bucket_diag(trades):
    """সময়/দিন/DTE ভেদে ট্রেডের গড়-নেটের t-স্ট্যাট। শুধু জানানো হয়, নিজে থেকে প্রয়োগ হয় না।"""
    out = []
    def mins(t):
        return int(t["in"][:2]) * 60 + int(t["in"][3:5])
    groups = {
        "এন্ট্রির সময় (৩০ মিনিট)": lambda t: "%s-%s" % (hm_str(mins(t) // 30 * 30), hm_str(mins(t) // 30 * 30 + 30)),
        "সপ্তাহের দিন": lambda t: t["dow"],
        "DTE (এক্সপায়ারি পর্যন্ত দিন)": lambda t: ("০-১" if t["dte"] <= 1 else "২-৩" if t["dte"] <= 3 else "৪-৭" if t["dte"] <= 7 else "৮+"),
        "CE/PE": lambda t: t["side"].split()[1],
    }
    for gname, fn in groups.items():
        g = {}
        for t in trades:
            g.setdefault(fn(t), []).append(t["net"])
        for k, v in sorted(g.items()):
            v = np.array(v, float)
            if len(v) < 20:
                continue
            sd = float(v.std(ddof=1))
            tt = float(v.mean() / (sd / math.sqrt(len(v)))) if sd > 0 else 0.0
            out.append({"g": gname, "k": k, "n": int(len(v)), "net": float(v.sum()), "avg": float(v.mean()), "t": tt,
                        "win": float(100 * (v > 0).mean())})
    return out


def advisor_formula_guard(settings):
    if any(condition_has_formula(slot) for c in settings["cases"] if c["on"]
           for part in ("entry","exit") for slot in c[part] if slot["on"]):
        raise ValueError("Advisor suggestions for custom formulas are unavailable; use explicit Backtest comparisons.")


def advise(D, raw, opts, progress=None):
    t0 = time.time()
    base = norm_settings(raw)
    advisor_formula_guard(base)
    G = base["general"]
    quick = (opts or {}).get("mode") == "quick"
    on_cases = [i for i, c in enumerate(base["cases"]) if c["on"]]
    if not on_cases:
        raise ValueError("কোনো Case চালু নেই")
    ci = int((opts or {}).get("case", on_cases[0]))
    if ci not in on_cases:
        ci = on_cases[0]
    cp = "cases.%d." % ci
    cap = G["capital"]
    if G["split"] <= 0:
        G["split"] = 70
    max_runs = 70 if quick else 170
    est = 38 if quick else 110
    runs = [0]
    R = parse_request((opts or {}).get("req", ""))
    _chk = (opts or {}).get("last") or (opts or {}).get("req", "")
    if _chk.strip() and not parse_request(_chk)["understood"]:
        raise ValueError("অনুরোধটা বুঝতে পারিনি: \"%s\"। যেমন লিখতে পারেন: \"ড্রডাউন ৩০%% কমাও\", \"লাভ বাড়াও\", \"win rate বাড়াও, SL ২৫%% এর বেশি না\", \"ট্রেইল চাই না\", \"স্ট্রাইক বদলিও না\", \"ITM চাই না\", \"ড্রডাউন ১০%% এর মধ্যে রাখো\"।" % _chk.strip()[:80])
    if ADV_CACHE.get("D") is not D:
        ADV_CACHE.clear()
        ADV_CACHE["D"] = D
    cache = ADV_CACHE.setdefault("c", {})
    if len(cache) > 3000:
        cache.clear()

    def ev(s):
        k = _ck(s)
        if k not in cache:
            cache[k] = backtest(D, s, light=True)
            runs[0] += 1
            if progress:
                progress(min(0.96, runs[0] / est))
        return cache[k]["stats"]

    b_st = ev(base)
    if b_st["train"]["n"] < 10:
        raise ValueError("TRAIN অংশে ট্রেড মাত্র %d টি — অ্যাডভাইজারের জন্য অন্তত ১০০+ ট্রেড দরকার। তারিখ-সীমা বাড়ান বা এন্ট্রি শিথিল করুন।" % b_st["train"]["n"])
    min_n = max(15, int((R["keep_trades"] or 0.5) * b_st["train"]["n"]))
    meta0 = cache[_ck(base)]["meta"]
    bdd, bwin = abs(b_st["train"]["dd"]), b_st["train"]["win"]
    scoref = lambda a, mn: _goal_score(R, a, cap, mn, bdd, bwin)
    cur = copy.deepcopy(base)
    changes, stages = [], []
    fz = set(R["freeze"])
    ALIAS = {"t1": "tg", "t2": "tg", "a1": "tg", "wf": "window", "wt": "window"}

    # অনুরোধে "চাই না" বলা প্যারামিটার আগে বন্ধ করা (পরিবর্তন হিসেবে দেখানো হবে)
    def force(key, label, muts, frm, to):
        nonlocal cur
        before = ev(cur)
        nxt = copy.deepcopy(cur)
        for pth, v in muts:
            set_path(nxt, pth, v)
        if _ck(nxt) == _ck(cur):
            return
        after = ev(nxt)
        changes.append({"key": key, "label": label, "from": frm, "to": to, "muts": muts,
                        "d_train": float(after["train"]["net"] - before["train"]["net"]),
                        "d_test": float(after["test"]["net"] - before["test"]["net"]), "plateau": "আপনার অনুরোধে",
                        "dd_from": float(before["train"]["dd"]), "dd_to": float(after["train"]["dd"])})
        cur = nxt
    cpf = "cases.%d." % ci
    c0 = base["cases"][ci]
    if "trail" in R["disable"] and c0["trail"]["mode"] != "none":
        force("trail", "ট্রেইলিং SL", [(cpf + "trail.mode", "none")], c0["trail"]["mode"], "বন্ধ")
    if "tp" in R["disable"] and c0["tp"]["mode"] != "none":
        force("tp", "ফাইনাল টার্গেট", [(cpf + "tp.mode", "none")], "%s %s" % (c0["tp"]["mode"], c0["tp"]["val"]), "নেই")
    if "be" in R["disable"] and c0["be"]["on"]:
        force("be", "ব্রেকইভেন", [(cpf + "be.on", False)], "চালু", "বন্ধ")
    if "tg" in R["disable"] and c0["tg"]["on"]:
        force("tg", "T1/T2 বুকিং", [(cpf + "tg.on", False)], "চালু", "বন্ধ")
    if "ts" in R["disable"] and c0.get("time_stop"):
        force("ts", "টাইম-স্টপ", [(cpf + "time_stop", 0)], str(c0.get("time_stop")), "বন্ধ")
    if R["strike_rule"] == "atm" and c0["strike"]["mode"] == "offset":
        force("strike", "স্ট্রাইক", [(cpf + "strike.off", 0)], "%+d" % int(float(c0["strike"]["off"])), "ATM")
        fz.add("strike")

    def get(path, s=None):
        o = s if s is not None else cur
        for k in path.split("."):
            o = o[int(k)] if isinstance(o, list) else o[k]
        return o

    def run_stage(key, label, cands, note=None, state=None, lots_override=None):
        """cands: [(disp, [(path, val)...], ordered)]। state: যে সেটিংসের ওপর চালাবে (default cur)"""
        nonlocal cur
        basis = state if state is not None else cur
        rows, ckey = [], _ck(basis)
        if runs[0] >= max_runs:
            return None
        if ALIAS.get(key, key) in fz:
            return basis if state is not None else None
        seen = set()
        for disp, muts, ordd in cands:
            s = copy.deepcopy(basis)
            for p, v in muts:
                set_path(s, p, v)
            kk = _ck(s)
            if kk in seen:
                continue
            seen.add(kk)
            st = ev(s)
            rows.append({"v": disp, "ord": ordd, "cur": kk == ckey, "muts": muts, "st": st})
        if not any(r["cur"] for r in rows):
            rows.insert(0, {"v": "বর্তমান", "ord": False, "cur": True, "muts": [], "st": ev(basis)})
        for r in rows:
            r["sc"] = scoref(r["st"]["train"], min_n)
            r["sc_te"] = scoref(r["st"]["test"], 3) if r["st"]["test"]["n"] else None
        ords = [r for r in rows if r["ord"]]
        sm = _smooth([r["sc"] for r in ords])
        for r, v in zip(ords, sm):
            r["sm"] = v
        for r in rows:
            r.setdefault("sm", r["sc"])
        cr = next(r for r in rows if r["cur"])
        valid = [r for r in rows if r["sm"] is not None]
        best = max(valid, key=lambda r: r["sm"]) if valid else cr
        cs_ = cr["sm"] if cr["sm"] is not None else -1e9
        picked = False
        if best is not cr and best["sm"] is not None and best["sm"] - cs_ >= max(0.03, 0.05 * abs(cs_)) and best["muts"]:
            picked = True
        plateau = "–"
        if picked and best["ord"]:
            i = ords.index(best)
            nb = [ords[j]["sc"] for j in (i - 1, i + 1) if 0 <= j < len(ords)]
            if len(nb) < 2:
                plateau = "প্রান্তে (রেঞ্জের বাইরেও ভালো হতে পারে)"
            elif best["sc"] and best["sc"] > 0 and all(x is not None and x >= 0.6 * best["sc"] for x in nb):
                plateau = "স্থিতিশীল ✓"
            else:
                plateau = "স্পাইক ⚠ (আশপাশের মান খারাপ — ওভারফিট ঝুঁকি)"
        out = {"key": key, "label": label, "note": note, "picked": picked, "plateau": plateau,
               "rows": [{"v": r["v"], "cur": r["cur"], "pick": bool(picked and r is best),
                         "sc": r["sc"], "tr": _tr(r["st"]["train"]), "te": _tr(r["st"]["test"])} for r in rows]}
        stages.append(out)
        if picked:
            gain = best["st"]["train"]["net"] - cr["st"]["train"]["net"]
            gain_te = best["st"]["test"]["net"] - cr["st"]["test"]["net"]
            changes.append({"key": key, "label": label, "from": cr["v"], "to": best["v"], "muts": best["muts"],
                            "d_train": float(gain), "d_test": float(gain_te), "plateau": plateau,
                            "dd_from": float(cr["st"]["train"]["dd"]), "dd_to": float(best["st"]["train"]["dd"])})
            nxt = copy.deepcopy(basis)
            for p, v in best["muts"]:
                set_path(nxt, p, v)
            if state is None:
                cur = nxt
            return nxt
        return basis if state is not None else None

    mode_s = cur["cases"][ci]["strike"]["mode"]
    # ---- স্ট্রাইক ----
    if mode_s == "offset":
        rng_ = (-2, -1, 0, 1, 2) if quick else (-3, -2, -1, 0, 1, 2, 3)
        if R["strike_rule"] == "no_itm":
            rng_ = tuple(v for v in rng_ if v >= 0)
        elif R["strike_rule"] == "no_otm":
            rng_ = tuple(v for v in rng_ if v <= 0)
        run_stage("strike", "স্ট্রাইক (ATM থেকে ধাপ; − = ITM, + = OTM)",
                  [("%+d" % v if v else "ATM", [(cp + "strike.off", v)], True) for v in rng_])
    elif mode_s == "prem":
        run_stage("strike", "স্ট্রাইক (লক্ষ্য প্রিমিয়াম ₹)",
                  [("₹%d" % v, [(cp + "strike.prem", v)], True) for v in (100, 150, 200, 300, 400, 500)])

    def sl_stage():
        vals = (10, 15, 20, 25, 30, 40) if quick else (8, 10, 12, 15, 18, 20, 25, 30, 35, 40, 50)
        if R["sl_max"]:
            vals = tuple(v for v in vals if v <= R["sl_max"])
        if R["sl_min"]:
            vals = tuple(v for v in vals if v >= R["sl_min"])
        c = [("%d%%" % v, [(cp + "sl.mode", "pct"), (cp + "sl.val", float(v))], True) for v in vals]
        if not (R["sl_max"] or R["sl_min"]):
            c.append(("SL নেই", [(cp + "sl.mode", "none")], False))
        run_stage("sl", "স্টপ লস (এন্ট্রি প্রিমিয়ামের %)", c)

    def tp_stage():
        vals = (30, 50, 80, 120) if quick else (20, 30, 40, 50, 60, 80, 100, 150)
        c = [("%d%%" % v, [(cp + "tp.mode", "pct"), (cp + "tp.val", float(v))], True) for v in vals]
        c.append(("টার্গেট নেই", [(cp + "tp.mode", "none")], False))
        if cur["cases"][ci]["sl"]["mode"] != "none" and not quick:
            c += [("RR %.1f×" % v, [(cp + "tp.mode", "rr"), (cp + "tp.val", v)], False) for v in (1.5, 2.0, 3.0)]
        run_stage("tp", "ফাইনাল টার্গেট", c)

    def trail_stage():
        c = [("ট্রেইল নেই", [(cp + "trail.mode", "none")], False)]
        vs, acts = ((10, 15, 20), (0, 10)) if quick else ((8, 10, 15, 20, 25), (0, 10, 20))
        for v in vs:
            for a in acts:
                c.append(("পিক থেকে %d%% পিছনে (চালু +%d%% থেকে)" % (v, a),
                          [(cp + "trail.mode", "pct"), (cp + "trail.val", float(v)), (cp + "trail.act", float(a))], False))
        for tg_, mv in ((10, 5), (15, 10), (20, 10), (30, 15)):
            c.append(("স্টেপ: +%d%% সরলে SL +%d%%" % (tg_, mv),
                      [(cp + "trail.mode", "step"), (cp + "trail.unit", "pct"), (cp + "trail.trig", float(tg_)),
                       (cp + "trail.move", float(mv))], False))
        run_stage("trail", "ট্রেইলিং SL", c)

    def be_stage():
        c = [("ব্রেকইভেন বন্ধ", [(cp + "be.on", False)], False)]
        for v in (10, 15, 20, 30):
            c.append(("+%d%% হলে SL = এন্ট্রি" % v, [(cp + "be.on", True), (cp + "be.val", float(v))], False))
        run_stage("be", "ব্রেকইভেন", c)

    sl_stage()
    tp_stage()
    trail_stage()
    be_stage()

    # ---- আংশিক বুকিং T1/T2 ----
    tg_block = None
    if not quick and "tg" not in fz:
        L0 = cur["general"]["lots"]
        lots_eff = L0 if L0 >= 2 else 4
        st_t = copy.deepcopy(cur)
        st_t["general"]["lots"] = lots_eff
        state0 = copy.deepcopy(st_t)
        pre_n = len(changes)
        pre_st = len(stages)
        stT = copy.deepcopy(state0)
        cands = [("T1 বন্ধ", [(cp + "tg.on", False)], False)]
        for v in (15, 20, 25, 30, 40, 50):
            for q in (33, 50):
                cands.append(("T1 +%d%%-এ %d%% বুক" % (v, q),
                              [(cp + "tg.on", True), (cp + "tg.unit", "pct"), (cp + "tg.t1.val", float(v)),
                               (cp + "tg.t1.qty", float(q)), (cp + "tg.t2.on", False)], False))
        s1 = run_stage("t1", "Target 1 (আংশিক বুকিং)", cands, "লট ≥ ২ লাগে; এখানে %d লটে মাপা" % lots_eff, state=stT)
        s2 = s1
        if s1 is not None and s1["cases"][ci]["tg"]["on"]:
            t1v = s1["cases"][ci]["tg"]["t1"]["val"]
            c2 = [("T2 বন্ধ", [(cp + "tg.t2.on", False)], False)]
            for m_ in (1.5, 2.0, 3.0):
                for q in (25, 50):
                    c2.append(("T2 +%d%%-এ %d%% বুক" % (round(t1v * m_), q),
                               [(cp + "tg.t2.on", True), (cp + "tg.t2.val", float(round(t1v * m_))),
                                (cp + "tg.t2.qty", float(q)), (cp + "tg.a2.mode", "t1")], False))
            s2 = run_stage("t2", "Target 2 (আংশিক বুকিং)", c2, state=s1) or s1
            c3 = [("T1-এর পর SL সরবে না", [(cp + "tg.a1.mode", "none")], False),
                  ("T1-এর পর SL = এন্ট্রি", [(cp + "tg.a1.mode", "be")], False),
                  ("T1-এর পর SL = এন্ট্রি +৫% লক", [(cp + "tg.a1.mode", "lock"), (cp + "tg.a1.val", 5.0)], False)]
            s3 = run_stage("a1", "T1-এর পর SL কোথায়", c3, state=s2) or s2
            tg_final = s3
        else:
            tg_final = s1
        t_changes = changes[pre_n:]
        if L0 >= 2:
            cur = tg_final if tg_final is not None else cur
        else:
            cur_tg = cur   # লট ১ হলে মূল সাজেশনে T-সেটিং ঢোকে না
        tg_block = {"lots_used": lots_eff, "applied_in_main": L0 >= 2,
                    "changes": [c["label"] + ": " + str(c["to"]) for c in t_changes],
                    "d_train": float(sum(c["d_train"] for c in t_changes)),
                    "d_test": float(sum(c["d_test"] for c in t_changes)),
                    "settings": {k: tg_final["cases"][ci]["tg"][k] for k in ("on", "unit", "t1", "t2", "a1", "a2")} if tg_final else None,
                    "base_test": _tr(ev(state0)["test"]), "base_train": _tr(ev(state0)["train"]),
                    "new_test": _tr(ev(tg_final)["test"]) if tg_final else None,
                    "new_train": _tr(ev(tg_final)["train"]) if tg_final else None}
        if L0 < 2:
            # মূল সাজেশনের changes থেকে T-ধাপ সরানো (লট ১-এ প্রযোজ্য নয়), আলাদা ব্লকে দেখানো হবে
            del changes[pre_n:]
        for st_ in stages[pre_st:]:
            st_["sub"] = True

    # ---- সময়, ট্রেড-সংখ্যা ----
    if not quick:
        w1 = ("09:20", "09:30", "09:45", "10:00", "10:30")
        w2 = ("11:00", "12:00", "13:00", "14:00", "14:30")
        run_stage("ts", "টাইম-স্টপ (মিনিট, ০ = বন্ধ)",
                  [("বন্ধ" if v == 0 else "%d মিনিট" % v, [(cp + "time_stop", v)], False) for v in (0, 15, 30, 45, 60, 90)])
        run_stage("wf", "এন্ট্রি শুরু", [(v, [("general.win_from", v)], True) for v in w1])
        run_stage("wt", "এন্ট্রি শেষ", [(v, [("general.win_to", v)], True) for v in w2])
        run_stage("mt", "দিনে সর্বোচ্চ ট্রেড", [(str(v), [("general.max_trades", v)], True) for v in (1, 2, 3, 4, 5)])
        # দ্বিতীয় পাস: বদলানো ভিত্তিতে SL/TP/ট্রেইল আবার (পরস্পরের প্রভাব)
        if changes:
            p2 = len(stages)
            sl_stage(); tp_stage(); trail_stage()
            for st_ in stages[p2:]:
                st_["label"] += " — ২য় পাস (বদলানো ভিত্তিতে)"

    # ---- একই প্যারামিটার দুই পাসে বদলালে একত্র করা ----
    merged = {}
    for c in changes:
        m = merged.get(c["key"])
        if m is None:
            merged[c["key"]] = dict(c)
        else:
            m["to"], m["muts"], m["plateau"] = c["to"], c["muts"], c["plateau"]
            m["d_train"] += c["d_train"]
            m["d_test"] += c["d_test"]
            m["dd_to"] = c["dd_to"]
    changes[:] = [c for c in merged.values() if not (c["from"] == c["to"])]

    # ---- যাচাই ----
    fin = ev(cur)
    f_tr, f_te, f_all = fin["train"], fin["test"], fin["all"]
    b_tr, b_te, b_all = b_st["train"], b_st["test"], b_st["all"]
    msgs, level = [], "pass"
    sb_tr, sf_tr = scoref(b_tr, 1), scoref(f_tr, 1)
    sb_te, sf_te = scoref(b_te, 1), scoref(f_te, 1)
    if not changes:
        level = "keep"
        msgs.append("বর্তমান সেটিং ইতিমধ্যেই এই ডেটায় প্রায় সেরা — বদলানোর মতো স্পষ্ট উন্নতি পাওয়া যায়নি।")
    else:
        if f_te["n"] < 10:
            level = "warn"
            msgs.append("TEST অংশে ট্রেড মাত্র %d টি — যাচাই দুর্বল।" % f_te["n"])
        elif f_te["net"] <= 0:
            level = "fail"
            msgs.append("TEST অংশে সাজেশনের নেট ঋণাত্মক (%s ₹) — সম্ভবত ওভারফিট।" % round(f_te["net"]))
        elif sb_te is not None and sf_te is not None and sb_te > 0 and sf_te < 0.8 * sb_te:
            level = "fail"
            msgs.append("TEST-এ সাজেশন বর্তমানের চেয়ে খারাপ (স্কোর %.2f বনাম %.2f) — ওভারফিট সম্ভাবনা।" % (sf_te, sb_te))
        elif f_te["net"] < b_te["net"] and R["goal"] in ("balanced", "profit"):
            level = "warn"
            msgs.append("TEST-এ নেট কিছুটা কমেছে (%s → %s ₹) কিন্তু ড্রডাউন/স্কোর মিলিয়ে দেখুন।" % (round(b_te["net"]), round(f_te["net"])))
        else:
            msgs.append("TEST অংশে (যেখানে বাছাই করা হয়নি) সাজেশন বর্তমানের চেয়ে ভালো বা সমান — ইতিবাচক লক্ষণ।")
        bad = [c["label"] for c in changes if c["d_test"] < 0]
        for c in changes:
            c["test_ok"] = bool(c["d_test"] >= 0)
        if bad:
            level = "warn" if level == "pass" else level
            msgs.append("এই পরিবর্তনগুলো TEST অংশে উল্টো ফল দিয়েছে (শুধু TRAIN-এ ভালো): %s — এগুলো প্রয়োগে সতর্ক থাকুন, বা বাদ দিন।" % "; ".join(bad))
        if any("স্পাইক" in c["plateau"] for c in changes):
            level = "warn" if level == "pass" else level
            msgs.append("কিছু সাজেশন 'স্পাইক' — আশপাশের মান খারাপ, তাই ওই মান ভাগ্যের ফল হতে পারে।")

    # ---- অনুরোধ অনুযায়ী ফলাফলের রিপোর্ট (সৎভাবে: লক্ষ্য পূরণ হলো কি না) ----
    def pc(a, b):
        return (100.0 * (a - b) / abs(b)) if b else 0.0
    goal_rep = None
    if R["goal"] != "balanced" or R["understood"]:
        d_tr = pc(abs(f_tr["dd"]), abs(b_tr["dd"]))
        d_te = pc(abs(f_te["dd"]), abs(b_te["dd"])) if b_te["n"] and f_te["n"] else None
        goal_rep = {"goal": R["goal"], "dd_change_train": d_tr, "dd_change_test": d_te,
                    "net_change_train": pc(f_tr["net"], b_tr["net"]),
                    "net_change_test": pc(f_te["net"], b_te["net"]) if b_te["n"] else None,
                    "win_from": b_all["win"], "win_to": f_all["win"], "pf_from": b_all["pf"], "pf_to": f_all["pf"],
                    "trades_from": b_all["n"], "trades_to": f_all["n"]}
        if R["goal"] == "dd":
            tgt = None
            if R.get("dd_cap_abs"):
                tgt = R["dd_cap_abs"]
            elif R.get("dd_cap_pct"):
                tgt = cap * R["dd_cap_pct"] / 100.0
            elif R.get("cut"):
                tgt = abs(b_tr["dd"]) * (1 - R["cut"] / 100.0)
            if tgt is not None:
                ok_ = abs(f_tr["dd"]) <= tgt * 1.001
                goal_rep["target"] = float(tgt)
                goal_rep["target_met"] = bool(ok_)
                msgs.append(("✓ ড্রডাউন লক্ষ্য (%s) পূরণ হয়েছে (TRAIN: %s)।" if ok_ else
                             "✗ ড্রডাউন লক্ষ্য (%s) পূরণ করা গেল না — এই স্ট্র্যাটেজি ও পরীক্ষিত মানের মধ্যে সবচেয়ে কাছেরটা দেওয়া হলো (TRAIN: %s)।") % (inr_(tgt), inr_(abs(f_tr["dd"]))))
            if d_te is not None and d_te > 0:
                level = "warn" if level in ("pass", "keep") else level
                msgs.append("TEST অংশে ড্রডাউন কমেনি, বরং %.0f%% বেড়েছে — কমানোটা শুধু TRAIN-এ কাজ করেছে।" % d_te)
    res_fin = backtest(D, cur, light=False)
    res_base = backtest(D, base, light=False)
    tf_, tb_ = res_fin["trades"], res_base["trades"]
    mc_f = _boot(np.array([t["net"] for t in tf_], float), cap)
    mc_b = _boot(np.array([t["net"] for t in tb_], float), cap)
    an = res_fin.get("an", {})
    ex_ = an.get("exc", {})
    reach = {}
    premium_diag=ex_.get("state")=="available" and ex_.get("basis")=="single_entry_premium_pct"
    if tf_ and premium_diag:
        buckets,_=excursion_partition(tf_)
        mf = np.array([r[1] for r in next(iter(buckets.values()))],float)
        reach = {str(x): float(100 * np.mean(mf >= x)) for x in (10, 15, 20, 30, 40, 50, 75, 100)}
    warns = []
    if f_all["n"] < 100:
        warns.append("মোট ট্রেড %d — ১০০-র কম সংখ্যায় যেকোনো সাজেশন ভরসাযোগ্য নয়।" % f_all["n"])
    nwin = int(round(f_all["n"] * f_all["win"] / 100.0))
    if nwin < 40:
        warns.append("জেতা ট্রেড মাত্র ~%d টি — লাভের গড়/ট্রেইল-টার্গেটের হিসাব অস্থির হবে।" % nwin)
    warns.append("সবকিছু ঐতিহাসিক ডেটার ওপর; লট সাইজ বদল, স্লিপেজ, লাইভ ফিল আর বাজার-চরিত্র বদলে ফল আলাদা হতে পারে। চালু করার আগে পেপার ট্রেড করুন।")
    if meta0.get("split_date"):
        warns.append("TRAIN/TEST ভাগ: %s তারিখের আগে TRAIN (বাছাই), পরে TEST (যাচাই)।" % meta0["split_date"])
    secs = time.time() - t0
    return {"case": cur["cases"][ci]["name"], "case_idx": ci, "quick": quick, "runs": runs[0], "secs": secs,
            "split_date": meta0.get("split_date"), "split": G["split"],
            "base": {"train": _tr(b_tr), "test": _tr(b_te), "all": _tr(b_all)},
            "final": {"train": _tr(f_tr), "test": _tr(f_te), "all": _tr(f_all)},
            "changes": changes, "stages": stages, "tg": tg_block,
            "req": {"text": (opts or {}).get("req", ""), "goal": R["goal"], "understood": R["understood"],
                    "ignored": R["ignored"]},
            "goal_rep": goal_rep,
            "validation": {"level": level, "msgs": msgs},
            "mc": {"final": mc_f, "base": mc_b},
            "diag": {"buckets": _bucket_diag(tf_), "reach": reach,
                     "excursion_basis":"single_entry_premium_pct" if premium_diag else None,
                     "mae_w": ex_.get("mae_w") if premium_diag else None,
                     "mfe_w": ex_.get("mfe_w") if premium_diag else None,
                     "give_med": ex_.get("give_med") if premium_diag else None,
                     "by_reason": an.get("by_reason", [])},
            "warnings": warns,
            "apply": [{"path": p, "value": v} for c in changes for p, v in c["muts"]],
            "score_note": "স্কোর = নেট লাভ ÷ (সর্বোচ্চ ড্রডাউন + ২% মূলধন); বাছাইয়ে পাশের মানের সাথে মসৃণ করা হয় যাতে একক 'ভাগ্যবান' মান না জেতে।"}





# =====================================================================
#  Advisor v2 — রুল অ্যাব্লেশন, ফিল্টার মাইনিং, স্মার্ট সার্চ, রোলিং Walk-Forward
# =====================================================================
def _seg_edges(dates, k):
    """তারিখ-তালিকা (সাজানো, ইউনিক) → k টি প্রায় সমান ক্যালেন্ডার-ভাগের সীমা"""
    if not dates:
        return []
    n = len(dates)
    return [dates[min(n - 1, (n * i) // k)] for i in range(k)] + ["9999-12-31"]


def _slice(trades, lo, hi):
    return [t for t in trades if lo <= t["date"] < hi]


def _sc_basic(trs, cap, min_n=1):
    if len(trs) < min_n:
        return None
    st = calc_stats(trs, cap)
    return float(st["net"] / (abs(st["dd"]) + 0.02 * cap)), st



def mc_fan(trades, cap, n=500, seed=7):
    """বুটস্ট্র্যাপ Monte Carlo: ট্রেডের ক্রম ওলট-পালট করে ইকুইটির P5/P25/P50/P75/P95 ফ্যান ও DD বণ্টন"""
    if len(trades) < 10:
        return None
    a = np.array([t["net"] for t in trades], float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), size=(n, len(a)))
    paths = np.cumsum(a[idx], axis=1)
    pk = np.maximum.accumulate(np.concatenate([np.zeros((n, 1)), paths], axis=1), axis=1)[:, 1:]
    mdd = (paths - pk).min(axis=1)
    q = np.percentile(paths, [5, 25, 50, 75, 95], axis=0)
    step = max(1, paths.shape[1] // 120)
    return {"p5": q[0][::step].round(0).tolist(), "p25": q[1][::step].round(0).tolist(), "p50": q[2][::step].round(0).tolist(),
            "p75": q[3][::step].round(0).tolist(), "p95": q[4][::step].round(0).tolist(),
            "dd_p50": float(np.percentile(mdd, 50)), "dd_p95": float(np.percentile(mdd, 5)),
            "end_p5": float(q[0][-1]), "end_p50": float(q[2][-1]), "end_p95": float(q[4][-1]),
            "p_profit": float(100 * (paths[:, -1] > 0).mean()), "p_ruin": float(100 * (paths.min(axis=1) < -0.5 * cap).mean()), "n": len(a), "step": step}


def _daily_curve(trades, dates):
    by = {}
    for t in trades:
        by[t["date"]] = by.get(t["date"], 0.0) + t["net"]
    c, out = 0.0, []
    for d in dates:
        c += by.get(d, 0.0)
        out.append(round(c, 0))
    return out


def advise2(D, raw, opts, progress=None):
    t0 = time.time()
    base = norm_settings(raw)
    advisor_formula_guard(base)
    G = base["general"]
    cap = G["capital"]
    on_cases = [i for i, c in enumerate(base["cases"]) if c["on"]]
    if not on_cases:
        raise ValueError("কোনো Case চালু নেই")
    ci = int((opts or {}).get("case", on_cases[0]))
    if ci not in on_cases:
        ci = on_cases[0]
    for i, c in enumerate(base["cases"]):
        c["on"] = (i == ci)               # শুধু নির্বাচিত Case বিশ্লেষণ
    if G["split"] <= 0:
        G["split"] = 70
    cp = "cases.%d." % ci
    runs = [0]
    if ADV_CACHE.get("D") is not D:
        ADV_CACHE.clear()
        ADV_CACHE["D"] = D
    cache = ADV_CACHE.setdefault("t", {})
    if len(cache) > 1500:
        cache.clear()
    est = 260

    def run(s):
        k = _ck(s)
        if k not in cache:
            cache[k] = backtest(D, s, light="trades")
            runs[0] += 1
            if progress:
                progress(min(0.96, runs[0] / est))
        return cache[k]

    b = run(base)
    bt = b["trades"]
    if len(bt) < 25:
        raise ValueError("মোট ট্রেড মাত্র %d — v2 বিশ্লেষণের জন্য অন্তত ৫০+ ট্রেড দরকার। তারিখ-সীমা বাড়ান।" % len(bt))
    split_date = b["meta"].get("split_date")
    dates = sorted({t["date"] for t in bt})
    K = int(min(8, max(3, len(bt) // 25)))
    edges = _seg_edges(sorted({day_str(d) for d in D.du.tolist() if day_str(d) >= (b["meta"].get("from") or "")
                               and day_str(d) <= (b["meta"].get("to") or "9999")}), K)
    min_split = lambda trs: (_slice(trs, "0000", split_date), _slice(trs, split_date, "9999")) if split_date else (trs, [])

    def ssc(trs):
        r = _sc_basic(trs, cap)
        return (r[0] if r else None), (r[1] if r else calc_stats([], cap))

    def seg_pos(trs):
        pos = 0
        for i in range(K):
            sl_ = _slice(trs, edges[i], edges[i + 1])
            if sl_ and sum(t["net"] for t in sl_) > 0:
                pos += 1
        return pos / float(K)

    def robust(trs):
        """पूरा-সময়ের স্কোর × (০.৫ + ০.৫ × কতগুলো সময়-ভাগে লাভ)"""
        r = _sc_basic(trs, cap, 10)
        if r is None:
            return None
        return r[0] * (0.5 + 0.5 * seg_pos(trs))

    base_rob = robust(bt)
    out = {"case": base["cases"][ci]["name"], "case_idx": ci, "K": K, "n_base": len(bt), "split_date": split_date}

    # ---------------- ১) Rule Ablation ----------------
    abl = []
    ents = base["cases"][ci]["entry"]
    live_idx = [i for i, sl_ in enumerate(ents) if sl_.get("on", True)]
    if len(live_idx) > 1:
        for i in live_idx:
            s = copy.deepcopy(base)
            s["cases"][ci]["entry"][i]["on"] = False
            r = run(s)["trades"]
            tr_a, te_a = min_split(r)
            tr_b, te_b = min_split(bt)
            sa, sta = ssc(tr_a); sb_, stb = ssc(tr_b)
            ta, stte = ssc(te_a); tb, stteb = ssc(te_b)
            l, op, rr_ = ents[i]["l"], ents[i]["op"], ents[i]["r"]
            abl.append({"idx": i, "rule": "%s %s %s%s" % (l, op, rr_, (" " + str(ents[i].get("num"))) if rr_ == "number" else ""),
                        "n": len(r), "d_net": float(sum(t["net"] for t in r) - sum(t["net"] for t in bt)),
                        "d_train": float(sta["net"] - stb["net"]), "d_test": float(stte["net"] - stteb["net"]),
                        "pf": float(calc_stats(r, cap)["pf"]), "dd": float(calc_stats(r, cap)["dd"]),
                        "dd_base": float(calc_stats(bt, cap)["dd"]), "rob": robust(r)})
    out["ablation"] = abl

    # ---------------- ২) Filter Mining ----------------
    filt = []
    try:
        Sx = SRC_CACHE["v"][0] if SRC_CACHE.get("D") is D else None
        if Sx is None or SRC_CACHE.get("k") is None:
            backtest(D, base, light="trades")
            Sx = SRC_CACHE["v"][0]
    except Exception:
        Sx = None
    mined = []
    if Sx is not None and len(bt) >= 40:
        tr_b, te_b = min_split(bt)
        def val(name, t):
            a = Sx.get(name)
            if a is None:
                return None
            v = a[t["ib"]]
            return None if v is None or not np.isfinite(v) else float(v)
        feats = ["adx", "rsi", "bodyatr", "cprw", "gap", "bbw", "minsopen", "atr"]
        cands = []
        for f in feats:
            vals = np.array([val(f, t) if val(f, t) is not None else np.nan for t in tr_b], float)
            ok = np.isfinite(vals)
            if ok.sum() < 30:
                continue
            for q in (20, 30, 40, 50, 60, 70, 80):
                thr = float(np.round(np.percentile(vals[ok], q), 2))
                for op in ("above", "below"):
                    keep = ok & ((vals > thr) if op == "above" else (vals < thr))
                    if keep.sum() < max(20, 0.4 * len(tr_b)):
                        continue
                    kt = [t for t, k in zip(tr_b, keep) if k]
                    r_ = _sc_basic(kt, cap, 20)
                    if r_:
                        cands.append((r_[0], {"l": f, "op": op, "r": "number", "num": thr}))
        # তুলনামূলক: ভলিউম, DI, VWAP
        for desc, l_, op_, r_, mul in (("volume > volsma", "volume", "above", "volsma", 1.0), ("volume > 1.5×volsma", "volume", "above", "volsma", 1.5),
                                       ("DI+ > DI-", "dip", "above", "dim", 1.0), ("DI- > DI+", "dim", "above", "dip", 1.0),
                                       ("close > vwap", "close", "above", "vwap", 1.0), ("close < vwap", "close", "below", "vwap", 1.0)):
            keep, kt = [], []
            for t in tr_b:
                a, c_ = val(l_, t), val(r_, t)
                if a is None or c_ is None:
                    continue
                if (a > c_ * mul) if op_ == "above" else (a < c_ * mul):
                    kt.append(t)
            if len(kt) >= max(20, 0.4 * len(tr_b)):
                r2 = _sc_basic(kt, cap, 20)
                if r2:
                    cands.append((r2[0], {"l": l_, "op": op_, "r": r_, "mul": mul, "num": 0.0}))
        cands.sort(key=lambda x: -x[0])
        base_sc = _sc_basic(tr_b, cap)[0]
        seen = set()
        cur_s = copy.deepcopy(base)
        cur_trades = bt
        for rnd in range(2):          # সর্বোচ্চ ২টি ফিল্টার (লোভী পদ্ধতি), প্রতিটি আসল ইঞ্জিনে যাচাই
            best = None
            for sc0, sl_ in cands[:10]:
                key = json.dumps(sl_, sort_keys=True)
                if key in seen:
                    continue
                s = copy.deepcopy(cur_s)
                ns = slot(sl_["l"], sl_["op"], sl_["r"], sl_.get("num", 0.0), mul=sl_.get("mul", 1.0), join="AND")
                s["cases"][ci]["entry"].append(ns)
                r = run(s)["trades"]
                a_tr, a_te = min_split(r)
                p_tr, p_te = min_split(cur_trades)
                sa, sta = ssc(a_tr); sp_, stp = ssc(p_tr)
                ta_, stta = ssc(a_te); tp_, sttp = ssc(p_te)
                if sa is None or sp_ is None:
                    continue
                rec = {"rule": "%s %s %s" % (sl_["l"], sl_["op"], (sl_["r"] if sl_["r"] != "number" else sl_["num"]) if sl_.get("mul", 1.0) == 1.0 else "%s×%s" % (sl_["mul"], sl_["r"])),
                       "n": len(r), "d_train": float(sta["net"] - stp["net"]), "d_test": float(stta["net"] - sttp["net"]),
                       "dd_tr": float(sta["dd"]), "dd_tr_prev": float(stp["dd"]), "dd_te": float(stta["dd"]), "dd_te_prev": float(sttp["dd"]),
                       "n_tr": len(a_tr), "n_te": len(a_te), "pf_te": float(stta["pf"]), "slot": sl_, "round": rnd + 1,
                       "rob": robust(r), "rob_prev": robust(cur_trades)}
                rec["ok"] = bool(rec["d_test"] >= 0 and stta["net"] > 0 and (rec["rob"] or -9) > (rec["rob_prev"] or -9) * 1.03)
                seen.add(key)
                filt.append(rec)
                if rec["ok"] and (best is None or (sa > best[0])):
                    best = (sa, rec, s, r)
            if best is None:
                break
            cur_s, cur_trades = best[2], best[3]
            best[1]["chosen"] = True
        out["filter_settings_entry"] = cur_s["cases"][ci]["entry"]
    out["filters"] = filt

    # ---------------- ৩) স্মার্ট সার্চ (Stage A random + Stage B hill-climb) ----------------
    c0 = base["cases"][ci]
    L0 = G["lots"]
    grid = {
        "strike": [-2, -1, 0, 1, 2] if c0["strike"]["mode"] == "offset" else [100, 150, 200, 300, 400] if c0["strike"]["mode"]=="prem" else [None],
        "sl": [None, 8, 10, 12, 15, 20, 25, 30, 40],
        "tp": [None, 30, 50, 80, 120, ("rr", 1.5), ("rr", 2.0), ("rr", 3.0)],
        "trail": [None] + [("pct", v, a) for v in (8, 10, 15, 20) for a in (0, 10, 20)] + [("step", 10, 5), ("step", 15, 10), ("step", 20, 10), ("step", 30, 15)],
        "be": [None, 10, 15, 20],
        "ts": [0, 15, 30, 45, 60, 90],
    }
    order = list(grid)
    cur_i = {}
    def to_idx(k):
        c = c0
        if k == "strike":
            v = c["strike"]["off"] if c["strike"]["mode"] == "offset" else c["strike"]["prem"] if c["strike"]["mode"]=="prem" else None
        elif k == "sl":
            v = None if c["sl"]["mode"] == "none" else (c["sl"]["val"] if c["sl"]["mode"] == "pct" else "x")
        elif k == "tp":
            v = None if c["tp"]["mode"] == "none" else (c["tp"]["val"] if c["tp"]["mode"] == "pct" else (("rr", c["tp"]["val"]) if c["tp"]["mode"] == "rr" else "x"))
        elif k == "trail":
            m = c["trail"]["mode"]
            v = None if m == "none" else (("pct", c["trail"]["val"], c["trail"]["act"]) if m == "pct" else ("step", c["trail"]["trig"], c["trail"]["move"]) if c["trail"].get("unit", "pct") == "pct" else "x")
        elif k == "be":
            v = (c["be"]["val"] if c["be"]["on"] else None)
        else:
            v = c.get("time_stop", 0) or 0
        for i, g in enumerate(grid[k]):
            if (isinstance(g, tuple) or g is None) and g == v:
                return i
            if not isinstance(g, tuple) and g is not None and v is not None and not isinstance(v, tuple) and v != "x" and abs(float(g) - float(v)) < 1e-9:
                return i
        return None
    for k in order:
        cur_i[k] = to_idx(k)

    def build(idx):
        s = copy.deepcopy(base)
        c = s["cases"][ci]
        k = idx["strike"]; g = grid["strike"][k] if k is not None else None
        if g is not None:
            if c["strike"]["mode"] == "offset":
                c["strike"]["off"] = g
            elif c["strike"]["mode"]=="prem":
                c["strike"]["prem"] = g
        k = idx["sl"]
        if k is not None:
            g = grid["sl"][k]
            c["sl"] = {"mode": "none", "val": c["sl"]["val"]} if g is None else {"mode": "pct", "val": float(g)}
        k = idx["tp"]
        if k is not None:
            g = grid["tp"][k]
            c["tp"] = {"mode": "none", "val": c["tp"]["val"]} if g is None else ({"mode": "rr", "val": g[1]} if isinstance(g, tuple) else {"mode": "pct", "val": float(g)})
        k = idx["trail"]
        if k is not None:
            g = grid["trail"][k]
            if g is None:
                c["trail"]["mode"] = "none"
            elif g[0] == "pct":
                c["trail"].update(mode="pct", val=float(g[1]), act=float(g[2]))
            else:
                c["trail"].update(mode="step", unit="pct", trig=float(g[1]), move=float(g[2]))
        k = idx["be"]
        if k is not None:
            g = grid["be"][k]
            c["be"]["on"] = g is not None
            if g is not None:
                c["be"]["val"] = float(g)
        k = idx["ts"]
        if k is not None:
            c["time_stop"] = grid["ts"][k]
        return s

    pool = {}           # json(idx) -> (idx, trades)
    def ev_idx(idx):
        kk = json.dumps(idx, sort_keys=True)
        if kk not in pool:
            pool[kk] = (dict(idx), run(build(idx))["trades"])
        return pool[kk]
    rng = np.random.default_rng(11)
    ev_idx(dict(cur_i))
    nA = 40
    for _ in range(nA):
        idx = {k: int(rng.integers(0, len(grid[k]))) for k in order}
        for k in order:                      # স্ট্রাইক মোড prem হলে বর্তমান-ভিত্তিক থাকুক
            pass
        ev_idx(idx)
    def top(n):
        sc = [(robust(tr) , kk) for kk, (ix, tr) in pool.items()]
        sc = [(a, kk) for a, kk in sc if a is not None]
        sc.sort(reverse=True)
        return [kk for a, kk in sc[:n]]
    for rnd in range(3):
        for kk in top(5):
            ix = dict(pool[kk][0])
            for k in order:
                for dlt in (-1, 1):
                    j = (ix[k] if ix[k] is not None else 0) + dlt
                    if 0 <= j < len(grid[k]):
                        ni = dict(ix)
                        ni[k] = j
                        ev_idx(ni)
        if runs[0] > 230:
            break

    # ---------------- ৪) Walk-Forward (পুল থেকে নির্বাচন, শুধু ট্রেন-অংশে) ----------------
    items = list(pool.items())
    base_kk = json.dumps(dict(cur_i), sort_keys=True)
    wfo = []
    oos_all, oos_base, is_sc = [], [], []
    tr_len = max(2, K - 2)
    for w in range(0, K - tr_len):
        lo, mid, hi = edges[w], edges[w + tr_len], edges[w + tr_len + 1]
        best_kk, best_sc = None, None
        for kk, (ix, tr) in items:
            r = _sc_basic(_slice(tr, lo, mid), cap, 8)
            if r and (best_sc is None or r[0] > best_sc):
                best_kk, best_sc = kk, r[0]
        if best_kk is None:
            continue
        o = _slice(pool[best_kk][1], mid, hi)
        ob = _slice(pool[base_kk][1], mid, hi)
        oos_all += o
        oos_base += ob
        wfo.append({"train": "%s→%s" % (lo[:7], mid[:7]), "test": "%s→%s" % (mid[:7], hi[:7] if hi != "9999-12-31" else "শেষ"),
                    "net_oos": float(sum(t["net"] for t in o)), "net_base": float(sum(t["net"] for t in ob)), "n_oos": len(o),
                    "net_is": float(sum(t["net"] for t in _slice(pool[best_kk][1], lo, mid)))})
    so, sb_ = calc_stats(oos_all, cap), calc_stats(oos_base, cap)
    is_net = sum(w["net_is"] for w in wfo)
    oos_net = sum(w["net_oos"] for w in wfo)
    wfe = (oos_net / (is_net * (1.0))) * (tr_len / 1.0) if is_net > 0 else 0.0     # প্রতি-সময়-ভাগে OOS ÷ IS
    out["wfo"] = {"windows": wfo, "oos": {"n": so["n"], "net": so["net"], "pf": so["pf"], "dd": so["dd"], "win": so["win"]},
                  "base": {"n": sb_["n"], "net": sb_["net"], "pf": sb_["pf"], "dd": sb_["dd"], "win": sb_["win"]},
                  "wfe": float(wfe), "tr_len": tr_len}

    # ---------------- ৫) চূড়ান্ত সাজেশন ----------------
    ranked = sorted([(robust(tr), kk) for kk, (ix, tr) in items if robust(tr) is not None], reverse=True)
    best_kk = ranked[0][1] if ranked else base_kk
    bix, btr = pool[best_kk]
    bs = build(bix)
    if out.get("filter_settings_entry"):
        pass
    # ফিল্টার + সেরা এক্সিট একসাথে চালিয়ে যাচাই
    comb = copy.deepcopy(bs)
    if out.get("filter_settings_entry"):
        comb["cases"][ci]["entry"] = out["filter_settings_entry"]
    comb_tr = run(comb)["trades"]

    # ---------------- ৩ক) ইন্ডিকেটর-প্যারামিটার ও এন্ট্রি-থ্রেশহোল্ড সার্চ (প্রতিবেশী-যাচাইসহ) ----------------
    IND_MAP = {"ma1": [("ind.ma1.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma2": [("ind.ma2.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma3": [("ind.ma3.len", [10, 20, 21, 34, 50, 100])],
               "rsi": [("ind.rsi.len", [7, 9, 14, 21])], "adx": [("ind.adx.len", [7, 10, 14, 20])], "dip": [("ind.adx.len", [7, 10, 14, 20])], "dim": [("ind.adx.len", [7, 10, 14, 20])],
               "atr": [("ind.atr.len", [7, 10, 14, 20])], "bodyatr": [("ind.atr.len", [7, 10, 14, 20])],
               "st1": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])], "st1dir": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])],
               "st2": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])], "st2dir": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])],
               "bbup": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])], "bblow": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
               "bbmid": [("ind.bb.len", [14, 20, 30])], "bbw": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
               "donhi": [("ind.don.n", [10, 15, 20, 30])], "donlo": [("ind.don.n", [10, 15, 20, 30])], "orbh": [("ind.orb.mins", [5, 15, 30])], "orbl": [("ind.orb.mins", [5, 15, 30])]}
    cands_i = []
    seen_p = set()
    for sl_i, sl_ in enumerate(comb["cases"][ci]["entry"]):
        if not sl_.get("on", True):
            continue
        for k_ in ("l", "r"):
            for pth, gv in IND_MAP.get(sl_[k_], []):
                if pth not in seen_p:
                    seen_p.add(pth)
                    cands_i.append(("ind", pth, gv))
        if sl_["r"] == "number":
            v0 = float(sl_.get("num", 0))
            if sl_["l"] in ("rsi",):
                gv = [round(v0 + d, 2) for d in (-10, -5, 5, 10)]
            elif v0 != 0:
                gv = [round(v0 * f, 2) for f in (0.7, 0.85, 1.15, 1.3)]
            else:
                gv = []
            if gv:
                cands_i.append(("slot", "cases.%d.entry.%d.num" % (ci, sl_i), gv))
    ind_rows = []
    cur_s, cur_tr = comb, comb_tr
    n_ind = 0
    for kind_, pth, gv in cands_i:
        if n_ind >= 30:
            break
        base_v = None
        try:
            o_ = cur_s
            for kk in pth.split("."):
                o_ = o_[int(kk)] if isinstance(o_, list) else o_[kk]
            base_v = o_
        except Exception:
            continue
        r0 = robust(cur_tr)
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
            rb = robust(tr2)
            if rb is None or r0 is None:
                continue
            a_tr, a_te = min_split(tr2)
            p_tr, p_te = min_split(cur_tr)
            _, sta = ssc(a_tr); _, stp = ssc(p_tr); _, stta = ssc(a_te); _, sttp = ssc(p_te)
            rec = {"param": pth, "from": base_v, "to": v, "d_train": float(sta["net"] - stp["net"]), "d_test": float(stta["net"] - sttp["net"]), "n": len(tr2), "rob": rb, "rob_prev": r0}
            rec["ok"] = bool(rb > r0 * 1.05 and rec["d_test"] >= 0 and len(tr2) >= 0.6 * len(cur_tr))
            ind_rows.append(rec)
            if rec["ok"] and (best is None or rb > best[0]):
                best = (rb, v, s2, tr2, rec)
        if best:
            # প্ল্যাটো-যাচাই: নির্বাচিত মানের দুই পাশের মান অন্তত ৮৫% স্কোর ধরে রাখতে হবে
            gl = sorted(set([x for x in gv] + [base_v]), key=lambda z: float(z))
            ix = gl.index(best[1])
            nb = [gl[j] for j in (ix - 1, ix + 1) if 0 <= j < len(gl)]
            okp = True
            for v in nb:
                s3 = copy.deepcopy(cur_s)
                set_path(s3, pth, v)
                try:
                    r3 = robust(run(s3)["trades"])
                except Exception:
                    r3 = None
                if r3 is None or r3 < best[0] * 0.85:
                    okp = False
            best[4]["plateau"] = bool(okp)
            if okp:
                best[4]["chosen"] = True
                cur_s, cur_tr = best[2], best[3]
    out["ind_search"] = ind_rows
    if cur_s is not comb:
        comb, comb_tr = cur_s, cur_tr
    def pack(trs):
        a, b2 = min_split(trs)
        return {"all": _tr(calc_stats(trs, cap)), "train": _tr(calc_stats(a, cap)), "test": _tr(calc_stats(b2, cap)),
                "seg_pos": seg_pos(trs), "rob": robust(trs)}
    out["base"] = pack(bt)
    out["exit_best"] = pack(btr)
    out["final"] = pack(comb_tr)
    alld = sorted({t["date"] for t in bt} | {t["date"] for t in comb_tr})
    out["curves"] = {"dates": alld, "base": _daily_curve(bt, alld), "final": _daily_curve(comb_tr, alld), "split": split_date}
    out["mc"] = {"base": mc_fan(bt, cap), "final": mc_fan(comb_tr, cap)}
    # পরিবর্তনের তালিকা (settings diff)
    chg = []
    def addc(label, a, b2, muts):
        if a != b2:
            chg.append({"label": label, "from": a, "to": b2, "muts": muts})
    cb, cn = base["cases"][ci], comb["cases"][ci]
    if cb["strike"]["mode"]==cn["strike"]["mode"] and cb["strike"]["mode"] in ("offset","prem"):
        addc("স্ট্রাইক", cb["strike"]["off"] if cb["strike"]["mode"] == "offset" else cb["strike"]["prem"],
             cn["strike"]["off"] if cn["strike"]["mode"] == "offset" else cn["strike"]["prem"],
             [(cp + "strike.off", cn["strike"]["off"])] if cn["strike"]["mode"] == "offset" else [(cp + "strike.prem", cn["strike"]["prem"])])
    addc("SL", (cb["sl"]["mode"], cb["sl"]["val"]), (cn["sl"]["mode"], cn["sl"]["val"]), [(cp + "sl.mode", cn["sl"]["mode"]), (cp + "sl.val", cn["sl"]["val"])])
    addc("টার্গেট", (cb["tp"]["mode"], cb["tp"]["val"]), (cn["tp"]["mode"], cn["tp"]["val"]), [(cp + "tp.mode", cn["tp"]["mode"]), (cp + "tp.val", cn["tp"]["val"])])
    tk = lambda c: (c["trail"]["mode"], c["trail"].get("val"), c["trail"].get("act"), c["trail"].get("trig"), c["trail"].get("move"))
    addc("ট্রেইলিং", tk(cb), tk(cn), [(cp + "trail.mode", cn["trail"]["mode"]), (cp + "trail.val", cn["trail"].get("val")), (cp + "trail.act", cn["trail"].get("act")),
                                    (cp + "trail.unit", cn["trail"].get("unit", "pct")), (cp + "trail.trig", cn["trail"].get("trig")), (cp + "trail.move", cn["trail"].get("move"))])
    addc("ব্রেকইভেন", (cb["be"]["on"], cb["be"]["val"]), (cn["be"]["on"], cn["be"]["val"]), [(cp + "be.on", cn["be"]["on"]), (cp + "be.val", cn["be"]["val"])])
    addc("টাইম-স্টপ", cb.get("time_stop", 0), cn.get("time_stop", 0), [(cp + "time_stop", cn.get("time_stop", 0))])
    for r_ in out["ind_search"]:
        if r_.get("chosen"):
            addc("ইন্ডিকেটর/থ্রেশহোল্ড " + r_["param"], r_["from"], r_["to"], [(r_["param"], r_["to"])])
    if out.get("filter_settings_entry") and len(out["filter_settings_entry"]) != len(cb["entry"]):
        addc("এন্ট্রি ফিল্টার", len(cb["entry"]), len(out["filter_settings_entry"]), [(cp + "entry", out["filter_settings_entry"])])
    out["changes"] = chg
    out["apply"] = [{"path": p, "value": v} for c in chg for p, v in c["muts"]]
    # রায়
    msgs, level = [], "pass"
    w = out["wfo"]
    if len(wfo) == 0:
        level = "warn"
        msgs.append("Walk-Forward চালানোর মতো পর্যাপ্ত সময়-ভাগ নেই — যাচাই দুর্বল।")
    else:
        if w["oos"]["net"] <= 0:
            level = "fail"
            msgs.append("Walk-Forward: অদেখা সময়ে (OOS) প্রক্রিয়াটির মোট নেট ঋণাত্মক — এই স্ট্র্যাটেজিতে টিউনিং ভরসাযোগ্য নয়।")
        elif w["oos"]["net"] < w["base"]["net"]:
            level = "warn"
            msgs.append("Walk-Forward: টিউনিং করা সেটিং অদেখা সময়ে বর্তমান সেটিংয়ের চেয়ে ভালো করেনি (OOS %s ₹ বনাম %s ₹)।" % (round(w["oos"]["net"]), round(w["base"]["net"])))
        else:
            msgs.append("Walk-Forward: অদেখা সময়ে টিউনিং বর্তমানের চেয়ে ভালো (OOS %s ₹ বনাম %s ₹)।" % (round(w["oos"]["net"]), round(w["base"]["net"])))
        if w["wfe"] < 0.5 and w["wfe"] != 0:
            level = "warn" if level == "pass" else level
            msgs.append("WFE %.0f%% (৫০%%-এর নিচে): ইন-স্যাম্পলের লাভ অদেখা সময়ে অর্ধেকের কম টিকেছে।" % (w["wfe"] * 100))
    fa, ba = out["final"], out["base"]
    if fa["seg_pos"] < 0.6:
        level = "warn" if level == "pass" else level
        msgs.append("সাজেশনে মাত্র %.0f%% সময়-ভাগে লাভ — ধারাবাহিকতা কম।" % (fa["seg_pos"] * 100))
    if fa["test"]["net"] < ba["test"]["net"]:
        level = "warn" if level == "pass" else level
        msgs.append("চূড়ান্ত সাজেশন TEST-অংশে (%s ₹) বর্তমানের (%s ₹) চেয়ে খারাপ।" % (round(fa["test"]["net"]), round(ba["test"]["net"])))
    if not chg:
        level = "keep"
        msgs.append("বর্তমান সেটিংই সার্চে সেরা — বদলানোর স্পষ্ট কারণ পাওয়া যায়নি।")
    out["validation"] = {"level": level, "msgs": msgs}
    out["runs"] = runs[0]
    out["secs"] = time.time() - t0
    out["pool"] = len(pool)
    out["warnings"] = ["সব ফল ঐতিহাসিক ডেটার ওপর; ট্রেড-সংখ্যা কম হলে (১০০-র নিচে) যেকোনো সাজেশন অস্থির।",
                       "সার্চে ~%d সেটিং-সংযোগ চালানো হয়েছে; বেশি চেষ্টা = বেশি ভাগ্যের ঝুঁকি, তাই রায় Walk-Forward-এর অদেখা অংশ দেখে নিন।" % len(pool)]
    return out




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


def advisor_trial(settings, cache, seen, evaluate):
    """Count distinct attempted settings independently of cache warmth."""
    key = _ck(settings)
    seen.add(key)
    if key not in cache:
        cache[key] = evaluate(settings)
    return cache[key]


def complete_advisor_profile_changes(base, candidate, case_index, changes):
    """Verify that published Apply mutations reproduce the evaluated scope.

    Descriptive knob labels may collapse different units or hide changes to
    a non-primary leg. Reconcile exact settings, without applying analysis-
    only case disabling or changing any other strategy's case/general fields.
    """
    changes = copy.deepcopy(changes)
    cp = "cases.%d." % case_index
    allowed = {"strike", "sl", "tp", "trail", "be", "tg", "legs", "basket", "time_stop", "entry", "exit"}
    applied = copy.deepcopy(base)
    for change in changes:
        for path, value in change["muts"]:
            if not (path.startswith("ind.") or (path.startswith(cp) and path[len(cp):].split(".")[0] in allowed)):
                raise ValueError("Advisor Apply mutation outside selected analysis scope")
            set_path(applied,path,copy.deepcopy(value))

    def reconcile(label, path, before, after):
        if before != after:
            changes.append({"label": label, "from": json.dumps(before,sort_keys=True,ensure_ascii=False),
                            "to": json.dumps(after,sort_keys=True,ensure_ascii=False),
                            "muts": [(path,copy.deepcopy(after))]})
            set_path(applied,path,copy.deepcopy(after))

    target = candidate["cases"][case_index]
    for key in sorted(allowed):
        current = applied["cases"][case_index].get(key)
        if key == "legs" and isinstance(current,list) and len(current)==len(target.get(key,[])):
            for i, (a,b) in enumerate(zip(current,target[key])):
                reconcile("Leg %d exact settings" % (i+1),cp+"legs.%d"%i,a,b)
        else:
            reconcile("Exact %s settings" % key,cp+key,current,target.get(key))
    for key in sorted(candidate["ind"]):
        reconcile("Exact %s indicator settings" % key,"ind."+key,applied["ind"].get(key),candidate["ind"][key])
    if applied["cases"][case_index] != target or applied["ind"] != candidate["ind"]:
        raise ValueError("Advisor Apply does not reproduce evaluated selected-case settings")
    return changes


def _advise_core(D, raw, opts, progress=None, v4=False):
    t0 = time.time()
    opts = opts or {}
    REQ = _merge_constraints(parse_request(opts.get("req") or opts.get("request") or ""), opts.get("constraints"))
    advisor_stop_bounds(REQ)
    keep_ratio=advisor_trade_retention_ratio(REQ)
    base = norm_settings(raw)
    advisor_formula_guard(base)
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
    seen_trials = set()
    computed_runs = [0]
    if ADV_CACHE.get("D") is not D:
        ADV_CACHE.clear()
        ADV_CACHE["D"] = D
    cache = ADV_CACHE.setdefault("t3", {})
    if len(cache) > 1800:
        cache.clear()
    lite = multi                       # মাল্টি-লেগ ব্যাকটেস্ট ভারী — সার্চের বাজেট ছোট
    EST = 150 if lite else 300

    def run(s):
        def evaluate(settings):
            computed_runs[0] += 1
            return backtest(D, settings, light="trades")
        result = advisor_trial(s, cache, seen_trials, evaluate)
        if progress:
            progress(min(0.97, len(seen_trials) / EST))
        return result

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
    train_trade_floor=advisor_trade_floor(len(bt_tr),keep_ratio,max(10,int(0.55*len(bt_tr))))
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

    cap_eff = _cap_eff(bt_tr, cap)
    base_dd_tr = abs(calc_stats(bt_tr, cap)["dd"])

    score_cache = {}

    def tscore(trs):
        """Memoize each immutable backtest trade-list's TRAIN score for this analysis."""
        key = id(trs)
        if key in score_cache:
            return score_cache[key][1]
        tr = TR(trs)
        value = None
        if len(tr) >= train_trade_floor:
            value = _qscore_train(tr, cap, cap_eff, train_days, seg_pos_tr(tr), REQ, base_dd_tr)
        # Keep the list alive to prevent id reuse. Scope is one advisor run.
        score_cache[key] = (trs, value)
        return value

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
        knobs[-1]["bound_values"] = lambda s: [s["cases"][ci]["legs"][k]["sl"]["val"] if s["cases"][ci]["legs"][k]["sl"]["mode"]=="pct" else None for k in mains]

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

    knobs, cnotes = apply_constraints_to_knobs(knobs, REQ, base)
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
            if j is None and k.get("required"):
                # A current setting outside hard constraints is comparison
                # evidence, not an eligible unchanged recommendation.
                if isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and all(isinstance(q,(int,float)) for q in k["vals"]):
                    j = min(range(len(k["vals"])),key=lambda i: abs(k["vals"][i]-v))
                else:
                    j = 0
            ix[k["key"]] = j
        return ix

    def build(ix, from_s=None):
        s = copy.deepcopy(from_s or base)
        for k in knobs:
            j = ix.get(k["key"])
            if j is None and k.get("required"):
                raise ValueError("Advisor required parameter missing from candidate")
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
        if len(seen_trials) > (80 if lite else 190):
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
        Sx, _ = compute_sources(D, G["tf"], base["ind"])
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
        for f in ("adx", "rsi", "bodyatr", "cprw", "gap", "bbw", "minsopen", "atr", "rvol", "nr7", "fvgb", "vrpz"):
            vals = np.array([val(f, t) if val(f, t) is not None else np.nan for t in tr_b], float)
            ok = np.isfinite(vals)
            if ok.sum() < 30:
                continue
            lst = []
            seen_thr = set()
            for q in (20, 30, 40, 50, 60, 70, 80):
                thr = float(np.round(np.percentile(vals[ok], q), 2))
                for op in ("above", "below"):
                    if (op, thr) in seen_thr:
                        continue
                    seen_thr.add((op, thr))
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
        if keep_ratio is not None:
            raise ValueError("Advisor no candidate preserves minimum %d TRAIN trades"%train_trade_floor)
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
            if j is None and k.get("required"):
                raise ValueError("Advisor profile missing required parameter")
            if j is not None:
                k["set"](s, k["vals"][j])
        return s

    # ---- এন্ট্রি–এক্সিট যুগ্ম পরিমার্জন: এন্ট্রি বদলালে এক্সিট-নবের সেরা মান বদলাতে পারে (শুধু TRAIN স্কোর) ----
    coupling = {"applied": False, "rounds": 0, "gain_pct": 0.0, "runs": 0}
    if (entry_final_s["cases"][ci]["entry"] != base["cases"][ci]["entry"] or entry_final_s["cases"][ci]["exit"] != base["cases"][ci]["exit"]
            or entry_final_s["ind"] != base["ind"]):
        cur_ix_b = dict(bal["ix"])
        cur_sc_b = tscore(run(apply_entry_to(cur_ix_b))["trades"])
        sc0_b = cur_sc_b
        budget = 18 if lite else 40
        used = 0
        for rnd in range(2):
            moved = False
            for k in order:
                for dl in (-1, 1):
                    if used >= budget:
                        break
                    j = (cur_ix_b[k] if cur_ix_b[k] is not None else 0) + dl
                    if not (0 <= j < len(kmap[k]["vals"])):
                        continue
                    ni = dict(cur_ix_b)
                    ni[k] = j
                    used += 1
                    try:
                        sc_n = tscore(run(apply_entry_to(ni))["trades"])
                    except Exception:
                        continue
                    if sc_n is not None and cur_sc_b is not None and sc_n > cur_sc_b * 1.02:
                        cur_ix_b, cur_sc_b, moved = ni, sc_n, True
            coupling["rounds"] = rnd + 1
            if not moved:
                break
        coupling["runs"] = used
        if cur_ix_b != bal["ix"] and sc0_b is not None and cur_sc_b is not None:
            bal = dict(bal)
            bal["ix"] = cur_ix_b
            coupling["applied"] = True
            coupling["gain_pct"] = float(100.0 * (cur_sc_b / sc0_b - 1.0)) if sc0_b > 0 else 0.0
    out["coupling"] = coupling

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
            if cb["strike"]["mode"]==cn["strike"]["mode"] and cb["strike"]["mode"] in ("offset","prem"):
                def sk(c):
                    return c["strike"]["off"] if c["strike"]["mode"] == "offset" else c["strike"]["prem"]
                skp = "strike.off" if cb["strike"]["mode"] == "offset" else "strike.prem"
                add("স্ট্রাইক", sk(cb), sk(cn), [(cp + skp, sk(cn))])
            def risk_value(c,key):
                p=c[key]
                if p["mode"]=="none":return None
                unit={"pct":"%","pts":" points","rr":" R"}.get(p["mode"]," "+p["mode"])
                return "%g%s" % (p["val"],unit)
            add("স্টপ-লস", risk_value(cb,"sl"), risk_value(cn,"sl"), [(cp + "sl.mode", cn["sl"]["mode"]), (cp + "sl.val", cn["sl"]["val"])])
            add("টার্গেট", risk_value(cb,"tp"), risk_value(cn,"tp"), [(cp + "tp.mode", cn["tp"]["mode"]), (cp + "tp.val", cn["tp"]["val"])])
            def tk(c):
                tr=c["trail"]
                if tr["mode"]=="none":return None
                if tr["mode"]=="pct":return ("pct",tr.get("val"),tr.get("act"))
                unit=" points" if tr.get("unit")=="pts" else "%"
                return "step %g%s → %g%s" % (tr["trig"],unit,tr["move"],unit)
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
        return complete_advisor_profile_changes(base,s_new,ci,chg)

    profiles = []
    for key, label, e in (("safe", "🛡️ Safe (কম DD)", safe), ("bal", "⚖️ Balanced (এক্সপার্ট পিক)", bal), ("agg", "🚀 Aggressive (সর্বোচ্চ রিটার্ন)", agg)):
        s_ = apply_entry_to(e["ix"])
        tr_ = run(s_)["trades"]
        # Entry/exit coupling can reduce the count even if the exit-only
        # candidate qualified. Fall back on TRAIN evidence alone, never use
        # held-out performance to choose a different configuration.
        retention_fallback=False
        if keep_ratio is not None and len(TR(tr_)) < train_trade_floor:
            s_=build(e["ix"])
            tr_=run(s_)["trades"]
            retention_fallback=True
            if len(TR(tr_)) < train_trade_floor:
                raise ValueError("Advisor profile cannot preserve required TRAIN trade count")
        ch = diff_vs_base(s_)
        profiles.append({"key": key, "label": label, "pack": pack(tr_), "changes": ch,
                         "apply": [{"path": p, "value": v} for c in ch for p, v in c["muts"]], "_s": s_, "_tr": tr_,
                         **({"trade_retention_fallback":True} if retention_fallback else {})})
    out["base"] = pack(bt)
    P_bal = profiles[1]
    out["final"] = P_bal["pack"]
    if keep_ratio is not None:
        test_base,test_candidate=len(TE(bt)),len(TE(P_bal["_tr"]))
        test_floor=advisor_trade_floor(test_base,keep_ratio,0)
        out["trade_retention"]={"requested_fraction":keep_ratio,"selection_basis":"TRAIN only",
            "train":{"base":len(bt_tr),"candidate":len(TR(P_bal["_tr"])),"floor":train_trade_floor,"met":len(TR(P_bal["_tr"]))>=train_trade_floor},
            "holdout":{"base":test_base,"candidate":test_candidate,"floor":test_floor,"met":test_candidate>=test_floor if test_base else None}}
    out["changes"] = P_bal["changes"]
    out["apply"] = P_bal["apply"]
    alld = sorted({t["date"] for t in bt} | {t["date"] for t in P_bal["_tr"]})
    out["curves"] = {"dates": alld, "base": _daily_curve(bt, alld), "final": _daily_curve(P_bal["_tr"], alld), "split": split_date if split_date != "9999-12-31" else None}
    out["mc"] = {"base": mc_fan(bt, cap), "final": mc_fan(P_bal["_tr"], cap)}

    # ============ ৭) Rolling Walk-Forward (অনির্দেশিত পুল; প্রতিটি উইন্ডোর [lo,mid] দেখেই বাছাই) ============
    # Stable tie order across interpreter hash seeds and warm/cold cache.
    items = [(kk, pool[kk]) for kk in sorted(unguided)]
    wfo, oos_all, oos_base = [], [], []
    tr_len = max(2, K - 2)
    for w in range(0, K - tr_len):
        lo, mid, hi = ed_all[w], ed_all[w + tr_len], ed_all[w + tr_len + 1]
        best_kk, best_sc = None, None
        fold_base_n=len(_slice(bt,lo,mid))
        fold_floor=advisor_trade_floor(fold_base_n,keep_ratio,8)
        for kk, (ix, tr) in items:
            r_ = _sc_basic(_slice(tr, lo, mid), cap, fold_floor)
            if r_ and (best_sc is None or r_[0] > best_sc):
                best_kk, best_sc = kk, r_[0]
        if best_kk is None:
            continue
        # The user's actual starting strategy, not a forced first grid
        # candidate under hard settings constraints, is the comparator.
        o, ob = _slice(pool[best_kk][1], mid, hi), _slice(bt, mid, hi)
        oos_all += o
        oos_base += ob
        wfo.append({"train": "%s→%s" % (lo[:7], mid[:7]), "test": "%s→%s" % (mid[:7], hi[:7] if hi != "9999-12-31" else "শেষ"),
                    "net_oos": float(sum(t["net"] for t in o)), "net_base": float(sum(t["net"] for t in ob)), "n_oos": len(o),
                    "net_is": float(sum(t["net"] for t in _slice(pool[best_kk][1], lo, mid))),
                    "n_train_base":fold_base_n,"n_train_candidate":len(_slice(pool[best_kk][1],lo,mid)),"train_trade_floor":fold_floor})
    so, sb2 = calc_stats(oos_all, cap), calc_stats(oos_base, cap)
    is_net = sum(w["net_is"] for w in wfo)
    oos_net = sum(w["net_oos"] for w in wfo)
    wfe = (oos_net / is_net) * float(tr_len) if is_net > 0 else 0.0
    out["wfo"] = {"windows": wfo, "oos": {k: so[k] for k in ("n", "net", "pf", "dd", "win")}, "base": {k: sb2[k] for k in ("n", "net", "pf", "dd", "win")},
                  "wfe": float(wfe), "tr_len": tr_len}

    # ============ ৮) Quant Doctor ডায়াগনসিস (বর্তমান সেটিংয়ের) ============
    diag = []
    exc=excursion_summary(bt)
    for group in exc["groups"]:
        label="premium %" if group["basis"]=="single_entry_premium_pct" else "modeled margin %"
        er=group["eratio"]
        diag.append({"k":"E-ratio ("+label+")","val":round(er,2) if er is not None else "Unavailable",
                     "flag":"warn","txt":f"Historical modeled evidence: {group['observed']} observations; not a prediction or execution proof."})
        give=group["give_med"]
        diag.append({"k":"Modeled median giveback ("+label+")","val":f"{give:.1f} pp" if give is not None else "Unavailable",
                     "flag":"warn","txt":f"Observed winners with comparable return: {group['give_count']}; no cross-basis average."})
    if exc["unknown"]:
        diag.append({"k":"Excursion evidence","val":f"{exc['unknown']} unavailable","flag":"warn",
                     "txt":"Missing modeled excursion or positive margin; never treated as zero."})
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
    perturb_attempts = 0
    perturb_failures = 0
    fin_net = float(sum(t["net"] for t in P_bal["_tr"]))
    if num_paths:
        for _ in range(((16 if lite else 30) if v4 else (8 if lite else 14))):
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
            perturb_attempts += 1
            try:
                tr_ = run(s)["trades"]
                value = float(sum(t["net"] for t in tr_))
                if not math.isfinite(value):
                    raise ValueError("Nonfinite perturbation P&L")
            except Exception:
                perturb_failures += 1
                continue
            pr_rows.append(value)
    if pr_rows:
        prof = 100.0 * sum(1 for x in pr_rows if x > 0) / perturb_attempts
        keep50 = 100.0 * sum(1 for x in pr_rows if x >= 0.5 * fin_net > 0) / perturb_attempts
        out["perturb"] = {"runs": len(pr_rows), "profitable_pct": prof, "keep50_pct": keep50, "median": float(np.median(pr_rows)), "worst": float(min(pr_rows)),
                          "verdict": "rock" if prof >= 85 and keep50 >= 60 else ("ok" if prof >= 65 else "fragile"), "params": len(num_paths)}
    else:
        out["perturb"] = {"runs": 0, "profitable_pct": 0.0, "keep50_pct": 0.0, "median": 0.0, "worst": 0.0, "verdict": "na", "params": 0}

    out["perturb"].update(attempted=perturb_attempts, failed=perturb_failures,
                          state="incomplete" if perturb_failures else "observed" if perturb_attempts else "not_applicable")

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
    out["slip2x_net"] = n2f
    tail = tail_risk_stats(dpa, cap)
    dsr_ = deflated_sharpe_ratio(dpa, max(1, len(seen_trials)), capital=cap)
    st_fin_all = calc_stats(P_bal["_tr"], cap)
    out["quant"] = {"tail": tail, "dsr": dsr_, "n_trials": int(len(seen_trials)), "skew": float(st_fin_all.get("skew", 0.0)), "cvar95_trade": float(st_fin_all.get("cvar95_trade", 0.0)),
                    "kelly_q": float(st_fin_all.get("kelly_q", 0.0))}
    comps = [("নমুনার আকার", c_sample, 15), ("OOS / Walk-Forward টিকে থাকা", c_oos, 25), ("ঝুঁকি-সমন্বিত রিটার্ন (Sharpe)", c_risk, 20),
             ("প্যারামিটার স্থিতিশীলতা", c_pert, 20), ("খরচ-সহনশীলতা (২× স্লিপেজ)", c_cost, 10), ("আউটলায়ার-মুক্ততা", c_out, 10)]
    score = sum(v * w for _, v, w in comps) / 100.0
    dsr_warn = None
    if dsr_.get("dsr") is not None and dsr_["dsr"] < 0.90:
        dsr_warn = "Deflated Sharpe %.2f < 0.90: %d বার সেটিং চেষ্টা ধরলে এই Sharpe ভাগ্যের ফলও হতে পারে; DSR gate আলাদাভাবে ব্যর্থ।" % (dsr_["dsr"], int(len(seen_trials)))
    out["health"] = {"score": round(score, 1), "grade": "A" if score >= 75 else "B" if score >= 60 else "C" if score >= 45 else "D",
                     "parts": [{"k": k, "v": round(v, 0), "w": w} for k, v, w in comps], "dsr_warning": dsr_warn}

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
    if dsr_warn:
        level = "warn" if level == "pass" else level
        msgs.append(dsr_warn)
    if keep_ratio is not None and out["trade_retention"]["holdout"]["met"] is not True:
        level="warn" if level in ("pass","keep") else level
        msgs.append("Held-out trade retention requirement not verified; TEST did not select the recommendation.")
    out["validation"] = {"level": level, "msgs": msgs}
    out["constraints"] = {"goal": REQ["goal"], "dd_cap_pct": REQ.get("dd_cap_pct"), "dd_cap_abs": REQ.get("dd_cap_abs"),
                          "sl_min":REQ.get("sl_min"), "sl_max":REQ.get("sl_max"), "keep_trades":keep_ratio,
                          "train_trade_floor":train_trade_floor,"frozen": sorted(REQ["freeze"]),
                          "disabled": sorted(REQ["disable"]), "notes": cnotes, "understood": REQ["understood"], "ignored": REQ["ignored"]}
    out["_bal_tr"], out["_base_tr"] = P_bal["_tr"], bt
    out["profiles"] = [{k: v for k, v in p.items() if not k.startswith("_")} for p in profiles]
    out["runs"] = len(seen_trials)
    out["computed_runs"] = computed_runs[0]
    out["unique_train_scores"] = len(score_cache)
    out["analysis_scope"] = {"kind": "single_case", "case_index": ci,
                             "active_case_count": len(on_cases),
                             "observed_session_count": len(all_days),
                             "exchange_calendar_certified": False}
    out["_observed_days"] = all_days
    out["secs"] = time.time() - t0
    out["pool"] = len(pool)
    out["leakage_note"] = "সব বাছাই (সার্চ, ফিল্টার, থ্রেশহোল্ড, প্রোফাইল) কেবল TRAIN (%s-এর আগে) ডেটায়; TEST শুধু শেষে রিপোর্টে।" % split_date
    out["warnings"] = ["সব ফল ঐতিহাসিক ডেটার ওপর; ট্রেড-সংখ্যা কম হলে (১০০-র নিচে) যেকোনো সাজেশন অস্থির।",
                       "সার্চে ~%d সেটিং-সংযোগ চালানো হয়েছে; বেশি চেষ্টা = বেশি ভাগ্যের ঝুঁকি — রায় Walk-Forward, TEST ও পারটারবেশন দেখে নিন।" % len(pool)]
    return out




# =====================================================================
#  GB-QAI v4 — সীমাবদ্ধতা, Q-স্কোর, ব্লক-বুটস্ট্র্যাপ MC, প্রমোশন-গেট, advise_v4
# =====================================================================
def _merge_constraints(R, extra):
    """parse_request-এর ফল + কাঠামোবদ্ধ constraints dict ({goal, dd_cap_pct, dd_cap_abs, freeze[], disable[], sl_max, sl_min, keep_trades})"""
    if not isinstance(extra, dict):
        return R
    if extra.get("goal") in ("balanced", "dd", "profit", "win", "pf"):
        R["goal"] = extra["goal"]
    for k in ("dd_cap_pct", "dd_cap_abs", "sl_max", "sl_min", "keep_trades"):
        v = extra.get(k)
        if v is None:
            continue
        try:
            if isinstance(v,bool) or not math.isfinite(float(v)) or float(v)<=0:
                raise ValueError("Invalid constraint")
            R[k]=float(v)
        except (TypeError, ValueError, OverflowError):
            if k in ("sl_min","sl_max"):
                raise ValueError("Advisor stop-loss bounds must be finite and positive") from None
            if k=="keep_trades":
                raise ValueError("Advisor trade retention must be a fraction in (0,1]") from None
    for k in ("freeze", "disable"):
        values=extra.get(k)
        for x in values if isinstance(values,(list,tuple)) else ():
            if x in ("sl", "tp", "trail", "be", "strike", "ts", "ols", "msl", "mtp"):
                R[k].add(x)
                R["understood"].append("%s: %s" % ("স্থির" if k == "freeze" else "বন্ধ", x))
    return R


def advisor_trade_retention_ratio(R):
    value=R.get("keep_trades")
    if value is None:return None
    if isinstance(value,bool) or not math.isfinite(float(value)) or not 0<float(value)<=1:
        raise ValueError("Advisor trade retention must be a fraction in (0,1]")
    return float(value)


def advisor_trade_floor(base_count,ratio,default):
    if ratio is None:return int(default)
    from fractions import Fraction
    return max(int(default),math.ceil(int(base_count)*Fraction(str(ratio))))


def advisor_stop_bounds(R):
    """Exact nominal percentage-stop constraints, not actual loss guarantees."""
    lo,hi=R.get("sl_min"),R.get("sl_max")
    for v in (lo,hi):
        if v is not None and (isinstance(v,bool) or not math.isfinite(float(v)) or float(v)<=0):
            raise ValueError("Advisor stop-loss bounds must be finite and positive")
    lo=float(lo) if lo is not None else 0.0
    hi=float(hi) if hi is not None else float("inf")
    if lo>hi:
        raise ValueError("Advisor stop-loss bounds are contradictory")
    return lo,hi


def apply_constraints_to_knobs(knobs, R, base=None):
    """Hard eligibility constraints on tuned profiles; frozen values stay exact."""
    notes, result = [], []
    disabled, frozen=set(R.get("disable",())),set(R.get("freeze",()))
    if disabled & frozen:
        raise ValueError("Advisor parameter cannot be both frozen and disabled")
    if "strike" in disabled:
        raise ValueError("Advisor cannot disable strike identity; freeze strike instead")
    unsupported=disabled-{k["key"] for k in knobs}
    if unsupported:
        raise ValueError("Advisor cannot disable unsupported parameters: " + ", ".join(sorted(unsupported)))
    lo,hi=advisor_stop_bounds(R)
    bounded=R.get("sl_min") is not None or R.get("sl_max") is not None
    if bounded and "sl" in disabled:
        raise ValueError("Advisor stop-loss bounds conflict with disabled stop-loss")
    off_val = {"ts": [0], "msl": [0], "mtp": [0], "ols": ["none"]}

    def eligible(v):
        return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and v>0 and lo<=v<=hi

    for original in knobs:
        k=dict(original)
        key=k["key"]
        if key in frozen:
            if base is None:
                raise ValueError("Advisor frozen parameter requires original settings")
            if key=="sl" and bounded:
                values=k["bound_values"](base) if "bound_values" in k else [k["get"](base)]
                if not values or not all(eligible(v) for v in values):
                    raise ValueError("Advisor frozen stop-loss conflicts with requested percentage bounds")
            # A getter can summarize heterogeneous legs or return a mode
            # sentinel. Never invoke a numeric setter on a frozen setting.
            notes.append("%s স্থির (পরিবর্তনযোগ্য নয়)" % k["label"])
            continue
        if key in disabled:
            k["vals"]=off_val.get(key,[None])
            k["required"]=True
            notes.append("%s বন্ধ রাখা হয়েছে" % k["label"])
        elif key=="sl" and bounded:
            choices=[float(v) for v in k["vals"] if eligible(v)]
            # Bounds may fall outside every built-in grid point. Include the
            # exact requested positive endpoints rather than violate them.
            if eligible(lo):choices.append(lo)
            if eligible(hi):choices.append(hi)
            if base is not None:
                v=k["get"](base)
                if eligible(v):choices.append(float(v))
            k["vals"]=sorted(set(choices))
            if not k["vals"]:
                raise ValueError("Advisor stop-loss range has no eligible values")
            k["required"]=True
            notes.append("SL সীমা %s–%s%%" % ("%g"%lo if lo else "০","%g"%hi if math.isfinite(hi) else "∞"))
        result.append(k)
    return result,notes


def _cap_eff(trades, cap):
    """কার্যকর মূলধন: ট্রেডে মার্জিন/আউটলে থাকলে তার P90, নইলে নিজস্ব মূলধন"""
    m = [float(t.get("margin") or 0.0) for t in trades if t.get("margin")]
    if len(m) >= 10:
        return float(max(0.25 * cap, min(cap, np.percentile(m, 90))))
    return float(cap)


def _qscore_train(tr, cap, cap_eff, days, segpos, R, base_dd):
    """Q = Net ÷ (CVaR95_দৈনিক·√Nd + 0.5·|DD| + 0.02·Cap_eff) × (0.5+0.5·SegPos) × Φ_skew
    Φ_skew = max(0.45, 1 + 0.15·min(0, skew)); লক্ষ্য-ভেদে DD/টেইল ওজন বদলায়; DD-সীমা ছাড়ালে বর্গ-শাস্তি।"""
    st = calc_stats(tr, cap)
    dp = {}
    for t in tr:
        dp[t["date"]] = dp.get(t["date"], 0.0) + t["net"]
    dv = np.array([dp.get(d, 0.0) for d in days], float) if days else np.array([x for x in dp.values()], float)
    nd = max(len(dv), 1)
    tl = tail_risk_stats(dv, cap)
    cvar = float(tl.get("cvar95") or 0.0)
    dd = abs(float(st["dd"]))
    g = R.get("goal", "balanced")
    ddw = {"dd": 1.5, "profit": 0.15}.get(g, 0.5)
    den = cvar * math.sqrt(nd) + ddw * dd + 0.02 * cap_eff
    if den <= 0:
        return None
    phi = max(0.45, 1.0 + 0.15 * min(0.0, float(tl.get("skew") or 0.0)))
    q = float(st["net"]) / den * (0.5 + 0.5 * float(segpos)) * phi
    if g == "win" and st["pf"] >= 1:
        q *= float(st["win"]) / 50.0
    elif g == "pf":
        q = (float(st["pf"]) - 1.0) * math.sqrt(max(st["n"], 1)) / 10.0 * (0.5 + 0.5 * float(segpos)) * phi
    lim = None
    if R.get("dd_cap_abs"):
        lim = float(R["dd_cap_abs"])
    elif R.get("dd_cap_pct"):
        lim = cap * float(R["dd_cap_pct"]) / 100.0
    elif g == "dd" and R.get("cut") and base_dd:
        lim = base_dd * (1 - float(R["cut"]) / 100.0)
    if lim and dd > lim:
        f = (lim / dd) ** 2
        q = q * f if q > 0 else q / f
    return float(q)


def block_mc_fan(trades, cap, n=1000, block_days=5, seed=7, *, observed_days=None):
    """দিন-ব্লক বুটস্ট্র্যাপ MC: দৈনিক P&L-কে ৫-দিনের ব্লকে পুনর্নমুনা (ক্রমিক-সম্পর্ক বজায় থাকে)।
    ফেরত: P5/25/50/75/95 ইক্যুইটি-পথ, dd_p50, dd_p95, p_profit, p_ruin (মূলধনের ৫০% ক্ষয়), cap20"""
    dp = {}
    for t in trades:
        dp[t["date"]] = dp.get(t["date"], 0.0) + t["net"]
    if observed_days is None:
        days = sorted(dp)
        basis = "trade_days_only"
    else:
        days = sorted(set(observed_days))
        if not set(dp).issubset(days):
            raise ValueError("Trade dates outside observed session ledger")
        basis = "observed_dataset_days_including_no_trade"
    if (not math.isfinite(float(cap)) or cap <= 0 or type(block_days) is not int
            or block_days < 1 or len(days) < 2 * block_days + 2):
        return None
    x = np.array([dp.get(d, 0.0) for d in days], float)
    if not np.all(np.isfinite(x)):
        raise ValueError("Nonfinite bootstrap P&L")
    nd = len(x)
    nb = int(math.ceil(nd / float(block_days)))
    rng = np.random.default_rng(seed)
    N = int(max(300, min(int(n), 2_000_000 // max(nd, 1))))
    st = rng.integers(0, nd - block_days + 1, (N, nb))
    idx = (st[:, :, None] + np.arange(block_days)[None, None, :]).reshape(N, -1)[:, :nd]
    M = x[idx]
    eq = np.cumsum(M, axis=1)
    pk = np.maximum.accumulate(np.maximum(eq, 0.0), axis=1)
    dd = (eq - pk).min(axis=1)
    fin = eq[:, -1]
    q = np.percentile(eq, [5, 25, 50, 75, 95], axis=0)
    step = max(1, nd // 60)
    sel = list(range(0, nd, step))
    if sel[-1] != nd - 1:
        sel.append(nd - 1)
    return {"N": N, "block_days": block_days, "n_days": nd, "sample_basis": basis,
            "no_trade_days": sum(d not in dp for d in days),
            "probability_basis": "historical_bootstrap_frequency_not_forecast",
            "capital_basis": "fixed_observed_pnl_drawdown_not_margin_requirement", "dates": [days[i] for i in sel],
            "paths": {"p5": [float(q[0][i]) for i in sel], "p25": [float(q[1][i]) for i in sel], "p50": [float(q[2][i]) for i in sel],
                      "p75": [float(q[3][i]) for i in sel], "p95": [float(q[4][i]) for i in sel]},
            "final": {"p5": float(q[0][-1]), "p50": float(q[2][-1]), "p95": float(q[4][-1])},
            "dd_p50": float(np.percentile(dd, 50)), "dd_p95": float(np.percentile(dd, 5)),
            "p_profit": float((fin > 0).mean() * 100), "p_ruin": float((dd <= -0.5 * cap).mean() * 100),
            "cap20": float(abs(np.percentile(dd, 5)) / 0.20)}


def promotion_gate(A):
    """Historical research only; unavailable or nonfinite evidence cannot verify."""
    def scope(d,k):
        value=d.get(k) if isinstance(d,dict) else None
        return value if isinstance(value,dict) else {}
    def number(d,k,lo=None,hi=None):
        value=_ai_num(d,k)
        if value is None or (lo is not None and value<lo) or (hi is not None and value>hi):
            return None
        return value
    def integer(d,k):
        value=number(d,k,0)
        return int(value) if value is not None and value.is_integer() else None
    def render(value,pattern):
        return pattern.format(value) if value is not None else "Unavailable"
    A=A if isinstance(A,dict) else {}
    final=scope(A,"final")
    n_tr=integer(scope(final,"all"),"n")
    held=scope(final,"test")
    n_test=integer(held,"n")
    held_net=number(held,"net") if n_test else None
    need_n=50 if A.get("swing") is True else 100
    health=number(scope(A,"health"),"score",0,100)
    dsr=number(scope(scope(A,"quant"),"dsr"),"dsr",0,1)
    wfo=number(scope(scope(A,"wfo"),"oos"),"net")
    slip=number(A,"slip2x_net")
    perturb=scope(A,"perturb")
    runs=integer(perturb,"runs")
    attempts=integer(perturb,"attempted") if "attempted" in perturb else runs
    failed_runs=integer(perturb,"failed") if "failed" in perturb else 0
    profitable=number(perturb,"profitable_pct",0,100) if runs else None
    complete=perturb.get("state")=="observed" and bool(runs) and attempts==runs and failed_runs==0
    checks=[
        ("health","হেলথ স্কোর ≥ 70",health is not None and health>=70,render(health,"{:.0f}")),
        ("dsr","Deflated Sharpe ≥ 0.90",dsr is not None and dsr>=0.90,render(dsr,"{:.2f}")),
        ("wfo","Walk-Forward OOS নেট > 0",wfo is not None and wfo>0,render(wfo,"₹{:,.0f}")),
        ("slip2x","২× স্লিপেজে নেট > 0",slip is not None and slip>0,render(slip,"₹{:,.0f}")),
        ("perturb","প্যারামিটার ±১০–১৫% এ লাভজনক ≥ ৭৫%",profitable is not None and profitable>=75,render(profitable,"{:.0f}%")),
        ("trades","সাজেশনের ট্রেড সংখ্যা ≥ %d"%need_n,n_tr is not None and n_tr>=need_n,render(n_tr,"{}")),
        ("heldout","Held-out TEST net > 0",held_net is not None and held_net>0,render(held_net,"₹{:,.0f}")),
        ("perturb_complete","Perturbation evidence complete",complete,
         "observed" if complete else "incomplete" if perturb else "Unavailable"),
    ]
    ratio=number(scope(A,"constraints"),"keep_trades",0,1)
    if ratio is not None and ratio>0:
        for part,key in (("train","keep_trades_train"),("test","keep_trades_holdout")):
            base_n=integer(scope(scope(A,"base"),part),"n")
            candidate_n=integer(scope(final,part),"n")
            floor=advisor_trade_floor(base_n,ratio,0) if base_n else None
            ok=floor is not None and candidate_n is not None and candidate_n>=floor
            checks.append((key,"Trade retention: "+part,ok,"%d / %d required"%(candidate_n,floor) if floor is not None and candidate_n is not None else "Unavailable"))
    failed=[{"id":c[0],"rule":c[1],"value":c[3]} for c in checks if not c[2]]
    if not failed:
        status="VERIFIED"
    elif any(x is not None and x<=0 for x in (wfo,slip)):
        status="REJECTED"
    else:
        status="SANDBOX"
    msg={"VERIFIED":"ঐতিহাসিক গেট পাস: শুধু পেপার যাচাইয়ের প্রার্থী। লাইভ অনুমোদন নয়।",
         "SANDBOX":"কিছু প্রমাণ অনুপস্থিত বা গেট অপূর্ণ: শুধু পেপার যাচাই।",
         "REJECTED":"অদেখা ফল বা অতিরিক্ত খরচের পরীক্ষায় ব্যর্থ: সেটিং ব্যবহারযোগ্য নয়।"}[status]
    return {"status":status,"message":msg,"checks":[{"id":c[0],"rule":c[1],"ok":bool(c[2]),"value":c[3]} for c in checks],
            "failed":failed,"execution_eligible":False}


def recommended_plan(A, mc, cap):
    """গেটের রায় ও ঝুঁকি-সংখ্যা থেকে প্রয়োগযোগ্য সুপারিশ (সংখ্যাসহ)"""
    g = A["promotion_gate"]["status"]
    kq = (A.get("quant") or {}).get("kelly_q") or 0.0
    plan = {"status": g, "profile": "bal", "apply_count": len(A.get("apply", [])), "min_capital_for_20pct_dd": None, "p95_drawdown": None, "quarter_kelly_pct": _f(100 * kq, 2),
            "steps": []}
    if mc:
        plan["min_capital_for_20pct_dd"] = _f(mc["cap20"], 0)
        plan["p95_drawdown"] = _f(mc["dd_p95"], 0)
        plan["p_ruin_pct"] = _f(mc["p_ruin"], 2)
        plan["p_profit_pct"] = _f(mc["p_profit"], 1)
    if g == "VERIFIED":
        plan["steps"] = ["Balanced প্রোফাইল প্রয়োগ করুন", "২–৪ সপ্তাহ পেপার-ট্রেডিংয়ে ফলাফল ব্যাকটেস্টের সাথে মিলিয়ে দেখুন", "স্বাধীন execution, margin ও broker risk যাচাই ছাড়া লাইভ চালাবেন না"]
    elif g == "SANDBOX":
        plan["steps"] = ["ব্যর্থ গেটগুলো ঠিক করার চেষ্টা করুন (ডেটা-পরিসর বাড়ান বা শর্ত সরল করুন)", "শুধু পেপার-ট্রেডিংয়ে চালান", "পুনরায় যাচাই না করে আসল মূলধনে যাবেন না"]
    else:
        plan["steps"] = ["এই সেটিং ব্যবহার করবেন না", "বর্তমান স্ট্র্যাটেজির এন্ট্রি-এজ পুনর্বিবেচনা করুন (Quant Doctor দেখুন)", "ভিন্ন সময়-পরিসর বা ইন্ডিকেটরে নতুন করে যাচাই করুন"]
    if mc and cap and mc["cap20"] > cap:
        plan["steps"].append("স্থির ঐতিহাসিক P&L ধরে ২০%% drawdown-এর সমতুল্য মূলধন ₹%s; বর্তমান ₹%s। এটি margin বা live loss guarantee নয়" % ("{:,.0f}".format(mc["cap20"]), "{:,.0f}".format(cap)))
    return plan


def advise3(D, raw, opts, progress=None):
    """সামঞ্জস্য-মোড়ক: 60_ai.js-এর প্রত্যাশিত সব কী আগের মতোই; সাথে v4-র অতিরিক্ত কী (promotion_gate, block_mc, quant …)"""
    return advise_v4(D, raw, opts, progress)


def advise_v4(D, raw, opts, progress=None):
    """GB-QAI v4: advise3-এর সব কিছু + Q-স্কোর (CVaR/skew), DSR, ব্লক-বুটস্ট্র্যাপ MC, ৩০-রান অ্যাসিড টেস্ট, প্রমোশন-গেট, সুপারিশ।
    opts: case, req (বাংলা/English অনুরোধ), constraints{goal,dd_cap_pct,dd_cap_abs,freeze[],disable[],sl_max,sl_min}"""
    o = dict(opts or {})
    o["acid_n"] = 30
    A = _advise_core(D, raw, o, progress, v4=True)
    cap = float(norm_settings(raw)["general"]["capital"])
    mc = block_mc_fan(A["_bal_tr"], cap, observed_days=A["_observed_days"])
    A["block_mc"] = {"final": mc, "base": block_mc_fan(A["_base_tr"], cap, observed_days=A["_observed_days"])}
    A["promotion_gate"] = promotion_gate(A)
    A["recommended_plan"] = recommended_plan(A, mc, cap)
    # Keep the legacy method label for existing clients; both route names use this same GB AI capability.
    A["engine"]="GB-QAI v4"
    A["assistant"]={"name":"GB AI","capability":"strategy_research","mode":"deterministic_history",
                    "llm_used":False}
    A["execution_eligible"]=False
    return {k: v for k, v in A.items() if not k.startswith("_")}
