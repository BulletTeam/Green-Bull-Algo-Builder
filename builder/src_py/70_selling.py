# =====================================================================
#  অপশন সেলিং ল্যাব: Black-Scholes Greeks/IV, মাল্টি-লেগ বাস্কেট ইঞ্জিন, টেমপ্লেট, মার্জিন
# =====================================================================
_RF = 0.07


def _ncdf(x):
    x = np.asarray(x, float)
    t = 1.0 / (1.0 + 0.2316419 * np.abs(x))
    poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))))
    pdf = np.exp(-0.5 * x * x) / np.sqrt(2 * np.pi)
    # Evaluate the lower tail directly; subtracting a rounded CDF from 1
    # loses precision for deep out-of-the-money options.
    tail = pdf * poly
    return np.where(x >= 0, 1.0 - tail, tail)


def _npdf(x):
    return np.exp(-0.5 * np.asarray(x, float) ** 2) / np.sqrt(2 * np.pi)


def bs_price(S, K, T, sig, typ, r=_RF):
    S, K, T, sig = (np.asarray(a, float) for a in (S, K, T, sig))
    T = np.maximum(T, 1e-8)
    sig = np.maximum(sig, 1e-6)
    sq = sig * np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sig * sig) * T) / sq
    d2 = d1 - sq
    if typ == "CE":
        return S * _ncdf(d1) - K * np.exp(-r * T) * _ncdf(d2)
    return K * np.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1)


def bs_iv(price, S, K, T, typ, r=_RF):
    """ভেক্টরাইজড বাইসেকশন IV (বার্ষিক, দশমিকে, যেমন 0.14). অসম্ভব দাম হলে nan"""
    price, S, K, T = (np.asarray(a, float) for a in (price, S, K, T))
    price, S, K, T = np.broadcast_arrays(price, S, K, T)
    if typ not in ("CE","PE") or not math.isfinite(float(r)):
        raise ValueError("Invalid option type or risk-free rate")
    valid=np.isfinite(price)&np.isfinite(S)&np.isfinite(K)&np.isfinite(T)&(price>0)&(S>0)&(K>0)&(T>0)
    # Work only on positive finite model inputs. Invalid cells remain NaN.
    S=np.where(valid,S,1.0);K=np.where(valid,K,1.0);T=np.where(valid,T,1.0)
    price=np.where(valid,price,0.0)
    discounted=K*np.exp(-r*T)
    lower=np.maximum(S-discounted if typ=="CE" else discounted-S,0.0)
    upper=S if typ=="CE" else discounted
    valid=valid&(price>lower)&(price<upper)
    lo = np.full(price.shape, 0.005)
    hi = np.full(price.shape, 4.0)
    for _ in range(46):
        mid = 0.5 * (lo + hi)
        p = bs_price(S, K, T, mid, typ, r)
        up = p < price
        lo = np.where(up, mid, lo)
        hi = np.where(up, hi, mid)
    iv = 0.5 * (lo + hi)
    bad = (~valid) | (iv > 3.99) | (iv < 0.0051)
    return np.where(bad, np.nan, iv)


def bs_greeks(S, K, T, sig, typ, r=_RF):
    S, K, T, sig = (np.asarray(a, float) for a in (S, K, T, sig))
    T = np.maximum(T, 1e-8)
    sig = np.maximum(sig, 1e-6)
    sq = sig * np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sig * sig) * T) / sq
    d2 = d1 - sq
    pdf = _npdf(d1)
    delta = _ncdf(d1) if typ == "CE" else _ncdf(d1) - 1.0
    gamma = pdf / (S * sq)
    vega = S * pdf * np.sqrt(T) / 100.0                    # প্রতি ১ ভোল-পয়েন্টে
    th = -S * pdf * sig / (2 * np.sqrt(T))
    th = th - r * K * np.exp(-r * T) * _ncdf(d2) if typ == "CE" else th + r * K * np.exp(-r * T) * _ncdf(-d2)
    return dict(delta=delta, gamma=gamma, vega=vega, theta=th / 365.0)      # theta: প্রতি ক্যালেন্ডার-দিন


def _T_years(ex, t):
    return max(ex * 1440 + 930 - int(t), 1) / 525600.0


def sell_templates():
    S = lambda a, o, m, v, lots=1, sl=0, role="core", exp=0: {"act": a, "opt": o, "strike": {"mode": m, "val": v}, "lots": lots, "sl": sl, "tp": 0, "role": role, "exp": exp}
    return {
        "short_straddle": {"name": "Short Straddle", "view": "নিউট্রাল / রেঞ্জ", "desc": "ATM CE + ATM PE বিক্রি। সর্বোচ্চ থিটা, তাই লেগ-SL ও SL-to-Cost জরুরি।",
                           "legs": [S("SELL", "CE", "atm", 0, sl=30), S("SELL", "PE", "atm", 0, sl=30)]},
        "short_strangle": {"name": "Short Strangle", "view": "নিউট্রাল (চওড়া রেঞ্জ)", "desc": "OTM CE + OTM PE বিক্রি (≈0.20Δ)। উচ্চ Win-rate, চওড়া ব্রেকইভেন।",
                           "legs": [S("SELL", "CE", "delta", 0.20, sl=30), S("SELL", "PE", "delta", 0.20, sl=30)]},
        "iron_condor": {"name": "Iron Condor", "view": "সীমিত ঝুঁকি, নিউট্রাল", "desc": "Short Strangle + দূরের বাই CE/PE হেজ। সর্বোচ্চ লস নির্দিষ্ট, মার্জিন কম।",
                        "legs": [S("BUY", "CE", "prem", 10, role="hedge"), S("BUY", "PE", "prem", 10, role="hedge"), S("SELL", "CE", "delta", 0.20, sl=30), S("SELL", "PE", "delta", 0.20, sl=30)]},
        "iron_butterfly": {"name": "Iron Butterfly", "view": "টাইট রেঞ্জ / এক্সপায়ারি", "desc": "ATM Straddle বিক্রি + ±৪ স্ট্রাইকে বাই উইং।",
                           "legs": [S("BUY", "CE", "atm", 6, role="hedge"), S("BUY", "PE", "atm", 6, role="hedge"), S("SELL", "CE", "atm", 0, sl=30), S("SELL", "PE", "atm", 0, sl=30)]},
        "bull_put": {"name": "Bull Put Spread", "view": "মৃদু বুলিশ", "desc": "OTM PE বিক্রি + আরও দূরের PE কেনা (ক্রেডিট স্প্রেড)।",
                     "legs": [S("BUY", "PE", "atm", 6, role="hedge"), S("SELL", "PE", "atm", 2, sl=35)]},
        "bear_call": {"name": "Bear Call Spread", "view": "মৃদু বেয়ারিশ", "desc": "OTM CE বিক্রি + আরও দূরের CE কেনা (ক্রেডিট স্প্রেড)।",
                      "legs": [S("BUY", "CE", "atm", 6, role="hedge"), S("SELL", "CE", "atm", 2, sl=35)]},
        "ratio_spread": {"name": "Call Ratio Spread (1×2)", "view": "আংশিক বুলিশ", "desc": "১× ATM CE কেনা + ২× OTM CE বিক্রি। ওপরে অসীম ঝুঁকি — সতর্ক।",
                         "legs": [S("BUY", "CE", "atm", 0, 1, role="hedge"), S("SELL", "CE", "atm", 3, 2, sl=40)]},
        "jade_lizard": {"name": "Jade Lizard", "view": "আংশিক বুলিশ", "desc": "OTM PE বিক্রি + (OTM CE বিক্রি + আরও দূরের CE কেনা) বেয়ার কল স্প্রেড।",
                        "legs": [S("BUY", "CE", "atm", 8, role="hedge"), S("SELL", "CE", "atm", 3, sl=35), S("SELL", "PE", "atm", 3, sl=35)]},
        "calendar": {"name": "Calendar Spread (CE)", "view": "লো IV / সময়-ভিত্তিক", "desc": "কাছের এক্সপায়ারিতে ATM CE বিক্রি + পরের এক্সপায়ারিতে ATM CE কেনা (ইন্ট্রাডে)।",
                     "legs": [S("BUY", "CE", "atm", 0, role="hedge", exp=1), S("SELL", "CE", "atm", 0, sl=35)]},
    }


def sell_defaults():
    return {
        "name": "Short Straddle 09:20", "template": "short_straddle",
        "legs": copy.deepcopy(sell_templates()["short_straddle"]["legs"]),
        "entry": {"time": "09:20", "min_dte": 0, "max_dte": 7, "dows": [0, 1, 2, 3, 4], "ivp_min": 0, "ivp_max": 100, "gap_max": 0},
        "exit": {"time": "15:15", "basket_sl": 0, "basket_tp": 0, "lock_at": 0, "lock_to": 0, "trail_step": 0, "trail_lock": 0},
        "rules": {"sl_to_cost": True, "reentry_max": 0, "reentry_mode": "asap", "adjust": False, "adj_ratio": 2.0, "adj_delta": 0.0, "adj_max": 2,
                  "auto_hedge": False, "hedge_prem": 10, "adjust_search_steps":5},
        "size": {"mode": "fixed", "lots": 1, "risk_pct": 1.0, "max_lots":20},
        "margin": {"pct": 13.0, "hedge_benefit": 1.0},
        "general": {"capital": 500000, "from": "", "to": "", "slip": 0.5, "brokerage": 20, "charges_pct": 0.15, "split": 70},
    }


def sell_norm(raw):
    d = sell_defaults()
    raw = raw or {}
    for k in ("entry", "exit", "rules", "size", "margin", "general"):
        d[k].update(raw.get(k) or {})
    for k in ("name", "template"):
        if raw.get(k):
            d[k] = str(raw[k])
    if "legs" in raw:
        if not isinstance(raw["legs"],list) or not raw["legs"]:
            raise ValueError("Basket requires explicit nonempty legs")
        d["legs"] = []
        for lg in raw["legs"]:
            if not isinstance(lg,dict):
                raise ValueError("Invalid basket leg")
            s = lg.get("strike") or {}
            act,opt=str(lg.get("act","SELL")).upper(),str(lg.get("opt","CE")).upper()
            mode=s.get("mode","atm")
            value=float(s.get("val",0) or 0)
            lots,exp=lg.get("lots",1),lg.get("exp",0)
            if act not in ("BUY","SELL") or opt not in ("CE","PE") or mode not in ("atm","pts","prem","delta","fixed"):
                raise ValueError("Invalid basket action, option type or strike mode")
            if not math.isfinite(value) or (mode=="atm" and value!=int(value)) or (mode in ("prem","fixed") and value<=0) or (mode=="delta" and not 0<value<=1):
                raise ValueError("Invalid basket strike target")
            if type(lots) not in (int,float) or not math.isfinite(lots) or lots!=int(lots) or lots<1:
                raise ValueError("Invalid basket leg lots")
            if isinstance(exp,str):exp=exact_expiry_date(exp)
            elif type(exp) not in (int,float) or not math.isfinite(exp) or exp!=int(exp) or not 0<=exp<=1:
                raise ValueError("Unsupported basket expiry offset")
            else:exp=int(exp)
            if lg.get("role","core") not in ("core","hedge"):
                raise ValueError("Invalid basket leg role")
            d["legs"].append({"act":act,"opt":opt,
                              "strike":{"mode":mode,"val":value,"search_steps":basket_search_steps(s.get("search_steps",45))},
                              "lots":int(lots), "sl": float(lg.get("sl", 0) or 0), "tp": float(lg.get("tp", 0) or 0),
                              "sl_mode":lg.get("sl_mode","pct"),"tp_mode":lg.get("tp_mode","pct"),
                              "role":lg.get("role","core"),"exp":exp,
                              "be": lg.get("be"), "trail": lg.get("trail"),"tg":normalize_partial_targets(lg.get("tg"))})
    if not d["legs"]:
        raise ValueError("কমপক্ষে একটি লেগ দিন")
    for lg in d["legs"]:
        validate_basket_leg_controls(lg)
    for k in ("min_dte", "max_dte", "ivp_min", "ivp_max", "gap_max"):
        d["entry"][k] = float(d["entry"][k])
    for k in ("basket_sl", "basket_tp", "lock_at", "lock_to", "trail_step", "trail_lock"):
        d["exit"][k] = float(d["exit"][k] or 0)
    if d["rules"]["adjust"] or d["rules"]["auto_hedge"]:
        d["rules"]["adjust_search_steps"]=basket_search_steps(d["rules"]["adjust_search_steps"])
        if not math.isfinite(float(d["rules"]["hedge_prem"])) or float(d["rules"]["hedge_prem"])<=0:
            raise ValueError("Invalid hedge premium")
        if not math.isfinite(float(d["rules"]["adj_ratio"])) or not math.isfinite(float(d["rules"]["adj_delta"])):
            raise ValueError("Invalid basket adjustment threshold")
    if d["entry"].get("end_time"):
        entry_window_minute(d["entry"]["end_time"])
    if hm(d["entry"]["time"]) >= hm(d["exit"]["time"]):
        raise ValueError("এন্ট্রির সময় স্কোয়ার-অফের আগে হতে হবে")
    for k in ("capital", "slip", "brokerage", "charges_pct", "split"):
        d["general"][k] = float(d["general"][k])
    return d


def validate_basket_leg_controls(lg):
    """Validate explicit modes without changing legacy numeric %-only legs."""
    for name,modes in (("sl",("none","pct","pts")),("tp",("none","pct","pts","rr"))):
        mode=lg.get(name+"_mode","pct")
        value=float(lg.get(name,0) or 0)
        if mode not in modes or not math.isfinite(value) or value<0:
            raise ValueError("Invalid basket leg "+name)
    if lg.get("tp_mode")=="rr" and lg.get("tp",0)>0 and (lg.get("sl_mode")=="none" or lg.get("sl",0)<=0):
        raise ValueError("Basket RR target requires a positive initial stop")
    tr=lg.get("trail") or {};mode=tr.get("mode","none")
    if mode not in ("none","pct","step"):raise ValueError("Invalid basket trailing mode")
    if mode=="pct" and (not math.isfinite(float(tr.get("val",0))) or not 0<float(tr.get("val",0))<100
                         or not math.isfinite(float(tr.get("act",0))) or float(tr.get("act",0))<0):
        raise ValueError("Invalid basket percentage trailing")
    if mode=="step":
        trig=float(tr.get("trig",0));move=float(tr.get("move",0))
        if tr.get("unit","pct") not in ("pct","pts") or not math.isfinite(trig) or not math.isfinite(move) or not 0<move<=trig:
            raise ValueError("Basket step trailing requires 0 < move <= trigger")


def _bar_at(ct, t):
    """(o,h,l,c) বা None — ঠিক t সময়ের বার"""
    tt = ct[0]
    j = int(np.searchsorted(tt, t))
    if j < len(tt) and tt[j] == t:
        o,h,l,c=(float(ct[k][j]) for k in (1,2,3,4))
        if all(math.isfinite(v) and v>0 for v in (o,h,l,c)) and h>=max(o,c) and l<=min(o,c):
            return o,h,l,c
    return None


def _spot_at(D, t):
    """Exact open, or bounded same-session preceding close in research only."""
    i=int(np.searchsorted(D.t,t,"right"))-1
    if i<0 or int(D.t[i])//1440!=int(t)//1440:
        return None
    age=int(t)-int(D.t[i])
    if age>10 or (age and getattr(D,"_strict_paper",False)):
        return None
    price=float(D.o[i] if age==0 else D.c[i])
    return price if math.isfinite(price) and price>0 else None


def _find_ct(D, ex, typ, stk, te):
    ct = D.opt.get((ex, typ, float(stk)))
    if ct is None:
        return None
    j = int(np.searchsorted(ct[0], te))
    # A next available candle is not a fill at the requested timestamp.
    # Keep historical and bound basket execution on the same exact grid.
    if j >= len(ct[0]) or int(ct[0][j])!=int(te):
        return None
    price=float(ct[1][j])
    if not math.isfinite(price) or price<=0:
        return None
    return ct, j


def basket_search_steps(value):
    if (type(value) not in (int,float) or not math.isfinite(value)
            or value!=int(value) or not 0<=value<=45):
        raise ValueError("Basket strike search steps must be an integer from 0 to 45")
    return int(value)


def basket_strike_window(strikes, spot, steps):
    steps=basket_search_steps(steps)
    if not len(strikes):return strikes
    atm=int(np.argmin(np.abs(np.asarray(strikes)-spot)))
    return strikes[max(0,atm-steps):atm+steps+1]


def exact_fixed_strike(grid,target):
    """Absolute strike identity; never round or fall back to nearest ATM."""
    if not any(float(x)==float(target) for x in grid):
        raise ValueError("Fixed strike unavailable in selected expiry/option side: %s" % target)
    return float(target)


def _pick_strike(D, ex, typ, spec, te, spot, avoid_beyond=None):
    mode, val = spec["mode"], float(spec["val"])
    # Bound baskets resolve all strike modes against the actual catalog.
    # Historical datasets use their stored strike grid.
    grid=getattr(D,"_basket_catalog_strikes",{})
    strict_catalog=bool(getattr(D,"_strict_paper",False) and (ex,typ) in grid)
    stk=grid.get((ex,typ),D.strikes.get((ex,typ)))
    if mode == "fixed":
        return exact_fixed_strike(stk if stk is not None else [],val)
    if stk is None or not len(stk):
        return None
    atm = int(np.argmin(np.abs(stk - spot)))
    if mode == "atm":
        k = atm + (int(val) if typ == "CE" else -int(val))
        return float(stk[k]) if 0 <= k < len(stk) else None
    if mode == "pts":
        tgt = float(stk[atm]) + (val if typ == "CE" else -val)
        return float(stk[int(np.argmin(np.abs(stk - tgt)))])
    cand = []
    T = _T_years(ex, te)
    for s_ in basket_strike_window(stk,spot,spec.get("search_steps",45)):
        r = _find_ct(D, ex, typ, s_, te)
        # Selection may only use a candle at or before entry time (never a future
        # one). Strict Paper/Live needs the exact candle; historical datasets with
        # a coarser grid use the latest candle at/before entry (max 10 minutes
        # stale) so liquidity gaps never silently remove every trade candidate.
        if getattr(D,"_strict_paper",False):
            if r is not None and r[0][0][r[1]]!=te:
                r = None
        else:
            r = None
            ct_ = D.opt.get((ex, typ, float(s_)))
            if ct_ is not None:
                j_ = int(np.searchsorted(ct_[0], te, side="right")) - 1
                if j_ >= 0 and int(ct_[0][j_])//1440==int(te)//1440 and te-int(ct_[0][j_])<=10:
                    r = (ct_, j_)
        if r is None:
            if strict_catalog:
                raise ValueError("Incomplete dynamic strike candidate window")
            continue
        pr = float(r[0][1][r[1]])
        if not math.isfinite(pr) or pr<=0:
            if strict_catalog:
                raise ValueError("Invalid dynamic strike candidate premium")
            continue
        cand.append((float(s_), pr))
    if not cand:
        return None
    if mode == "prem":
        return min(cand, key=lambda x: abs(x[1] - val))[0]
    # delta
    ks = np.array([c[0] for c in cand])
    ps = np.array([c[1] for c in cand])
    iv = bs_iv(ps, spot, ks, T, typ)
    dl = np.abs(bs_greeks(spot, ks, T, np.where(np.isfinite(iv), iv, 0.2), typ)["delta"])
    valid=np.isfinite(iv)&np.isfinite(dl)
    if not np.any(valid):
        if strict_catalog:raise ValueError("No valid implied volatility for delta selection")
        return None
    return float(ks[valid][int(np.argmin(np.abs(dl[valid]-val)))])


def sell_margin(legs, spot, cfg, lot):
    """আনুমানিক মার্জিন: নেকেড সেলিং = pct% × নোশনাল; হেজড হলে স্প্রেডের সর্বোচ্চ-লসে সীমাবদ্ধ।"""
    pct = float(cfg["margin"]["pct"]) / 100.0
    side = {}
    for lg in legs:
        q = lg["qty"] * (1 if lg["act"] == "BUY" else -1)
        side.setdefault(lg["opt"], []).append((lg["strike"], q, lg["entry"]))
    m = {}
    prem = 0.0
    for typ, ls in side.items():
        shorts = [(s, -q) for s, q, e in ls if q < 0]
        longs = [(s, q) for s, q, e in ls if q > 0]
        sq = sum(q for s, q in shorts)
        if sq <= 0:
            continue
        naked = pct * spot * sq
        lq = sum(q for s, q in longs)
        if lq >= sq and longs:
            # প্রতিটি শর্টের সাথে সবচেয়ে কাছের লং জোড়া; সর্বোচ্চ লস = Σ |স্ট্রাইক-ব্যবধান| × qty
            width = 0.0
            lst = sorted(longs)
            rem = [list(x) for x in lst]
            for s, q in sorted(shorts):
                need = q
                for r_ in sorted(rem, key=lambda z: abs(z[0] - s)):
                    take = min(need, r_[1])
                    if take > 0:
                        # CE: লং স্ট্রাইক ওপরে থাকলে সীমিত ঝুঁকি; নিচে থাকলে (ITM-বাই) ঝুঁকি নেই
                        w = (r_[0] - s) if typ == "CE" else (s - r_[0])
                        width += max(w, 0.0) * take
                        r_[1] -= take
                        need -= take
                    if need <= 0:
                        break
                if need > 0:
                    width += pct * spot * need
            m[typ] = min(naked, width + 0.01 * spot * sq) * float(cfg["margin"].get("hedge_benefit", 1.0))
        else:
            m[typ] = naked
    if not m:
        return 0.0
    v = sorted(m.values(), reverse=True)
    return float(v[0] + (0.3 * v[1] if len(v) > 1 else 0.0))


def basket_exact_candidates(D,ex,typ,t,spot,steps,eligible=lambda strike:True):
    """Same bounded catalogue window for history and strict Paper feed.
    Compare exact opens only; never substitute a later candle.
    """
    grid=getattr(D,"_basket_catalog_strikes",{})
    strict=bool(getattr(D,"_strict_paper",False))
    strikes=grid.get((ex,typ),D.strikes.get((ex,typ)))
    if strikes is None or not len(strikes):return []
    result=[]
    for strike in basket_strike_window(strikes,spot,steps):
        strike=float(strike)
        if not eligible(strike):continue
        found=_find_ct(D,ex,typ,strike,t)
        if found is None or int(found[0][0][found[1]])!=t:
            if strict:raise ValueError("Incomplete basket adjustment candidate window")
            continue
        price=float(found[0][1][found[1]])
        if not math.isfinite(price) or price<=0:
            if strict:raise ValueError("Invalid basket adjustment candidate premium")
            continue
        result.append((strike,found,price))
    return result


def basket_roll_choice(candidates,target):
    """Nearest premium in the exact candidate window; lower strike wins ties."""
    return min(candidates,key=lambda x:(abs(x[2]-target),x[0])) if candidates else None


def _sell_day_setup(D, cfg, d, ex, te, auto_hedge=True):
    """এন্ট্রি-মুহূর্তে লেগগুলো বেছে নেয়। ফেরত: (legs, spot) বা (None, কারণ)"""
    spot = _spot_at(D, te)
    if spot is None:
        return None, "স্পট বার নেই"
    exps = D.expiries
    k0 = bisect.bisect_left(exps, ex)
    out = []
    core_short = []
    for lg in cfg["legs"]:
        role=lg["exp"]
        if isinstance(role,str):
            e2=case_expiry_for_day(D,ex,d,role)
            if e2 is None:return None,"Selected expiry session coverage unavailable: "+role
        else:
            k = k0 + int(role)
            if k >= len(exps):
                return None, "পরের এক্সপায়ারি নেই"
            e2 = exps[k]
        if e2 < d:
            return None,"Expiry precedes entry session"
        stk = _pick_strike(D, e2, lg["opt"], lg["strike"], te, spot)
        if stk is None:
            return None, "স্ট্রাইক পাওয়া যায়নি"
        r = _find_ct(D, e2, lg["opt"], stk, te)
        if r is None:
            return None, "কন্ট্র্যাক্টে বার নেই"
        out.append({"act": lg["act"], "opt": lg["opt"], "strike": float(stk), "ex": e2, "lots": lg["lots"], "sl": lg["sl"], "tp": lg["tp"],
                    "sl_mode":lg.get("sl_mode","pct"),"tp_mode":lg.get("tp_mode","pct"),"role": lg["role"], "ct": r[0],
                    "j0": r[1], "spec": lg["strike"], "be": lg.get("be"), "trail": lg.get("trail"),"tg":lg.get("tg")})
    rules = cfg["rules"]
    if rules.get("auto_hedge"):
        # Separate expiry/option sides; a different expiry or insufficient
        # long quantity cannot satisfy the requested protective wing.
        groups=sorted({(x["ex"],x["opt"]) for x in out if x["act"]=="SELL"})
        for expiry,typ in groups:
            sh=[x for x in out if x["act"]=="SELL" and (x["ex"],x["opt"])==(expiry,typ)]
            far=(max if typ=="CE" else min)(x["strike"] for x in sh)
            protective=lambda strike:strike>far if typ=="CE" else strike<far
            lo=[x for x in out if x["act"]=="BUY" and (x["ex"],x["opt"])==(expiry,typ) and protective(x["strike"])]
            # Only grant coverage for the exact contract lot metadata when
            # available. Never assume cross-expiry or fractional lot credit.
            def contract_lot(x):
                key=(x["ex"],x["opt"],float(x["strike"]))
                lot=getattr(D,"opt_contract_lot",{}).get(key)
                if getattr(D,"_strict_paper",False) and not lot:
                    raise ValueError("Exact auto-hedge contract lot unavailable")
                if lot is None:lot=D.exp_lot.get(x["ex"])
                if lot is None or not math.isfinite(lot) or lot<=0 or int(lot)!=lot:
                    raise ValueError("Auto-hedge lot metadata unavailable")
                return int(lot)
            need=sum(x["lots"]*contract_lot(x) for x in sh)-sum(x["lots"]*contract_lot(x) for x in lo)
            if need<=0:continue
            cand=basket_exact_candidates(D,expiry,typ,te,spot,rules["adjust_search_steps"],protective)
            if not cand:return None,"Auto hedge unavailable in selected strike window"
            strike,found,price=min(cand,key=lambda x:(abs(x[2]-float(rules["hedge_prem"])),x[0]))
            lot=contract_lot(dict(ex=expiry,opt=typ,strike=strike))
            out.append(dict(act="BUY",opt=typ,strike=strike,ex=expiry,lots=(need+lot-1)//lot,
                sl=0,tp=0,role="hedge",ct=found[0],j0=found[1],
                spec={"mode":"prem","val":float(rules["hedge_prem"])}))
    out.sort(key=lambda x: 0 if x["act"] == "BUY" else 1)       # হেজ আগে
    return out, spot


def unified_to_sell_cfg(st, cs):
    """একীভূত Case(legs[]) → সেলিং-ইঞ্জিনের কনফিগ"""
    G = st["general"]
    legs = []
    for lg in cs["legs"]:
        sk = lg["strike"]
        spec = {"mode": "atm", "val": sk["off"]} if sk["mode"] == "offset" else {"mode":sk["mode"],"val":sk[sk["mode"]]}
        if sk["mode"] in ("prem","delta"):
            spec["search_steps"]=basket_search_steps(sk.get("search_steps",45))
        sm,tm=lg["sl"]["mode"],lg["tp"]["mode"]
        sl = float(lg["sl"]["val"]) if sm!="none" else 0.0
        tp = float(lg["tp"]["val"]) if tm!="none" else 0.0
        if lg["action"] == "SELL" and tm=="pct" and tp > 0:
            tp = min(max(tp, 0.05), 95.0)
        legs.append({"act": lg["action"], "opt": lg["opt"], "strike": spec, "lots": lg["lots"], "sl": sl, "tp": tp,
                     "sl_mode":sm,"tp_mode":tm,
                     "role": "core" if lg["role"] == "main" else "hedge", "exp": expiry_role(lg) if lg["exp"]=="selected" else 1 if lg["exp"] == "next" else 0,
                     "be": lg["be"] if lg["be"].get("on") else None, "trail": lg["trail"] if lg["trail"].get("mode") != "none" else None,
                     "tg":lg.get("tg")})
    bk = cs["basket"]

    def _bk(k, d):
        try:
            v = bk.get(k, d)
            return d if v is None else (type(d)(v) if not isinstance(d, bool) else v)
        except (TypeError, ValueError):
            return d
    return {"name": cs["name"], "template": cs["name"], "legs": legs,
            "entry": {"time": G["win_from"], "end_time": hm_str(case_entry_bounds(G,cs)[1]) if cs.get("entry_end") else "", "min_dte": G["min_dte"], "max_dte": G["max_dte"], "dows": G["dows"], "ivp_min": G["ivp_min"], "ivp_max": G["ivp_max"], "gap_max": G["gap_max"], **({"skip_expiry_day":True} if G.get("skip_expiry_day") else {})},
            "exit": {"time": G["sqoff"], "basket_sl": bk["mtm_sl"], "basket_tp": bk["mtm_tp"], "lock_at": _bk("lock_at", 0), "lock_to": _bk("lock_to", 0),
                     "trail_step": _bk("trail_step", 0), "trail_lock": _bk("trail_lock", 0)},
            "rules": {"sl_to_cost": bk["on_leg_sl"] == "cost", "exit_all_on_sl": bk["on_leg_sl"] == "exit_all", "reentry_max": bk["reentry"], "reentry_mode": bk.get("reentry_mode","asap"),
                      "adjust": bool(_bk("adjust", False)), "adj_ratio": _bk("adj_ratio", 2.0), "adj_delta": _bk("adj_delta", 0.0), "adj_max": int(_bk("adj_max", 2)),
                      "auto_hedge": bool(_bk("auto_hedge", False)), "hedge_prem": _bk("hedge_prem", 10),
                      "adjust_search_steps":basket_search_steps(bk.get("adjust_search_steps",5))},
            "size": {"mode": G["size_mode"] if len(cs["legs"])>1 else "fixed", "lots": G["lots"], "risk_pct": G["risk_pct"], "max_lots":G["max_lots"]},
            "margin": {"pct": 13.0, "hedge_benefit": 1.0, "flat_naked": G["margin_naked"], "flat_hedged": G["margin_hedged"]},
            "general": {"capital": G["capital"], "from": G["from"], "to": G["to"], "slip": G["slip"], "brokerage": G["brokerage"], "charges_pct": G["charges_pct"], "split": G["split"]}}


def _iv_hist_all(D, te_m, min_dte=0):
    """প্রতিটি ট্রেডিং-দিনের (এন্ট্রি-ফিল্টারে বাদ পড়া দিনসহ) এন্ট্রি-সময়ের ATM IV — IVP-র ৬০-দিনের লুকব্যাকের জন্য।
    ক্যাশ: D._ivh[(te_m, min_dte)]। শুধু d-র নিজের ও আগের বার ব্যবহৃত, তাই লিকেজ নেই।"""
    ck = (int(te_m), int(min_dte))
    cache = D.__dict__.setdefault("_ivh", {})
    if ck in cache:
        return cache[ck]
    ivh = {}
    for d in D.du.tolist():
        d = int(d)
        k = bisect.bisect_left(D.expiries, d + int(min_dte))
        if k >= len(D.expiries):
            continue
        ex = D.expiries[k]
        te = d * 1440 + int(te_m)
        spot = _spot_at(D, te)
        stk = D.strikes.get((ex, "CE"))
        if spot is None or stk is None or not len(stk):
            continue
        s_ = float(stk[int(np.argmin(np.abs(stk - spot)))])
        r = _find_ct(D, ex, "CE", s_, te)
        rp = _find_ct(D, ex, "PE", s_, te)
        if r is None:
            continue
        T = _T_years(ex, te)
        v = bs_iv(float(r[0][1][r[1]]), spot, s_, T, "CE")
        if rp is not None:
            v2 = bs_iv(float(rp[0][1][rp[1]]), spot, s_, T, "PE")
            v = np.nanmean([v, v2]) if np.isfinite(v2) or np.isfinite(v) else v
        if np.isfinite(v):
            ivh[d] = float(v)
    cache[ck] = ivh
    return ivh


def day_filters(D, eligible, G, te_m):
    """IVP ও গ্যাপ ফিল্টার (একক-লেগ পথের জন্য)। ফেরত: অনুমোদিত দিনের সেট ও বাদের কারণ"""
    ok, skipped = set(), {}
    need_iv = G["ivp_min"] > 0 or G["ivp_max"] < 100
    ivh = _iv_hist_all(D, te_m, G.get("min_dte", 0)) if need_iv else {}
    ivd = sorted(ivh)
    for d, ex in eligible:
        if need_iv:
            iv_now = ivh.get(d)
            past = [ivh[x] for x in ivd if x < d][-60:]
            ivp = None
            if iv_now is not None and len(past) >= 10:
                ivp = 100.0 * sum(1 for x in past if x <= iv_now) / len(past)
            if ivp is None or ivp < G["ivp_min"] or ivp > G["ivp_max"]:
                skipped["IV ফিল্টার"] = skipped.get("IV ফিল্টার", 0) + 1
                continue
        if G["gap_max"] > 0:
            exceeds=observed_session_gap_exceeds(D,d,G["gap_max"])
            reason=("Exact session gap unavailable" if exceeds is None else "গ্যাপ ফিল্টার" if exceeds else None)
            if reason is not None:
                skipped[reason]=skipped.get(reason,0)+1
                continue
        ok.add(d)
    return ok, skipped


def basket_open_leg(lg,raw_e,qty,lot_size,minute,slip,re_left):
    """Initialize each new basket entry from its own fill and whole lots.

    Re-entry uses the original configured lot ratio, not the old remaining
    runner quantity. Never carry a closed leg's partial fills or trailing
    extremes into a new trade. Preserve the original recost reference.
    """
    side=-1 if lg["act"]=="SELL" else 1
    leg=dict(lg,side=side,lot_size=int(lot_size),qty=int(qty),entry_raw=raw_e,
             entry=raw_e+side*slip,open=True,exit=None,exit_raw=None,t_in=int(minute),
             t_out=None,why=None,last=raw_e,sl_px=None,tp_px=None,
             orig=lg.get("orig",raw_e),re_left=int(re_left),best=raw_e,
             model_leg_parent_index=None,model_leg_transition="initial")
    for key in ("partial_plan","partial_records","remaining_qty","exit_is_mark","reent","adj"):
        leg.pop(key,None)
    sm,tm=leg.get("sl_mode","pct"),leg.get("tp_mode","pct")
    if leg["sl"]>0 and sm!="none":
        distance=raw_e*leg["sl"]/100.0 if sm=="pct" else leg["sl"]
        leg["sl_px"]=max(raw_e-side*distance,.05)
    leg["initial_sl"]=leg["sl_px"]
    if leg["tp"]>0 and tm!="none":
        if tm=="pct":distance=raw_e*leg["tp"]/100.0
        elif tm=="pts":distance=leg["tp"]
        else:distance=abs(raw_e-leg["initial_sl"])*leg["tp"]
        leg["tp_px"]=max(raw_e+side*distance,.05)
    if (leg.get("tg") or {}).get("on"):
        leg["partial_plan"]=partial_target_plan(leg["tg"],leg["qty"]//leg["lot_size"],
                                                raw_e,side,leg["sl_px"],leg["tp_px"])
        leg["partial_records"]=[]
        leg["remaining_qty"]=leg["qty"]
    return leg


def basket_reentry_allowed(mode,action,opening,cost):
    """Shared ASAP/recost entry decision; only the observed open is used."""
    return mode=="asap" or (mode=="recost" and
        (opening<=cost if action=="SELL" else opening>=cost))


def basket_leg_signal(x,bar):
    """Shared SL-first basket leg and whole-lot target decisions."""
    o_,h_,l_,c_=bar
    hit = None
    if x["act"] == "SELL":
        if x["sl_px"] is not None and h_ >= x["sl_px"]:
            hit = ("SL", max(x["sl_px"], o_))
        elif x["tp_px"] is not None and l_ <= x["tp_px"]:
            hit = ("TP", min(x["tp_px"], o_))
    else:
        if x["sl_px"] is not None and l_ <= x["sl_px"]:
            hit = ("SL", min(x["sl_px"], o_))
        elif x["tp_px"] is not None and h_ >= x["tp_px"]:
            hit = ("TP", max(x["tp_px"], o_))
    targets=[]
    if "partial_plan" in x and (hit is None or (hit[0]=="TP" and hit[1]==x["tp_px"])):
        for p,n,tag in x["partial_plan"][len(x["partial_records"]):]:
            if (h_>=p if x["side"]==1 else l_<=p):
                targets.append((p,n,tag))
            else:break
    return hit,targets


def basket_apply_target_stop(x,p,tag):
    """Advance stop only after a completed booking; effective next candle."""
    tg=x["tg"];action=tg["a1"] if tag=="T1" else tg["a2"]
    mode=action["mode"];level=None
    if mode=="be":level=x["entry_raw"]
    elif mode=="lock":level=x["entry_raw"]*(1+x["side"]*action["val"]/100)
    elif mode=="t1":level=x["partial_plan"][0][0]
    if level is not None and level>0:
        old=x["sl_px"]
        x["sl_px"]=level if old is None else (max(old,level) if x["side"]==1 else min(old,level))


def basket_update_leg_trailing(x,bar):
    """Shared basket break-even and trailing transition."""
    o_,h_,l_,c_=bar
    e0 = x["entry_raw"]
    if x["act"] == "SELL":
        x["best"] = min(x.get("best", e0), l_)
        fav = (e0 - x["best"]) / e0 * 100.0
    else:
        x["best"] = max(x.get("best", e0), h_)
        fav = (x["best"] - e0) / e0 * 100.0
    be_, tr_ = x.get("be") or {}, x.get("trail") or {}
    if be_.get("on") and fav >= float(be_.get("val", 0) or 0):
        x["sl_px"] = e0 if x["sl_px"] is None else (min(x["sl_px"], e0) if x["act"] == "SELL" else max(x["sl_px"], e0))
    if tr_.get("mode") == "pct" and float(tr_.get("val", 0) or 0) > 0 and fav >= float(tr_.get("act", 0) or 0):
        dist = float(tr_["val"]) / 100.0
        if x["act"] == "SELL":
            ns = x["best"] * (1 + dist)
            x["sl_px"] = ns if x["sl_px"] is None else min(x["sl_px"], ns)
        else:
            ns = max(x["best"] * (1 - dist), 0.05)
            x["sl_px"] = ns if x["sl_px"] is None else max(x["sl_px"], ns)
    if tr_.get("mode")=="step":
        scale=1.0 if tr_.get("unit","pct")=="pts" else e0/100.0
        trigger=float(tr_["trig"])*scale
        move=float(tr_["move"])*scale
        steps=int(abs(x["best"]-e0)//trigger)
        if steps>=1:
            base=x["initial_sl"] if x["initial_sl"] is not None else e0
            ns=max(.05,base+x["side"]*steps*move)
            old=x["sl_px"]
            x["sl_px"]=ns if old is None else (max(old,ns) if x["side"]==1 else min(old,ns))


def basket_size_multiplier(cfg,prior_realized=0):
    """Whole-basket units using configured capital and closed case P&L.

    The risk budget scales the configured gross basket stop, not broker margin
    or guaranteed worst-case loss. Gaps, leg sequencing and fees can exceed it.
    Each case is independently sized, not a portfolio-level capital allocator.
    """
    from decimal import Decimal,InvalidOperation
    def number(value):
        try:v=Decimal(str(value))
        except InvalidOperation:raise ValueError("Invalid basket sizing number") from None
        if not v.is_finite():raise ValueError("Invalid basket sizing number")
        return v
    size=cfg["size"];mode=size["mode"]
    lots=number(size["lots"])
    if lots<=0 or lots!=int(lots):raise ValueError("Basket lots must be positive whole units")
    if mode=="fixed":return int(lots)
    if mode not in ("compound","risk"):raise ValueError("Unsupported basket sizing mode")
    capital=number(cfg["general"]["capital"])
    maximum=number(size["max_lots"])
    if capital<=0 or maximum<=0 or maximum!=int(maximum):
        raise ValueError("Invalid basket capital or maximum units")
    equity=capital+number(prior_realized)
    if mode=="risk":
        stop=number(cfg["exit"]["basket_sl"]);risk=number(size["risk_pct"])
        if stop<=0 or not 0<risk<=100:
            raise ValueError("Risk basket sizing requires positive basket SL and risk percentage")
        units=int(max(equity,0)*risk/100//stop)
    else:
        units=int(lots*max(equity,0)//capital)
    return min(int(maximum),units)


def basket_signal_exit_reason(reason,minute,entry,signal_minutes):
    if reason is None and signal_minutes and minute>entry and minute in signal_minutes:
        return "Signal Exit"
    return reason


def basket_adjustment_trigger(open_l,R,lot,mult,t,spot_close,*,require_delta=False):
    """Shared roll trigger; uses completed marks, never a fill or order price."""
    sh=[x for x in open_l if x["act"]=="SELL" and x["role"]=="core"]
    ce=[x for x in sh if x["opt"]=="CE"]
    pe=[x for x in sh if x["opt"]=="PE"]
    if not ce or not pe:return None
    pc,pp=ce[0]["last"],pe[0]["last"]
    trig=R["adj_ratio"]>1 and (pc>=R["adj_ratio"]*pp or pp>=R["adj_ratio"]*pc)
    if R["adj_delta"]>0 and not trig:
        sp_=spot_close()
        nd=0.;valid=sp_ is not None and sp_>0
        if valid:
            for x in open_l:
                T=_T_years(x["ex"],t)
                iv=bs_iv(x["last"],sp_,x["strike"],T,x["opt"])
                if not np.isfinite(iv):
                    valid=False;break
                nd+=float(bs_greeks(sp_,x["strike"],T,iv,x["opt"])["delta"])*x["side"]*x.get("remaining_qty",x["qty"])/lot/max(mult,1)
        if require_delta and not valid:raise ValueError("Adjustment delta evidence unavailable")
        trig=valid and abs(nd)>R["adj_delta"]
    return (ce[0] if pc<pp else pe[0],max(pc,pp),t) if trig else None


def basket_mtm_exit_reason(mtm, peak, sl_b, tp_b, lock_at, lock_to, tr_step, tr_lock):
    """Shared basket gross P&L threshold decision, independent of fill source."""
    if sl_b > 0 and mtm <= -sl_b:
        return "Basket SL"
    if tp_b > 0 and mtm >= tp_b:
        return "Basket TP"
    lk = None
    if lock_at > 0 and peak >= lock_at:
        lk = lock_to
        if tr_step > 0 and tr_lock > 0:
            lk = lock_to + int((peak - lock_at) // tr_step) * tr_lock
    if lk is not None and mtm <= lk:
        return "Lock/Trail Profit"
    return None


def sell_backtest(D, raw, progress=None, only_day=None, etimes=None, xset=None, time_stop=0, now=None, *, prior_realized=0,trades_only=False):
    cfg = sell_norm(raw)
    G = cfg["general"]
    E, X, R = cfg["entry"], cfg["exit"], cfg["rules"]
    # Validate before signal/data filtering, even if there are no trades.
    basket_size_multiplier(cfg,prior_realized)
    # Reuse exact settled model cents for deterministic whole-basket units.
    realized=model_realized_amount(prior_realized)
    te_m, sq_m = hm(E["time"]), hm(X["time"])
    slip, brk, chg = G["slip"], G["brokerage"], G["charges_pct"]
    d_from = day_int(G["from"]) if G["from"] else -10 ** 9
    d_to = day_int(G["to"]) if G["to"] else 10 ** 9
    exps = D.expiries
    eligible = []
    for d in D.du[np.searchsorted(D.du,d_from,"left"):np.searchsorted(D.du,d_to,"right")].tolist():
        if ((d + 3) % 7) not in [int(x) for x in E["dows"]]:
            continue
        k = bisect.bisect_left(exps, d + int(E["min_dte"]))
        if k >= len(exps):
            continue
        ex = exps[k]
        if ex - d > E["max_dte"]:
            continue
        lo, hi = D.exp_range[ex]
        if (lo <= d * 1440 + 1439 and hi >= d * 1440) or any(
                isinstance(lg["exp"],str) and case_expiry_for_day(D,ex,d,lg["exp"]) is not None for lg in cfg["legs"]):
            eligible.append((d, ex))
    if only_day is not None:
        eligible = [x for x in eligible if x[0] == only_day]
    if etimes is not None:
        eligible = [x for x in eligible if x[0] in etimes]
    # IV ইতিহাস (IVP ফিল্টার ও রিপোর্টের জন্য): সব ট্রেডিং-দিনে এন্ট্রি-সময়ের ATM IV (ফিল্টারে বাদ পড়া দিনসহ)
    ivh = _iv_hist_all(D, te_m, E["min_dte"])
    ivd = sorted(ivh)
    trades = []
    skipped = {}
    sk = lambda w: skipped.__setitem__(w, skipped.get(w, 0) + 1)
    total = max(len(eligible), 1)
    prev_close = {}
    for di, (d, ex) in enumerate(eligible):
        if progress and di % 10 == 0:
            progress(di / total)
        te = int(etimes[d]) if etimes is not None else d * 1440 + te_m
        sqt = d * 1440 + sq_m
        entry_deadline=d*1440+entry_window_minute(E["end_time"]) if E.get("end_time") else sqt
        if E.get("end_time") and te>entry_deadline:continue
        if te>=sqt:
            sk("Basket entry is not before square-off")
            continue
        if time_stop and time_stop > 0:
            sqt = min(sqt, te + int(time_stop))
        strict=bool(getattr(D,"_strict_paper",False))
        if now is not None and (te>now or (strict and te>=now)):
            continue
        # IV-ফিল্টার
        iv_now = ivh.get(d)
        ivp = None
        if iv_now is not None:
            past = [ivh[x] for x in ivd if x < d][-60:]
            if len(past) >= 10:
                ivp = 100.0 * sum(1 for x in past if x <= iv_now) / len(past)
        if (E["ivp_min"] > 0 or E["ivp_max"] < 100) and (ivp is None or ivp < E["ivp_min"] or ivp > E["ivp_max"]):
            sk("IV ফিল্টার")
            continue
        if E["gap_max"] > 0:
            exceeds=observed_session_gap_exceeds(D,d,E["gap_max"])
            if exceeds is None:
                sk("Exact session gap unavailable")
                continue
            if exceeds:
                sk("গ্যাপ ফিল্টার")
                continue
        legs0, spot = _sell_day_setup(D, cfg, d, ex, te)
        if legs0 is None:
            sk(spot)
            continue
        if E.get("skip_expiry_day") and any(lg["ex"]==d for lg in legs0):
            sk("Basket selected leg expires on entry session")
            continue
        lot = D.exp_lot.get(ex)
        if lot is None:
            # Margin helpers may use the base expiry lot; don't invent it.
            sk("Basket expiry lot metadata unavailable")
            continue
        if not math.isfinite(lot) or lot<=0 or int(lot)!=lot:
            sk("Invalid basket expiry lot metadata")
            continue
        lot=int(lot)
        # Whole basket ratios are frozen at entry; only prior closed case
        # returns can change the next basket's size.
        mult=basket_size_multiplier(cfg,realized)
        if mult==0:
            sk("Basket sizing budget below one unit")
            continue
        legs = []
        later_expiry=any(lg["ex"]!=ex for lg in legs0)
        for i, lg in enumerate(legs0):
            side = -1 if lg["act"] == "SELL" else 1
            raw_e = float(lg["ct"][1][lg["j0"]])
            key=(lg["ex"],lg["opt"],float(lg["strike"]))
            exact=getattr(D,"opt_contract_lot",{}).get(key)
            if strict and (later_expiry or R["auto_hedge"] or R["adjust"]) and exact is None:
                raise ValueError("Exact basket contract lot unavailable")
            leg_lot=exact if exact is not None else D.exp_lot.get(lg["ex"])
            if leg_lot is None or not math.isfinite(leg_lot) or leg_lot<=0 or int(leg_lot)!=leg_lot:
                legs=[]
                sk("Basket contract lot metadata unavailable")
                break
            leg_lot=int(leg_lot)
            legs.append(basket_open_leg(lg,raw_e,lg["lots"]*mult*leg_lot,leg_lot,
                                        lg["ct"][0][lg["j0"]],slip,R["reentry_max"]))
        if len(legs)!=len(legs0):
            continue
        margin = sell_margin([dict(act=x["act"], opt=x["opt"], strike=x["strike"], qty=x["qty"], entry=x["entry_raw"]) for x in legs], spot, cfg, lot)
        if cfg["margin"].get("flat_naked"):
            has_h = any(x["act"] == "BUY" for x in legs)
            margin = float(cfg["margin"]["flat_hedged"] if has_h else cfg["margin"]["flat_naked"]) * mult * max(1, max(x["lots"] for x in legs if x["act"] == "SELL") if any(x["act"] == "SELL" for x in legs) else 1)
        if later_expiry:
            # No cross-expiry hedge credit in the illustrative margin model.
            # Actual broker margin remains unknown and is not certified here.
            margin=sum(float(cfg["margin"].get("flat_naked") or
                             cfg["margin"]["pct"]/100.0*spot*x["lot_size"])*x["qty"]/x["lot_size"]
                       if x["act"]=="SELL" else x["entry_raw"]*x["qty"] for x in legs)
        sl_b, tp_b = X["basket_sl"] * mult, X["basket_tp"] * mult
        lock_at, lock_to = X["lock_at"] * mult, X["lock_to"] * mult
        tr_step, tr_lock = X["trail_step"] * mult, X["trail_lock"] * mult
        allt = np.unique(np.concatenate([x["ct"][0][(x["ct"][0] >= te) & (x["ct"][0] <= sqt)] for x in legs]))
        if now is not None:
            allt = allt[allt < now] if strict else allt[allt <= now]
        is_open_now = False
        peak = -1e18
        low = 1e18
        pend = []
        nadj = 0
        roll_pending=None
        done_reason = None
        pending_close=None
        last_joint_mark=None
        events = []
        all_legs = list(legs)
        t_end = te
        for t in allt.tolist():
            t_end = t
            bars = {}
            for x in all_legs:
                if x["open"]:
                    b = _bar_at(x["ct"], t)
                    if b is not None:
                        bars[id(x)] = b
            if pending_close is not None:
                # Preserve the request; close together only at the next common
                # observed open. Do not fill a missing leg at its older mark.
                remaining=[x for x in all_legs if x["open"]]
                if all(id(x) in bars for x in remaining):
                    for x in remaining:
                        x["last"]=bars[id(x)][0];x["last_observed"]=t
                    last_joint_mark=t
                    done_reason=pending_close
                    break
                continue
            stopped = []
            # Adjustment signal is from an earlier completed candle. Use
            # exact next available open for both the close and replacement.
            if roll_pending is not None:
                win,target,signal_t=roll_pending
                if t>signal_t:
                    roll_pending=None
                    if win["open"] and t<sqt and t<=entry_deadline and id(win) in bars:
                        sp_=_spot_at(D,t)
                        if sp_ is not None:
                            # Keep an automatic protective wing outside the
                            # rolled short: no farther OTM short than before.
                            allowed=lambda strike:(not R["auto_hedge"] or
                                (strike<=win["strike"] if win["opt"]=="CE" else strike>=win["strike"]))
                            candidates=basket_exact_candidates(D,win["ex"],win["opt"],t,sp_,
                                R["adjust_search_steps"],allowed)
                            if candidates:
                                strike,found,price=basket_roll_choice(candidates,target)
                                if strike!=win["strike"]:
                                    key=(win["ex"],win["opt"],strike)
                                    lot_new=getattr(D,"opt_contract_lot",{}).get(key)
                                    if strict and not lot_new:raise ValueError("Exact rolled contract lot unavailable")
                                    if lot_new is None:lot_new=D.exp_lot.get(win["ex"])
                                    remaining=win.get("remaining_qty",win["qty"])
                                    if lot_new is not None and math.isfinite(lot_new) and lot_new>0 and int(lot_new)==lot_new and remaining%int(lot_new)==0:
                                        lot_new=int(lot_new)
                                        close=bars[id(win)][0]
                                        win.update(open=False,exit_raw=close,exit=close-win["side"]*slip,
                                                   t_out=t,why="Adjust (roll)")
                                        nl=basket_open_leg(dict(win,strike=strike,ct=found[0],j0=found[1],orig=price),
                                            price,remaining,lot_new,t,slip,win["re_left"])
                                        nl["adj"]=True
                                        nl.update(model_leg_parent_index=next(i for i,x in enumerate(all_legs) if x is win),
                                                  model_leg_transition="roll")
                                        all_legs.append(nl)
                                        bars[id(nl)]=_bar_at(nl["ct"],t)
                                        nadj+=1
                                        events.append("%s Roll %s %d → %d × %d" %
                                            (hm_str(t%1440),win["opt"],int(win["strike"]),int(strike),remaining))
            # পেন্ডিং রি-এন্ট্রি
            if t>entry_deadline:pend.clear()
            for pr in list(pend):
                x0 = pr["leg"]
                b = _bar_at(x0["ct"], t)
                if b is None or t <= pr["after"] or t>=sqt:
                    continue
                # A recost decision at the open must use that open, never
                # the future close of the same candle.
                go = basket_reentry_allowed(pr["mode"],x0["act"],b[0],pr["cost"])
                if go:
                    nl=basket_open_leg(x0,b[0],x0["qty"],x0["lot_size"],t,slip,pr["left"]-1)
                    nl["reent"]=True
                    nl.update(model_leg_parent_index=next(i for i,x in enumerate(all_legs) if x is x0),
                              model_leg_transition="reentry")
                    all_legs.append(nl)
                    bars[id(nl)] = b
                    pend.remove(pr)
                    events.append("%s রি-এন্ট্রি %s %s" % (hm_str(t % 1440), nl["opt"], int(nl["strike"])))
            # লেগ SL / TP
            for x in all_legs:
                if not x["open"] or id(x) not in bars:
                    continue
                o_, h_, l_, c_ = bars[id(x)]
                x["last"] = c_
                x["last_observed"]=t
                hit,targets=basket_leg_signal(x,bars[id(x)])
                for p,n,tag in targets:
                    fill=(max(p,o_) if x["side"]==1 else min(p,o_)) if t>x["t_in"] else p
                    q=n*x["lot_size"]
                    x["partial_records"].append((q,fill,t,tag))
                    x["remaining_qty"]-=q
                    events.append("%s %s %s %s × %d" % (hm_str(t%1440),x["opt"],int(x["strike"]),tag,n))
                if hit is None:
                    for p,n,tag in targets:
                        basket_apply_target_stop(x,p,tag)
                if hit:
                    x["open"] = False
                    x["exit_raw"] = hit[1]
                    x["exit"] = hit[1] - x["side"] * slip
                    x["t_out"] = t
                    x["why"] = "Leg " + hit[0]
                    stopped.append((x, hit[0]))
            # Leg-level break-even / percentage or step trailing.
            # All updates apply from the next candle, including after a roll.
            for x in all_legs:
                if not x["open"] or id(x) not in bars:
                    continue
                o_, h_, l_, c_ = bars[id(x)]
                basket_update_leg_trailing(x,bars[id(x)])
            for x, kind in stopped:
                events.append("%s %s %s %s" % (hm_str(t % 1440), x["opt"], int(x["strike"]), x["why"]))
                if kind == "SL" and x["role"] == "core" and R.get("exit_all_on_sl") and done_reason is None:
                    done_reason = "Leg SL → সব বন্ধ"
                if kind == "SL":
                    if R["sl_to_cost"]:
                        for y in all_legs:
                            if y["open"] and y["role"] == "core" and y["act"] == "SELL" and y is not x:
                                y["sl_px"] = y["entry_raw"] if y["sl_px"] is None else min(y["sl_px"], y["entry_raw"])
                    if x["re_left"] > 0 and (not E.get("end_time") or t<entry_deadline):
                        pend.append({"leg": x, "mode": R["reentry_mode"], "after": t, "left": x["re_left"], "cost": x["orig"]})
            # MTM
            open_l = [x for x in all_legs if x["open"]]
            mtm = 0.0
            for x in all_legs:
                px = x["exit"] if not x["open"] else x["last"]
                if "partial_records" in x:
                    mtm+=sum((p-x["side"]*slip-x["entry"])*x["side"]*q for q,p,_,_ in x["partial_records"])
                    mtm+=(px-x["entry"])*x["side"]*x["remaining_qty"]
                else:
                    mtm += (px - x["entry"]) * x["side"] * x["qty"]
            # side: SELL=-1 → (px-entry)*(-1) = entry-px  ✓.  BUY=+1 ✓
            complete=all(id(x) in bars for x in open_l)
            if complete:
                last_joint_mark=t
                peak,low=max(peak,mtm),min(low,mtm)
            if not open_l and not pend:
                done_reason = "সব লেগ SL/TP-তে"
                break
            mtm_reason=basket_mtm_exit_reason(mtm,peak,sl_b,tp_b,lock_at,lock_to,tr_step,tr_lock) if complete else None
            if mtm_reason is not None:
                done_reason = mtm_reason
            # Observe completed bars, schedule at most one bounded roll.
            if done_reason is None and R["adjust"] and nadj<int(R["adj_max"]) and t<sqt and (not E.get("end_time") or t<entry_deadline):
                if all(id(x) in bars for x in open_l):
                    def spot_close():
                        ix=int(np.searchsorted(D.t,t))
                        return float(D.c[ix]) if ix<len(D.t) and D.t[ix]==t else None
                    signal=basket_adjustment_trigger(open_l,R,lot,mult,t,spot_close)
                    if signal is not None:roll_pending=signal
            done_reason = basket_signal_exit_reason(done_reason,t,te,xset)
            if done_reason:
                if complete:break
                pending_close=done_reason
                done_reason=None
                pend.clear()
                roll_pending=None
        if not done_reason and t_end < sqt:
            # A shared earlier mark is not a fill at the scheduled exit.
            # Historical research must not realize that P&L. Paper retains
            # its observed open legs (marks only), including after a missed
            # deadline, rather than inventing a closing execution.
            deadline_observable = now is None or (now > sqt if strict else now >= sqt)
            if deadline_observable:
                sk("Scheduled basket exit bar unavailable")
            is_open_now = now is not None
        if any(x["open"] for x in all_legs) and last_joint_mark!=t_end:
            sk("Incomplete contemporaneous basket marks")
            if not is_open_now:continue
        if not done_reason and t_end < sqt and now is None:
            continue
        if last_joint_mark is None:
            sk("Complete basket valuation unavailable")
            continue
        # শেষ: সেল লেগ আগে, হেজ পরে ক্লোজ (খরচের হিসাবে একই)
        for x in sorted([y for y in all_legs if y["open"]], key=lambda y: 0 if y["act"] == "SELL" else 1):
            x["open"] = False
            x["exit_raw"] = x["last"]
            x["exit_is_mark"] = bool(is_open_now)
            x["exit"] = x["last"] - x["side"] * slip
            x["t_out"]=x.get("last_observed",x["t_in"]) if is_open_now else t_end
            x["why"]=done_reason or ("OPEN" if is_open_now else "Square-off")
        gross = costs = turn = 0.0
        entry_credit = exit_credit = 0.0
        modeled_units = 0
        ltxt = []
        for x in all_legs:
            key=(x["ex"],x["opt"],float(x["strike"]))
            leg_lot=x["lot_size"]
            marked=bool(x.get("exit_is_mark",False))
            remaining=x.get("remaining_qty",x["qty"])
            exits=[]
            if "partial_records" in x:
                for q,p,t,tag in x["partial_records"]:
                    exits.append(dict(kind="exit",why=tag,minute=int(t),quantity=int(q),
                                      price=round(p-x["side"]*slip,2)))
                exits.append(dict(kind="mark" if marked else "exit",why=x["why"],minute=int(x["t_out"]),
                                  quantity=int(remaining),price=round(x["exit"],2)))
                for event in exits:
                    event["lots"]=event["quantity"]//leg_lot
                    event["time"]=hm_str(event["minute"]%1440)
                    event["liquidity"]=option_liquidity(D,key,event["minute"],event["quantity"],leg_lot,slip)
                parts=[(q,p-x["side"]*slip) for q,p,_,_ in x["partial_records"]]+[(remaining,x["exit"])]
                g=sum((p-x["entry"])*x["side"]*q for q,p in parts)
                exit_notional=sum(q*p for q,p in parts)
                costs+=(1+len(parts))*brk
                turn+=sum((x["entry"] if x["act"]=="SELL" else p)*q for q,p in parts)
            else:
                g=(x["exit"]-x["entry"])*x["side"]*x["qty"]
                exit_notional=x["exit"]*x["qty"]
                costs+=2*brk
                turn+=(x["entry"] if x["act"]=="SELL" else x["exit"])*x["qty"]
            # All modeled entries (including re-entries and rolls) and their
            # exact partial/remaining exit parts share this credit basis.
            # Keep the last leg exit price separately for event identity.
            entry_credit-=x["side"]*x["entry"]*x["qty"]
            exit_credit-=x["side"]*exit_notional
            modeled_units+=x["qty"]
            gross+=g
            evidence=option_liquidity(D,key,x["t_in"],x["qty"],leg_lot,slip)
            exit_evidence=option_liquidity(D,key,x["t_out"],remaining,leg_lot,slip)
            ltxt.append({"act": x["act"], "opt": x["opt"], "strike": x["strike"], "expiry": day_str(x["ex"]),
                         "qty": int(x["qty"]), "lots": int(x["qty"]//leg_lot), "lot_size": int(leg_lot), "liquidity": evidence,
                         "exit_liquidity":exit_evidence, "exit_is_mark":bool(x.get("exit_is_mark",False)),
                         "in": hm_str(x["t_in"] % 1440), "out": hm_str(x["t_out"] % 1440),
                         "entry_minute":int(x["t_in"]),"exit_minute":int(x["t_out"]),
                         "model_leg_parent_index":x["model_leg_parent_index"],"model_leg_transition":x["model_leg_transition"],
                         "entry": round(x["entry"], 2), "exit": round(x["exit"], 2), "exit_avg":round(exit_notional/x["qty"],2),
                         "pnl": round(g, 2), "why": x["why"], "role": x["role"],
                         # Presentation evidence from this exact modeled entry,
                         # not the parent Case or reconstructed current rules.
                         # Re-entry/roll uses a fresh basket_open_leg plan.
                         "chart_levels": dict(raw_entry=x["entry_raw"], initial_sl=x["initial_sl"],
                             target=x["tp_px"], partial_targets=[
                                 dict(price=p,lots=n,tag=tag) for p,n,tag in x.get("partial_plan",[])]),
                         **({"exit_details":exits,"rem":remaining//leg_lot if marked else 0} if exits else {})})
        if modeled_units<=0 or not math.isclose(entry_credit-exit_credit,gross,rel_tol=1e-9,abs_tol=1e-7):
            raise ValueError("Basket modeled credit does not reconcile to gross P&L")
        costs += chg / 100.0 * turn
        net = gross - costs
        reason=done_reason or ("OPEN" if is_open_now else "Square-off")
        initial_buy=sum(x["qty"] for x in legs if x["act"]=="BUY")
        initial_sell=sum(x["qty"] for x in legs if x["act"]=="SELL")
        credit_state=("modeled_open_mark" if any(x["exit_is_mark"] for x in ltxt) else
                      "modeled_pending_reentry" if is_open_now else "modeled_closed")
        trades.append({"date": day_str(d), "case": cfg["name"], "side": cfg["template"], "expiry": day_str(ex), "in": hm_str(te % 1440), "out": hm_str(t_end % 1440),
                       "reason": reason, "lots": mult, "lot_size": int(lot), "qty":int(initial_buy+initial_sell),
                       "qty_basis":"initial_leg_units", "initial_buy_qty":int(initial_buy),"initial_sell_qty":int(initial_sell),
                       "modeled_leg_units":int(modeled_units), "modeled_entry_credit":float(entry_credit),"modeled_exit_credit":float(exit_credit),
                       "credit_basis":"modeled_signed_leg_notional","credit_state":credit_state,
                       "liquidity": {"state":"basket_depth_unknown","liquidity_verified":False,"execution_eligible":False},
                       "gross": round(gross, 2), "costs": round(costs, 2),
                       "net": round(net, 2), "legs": ltxt, "events": events, "spot": round(spot, 2), "dte": int(ex - d), "dow": DOWN[(d + 3) % 7],
                       "margin": round(margin, 0), "rom": round(100.0 * net / margin, 2) if margin else None, "mtm_peak": round(peak, 0), "mtm_low": round(low, 0),
                       "iv": round(iv_now * 100, 2) if iv_now else None, "ivp": round(ivp, 0) if ivp is not None else None,
                       "hold": int(t_end - te), "r": round(net / sl_b, 2) if sl_b else None, "ret": 0.0,
                       "entry":round(entry_credit/modeled_units,2),"exit":round(exit_credit/modeled_units,2),"bars":0,
                       "te_abs": int(te), "open": bool(is_open_now), "deployed": round(margin, 0)})
        if not is_open_now:realized+=model_realized_amount(trades[-1]["net"])
    cap = G["capital"]
    days_list = [day_str(d) for d, _ in eligible]
    cut = int(len(days_list) * G["split"] / 100.0)
    sd = days_list[cut] if 0 < cut < len(days_list) else None
    meta={"days": len(days_list), "from": days_list[0] if days_list else None, "to": days_list[-1] if days_list else None,
          "split_date": sd, "skipped": skipped, "template": cfg["template"]}
    if trades_only:
        validate_model_trade_pnl(trades)
        return {"meta":meta,"trades":trades}
    tr_tr = [t for t in trades if sd and t["date"] < sd] if sd else trades
    tr_te = [t for t in trades if sd and t["date"] >= sd] if sd else []
    out = {"stats": {"all": calc_stats(trades, cap), "train": calc_stats(tr_tr, cap), "test": calc_stats(tr_te, cap)},
           "meta":meta,"trades": trades}
    if trades:
        eq, c_ = [], 0.0
        for t in trades:
            c_ += t["net"]
            eq.append(round(c_, 2))
        out["equity"] = eq
        mg = [t["margin"] for t in trades if t["margin"]]
        avg_m = float(np.mean(mg)) if mg else 0.0
        net = out["stats"]["all"]["net"]
        out["margin"] = {"avg": avg_m, "max": float(max(mg)) if mg else 0.0, "rom_total": float(100 * net / avg_m) if avg_m else 0.0,
                         "dd_pct_margin": float(100 * out["stats"]["all"]["dd"] / avg_m) if avg_m else 0.0}
        yr = max(len(days_list) / 252.0, 1e-9)
        out["margin"]["rom_annual"] = out["margin"]["rom_total"] / yr
        for kk, keyf in (("by_reason", lambda t: t["reason"]), ("by_dow", lambda t: t["dow"]), ("by_dte", lambda t: str(t["dte"]))):
            g = {}
            for t in trades:
                g.setdefault(keyf(t), []).append(t)
            out[kk] = [dict(k=k, **{a: b for a, b in calc_stats(v, cap).items() if a in ("n", "win", "net", "pf", "exp")}) for k, v in sorted(g.items())]
        mo = {}
        for t in trades:
            mo.setdefault(t["date"][:7], []).append(t)
        out["monthly"] = [dict(k=k, **calc_stats(v, cap)) for k, v in sorted(mo.items())]
        by = {}
        for t in trades:
            by[t["date"]] = by.get(t["date"], 0.0) + t["net"]
        dp = np.array([by.get(x, 0.0) for x in days_list], float)
        if len(dp) > 2 and dp.std(ddof=1) > 0:
            out["sharpe"] = float(dp.mean() / dp.std(ddof=1) * np.sqrt(252))
            dsd = float(np.sqrt((np.minimum(dp, 0) ** 2).mean()))
            out["sortino"] = float(dp.mean() / dsd * np.sqrt(252)) if dsd > 0 else 0.0
    return out


def sell_chain(D, raw, body):
    """একটি দিন-সময়ে স্ট্রাইকওয়ার্ক প্রিমিয়াম, IV (স্কিউ) ও ডেল্টা (OI ডেটা আমাদের ডেটাবেসে নেই)"""
    d = day_int(body["date"])
    tm = hm(body.get("time", "09:20"))
    exps = D.expiries
    k = bisect.bisect_left(exps, d)
    if k >= len(exps):
        raise ValueError("এক্সপায়ারি পাওয়া যায়নি")
    ex = exps[k]
    a = int(np.searchsorted(D.day, d, "left"))
    b = int(np.searchsorted(D.day, d, "right"))
    if b <= a:
        raise ValueError("এই দিনের স্পট নেই")
    T = D.t[a:b]
    i = min(int(np.searchsorted(T % 1440, tm)), len(T) - 1)
    te = int(T[i])
    spot = float(D.o[a + i])
    Ty = _T_years(ex, te)
    rows = []
    for typ in ("CE", "PE"):
        for s_ in D.strikes.get((ex, typ), []):
            if abs(s_ - spot) > 0.08 * spot:
                continue
            ct = D.opt.get((ex, typ, float(s_)))
            if ct is None:
                continue
            j = int(np.searchsorted(ct[0], te))
            if j >= len(ct[0]) or ct[0][j] != te:
                continue
            pr = float(ct[4][j])
            iv = float(bs_iv(pr, spot, float(s_), Ty, typ))
            dl = float(bs_greeks(spot, float(s_), Ty, iv, typ)["delta"]) if np.isfinite(iv) else None
            rows.append({"strike": float(s_), "opt": typ, "price": round(pr, 2), "iv": round(iv * 100, 2) if np.isfinite(iv) else None,
                         "delta": None if dl is None else round(dl, 3)})
    return {"spot": spot, "time": hm_str(te % 1440), "expiry": day_str(ex), "rows": rows}



def payoff_expiry_choices(D, date_str=None):
    """Historical coverage only; never a current exchange instrument catalog."""
    days = {int(d) for d in D.du.tolist()}
    if not days:
        raise ValueError("No historical observation days")
    d = day_int(date_str) if date_str else max(days)
    if d not in days:
        raise ValueError("Selected observation date is not in the historical dataset")
    eligible = []
    for e in sorted(D.expiries):
        bounds = D.exp_range.get(e)
        if e >= d and bounds and bounds[0] // 1440 <= d <= bounds[1] // 1440:
            eligible.append(e)
    return d, eligible


def sell_preview(D, raw, date_str=None, expiry_str=None):
    """Read-only historical scenario; no implied entry signal or live quote."""
    cfg = sell_norm(raw)
    E = cfg["entry"]
    d, eligible = payoff_expiry_choices(D, date_str)
    if expiry_str:
        ex = day_int(expiry_str)
        if ex not in eligible:
            raise ValueError("Selected expiry is not covered on the observation date")
    else:
        ex = next((e for e in eligible if e >= d + int(E["min_dte"])), None)
        if ex is None:
            raise ValueError("No eligible expiry on the selected observation date")
    te = d * 1440 + hm(E["time"])
    i = int(np.searchsorted(D.t, te))
    if i>=len(D.t) or D.t[i]!=te or not OPEN_MIN<=te%1440<930:
        raise ValueError("Exact historical spot bar unavailable at preview time")
    # Existing selector's strict mode refuses future option bars. A shallow
    # view avoids mutating the shared historical dataset or its trading rules.
    view = copy.copy(D)
    view._strict_paper = True
    legs, spot = _sell_day_setup(view, cfg, d, ex, te)
    if legs is None:
        raise ValueError("Historical preview unavailable: %s" % spot)
    if not np.isfinite(spot) or spot <= 0:
        raise ValueError("Invalid historical spot")
    base_expiry=ex
    if len(legs)==1 and len(cfg["legs"])==1 and cfg["legs"][0]["exp"]!=0:
        # The selected single contract has a single terminal horizon. Keep
        # the hypothetical preview's base selector as evidence separately.
        ex=legs[0]["ex"]
    lot = D.exp_lot.get(ex)
    # Preview is a standalone hypothetical entry at configured initial
    # capital; no unobserved previous trades are assumed.
    mult=basket_size_multiplier(cfg)
    if mult<=0:raise ValueError("Preview sizing budget below one unit")
    res = []
    ivs = []
    for lg in legs:
        px = float(lg["ct"][1][lg["j0"]])
        if not np.isfinite(px) or px <= 0 or int(lg["ct"][0][lg["j0"]]) != te:
            raise ValueError("Exact positive option premium unavailable at preview time")
        key = (lg["ex"], lg["opt"], float(lg["strike"]))
        leg_lot = getattr(D, "opt_contract_lot", {}).get(key)
        lot_source = "contract"
        if leg_lot is None:
            leg_lot = D.exp_lot.get(lg["ex"])
            lot_source = "expiry_metadata"
        if leg_lot is None or not np.isfinite(leg_lot) or leg_lot <= 0 or int(leg_lot) != leg_lot:
            raise ValueError("Historical lot size unavailable for selected leg")
        leg_lots = int(lg["lots"]) * mult
        T = _T_years(lg["ex"], te)
        iv = float(bs_iv(px, spot, lg["strike"], T, lg["opt"]))
        g = bs_greeks(spot,lg["strike"],T,iv,lg["opt"]) if np.isfinite(iv) else None
        greek=lambda key,places:round(float(g[key]),places) if g is not None and np.isfinite(g[key]) else None
        res.append({"act": lg["act"], "opt": lg["opt"], "strike": lg["strike"], "lots": leg_lots, "qty": leg_lots * int(leg_lot), "lot_size": int(leg_lot), "lot_source": lot_source, "premium": round(px, 2),
                    "iv":round(iv*100,2) if np.isfinite(iv) else None,"delta":greek("delta",3),"theta":greek("theta",2),
                    "vega":greek("vega",2),"gamma":greek("gamma",5),"T_days":round(T*365,6),"role":lg["role"],"ex":day_str(lg["ex"])})
        ivs.append(iv)
    atm_iv = float(np.mean([v for v in ivs if np.isfinite(v)])) if any(np.isfinite(v) for v in ivs) else None
    mixed = any(x["ex"] != day_str(ex) for x in res)
    m = None if mixed else sell_margin([dict(act=x["act"], opt=x["opt"], strike=x["strike"], qty=x["qty"], entry=x["premium"]) for x in res], spot, cfg, lot)
    stk = D.strikes.get((ex, "CE"))
    return {"date": day_str(d), "time": hm_str(te % 1440), "expiry": day_str(ex), "source": "historical_dataset",
            **({"base_expiry":day_str(base_expiry)} if base_expiry!=ex else {}),
            "available_expiries": [day_str(e) for e in eligible], "spot": round(spot, 2), "lot": lot, "legs": res,
            "size_mode":cfg["size"]["mode"],"basket_units":mult,
            "atm_iv":round(atm_iv*100,2) if atm_iv is not None else None,
            "iv_basis":"mean_available_selected_leg_implied_volatility" if atm_iv is not None else None,
            "margin":None if m is None else round(m,0),"mixed_expiry":mixed,
            "T_days": round(_T_years(ex, te) * 365, 6), "rf": _RF, "strike_step": float(np.median(np.diff(stk))) if stk is not None and len(stk)>1 else None}



