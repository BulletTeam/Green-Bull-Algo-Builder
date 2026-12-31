# =====================================================================
#  ডিফল্ট সেটিংস
# =====================================================================

def slot(l="close", op="above", r="number", num=0.0, ls=0, rs=0, mul=1.0, join="AND", on=True):
    return {"on": on, "join": join, "l": l, "ls": ls, "op": op, "r": r, "rs": rs, "mul": mul, "num": num}


def default_case(i=1):
    return {
        "name": "Case %d" % i, "on": True, "action": "BUY", "opt": "CE",
        "strike": {"mode": "offset", "off": 0, "prem": 300, "band": 30, "delta": 0.25, "search_steps":45},
        "entry": [slot("close", "cross_above", "orbh"), slot("rsi", "above", "number", 55),
                  slot("close", "above", "vwap")],
        "exit": [slot("close", "cross_below", "orbm", join="OR")],
        "sl": {"mode": "pct", "val": 20}, "tp": {"mode": "pct", "val": 40},
        "trail": {"mode": "none", "val": 15, "act": 0, "trig": 10, "move": 5, "unit": "pct"}, "be": {"on": False, "val": 20},
        "time_stop": 0,
        "trigger": "cond", "entry_time": "09:20", "entry_start": "", "entry_end": "",
        "basket": {"mtm_sl": 0, "mtm_tp": 0, "on_leg_sl": "none", "reentry": 0, "reentry_mode":"asap", "lock_at": 0, "lock_to": 0, "trail_step": 0, "trail_lock": 0,
                   "adjust": False, "adj_ratio": 2.0, "adj_delta": 0.0, "adj_max": 2, "auto_hedge": False, "hedge_prem": 10, "adjust_search_steps":5},
        "legs": None,
        "tg": {"on": False, "unit": "pct", "t1": {"val": 20, "qty": 50}, "t2": {"on": False, "val": 40, "qty": 25},
               "a1": {"mode": "be", "val": 5}, "a2": {"mode": "t1"}},
    }


LEG_KEYS = ("action", "opt", "strike", "sl", "tp", "trail", "be", "tg")


def default_leg(action="BUY", opt="CE", role="main", off=0, lots=1):
    c = default_case(1)
    return {"action": action, "opt": opt, "role": role, "exp": "near", "lots": lots,
            "strike": {"mode": "offset", "off": off, "prem": 150, "delta": 0.25, "band": 30, "search_steps":45},
            "sl": {"mode": "pct", "val": 20}, "tp": {"mode": "none", "val": 40}, "trail": copy.deepcopy(c["trail"]), "be": {"on": False, "val": 20},
            "tg": copy.deepcopy(c["tg"])}


def leg_from_case(c):
    """পুরনো একক-লেগ Case-এর সংশ্লিষ্ট ক্ষেত্র থেকে ১টি লেগ"""
    lg = {"role": "main", "exp":c.get("exp","near"), "lots": 1}
    if lg["exp"]=="selected":lg["expiry_date"]=c.get("expiry_date")
    normalize_expiry(lg)
    for k in LEG_KEYS:
        lg[k] = copy.deepcopy(c[k])
    lg["strike"].setdefault("delta", 0.25)
    return lg


def case_templates():
    """Quick Strategy Template: Case-এর trigger/basket/legs একসাথে বসায়"""
    L = default_leg
    def sell(opt, off=0, sl=30, role="main", lots=1):
        g = L("SELL", opt, role, off, lots)
        g["sl"] = {"mode": "pct", "val": sl}
        g["tp"] = {"mode": "none", "val": 50}
        return g
    def delta(opt, d, sl=30):
        g = sell(opt, 0, sl)
        g["strike"]["mode"] = "delta"
        g["strike"]["delta"] = d
        return g
    def hedge(opt, off):
        g = L("BUY", opt, "hedge", off)
        g["sl"] = {"mode": "none", "val": 20}
        return g
    tm = {"trigger": "time", "entry_time": "09:20"}
    bk = lambda **kw: dict({"mtm_sl": 0, "mtm_tp": 0, "on_leg_sl": "none", "reentry": 0}, **kw)
    return {
        "buy_ce": {"name": "Single Buy CE", "opt": "CE", "trigger": "cond", "basket": bk(), "legs": [L("BUY", "CE")]},
        "buy_pe": {"name": "Single Buy PE", "opt": "PE", "trigger": "cond", "basket": bk(), "legs": [L("BUY", "PE")]},
        "short_straddle": dict(tm, name="Short Straddle", basket=bk(on_leg_sl="cost"), legs=[sell("CE"), sell("PE")]),
        "short_strangle": dict(tm, name="Short Strangle", basket=bk(on_leg_sl="cost"), legs=[delta("CE", 0.20), delta("PE", 0.20)]),
        "iron_fly": dict(tm, name="Iron Fly", basket=bk(on_leg_sl="cost"), legs=[hedge("CE", 6), hedge("PE", 6), sell("CE"), sell("PE")]),
        "iron_condor": dict(tm, name="Iron Condor", basket=bk(on_leg_sl="cost"), legs=[hedge("CE", 8), hedge("PE", 8), delta("CE", 0.20), delta("PE", 0.20)]),
        "bull_put": dict(tm, name="Bull Put Spread", basket=bk(), legs=[hedge("PE", 6), sell("PE", 2, 35)]),
        "bear_call": dict(tm, name="Bear Call Spread", basket=bk(), legs=[hedge("CE", 6), sell("CE", 2, 35)]),
    }


def strategy_number(value,label,*,minimum=0,maximum=10**12,integer=False):
    """Bad data is an explicit invalid strategy, not an option to disable risk."""
    if isinstance(value,bool):raise ValueError("Invalid "+label)
    try:n=float(value)
    except (TypeError,ValueError,OverflowError):raise ValueError("Invalid "+label) from None
    if not math.isfinite(n) or not minimum<=n<=maximum or (integer and not n.is_integer()):
        raise ValueError("Invalid "+label)
    return int(n) if integer else n


def strategy_strike(raw,defaults,*,name="Case"):
    if not isinstance(raw,dict):raise ValueError("Invalid strike settings")
    sk=deep_merge(defaults,raw)
    mode=sk["mode"]
    if mode not in ("offset","prem","delta","fixed"):raise ValueError("Invalid strike mode")
    if mode=="fixed":
        sk["fixed"]=strategy_number(sk.get("fixed"),name+" fixed strike",minimum=0.000001,maximum=10**8)
    for k in ("off","prem","delta","band"):
        sk[k]=strategy_number(sk[k],name+" strike "+k,minimum=-10000 if k=="off" else 0,
                              maximum=1 if k=="delta" else 10**8,integer=k=="off")
    if mode in ("prem","delta") and sk[mode]<=0:
        raise ValueError("Invalid dynamic strike target")
    if mode in ("prem","delta"):sk["search_steps"]=basket_search_steps(sk["search_steps"])
    return sk


def exact_expiry_date(value):
    if not isinstance(value,str):
        raise ValueError("Selected expiry must be an exact ISO date")
    try:parsed=dt.date.fromisoformat(value)
    except ValueError:raise ValueError("Selected expiry must be an exact ISO date") from None
    if parsed.isoformat()!=value:raise ValueError("Selected expiry must be an exact ISO date")
    return value


def normalize_expiry(item):
    role=item.get("exp","near")
    if isinstance(role,bool) or role not in ("near","next","selected",0,1):
        raise ValueError("Invalid option leg expiry")
    item["exp"]="next" if role in ("next",1) else "selected" if role=="selected" else "near"
    if item["exp"]=="selected":
        item["expiry_date"]=exact_expiry_date(item.get("expiry_date"))
    else:
        item.pop("expiry_date",None)
    return item


def expiry_role(leg):
    return leg["expiry_date"] if leg["exp"]=="selected" else leg["exp"]


def case_expiry_for_day(D, base, day, role):
    """Resolve exactly the saved relative role or ISO date; never nearest guess."""
    if role=="near":ex=base
    elif role=="next":
        k=bisect.bisect_right(D.expiries,base)
        ex=D.expiries[k] if k<len(D.expiries) else None
    else:
        ex=day_int(exact_expiry_date(role))
        if ex not in D.expiries:raise ValueError("Selected expiry unavailable: "+role)
    if ex is None or ex<max(day,base):return None
    bounds=D.exp_range.get(ex)
    return ex if bounds and bounds[0]//1440<=day<=bounds[1]//1440 else None


def _norm_leg(lg, name="Case"):
    d = default_leg()
    if not isinstance(lg,dict):raise ValueError("Invalid strategy leg")
    out=deep_merge(d,{k:v for k,v in lg.items() if k!="strike"})
    out["strike"]=strategy_strike(lg.get("strike",{}),d["strike"],name=name)
    side,opt=str(out["action"]).upper(),str(out["opt"]).upper()
    if side not in ("BUY","SELL") or opt not in ("CE","PE"):
        raise ValueError("Invalid option leg identity")
    if out["role"] not in ("main","hedge"):raise ValueError("Invalid option leg role")
    normalize_expiry(out)
    out["action"],out["opt"]=side,opt
    out["lots"]=strategy_number(out["lots"],"option leg lots",minimum=1,maximum=10000,integer=True)
    return out


def default_settings():
    return {
        "general": {
            "tf": (5 if 5 % BASE_TF == 0 else BASE_TF), "from": "", "to": "", "lots": 1, "capital": 100000,
            "win_from": "09:20", "win_to": "14:30", "sqoff": "15:15",
            "max_trades": 3, "day_loss": 0, "day_profit": 0,
            "fresh": True, "min_dte": 0, "skip_expiry_day": False,
            "brokerage": 20, "slip": 0.5, "charges_pct": 0.15,
            "sl_first": True, "split": 0, "chart": "spot",
            "size_mode": "fixed", "risk_pct": 1.0, "max_lots": 20, "delay": 0,
            "max_dte": 60, "dows": [0, 1, 2, 3, 4], "ivp_min": 0, "ivp_max": 100, "gap_max": 0,
            "margin_naked": 140000, "margin_hedged": 55000,
        },
        "ind": {
            "ma1": {"type": "ema", "len": 5, "tf": 0, "src": "close"},
            "ma2": {"type": "ema", "len": 20, "tf": 0, "src": "close"},
            "ma3": {"type": "ema", "len": 50, "tf": 0, "src": "close"},
            "rsi": {"len": 14, "tf": 0, "src": "close"},
            "adx": {"len": 14, "smooth": 14, "tf": 0},
            "atr": {"len": 14, "tf": 0},
            "st1": {"len": 10, "mult": 1.0, "tf": 0},
            "st2": {"len": 10, "mult": 3.0, "tf": 0},
            "macd": {"fast": 12, "slow": 26, "sig": 9, "tf": 0},
            "bb": {"len": 20, "mult": 2.0, "src": "close", "tf": 0},
            "vol": {"len": 20},
            "don": {"n": 20},
            "orb": {"mins": 15},
        },
        "cases": [default_case(1)],
    }


def deep_merge(base, inc):
    out = copy.deepcopy(base)
    if not isinstance(inc, dict):
        return out
    for k, v in inc.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def normalize_partial_targets(raw,name="Strategy"):
    tg=deep_merge(default_case()["tg"],raw or {})
    tg["on"] = bool(tg.get("on"))
    if tg.get("unit") not in ("pct", "pts", "rr"):
        tg["unit"] = "pct"
    for k in ("t1", "t2"):
        tg[k]["val"] = float(tg[k].get("val", 0) or 0)
        tg[k]["qty"] = min(max(float(tg[k].get("qty", 0) or 0), 1.0), 99.0)
    tg["t2"]["on"] = bool(tg["t2"].get("on"))
    if tg["on"] and tg["t1"]["val"] <= 0:
        raise ValueError("%s: Target 1-এর মান ০-র বেশি হতে হবে" % name)
    if tg["on"] and tg["t2"]["on"] and tg["t2"]["val"] <= tg["t1"]["val"]:
        raise ValueError("%s: Target 2 অবশ্যই Target 1-এর চেয়ে বড় হতে হবে" % name)
    tg["a1"]["val"] = float(tg["a1"].get("val", 0) or 0)
    if tg["a1"].get("mode") not in ("none", "be", "lock"):
        tg["a1"]["mode"] = "be"
    if tg["a2"].get("mode") not in ("none", "t1", "be"):
        tg["a2"]["mode"] = "t1"
    if tg["on"] and not all(math.isfinite(float(v)) for v in
            (tg["t1"]["val"],tg["t1"]["qty"],tg["t2"]["val"],tg["t2"]["qty"],tg["a1"]["val"])):
        raise ValueError("Invalid partial target number")
    return tg


def entry_window_minute(value):
    if (not isinstance(value,str) or len(value)!=5 or value[2]!=":" or
            not value[:2].isascii() or not value[3:].isascii() or
            not value[:2].isdigit() or not value[3:].isdigit() or
            int(value[:2])>23 or int(value[3:])>59):
        raise ValueError("Entry time must be HH:MM")
    return hm(value)


def case_entry_bounds(G,cs):
    """Inclusive Case cutoff. Unset fields retain the original trigger window."""
    mode=cs["trigger"]
    start=entry_window_minute(cs["entry_time"]) if mode=="time" else entry_window_minute(G["win_from"])
    square=entry_window_minute(G["sqoff"])
    end=square-1 if mode=="time" else min(entry_window_minute(G["win_to"]),square-1)
    if mode=="both":start=max(start,entry_window_minute(cs["entry_time"]))
    if cs.get("entry_start"):
        specified=entry_window_minute(cs["entry_start"])
        # A time-only trigger cannot be shifted to a different clock time.
        if mode=="time" and start<specified:
            return specified,min(end,start-1)
        start=max(start,specified)
    if cs.get("entry_end"):
        end=min(end,entry_window_minute(cs["entry_end"]))
    return start,end


def norm_settings(inp, *, mapped_binding=None, source_interval=None):
    # A research draft may be evaluated only after its archive identity is
    # resolved again. Existing Paper/Live and option-backtest callers supply none.
    general = (inp or {}).get("general", {})
    if "mapped_series" in general and (mapped_binding is None or general["mapped_series"] != mapped_binding):
        raise ValueError("Use the bound mapped instrument for this strategy")
    base_tf = BASE_TF if source_interval is None else source_interval
    d = default_settings()
    st = {"general": deep_merge(d["general"], (inp or {}).get("general", {})),
          "ind": deep_merge(d["ind"], (inp or {}).get("ind", {}))}
    cases = (inp or {}).get("cases")
    if cases is None:
        cases = d["cases"]
    st["cases"] = []
    if not isinstance(cases,list) or any(not isinstance(c,dict) for c in cases):
        raise ValueError("Invalid strategy cases")
    for i, c in enumerate(cases):
        dc = default_case(i + 1)
        m = deep_merge({k: v for k, v in dc.items() if k not in ("entry", "exit")}, {k: v for k, v in c.items() if k not in ("entry", "exit")})
        for part in ("entry","exit"):
            supplied=c.get(part,dc[part])
            if not isinstance(supplied,list) or any(not isinstance(row,dict) for row in supplied):
                raise ValueError("Invalid condition list")
            m[part]=[deep_merge(slot(),row) for row in supplied]
            validate_condition_groups(m[part])
        # ---- Tier-3 লেগ: পুরনো Case-এ legs না থাকলে নিজে থেকে ১-লেগে মোড়ানো (অটো-মাইগ্রেশন) ----
        raw_legs = c.get("legs")
        if raw_legs is not None and (not isinstance(raw_legs,list) or any(not isinstance(lg,dict) for lg in raw_legs)):raise ValueError("Invalid strategy legs")
        if raw_legs and len(raw_legs) == 1 and any(k not in c for k in LEG_KEYS):
            lg1 = _norm_leg(raw_legs[0])            # শুধু legs দেওয়া একক-লেগ (যেমন LLM আউটপুট): লেগই প্রামাণিক
            for k in LEG_KEYS:
                m[k] = copy.deepcopy(lg1[k])
            m["legs"] = [lg1]
        elif raw_legs and len(raw_legs) > 1:
            m["legs"] = [_norm_leg(x) for x in raw_legs]
            m["action"], m["opt"] = m["legs"][0]["action"], m["legs"][0]["opt"]
        else:
            m["legs"] = [leg_from_case(m)]
        if len(m["legs"])==1:
            # New UI saves explicit case expiry; older imported leg-only
            # snapshots may already carry a non-near expiry. Preserve that
            # identity instead of silently converting it to nearest.
            if "exp" not in c and raw_legs and len(raw_legs)==1 and raw_legs[0].get("exp","near") not in ("near",0):
                m["exp"]=raw_legs[0]["exp"]
                if m["exp"]=="selected":m["expiry_date"]=raw_legs[0].get("expiry_date")
            if "exp" in m:
                normalize_expiry(m)
                if m["exp"]=="near":m.pop("exp",None)
            elif "expiry_date" in m:
                raise ValueError("Selected expiry mode required")
        if m.get("trigger") not in ("cond","time","both"):
            raise ValueError("Invalid case trigger")
        entry_window_minute(m["entry_time"])
        bk = deep_merge(dc["basket"], m.get("basket") or {})
        bk["mtm_sl"],bk["mtm_tp"]=(strategy_number(bk[k],k) for k in ("mtm_sl","mtm_tp"))
        bk["on_leg_sl"] = bk.get("on_leg_sl") if bk.get("on_leg_sl") in ("none", "cost", "exit_all") else "none"
        bk["reentry"]=strategy_number(bk["reentry"],"basket re-entry count",maximum=5,integer=True)
        if bk["reentry_mode"] not in ("asap","recost"):raise ValueError("Invalid basket re-entry mode")
        for k in ("lock_at","lock_to","trail_step","trail_lock"):
            bk[k]=strategy_number(bk[k],k)
        bk["adj_delta"]=strategy_number(bk["adj_delta"],"basket adjustment delta",maximum=1)
        bk["adj_ratio"]=max(1.1,strategy_number(bk["adj_ratio"],"basket adjustment ratio") or 2.0)
        bk["hedge_prem"]=strategy_number(bk["hedge_prem"],"hedge premium",minimum=.5)
        bk["adj_max"]=strategy_number(bk["adj_max"],"basket adjustment count",maximum=5,integer=True)
        bk["adjust"], bk["auto_hedge"] = bool(bk.get("adjust")), bool(bk.get("auto_hedge"))
        bk["adjust_search_steps"]=basket_search_steps(bk.get("adjust_search_steps",5))
        m["basket"] = bk
        st["cases"].append(m)
    G = st["general"]
    for k in ("tf", "lots", "max_trades", "min_dte", "split"):
        G[k]=strategy_number(G[k],k,minimum=1 if k in ("tf","lots") else 0,maximum=10000,integer=True)
    for k in ("capital", "day_loss", "day_profit", "brokerage", "slip", "charges_pct", "risk_pct"):
        G[k]=strategy_number(G[k],k,minimum=1 if k=="capital" else 0)
    G["max_lots"] = max(1, int(float(G.get("max_lots", 20) or 20)))
    G["max_dte"] = max(0, int(float(G.get("max_dte", 60) or 0)))
    G["dows"] = sorted({int(x) for x in (G.get("dows") or []) if 0 <= int(x) <= 4}) or [0, 1, 2, 3, 4]
    for k in ("ivp_min", "ivp_max", "gap_max", "margin_naked", "margin_hedged"):
        G[k] = float(G.get(k, 0) or 0)
    if G["ivp_max"] <= 0:
        G["ivp_max"] = 100.0
    G["delay"] = max(0, min(5, int(float(G.get("delay", 0) or 0))))
    if G.get("size_mode") not in ("fixed", "compound", "risk"):
        G["size_mode"] = "fixed"
    if type(base_tf) is not int or base_tf<1:raise ValueError("Invalid source candle interval")
    if G["chart"] not in ("spot","prem"):raise ValueError("Invalid strategy chart basis")
    secondary=G.get("secondary_index")
    if "secondary_index" in G and (not isinstance(secondary,str) or secondary not in SECONDARY_INDEX_CODES
            or G["chart"]!="spot" or mapped_binding is not None):
        raise ValueError("Secondary index requires an exact supported historical spot-index binding")
    if G["tf"] % base_tf != 0 or G["tf"] < base_tf:
        raise ValueError("চার্ট TF %d মিনিটের গুণিতক হতে হবে (ডেটার ক্যান্ডেল %d মিনিট)" % (base_tf, base_tf))
    for c in st["cases"]:
        for field in ("entry_start","entry_end"):
            if c[field]!="":entry_window_minute(c[field])
        start,end=case_entry_bounds(G,c)
        if c["on"] and start>end:
            raise ValueError("%s: Entry start must be at or before entry end inside the trading window" % c["name"])
        for lg in c["legs"]:
            if lg["action"] == "SELL" and lg["tp"].get("mode") == "pct":
                lg["tp"]["val"] = min(max(float(lg["tp"].get("val", 50) or 50), 0.05), 95.0)
        if len(c["legs"]) == 1 and c["action"] == "SELL" and c["tp"].get("mode") == "pct":
            c["tp"]["val"] = min(max(float(c["tp"].get("val", 50) or 50), 0.05), 95.0)
        if len(c["legs"]) == 1:
            sk=strategy_strike(c["strike"],default_case()["strike"],name=c["name"])
            c["strike"]=sk
            if c["action"] not in ("BUY","SELL") or c["opt"] not in ("CE","PE"):
                raise ValueError("Invalid option leg identity")
            if sk.get("mode")=="delta" and G["chart"]=="prem" and c["on"]:
                raise ValueError("Delta strike selection requires spot-signal mode")
            if sk.get("mode") in ("prem","delta"):
                sk["search_steps"]=basket_search_steps(sk.get("search_steps",45))
                target=float(sk["prem"] if sk["mode"]=="prem" else sk["delta"])
                if not math.isfinite(target) or target<=0 or (sk["mode"]=="delta" and target>1):
                    raise ValueError("Invalid dynamic strike target")
            c["legs"] = [leg_from_case(c)]
        c["tg"]=normalize_partial_targets(c["tg"],c["name"])
        if len(c["legs"])>1:
            for lg in c["legs"]:
                lg["tg"]=normalize_partial_targets(lg["tg"],c["name"])
        else:
            c["legs"]=[leg_from_case(c)]
        for part in ("entry", "exit"):
            for s in c[part]:
                if s["l"] not in SRC_IDS or s["l"] == "number":
                    raise ValueError("%s: বাম সোর্স ঠিক নেই (%s)" % (c["name"], s["l"]))
                if s["r"] not in SRC_IDS:
                    raise ValueError("%s: ডান সোর্স ঠিক নেই (%s)" % (c["name"], s["r"]))
                if s["op"] not in ("above","below","rising","falling","cross_above","cross_below"):
                    raise ValueError("Invalid condition operator")
                for k in ("ls","rs"):
                    v=float(s.get(k,0))
                    if not math.isfinite(v) or v<0 or int(v)!=v:
                        raise ValueError("Condition shift must be a nonnegative integer")
                    s[k]=int(v)
                s["mul"]=float(s["mul"])
                s["num"]=float(s["num"])
                if not all(math.isfinite(s[k]) for k in ("mul","num")):
                    raise ValueError("Condition values must be finite")
                for side in ("left","right"):
                    if side+"_formula" in s:
                        s[side+"_formula"]=condition_formula(s,side)
                referenced=set(slot_source_names(s,"left"))|set(slot_source_names(s,"right"))
                if referenced & SECONDARY_SOURCE_IDS and secondary is None:
                    raise ValueError("Secondary condition sources require a pinned secondary index")
    return st


