# =====================================================================
#  ব্যাকটেস্ট ইঞ্জিন
# =====================================================================


def contract_view(D, ct, key=None):
    """Build the premium chart with only exact, existing contract evidence."""
    t, o, h, l, c = ct
    mod = t % 1440
    m = (mod >= OPEN_MIN) & (mod <= OPEN_MIN + 374)
    V = Data()
    V._bars, V._cache = {}, {}
    V.t, V.o, V.h, V.l, V.c = t[m], o[m], h[m], l[m], c[m]
    V._option_view = True
    V._exact_archive_counts=getattr(D,"_exact_archive_counts",False)
    V.base = 1
    V.v = np.full(len(V.t), np.nan)
    options = getattr(D, "opt", {})
    if key is None:
        # Chart callers already hold the exact tuple from D.opt. Find its
        # unique identity, never borrow another strike/expiry's volume.
        matches = [k for k, stored in options.items() if stored is ct]
        key = matches[0] if len(matches) == 1 else None
    series = getattr(D, "opt_liq", {}).get(key) if key is not None and options.get(key) is ct else None
    if isinstance(series, (tuple, list)) and len(series) == 3:
        volume, _, interval = series
        # The archived row-aligned array must have explicit one-minute
        # interval evidence; unknown CSV interval or length is not a match.
        if interval == 1 and volume is not None:
            try:
                values = np.asarray(volume, dtype=float)
                if values.shape == t.shape:
                    observed = np.isfinite(values) & (values >= 0) & (values == np.floor(values))
                    V.v = np.where(observed, values, np.nan)[m]
            except (TypeError, ValueError, OverflowError):
                pass
    V.day, V.mod = V.t // 1440, V.t % 1440
    if len(V.t) == 0:
        return V
    V.du = np.unique(V.day)
    st = np.flatnonzero(np.r_[True, V.day[1:] != V.day[:-1]])
    en = np.r_[st[1:], len(V.day)]
    V.dO, V.dH = V.o[st], np.maximum.reduceat(V.h, st)
    V.dL, V.dC = np.minimum.reduceat(V.l, st), V.c[en - 1]
    return V


def case_entry_signals(G,cs,B,ent,*,delay=0,premium=False,geometry=None,entry_known=None):
    """Restrict entries only; preserve legacy premium triggers if no window."""
    emod=B.e%1440
    if B.n==0:return np.zeros(0,dtype=bool)
    if type(delay) is not int or delay<0:raise ValueError("Invalid entry fill delay")
    first=np.r_[True,B.day[1:]!=B.day[:-1]]
    complete,adjacent=model_bar_evidence(B) if geometry is None else geometry
    explicit=bool(cs.get("entry_end") or cs.get("entry_start"))
    trig=cs["trigger"] if not premium or explicit else "cond"
    start,end=case_entry_bounds(G,cs if trig==cs["trigger"] else dict(cs,trigger=trig))
    if trig=="time":
        ready=emod>=hm(cs["entry_time"])
        prev=np.r_[False,ready[:-1]]
        prev[first]=False
        sig=ready&~prev
        if hasattr(B,"anchor_end") and hasattr(B,"tf"):
            # A missing scheduled chart bucket cannot move a fixed-time
            # trigger to the next surviving candle. For coarse complete
            # charts retain the first grid close at/after the requested time.
            minute=hm(cs["entry_time"])
            expected=min(OPEN_MIN+375,OPEN_MIN+max(1,(minute-OPEN_MIN+B.tf-1)//B.tf)*B.tf)
            sig &= (B.anchor_end%1440==expected)
    else:
        if ent is None:return np.zeros(B.n,dtype=bool)
        sig=ent
        if G["fresh"]:
            prev=np.r_[False,ent[:-1]]
            prev[first]=False
            sig=ent&~prev
            if entry_known is not None:
                known=np.asarray(entry_known,dtype=bool)
                if known.shape!=(B.n,):raise ValueError("Condition evidence length mismatch")
                prior_known=np.r_[True,known[:-1]]
                prior_known[first]=True  # preserve the explicit session reset
                sig &= known & prior_known
            if adjacent is not None:sig &= (adjacent|first)
    mask=sig&(emod>=start)&(emod<=end)
    if complete is not None:mask &= complete
    # Even legacy setups without a Case-specific cutoff cannot open on/after
    # square-off as a result of modeled delay or incomplete observations.
    mask &= (emod+delay<entry_window_minute(G["sqoff"]))
    if cs.get("entry_end"):
        mask &= (emod+delay<=end)
    return mask


def premium_backtest_cases(st):
    # A premium signal belongs to one contract. Do not silently execute the
    # primary leg of an unsupported basket and report it as tested.
    return [(i,c) for i,c in enumerate(st["cases"]) if c["on"] and len(c["legs"])==1]


def has_enabled_model_conditions(cases):
    return any(sl.get("on",True) for cs in cases for part in ("entry","exit") for sl in cs[part])


def validate_model_trade_pnl(trades):
    # Trades-only callers still require the same nonfinite-P&L rejection as
    # calc_stats, without calculating statistics that they will discard.
    if any(not math.isfinite(float(t["net"])) for t in trades):
        raise ValueError("Nonfinite trade P&L")


def premium_candidate_pool(D, ex, dpi, cs):
    """Exact existing daily premium strike selection, before signal evaluation."""
    typ, sm = cs["opt"], cs["strike"]
    stks = D.strikes.get((ex, typ))
    if sm["mode"] == "fixed":
        return [exact_fixed_strike(stks if stks is not None else [],sm["fixed"])], None, None
    if stks is None or not len(stks):
        return [], None, None
    if sm["mode"] == "prem":
        return [float(x) for x in stks], float(sm["prem"]), float(sm.get("band", 30)) / 100.0
    atm = int(np.argmin(np.abs(stks - D.dO[dpi])))
    kk = atm + (int(float(sm["off"])) if typ == "CE" else -int(float(sm["off"])))
    return ([float(stks[kk])] if 0 <= kk < len(stks) else []), None, None


def formula_model_evidence(S,B,G,cs,days,delay,*,premium=False,now=None,geometry=None):
    """Fail explicitly for undefined formula operands in reachable closed bars.

    Historical/Paper evaluation cannot describe unknown mathematical results
    as no-match. Entry uncertainty fails here; exit uncertainty is returned
    for checking against the actual modeled exposure. Unrelated dates/times
    and not-yet-closed bars are excluded.
    """
    if not days or not any(sl["on"] and condition_has_formula(sl) for part in ("entry","exit") for sl in cs[part]):
        return set()
    complete,adjacent=model_bar_evidence(B) if geometry is None else geometry
    closed=np.isin(B.day,list(days))
    if now is not None:closed &= B.e<=now
    emod=B.e%1440
    explicit=bool(cs.get("entry_start") or cs.get("entry_end"))
    trig=cs["trigger"] if not premium or explicit else "cond"
    effective=cs if trig==cs["trigger"] else dict(cs,trigger=trig)
    start,end=case_entry_bounds(G,effective)
    square=hm(G["sqoff"])
    entry=closed&(emod>=start)&(emod<=end)&(emod+delay<square)
    if cs.get("entry_end"):entry &= emod+delay<=end
    # Record unknown exits, but do not reject a bar at which no position
    # actually exists. The trade path checks the observed exposure interval.
    exit_window=closed & (emod>start) & (emod<square)
    exit_unknown=set()
    for part,mask in (("entry",entry),("exit",exit_window)):
        if part=="entry" and trig=="time":continue
        for sl in cs[part]:
            if not sl["on"] or not condition_has_formula(sl) or not mask.any():continue
            left,right=slot_operands(S,sl,B.n,complete=complete,adjacent=adjacent)
            known=np.isfinite(left)
            if right is not None:known &= np.isfinite(right)
            op=sl["op"]
            if op not in ("above","below"):
                known &= np.isfinite(shift_arr(left,1))
                if right is not None:known &= np.isfinite(shift_arr(right,1))
                if adjacent is not None:known &= adjacent
            if part=="entry" and G["fresh"] and B.n:
                first=np.r_[True,B.day[1:]!=B.day[:-1]]
                prior=np.r_[False,known[:-1]]
                if adjacent is not None:prior &= adjacent
                known &= first|prior
            if part=="exit":
                exit_unknown.update(int(t) for t in B.e[mask & ~known])
            elif np.any(mask & ~known):
                raise ValueError("Custom formula operands unknown in "+cs["name"]+" entry window")
    return exit_unknown


def formula_exit_evidence(unknown,entry,exit_time,case):
    if any(entry<t<=exit_time for t in unknown):
        raise ValueError("Custom formula operands unknown in "+case["name"]+" exit window")


def prem_signals(D, st, exset, *, delay=0, required_keys=None, formula_days=None,now=None):
    """প্রতিটা কন্ট্র্যাক্টের প্রিমিয়াম চার্টে সিগন্যাল/এক্সিট সময় বের করে (ছোট অ্যারে হিসেবে ক্যাশ হয়)"""
    G = st["general"]
    ck = json.dumps([G["tf"], G["fresh"], G["win_from"], G["win_to"], st["ind"],
                     G["sqoff"], delay, [[c["opt"], c["on"], len(c["legs"]), c["trigger"], c["entry_time"], c["entry_start"], c["entry_end"], c["entry"], c["exit"]] for c in st["cases"]]], sort_keys=True)
    formula_cases={i for i,cs in premium_backtest_cases(st)
                   if any(sl["on"] and condition_has_formula(sl) for part in ("entry","exit") for sl in cs[part])}
    if formula_cases:
        # A narrower prior scan must not cache away uncertainty in a later
        # broader interval, or count an open future candle in Paper replay.
        ck += json.dumps([G["from"],G["to"],G["dows"],now,
              sorted((list(key),ci,sorted(days)) for (key,ci),days in (formula_days or {}).items())],sort_keys=True)
    pc = D.__dict__.setdefault("_pc", {})
    store = pc.setdefault(ck, {})
    if len(pc) > 3:
        pc.pop(next(iter(pc)))
    by_type = {}
    for ci, cs in premium_backtest_cases(st):
        by_type.setdefault(cs["opt"], []).append((ci, cs))
    condition_types = {typ for typ,cases in by_type.items() if has_enabled_model_conditions(cs for _,cs in cases)}
    # The caller may narrow the work to reachable contracts only. Do not
    # create empty cache entries for skipped keys: later dates or strike
    # settings can make them reachable with the same signal-cache identity.
    contracts = (D.opt.items() if required_keys is None else
                 ((key, D.opt[key]) for key in sorted(required_keys) if key in D.opt))
    for (ex, typ, stk), ct in contracts:
        if ex not in exset or (ex, typ, stk) in store or typ not in by_type:
            continue
        res = {}
        V = contract_view(D, ct, (ex, typ, stk))
        if len(V.t) > 5 or (len(V.t)>0 and any(ci in formula_cases for ci,_ in by_type[typ])):
            if typ in condition_types:
                S, B = compute_sources(V, G["tf"], st["ind"])
            else:
                S, B = {}, get_bars(V,G["tf"])
            geometry=model_bar_evidence(B)
            complete,adjacent=geometry
            for ci, cs in by_type[typ]:
                ent,known = eval_cond_evidence(S, cs["entry"], B.n,complete=complete,adjacent=adjacent)
                ent = case_entry_signals(G,cs,B,ent,delay=delay,premium=True,geometry=geometry,entry_known=known)
                unknown_exit=set()
                if ci in formula_cases:
                    key=(ex,typ,stk)
                    days=(formula_days.get((key,ci),set()) if formula_days is not None else
                          {int(d) for d in B.day if ((d+3)%7) in G["dows"]
                           and (not G["from"] or d>=day_int(G["from"])) and (not G["to"] or d<=day_int(G["to"]))})
                    unknown_exit=formula_model_evidence(S,B,G,cs,days,delay,premium=True,now=now,geometry=geometry)
                xx = eval_cond(S, cs["exit"], B.n,complete=complete,adjacent=adjacent)
                res[ci] = (B.e[ent], B.c[ent], B.e[xx] if xx is not None else np.zeros(0, "int64"))
                if ci in formula_cases:res[ci]+=(unknown_exit,)
        V._cache.clear()
        store[(ex, typ, stk)] = res
    return store


SRC_CACHE = {}
ADV_CACHE = {}


def partial_target_plan(tg,L,raw_e,side,sl0,tp):
    """Shared whole-lot T1/T2 allocation; always retain a runner."""
    books = []
    if tg.get("on") and L >= 2:
        unit = tg.get("unit", "pct")
        def tpx(v):
            if unit == "pct":
                return raw_e * (1 + side * v / 100)
            if unit == "pts":
                return raw_e + side * v
            if unit == "rr" and sl0 is not None:
                return raw_e + side * v * abs(raw_e - sl0)
            return None
        spec = [("T1", float(tg["t1"]["val"]), float(tg["t1"]["qty"]))]
        if tg["t2"].get("on"):
            spec.append(("T2", float(tg["t2"]["val"]), float(tg["t2"]["qty"])))
        left = L - 1
        for tag, v, q in spec:
            if left <= 0:
                break
            p = tpx(v)
            if p is None or p <= 0:
                continue
            if books and (p - books[-1][0]) * side <= 0:
                continue
            if tp is not None and (p - tp) * side >= 0:
                continue
            n = max(1, min(int(L * q / 100.0 + 0.4999), left))     # ৩ লটের ৫০% = ১ লট
            books.append([p, n, tag])
            left -= n
    return books


def model_realized_amount(value):
    """Canonical settled model P&L in exact persisted cents for sizing."""
    from decimal import Decimal,InvalidOperation
    if isinstance(value,bool):raise ValueError("Invalid realized model P&L")
    try:amount=Decimal(str(value))
    except (InvalidOperation,TypeError,ValueError,OverflowError):
        raise ValueError("Invalid realized model P&L") from None
    if not amount.is_finite():raise ValueError("Nonfinite trade P&L")
    try:
        if amount!=amount.quantize(Decimal(".01")):raise ValueError("Invalid realized model P&L")
        return amount
    except (InvalidOperation,TypeError,ValueError,OverflowError):
        raise ValueError("Invalid realized model P&L") from None


def single_leg_size(G, prior_realized, raw_entry, side, stop_mode, stop_value, lot):
    """Whole-lot model size. Risk mode uses exact nominal stop distance.

    Excludes gap risk, fees, slippage and broker margin; not a live risk
    authorization. Invalid or insufficient budget produces no model entry.
    Fixed mode preserves explicitly configured quantity.
    """
    from fractions import Fraction

    def number(v):
        if isinstance(v, bool):
            raise ValueError("Boolean sizing input")
        return Fraction(str(v))

    try:
        lots = number(G["lots"])
        units = number(lot)
        entry = number(raw_entry)
        if lots <= 0 or lots.denominator != 1 or units <= 0 or units.denominator != 1 or entry <= 0:
            return 0, "invalid_sizing_input"
        mode = G["size_mode"]
        if mode == "fixed":
            return int(lots), None
        capital = number(G["capital"])
        maximum = number(G["max_lots"])
        equity = capital + number(prior_realized)
        if capital <= 0 or maximum <= 0 or maximum.denominator != 1:
            return 0, "invalid_sizing_input"
        if equity <= 0:
            return 0, "capital_exhausted"
        if mode == "compound":
            result = min(int(maximum), (lots * equity) // capital)
        elif mode == "risk":
            if stop_mode not in ("pct", "pts"):
                return 0, "risk_stop_required"
            risk_pct, stop = number(G["risk_pct"]), number(stop_value)
            if not 0 < risk_pct <= 100 or stop <= 0 or side not in (1, -1):
                return 0, "invalid_sizing_input"
            distance = entry * stop / 100 if stop_mode == "pct" else stop
            stop_price = entry - side * distance
            if side == 1:
                stop_price = max(Fraction(1, 20), stop_price)
            distance = (entry - stop_price) * side
            if distance <= 0 or stop_price <= 0:
                return 0, "risk_stop_required"
            result = min(int(maximum), (equity * risk_pct / 100) // (distance * units))
        else:
            return 0, "invalid_sizing_input"
        return (result, None) if result > 0 else (0, "risk_budget_below_one_lot" if mode == "risk" else "equity_below_one_lot")
    except (ValueError, TypeError, ZeroDivisionError, KeyError, OverflowError):
        return 0, "invalid_sizing_input"


def evaluate_leg_trade(cs, xs, ct, j, te, day_end, lot, G, size_state, now, sq, slip, sl_first,
                       *, confirmed_entry=None, confirmed_targets=None):
    """Shared single-leg exit evaluator. Normal path is the existing model.
    For a confirmed-entry review, stop at the FIRST unsatisfied exit trigger;
    never simulate a fill, move the stop after a hypothetical booking, or
    convert historical candle prices into executable limits. Caller validates
    actual fill identity, quantity and complete post-fill candle evidence.
    """
    t, o, h, l, c = ct
    side = 1 if cs["action"] == "BUY" else -1
    review = confirmed_entry is not None
    if confirmed_targets is not None and not review:
        raise ValueError("Confirmed target evidence requires confirmed entry")
    raw_e = float(confirmed_entry[0]) if review else float(o[j])
    if review and (not math.isfinite(raw_e) or raw_e<=0 or
            type(confirmed_entry[1]) is not int or confirmed_entry[1]<=0 or confirmed_entry[1]%lot):
        raise ValueError("Invalid confirmed entry price or whole-lot quantity")
    sl = tp = None
    sm, sv = cs["sl"]["mode"], float(cs["sl"]["val"])
    if sm == "pct":
        sl = raw_e * (1 - side * sv / 100)
    elif sm == "pts":
        sl = raw_e - side * sv
    if sl is not None and side == 1 and sl < 0.05:
        sl = 0.05              # লং-এ SL ঋণাত্মক/শূন্য প্রিমিয়াম হতে পারে না
    sl0 = sl
    tm, tv = cs["tp"]["mode"], float(cs["tp"]["val"])
    if tm == "pct":
        if side == -1:
            tv = min(max(tv, 0.05), 95.0)      # সেল-লেগে TP ≤ ৯৫% (প্রিমিয়াম শূন্য ছোঁয়া অসম্ভব)
        tp = raw_e * (1 + side * tv / 100)
    elif tm == "pts":
        tp = raw_e + side * tv
        if side == -1:
            tp = max(tp, 0.05)
    elif tm == "rr" and sl is not None:
        tp = raw_e + side * tv * abs(raw_e - sl)
    # ---- আংশিক প্রফিট বুকিং (T1/T2) — লট পূর্ণসংখ্যায়, অন্তত ১ লট রানারের জন্য থাকে ----
    if review:
        L=confirmed_entry[1]//lot
    else:
        L, sizing_reason = single_leg_size(G, size_state["cum"], raw_e, side, sm, sv, lot)
        if sizing_reason:
            return dict(state=sizing_reason, quantity=0)
    tg = cs.get("tg", {})
    books = partial_target_plan(tg,L,raw_e,side,sl0,tp)
    # The model path is unchanged. Review replays only actual attributed fills;
    # a target touch alone never reduces remaining quantity or moves its stop.
    review_remaining = L * lot
    review_quota = {tag:n*lot for _,n,tag in books}
    review_filled = {tag:0 for tag in review_quota}
    triggered = {}
    fills_by_minute = {}
    last_fill = te
    def review_block(reason):
        return dict(state=reason,quantity=0)
    if confirmed_targets is not None:
        allocations=confirmed_targets["allocations"]
        for tag,qty in allocations.items():
            if type(qty) is not int or review_quota.get(tag)!=qty:
                return review_block("confirmed_target_plan_mismatch")
        previous_minute=te
        for minute,tag,qty in confirmed_targets["fills"]:
            if (type(minute) is not int or minute<previous_minute or minute<=te
                    or minute<int(t[j]) or minute>int(t[-1])
                    or tag not in allocations or type(qty) is not int or qty<=0):
                return review_block("confirmed_target_timeline_conflict")
            fills_by_minute.setdefault(minute,[]).append((tag,qty))
            previous_minute=last_fill=minute
    a1, a2 = tg.get("a1", {}), tg.get("a2", {})
    tr = cs["trail"]
    tmode = tr.get("mode", "none")
    trail_v = float(tr.get("val", 15))
    trail_act = float(tr.get("act", 0) or 0)
    t_pts = tr.get("unit", "pct") == "pts"
    t_trig = float(tr.get("trig", 10) or 0)
    t_move = float(tr.get("move", 5) or 0)
    trig_pts = t_trig if t_pts else raw_e * t_trig / 100.0
    move_pts = t_move if t_pts else raw_e * t_move / 100.0
    be_on = bool(cs["be"]["on"])
    be_v = float(cs["be"]["val"])
    tstop = int(float(cs.get("time_stop", 0) or 0))
    scheduled_exit = te//1440*1440 + sq
    if tstop > 0:
        scheduled_exit = min(scheduled_exit, te+tstop)
    peak = raw_e
    mfe = mae = 0.0
    nb = len(t)
    jj = j
    rem = L
    bk = 0
    legs = []
    reason = px = None
    exit_idx = None

    def tighten(cur, new):
        if cur is None:
            return new
        return max(cur, new) if side == 1 else min(cur, new)
    slh = []
    last_sl = sl
    while jj < nb and t[jj] < day_end and (now is None or t[jj] <= now):
        s = int(t[jj])
        # The modeled scheduled exit requires its exact observed candle.
        # Do not turn either the prior close or a later open into that fill.
        # Confirmed-entry review retains its existing trigger-only behavior.
        if not review and s > scheduled_exit:
            break
        oo, hh, ll = float(o[jj]), float(h[jj]), float(l[jj])
        if now is not None and s == now:
            hh = ll = oo       # চলতি মিনিটের শুধু open জানা (লাইভে হাই/লো এখনো গঠনাধীন)
        full = None
        if jj > j or review:
            if s % 1440 >= sq:
                full = ("Square-off", oo)
            elif s in xs:
                full = ("Signal Exit", oo)
            elif tstop and s - te >= tstop:
                full = ("Time Stop", oo)
        hits = []
        if full is None:
            if side == 1:
                sl_hit = sl is not None and ll <= sl
                tp_hit = tp is not None and hh >= tp
                gap_sl = (jj > j or review) and sl is not None and oo <= sl
                gap_tp = (jj > j or review) and tp is not None and oo >= tp
            else:
                sl_hit = sl is not None and hh >= sl
                tp_hit = tp is not None and ll <= tp
                gap_sl = (jj > j or review) and sl is not None and oo >= sl
                gap_tp = (jj > j or review) and tp is not None and oo <= tp
            kk = bk
            while kk < len(books):
                p = books[kk][0]
                g = (jj > j or review) and ((oo >= p) if side == 1 else (oo <= p))
                hit = (hh >= p) if side == 1 else (ll <= p)
                if hit or g:
                    hits.append((kk, oo if g else p))
                    kk += 1
                else:
                    break
            if gap_sl:
                full, hits = ("SL (gap)", oo), []
            elif gap_tp:
                full, hits = ("Target (gap)", oo), []
            elif sl_hit and tp_hit:
                full = ("SL", sl) if sl_first else ("Target", tp)
                if sl_first:
                    hits = []
            elif sl_hit:
                full = ("SL", sl)
                if sl_first:
                    hits = []
            elif tp_hit:
                full = ("Target", tp)
        if review:
            if full is not None:
                # An earlier full exit competes with the later actual target
                # fills. Minute OHLC cannot prove the execution sequence.
                if s<=last_fill:
                    return review_block("confirmed_target_timeline_conflict")
                return dict(state="exit_signal_review",trigger_minute=s,reason=full[0],
                            quantity=review_remaining,entry_price=raw_e,entry_quantity=int(L*lot),
                            stop=sl,target=tp,model_threshold=full[1])
            for k,fp in hits:
                triggered.setdefault(books[k][2],(s,fp))
            if s>last_fill and bk<len(books):
                tag=books[bk][2]
                if tag in triggered:
                    minute,threshold=triggered[tag]
                    quantity=review_quota[tag]-review_filled[tag]
                    if quantity%lot or quantity>review_remaining:
                        return review_block("non_whole_lot_target_residual")
                    return dict(state="exit_signal_review",trigger_minute=minute,reason=tag,
                                quantity=quantity,entry_price=raw_e,entry_quantity=int(L*lot),
                                stop=sl,target=tp,model_threshold=threshold,target_tag=tag,
                                target_quantity=review_quota[tag])
            # A fill must follow an already completed trigger minute. Never
            # use this bar's high/low to justify a fill inside the same bar.
            hits=[]
            for tag,quantity in fills_by_minute.pop(s,[]):
                if (bk>=len(books) or books[bk][2]!=tag or tag not in triggered
                        or triggered[tag][0]>=s or quantity>review_remaining
                        or review_filled[tag]+quantity>review_quota[tag]):
                    return review_block("confirmed_target_timeline_conflict")
                review_filled[tag]+=quantity
                review_remaining-=quantity
                if review_filled[tag]==review_quota[tag]:
                    hits.append((bk,books[bk][0]))
                    bk+=1
        # MAE/MFE: বারের ভেতরের ক্রম অজানা, তাই ইঞ্জিনের নিজের ধারণা (sl_first) মেনেই হিসাব।
        # ট্রেড বন্ধের পরের দাম ধরা হয় না; এক্সিট বারের খোলার দাম ধরা হয়।
        f_full, a_full = (hh, ll) if side == 1 else (ll, hh)
        if full is None:
            fav, adv = f_full, a_full
        elif full[0] == "SL":
            fav, adv = (oo if sl_first else f_full), sl
        elif full[0] == "Target":
            fav = tp
            adv = oo if (sl is not None and ((ll <= sl) if side == 1 else (hh >= sl))) else a_full
        else:
            fav = adv = oo
        mfe = max(mfe, (fav - raw_e) * side)
        mae = max(mae, (raw_e - adv) * side)
        if not review:
            for kk, fp in hits:
                legs.append((books[kk][1], fp, s, books[kk][2]))
                rem -= books[kk][1]
                bk = kk + 1
        if full is not None:
            legs.append((rem, full[1], s, full[0]))
            reason, px = full
            exit_idx = jj
            break
        # টার্গেট লাগার পর SL সরানো (পরের বার থেকে কার্যকর)
        for kk, _ in hits:
            tag = books[kk][2]
            if tag == "T1":
                m1 = a1.get("mode", "be")
                if m1 == "be":
                    sl = tighten(sl, raw_e)
                elif m1 == "lock":
                    sl = tighten(sl, raw_e * (1 + side * float(a1.get("val", 5) or 0) / 100.0))
            elif tag == "T2":
                m2 = a2.get("mode", "t1")
                if m2 == "t1" and books:
                    sl = tighten(sl, books[0][0])
                elif m2 == "be":
                    sl = tighten(sl, raw_e)
        # বারের শেষে ট্রেইলিং / ব্রেকইভেন আপডেট
        peak = max(peak, hh) if side == 1 else min(peak, ll)
        if be_on and (peak - raw_e) * side / raw_e * 100 >= be_v:
            sl = tighten(sl, raw_e)
        fav = (peak - raw_e) * side
        lvl = None
        if tmode == "pct" and fav / raw_e * 100 >= trail_act:
            lvl = peak * (1 - side * trail_v / 100)
        elif tmode == "step" and trig_pts > 0:
            k = int(fav // trig_pts)
            if k >= 1:
                lvl = (sl0 if sl0 is not None else raw_e) + side * k * move_pts
        if lvl is not None:
            sl = tighten(sl, lvl)
        if sl is not None and sl != last_sl:
            slh.append((int(t[jj + 1]) if jj + 1 < nb else s, float(sl)))
            last_sl = sl
        jj += 1
    if review:
        if fills_by_minute:
            return review_block("confirmed_target_timeline_conflict")
        return dict(state="awaiting_exit_signal",entry_price=raw_e,entry_quantity=int(L*lot),
                    stop=sl,target=tp,quantity=0)
    is_open = False
    missing_exit_evidence = False
    if exit_idx is None:
        if now is None:
            return dict(state="Scheduled single-leg exit bar unavailable",quantity=0,entry_occurred=True)
        exit_idx = jj - 1
        is_open = True
        missing_exit_evidence = now >= scheduled_exit
        reason = "OPEN"
        px = float(o[exit_idx]) if int(t[exit_idx]) == now else float(c[exit_idx])
        legs.append((rem, px, int(t[exit_idx]), reason))
    entry_eff = raw_e + side * slip
    qty = L * lot
    gross = 0.0
    costs = G["brokerage"]
    sell_turn = 0.0
    wsum = 0.0
    ltxt = []
    exit_events = []
    raw_w = 0.0
    for (q_l, p_l, t_l, why) in legs:
        raw_w += p_l * q_l
        q_ = q_l * lot
        ex_eff = p_l - side * slip
        gross += (ex_eff - entry_eff) * side * q_
        costs += G["brokerage"]
        sell_turn += (ex_eff if side == 1 else entry_eff) * q_
        wsum += ex_eff * q_
        ltxt.append(dict(q=int(q_l), px=round(ex_eff, 2), t=hm_str(t_l), why=why))
        exit_events.append(dict(minute=int(t_l), lots=int(q_l), quantity=int(q_), price=round(ex_eff,2),
                                kind="mark" if why=="OPEN" else "exit"))
    costs += G["charges_pct"] / 100.0 * sell_turn
    exit_eff = (legs[0][1] - side * slip) if len(legs) == 1 else (wsum / qty if qty else 0.0)
    return dict(exit_t=int(t[exit_idx]), exit_px=float(px), entry_eff=entry_eff, exit_eff=exit_eff,
                reason=reason, qty=qty, exit_events=exit_events, gross=float(gross), costs=float(costs), net=float(gross - costs), is_open=is_open, rem=int(rem), sl_now=(float(sl) if sl is not None else None), slh=slh, sl_init=(float(sl0) if sl0 is not None else None), tp_now=(float(tp) if tp is not None else None),
                bars=int(exit_idx - j + 1), mae=float(mae / raw_e * 100) if raw_e else 0.0,
                mfe=float(mfe / raw_e * 100) if raw_e else 0.0,
                rret=float((raw_w / L - raw_e) * side / raw_e * 100) if raw_e and L else 0.0, legs=ltxt if len(ltxt) > 1 else None,
                risk=float(abs(raw_e - sl0) * qty) if sl0 is not None else None,
                ret=float((exit_eff - entry_eff) * side / entry_eff * 100) if entry_eff else 0.0,
                **({"missing_exit_evidence":True} if missing_exit_evidence else {}))

# A bounded planning pass is used only when a basket and a configured
# strategy-wide daily realized limit coexist. The default/single-lane path
# retains its existing behaviour. No broker or intraminute risk authority.
MAX_DAILY_PORTFOLIO_SESSIONS=3000
MAX_DAILY_PORTFOLIO_TRADES=100000


def _daily_portfolio_cutoff(trades,G,day):
    """First completed-minute whole-trade net threshold, latched for the day.

    All closes at the same model minute are aggregated; intraminute order
    is not observed. Do not retrospectively exclude an entry in that same
    minute. Open marks/partially booked but open baskets are not closed net.
    """
    from decimal import Decimal
    exits={}
    for trade in trades:
        if trade.get("date")!=day_str(day) or type(trade.get("open")) is not bool:
            raise ValueError("Invalid daily portfolio trade evidence")
        if trade["open"]:continue
        entry=trade.get("entry_minute")
        out=trade.get("out")
        if not isinstance(out,str) or hm_str(hm(out))!=out or type(entry) is not int:
            raise ValueError("Invalid daily portfolio exit timing")
        minute=day*1440+hm(out)
        if not day*1440<=entry<=minute<(day+1)*1440:
            raise ValueError("Invalid daily portfolio exit timing")
        exits[minute]=exits.get(minute,model_realized_amount(0))+model_realized_amount(trade["net"])
    loss=Decimal(str(G["day_loss"]));profit=Decimal(str(G["day_profit"]))
    cumulative=model_realized_amount(0)
    for minute,net in sorted(exits.items()):
        cumulative+=net
        reason="daily_loss" if loss>0 and cumulative<=-loss else (
               "daily_profit" if profit>0 and cumulative>=profit else None)
        if reason:
            return dict(date=day_str(day),minute=minute,time=hm_str(minute),
                        reason=reason,closed_model_net=float(cumulative))
    return None


def _daily_plan_expected(trades,cutoff):
    """Verification oracle only: the actual result is independently rerun."""
    return [t for t in trades if cutoff is None or t["entry_minute"]<=cutoff["minute"]]


def _backtest_daily_portfolio_plan(D,raw,st,light,progress,now,prior_basket_pnl,
                                  prior_single_pnl,closed_rule_observations):
    G=st["general"]
    first=day_int(G["from"]) if G["from"] else -10**9
    last=day_int(G["to"]) if G["to"] else 10**9
    if now is not None:last=min(last,now//1440)
    days=D.du[np.searchsorted(D.du,first,"left"):np.searchsorted(D.du,last,"right")].tolist()
    if len(days)>MAX_DAILY_PORTFOLIO_SESSIONS:
        raise ValueError("Daily portfolio realized-limit plan exceeds supported observed-session capacity")
    cutoffs={};expected=[]
    # Snapshot-local, never global: all provisional passes have identical
    # immutable model rule/input scope except selected date bounds.
    signal_plan={}
    if G["size_mode"]=="fixed":
        # Fixed size has no interday equity dependency: one provisional pass
        # suffices. Never return filtered provisional trades; the final full
        # evaluator rejects the actual later entry candidates itself.
        provisional=backtest(D,raw,light="trades",now=now,prior_basket_pnl=prior_basket_pnl,
            prior_single_pnl=prior_single_pnl,_daily_portfolio_cutoffs={},_daily_signal_plan=signal_plan)["trades"]
        if len(provisional)>MAX_DAILY_PORTFOLIO_TRADES:
            raise ValueError("Daily portfolio realized-limit plan exceeds supported trade capacity")
        by_day={}
        for t in provisional:by_day.setdefault(t["date"],[]).append(t)
        for day in days:
            rows=by_day.get(day_str(day),[])
            cutoff=_daily_portfolio_cutoff(rows,G,day)
            if cutoff:cutoffs[day]=cutoff
            expected.extend(_daily_plan_expected(rows,cutoff))
        if progress:progress(.7)
    else:
        # Whole-lot risk/compound sizes depend on the exact prior accepted
        # closed receipts. Date slicing keeps eligibility work local to the
        # requested observed day; source caches retain shared archive data.
        prior={i:model_realized_amount(v) for i,v in (prior_basket_pnl or {}).items()}
        single=model_realized_amount(prior_single_pnl)
        for i,day in enumerate(days):
            day_raw=copy.deepcopy(raw)
            day_raw.setdefault("general",{}).update({"from":day_str(day),"to":day_str(day)})
            provisional=backtest(D,day_raw,light="trades",now=now,prior_basket_pnl=prior,
                prior_single_pnl=single,_daily_portfolio_cutoffs={},_daily_signal_plan=signal_plan)["trades"]
            cutoff=_daily_portfolio_cutoff(provisional,G,day)
            expected_day=_daily_plan_expected(provisional,cutoff)
            if cutoff:
                cutoffs[day]=cutoff
                if len(expected_day)!=len(provisional):
                    accepted=backtest(D,day_raw,light="trades",now=now,prior_basket_pnl=prior,
                        prior_single_pnl=single,_daily_portfolio_cutoffs={day:cutoff},_daily_signal_plan=signal_plan)["trades"]
                    if accepted!=expected_day:raise ValueError("Daily portfolio accepted-trade recomputation disagreed")
                else:accepted=provisional
            else:accepted=provisional
            # Only actually accepted model receipts seed future sizing.
            for t in accepted:
                if t["open"]:continue
                net=model_realized_amount(t["net"])
                if t.get("basket"):
                    ci=t["case_index"];prior[ci]=prior.get(ci,model_realized_amount(0))+net
                else:single+=net
            expected.extend(accepted)
            if len(expected)>MAX_DAILY_PORTFOLIO_TRADES:
                raise ValueError("Daily portfolio realized-limit plan exceeds supported trade capacity")
            if progress and i%10==0:progress(.7*(i+1)/max(1,len(days)))
    if len(expected)>MAX_DAILY_PORTFOLIO_TRADES:
        raise ValueError("Daily portfolio realized-limit plan exceeds supported trade capacity")
    return backtest(D,raw,light=light,progress=(lambda p:progress(.7+.3*p)) if progress else None,now=now,
        prior_basket_pnl=prior_basket_pnl,prior_single_pnl=prior_single_pnl,
        closed_rule_observations=closed_rule_observations,_daily_portfolio_cutoffs=cutoffs,
        _daily_portfolio_expected=expected,_daily_signal_plan=signal_plan)


def backtest(D, raw, light=False, progress=None, now=None, *, prior_basket_pnl=None,
             prior_single_pnl=0, closed_rule_observations=None, _daily_portfolio_cutoffs=None,
             _daily_portfolio_expected=None,_daily_signal_plan=None):
    st = norm_settings(raw)
    G = st["general"]
    if G.get("secondary_index"):
        raise ValueError("Secondary-index conditions are historical saved setup research only; Backtest/Paper/Live unavailable")
    if (_daily_portfolio_cutoffs is None and G.get("chart")!="prem"
            and (G["day_loss"]>0 or G["day_profit"]>0)
            and any(c["on"] and len(c["legs"])>1 for c in st["cases"])):
        return _backtest_daily_portfolio_plan(D,raw,st,light,progress,now,prior_basket_pnl,
                                              prior_single_pnl,closed_rule_observations)
    # Formula checks can reject after candidate computation. Do not publish
    # incomplete audit observations to the caller when a model run fails.
    original_formula_audit=None
    if (light=="trades" and type(closed_rule_observations) is list and
            any(c["on"] and any(sl["on"] and condition_has_formula(sl)
                for part in ("entry","exit") for sl in c[part]) for c in st["cases"])):
        original_formula_audit=closed_rule_observations
        closed_rule_observations=list(closed_rule_observations)
    PM = G.get("chart") == "prem"
    ck = (G["tf"], json.dumps(st["ind"], sort_keys=True))
    daily_signals=_daily_signal_plan if light=="trades" and not PM else None
    if daily_signals is not None:
        # Full entry/exit rule arrays do not depend on selected from/to.
        # Date-specific custom formula completeness checks below still run
        # for each requested day; never cache away missing operands.
        identity=(id(D),json.dumps(dict(st,general={k:v for k,v in G.items() if k not in ("from","to")}),
                                    sort_keys=True,separators=(",",":"),allow_nan=False))
        if daily_signals and daily_signals.get("identity")!=identity:
            raise ValueError("Daily risk plan signal scope changed")
    if daily_signals and "source" in daily_signals:
        S,B,condition_cache,geometry=daily_signals["source"]
    else:
        # Premium rule sources are computed from each reachable contract,
        # not spot. Time-only models need geometry but not indicator values.
        if light=="trades" and (PM or not has_enabled_model_conditions(c for c in st["cases"] if c["on"])):
            S,B={},get_bars(D,G["tf"])
            condition_cache={}
        else:
            if SRC_CACHE.get("D") is D and SRC_CACHE.get("k")==ck:
                S,B=SRC_CACHE["v"]
            else:
                S,B=compute_sources(D,G["tf"],st["ind"])
                SRC_CACHE.update(D=D,k=ck,v=(S,B),cond={})
            condition_cache=SRC_CACHE["cond"]
        geometry=model_bar_evidence(B)
        if daily_signals is not None:
            daily_signals.update(identity=identity,source=(S,B,condition_cache,geometry),cases={})
    n=B.n
    complete,adjacent=geometry
    w0, w1, sq = hm(G["win_from"]), hm(G["win_to"]), hm(G["sqoff"])

    cases, mcases = [], []
    et_cache = {}
    for ci, cs in enumerate(st["cases"]):
        if not cs["on"] or PM:
            continue
        cached=daily_signals["cases"].get(ci) if daily_signals is not None else None
        if cached is not None:
            sg_,xs=cached
        else:
            cc=json.dumps([cs["entry"],cs["exit"]],sort_keys=True)
            hit=condition_cache.get(cc)
            if hit is None:
                ent,known=eval_cond_evidence(S,cs["entry"],n,complete=complete,adjacent=adjacent)
                hit=(ent,eval_cond(S,cs["exit"],n,complete=complete,adjacent=adjacent),known)
                if len(condition_cache)>6:condition_cache.clear()
                condition_cache[cc]=hit
            ent=hit[0]
            if ent is None and cs["trigger"]!="time":continue
            sg_=case_entry_signals(G,cs,B,ent,delay=G["delay"]*int(D.base),geometry=geometry,entry_known=hit[2])
            ex=hit[1];xs=set(B.e[ex].tolist()) if ex is not None else set()
            if daily_signals is not None:daily_signals["cases"][ci]=(sg_,xs)
        # Optional inert audit sink: capture the rule's completed candle before
        # contract selection, fill delay, or a model/broker order can occur.
        if (type(closed_rule_observations) is list and type(now) is int
                and getattr(D,"_strict_paper",False) is True and int(D.base)==1):
            eligible=np.flatnonzero(sg_ & B.coverage_complete & (B.day==now//1440)
                                    & (B.anchor_end<=now) & (B.anchor_end==B.e)
                                    & ((B.anchor_end-B.anchor_t)==B.tf))
            for i in eligible[-128:]:
                closed_rule_observations.append((ci,int(B.anchor_t[i]),int(B.anchor_end[i]),int(B.tf)))
            del closed_rule_observations[:-128]

        (mcases if len(cs["legs"]) > 1 else cases).append((ci, cs, sg_, xs))

    d_from = day_int(G["from"]) if G["from"] else -10 ** 9
    d_to = day_int(G["to"]) if G["to"] else 10 ** 9
    exps = D.expiries
    for cs in st["cases"]:
        for lg in cs["legs"] if cs["on"] else ():
            if lg["exp"]=="selected" and day_int(lg["expiry_date"]) not in exps:
                raise ValueError("Selected expiry unavailable: "+lg["expiry_date"])
    eligible = []
    for d in D.du[np.searchsorted(D.du,d_from,"left"):np.searchsorted(D.du,d_to,"right")].tolist():
        k = bisect.bisect_left(exps, d + G["min_dte"])
        if k >= len(exps):
            continue
        ex = exps[k]
        # Skip expiry-day trades against the actual selected leg below, not
        # against this base-relative archive index.
        if ((d + 3) % 7) not in G["dows"] or ex - d > G["max_dte"]:
            continue
        lo, hi = D.exp_range[ex]
        if (lo <= d * 1440 + 1439 and hi >= d * 1440) or any(
                lg["exp"]!="near" and case_expiry_for_day(D,ex,d,expiry_role(lg)) is not None
                for cs in st["cases"] if cs["on"] for lg in cs["legs"]):
            eligible.append((d, ex))
    if G["ivp_min"] > 0 or G["ivp_max"] < 100 or G["gap_max"] > 0:
        ok_days, sk_f = day_filters(D, eligible, G, hm(G["win_from"]))
        eligible_all = eligible
        eligible = [x for x in eligible if x[0] in ok_days]
    else:
        sk_f = {}

    # The date/DTE/day filters are now resolved. Strict formula checks use
    # only candidate days for this case, not the archive's unrelated bars.
    case_formula_exits={}
    if not PM:
        for ci,cs,sg,_ in cases+mcases:
            if not any(sl["on"] and condition_has_formula(sl) for part in ("entry","exit") for sl in cs[part]):
                continue
            days=set()
            for d,ex in eligible:
                chosen=[case_expiry_for_day(D,ex,d,expiry_role(lg)) for lg in cs["legs"]]
                if all(x is not None and x-d<=G["max_dte"] and
                       (not G["skip_expiry_day"] or x!=d) for x in chosen):
                    days.add(d)
            case_formula_exits[ci]=formula_model_evidence(S,B,G,cs,days,G["delay"]*int(D.base),now=now,geometry=geometry)

    pcases=premium_backtest_cases(st) if PM else []
    premium_delay=G["delay"]*int(D.base) if pcases else 0
    required_premium_contracts = set()
    formula_days={}
    if pcases:
        for d, ex in eligible:
            dpi = int(np.searchsorted(D.du, d))
            for ci, cs in pcases:
                chosen=case_expiry_for_day(D,ex,d,expiry_role(cs["legs"][0]))
                if chosen is None or chosen-d>G["max_dte"] or (G["skip_expiry_day"] and chosen==d):continue
                pool, _, _ = premium_candidate_pool(D, chosen, dpi, cs)
                for sk in pool:
                    key=(chosen,cs["opt"],sk)
                    required_premium_contracts.add(key)
                    if any(sl["on"] and condition_has_formula(sl) for part in ("entry","exit") for sl in cs[part]):
                        formula_days.setdefault((key,ci),set()).add(d)
    PS=prem_signals(D,st,{key[0] for key in required_premium_contracts},delay=premium_delay,
                    required_keys=required_premium_contracts,formula_days=formula_days,now=now) if pcases else None
    skipped = {"ডেটা নেই (কন্ট্র্যাক্টে বার নেই)": 0, "স্ট্রাইক পাওয়া যায়নি": 0}
    skipped.update(sk_f)
    trades = []
    slip = G["slip"]
    sl_first = bool(G["sl_first"])
    # Backtest and Paper replay use the exact same serial single-leg equity
    # basis. Prior closed cents can be restored without rounding drift.
    size_state = {"cum": model_realized_amount(prior_single_pnl)}

    def locate(ex, typ, stk, te):
        ct = D.opt.get((ex, typ, float(stk)))
        if ct is None:
            return None
        j = int(np.searchsorted(ct[0], te))
        if j < len(ct[0]) and ct[0][j] == te:
            return ct, j
        return None

    def pick(cs, ex, te, spot_ref):
        typ,sm=cs["opt"],cs["strike"]
        grid=getattr(D,"_basket_catalog_strikes",{})
        stk=grid.get((ex,typ),D.strikes.get((ex,typ)))
        if sm["mode"]=="fixed":
            s_=exact_fixed_strike(stk if stk is not None else [],sm["fixed"])
        elif stk is None or not len(stk):
            return None
        elif sm["mode"] in ("prem","delta"):
            spec={"mode":sm["mode"],"val":sm["prem"] if sm["mode"]=="prem" else sm["delta"],
                  "search_steps":basket_search_steps(sm.get("search_steps",45))}
            s_=_pick_strike(D,ex,typ,spec,te,spot_ref)
            if s_ is None:return None
        else:
            atm=int(np.argmin(np.abs(stk-spot_ref)))
            off=int(float(sm["off"]))
            k=atm+(off if typ=="CE" else -off)
            if not 0<=k<len(stk):return "nostrike"
            s_=float(stk[k])
        r=locate(ex,typ,s_,te)
        if r is None:return None
        return (r[0],r[1],s_)

    total = max(len(eligible), 1)
    for di, (d, base_expiry) in enumerate(eligible):
        if progress and di % 15 == 0:
            progress(di / total)
        i0 = int(np.searchsorted(B.day, d, "left"))
        i1 = int(np.searchsorted(B.day, d, "right"))
        if i1 <= i0 or not (cases or pcases):
            continue
        cand = [np.flatnonzero(sg[i0:i1]) + i0 for (_, _, sg, _) in cases]
        evs = []
        if PM:
            dpi = int(np.searchsorted(D.du, d))
            for ci, cs in pcases:
                typ = cs["opt"]
                chosen=case_expiry_for_day(D,base_expiry,d,expiry_role(cs["legs"][0]))
                if chosen is None or chosen-d>G["max_dte"] or (G["skip_expiry_day"] and chosen==d):
                    reason="Selected/next expiry coverage or DTE unavailable"
                    skipped[reason]=skipped.get(reason,0)+1
                    continue
                pool, X, bd = premium_candidate_pool(D, chosen, dpi, cs)
                lst = []
                for sk in pool:
                    rr = PS.get((chosen, typ, sk), {}).get(ci)
                    if rr is None:
                        continue
                    a = np.flatnonzero((rr[0] >= d * 1440) & (rr[0] < (d + 1) * 1440))
                    for q in a:
                        pr = float(rr[1][q])
                        if X is not None and (pr <= 0 or abs(pr - X) > X * bd):
                            continue
                        lst.append((int(rr[0][q]), abs(pr - X) if X is not None else 0.0, sk, ci, cs, chosen))
                lst.sort(key=lambda e: (e[0], e[1]))
                evs.append(lst)
        cursor = -1
        ntr = 0
        dpnl = 0.0
        day_end = (d + 1) * 1440
        while ntr < G["max_trades"]:
            if PM:
                bestp = None
                for lst in evs:
                    for e in lst:
                        if e[0] > cursor:
                            if bestp is None or e[0] < bestp[0]:
                                bestp = e
                            break
                if bestp is None:
                    break
                signal_time, _, sk, ci, cs, ex = bestp
                # Contract selection and the premium condition use the closed
                # signal candle; the modeled fill uses the delayed exact bar.
                te = signal_time + premium_delay
                cutoff=(_daily_portfolio_cutoffs or {}).get(d)
                if cutoff and te>cutoff["minute"]:
                    skipped["Daily portfolio realized limit: later single entry blocked"]=skipped.get("Daily portfolio realized limit: later single entry blocked",0)+1
                    break
                if now is not None and (te > now or (getattr(D,"_strict_paper",False) and te==now)):
                    break
                if te >= day_end:
                    break
                r0 = locate(ex, cs["opt"], sk, te)
                if r0 is None:
                    skipped["ডেটা নেই (কন্ট্র্যাক্টে বার নেই)"] += 1
                    cursor = te
                    continue
                ct, j = r0
                if ct[1][j] <= 0:
                    cursor = te
                    continue
                xs = set(PS[(ex, cs["opt"], sk)][ci][2].tolist())
                sp_i = max(int(np.searchsorted(D.t, te)) - 1, 0)
                spot_px = float(D.c[sp_i])
                stk = sk
                ii = max(int(np.searchsorted(B.e, te, side="right")) - 1, 0)
            else:
                best = None
                for k in range(len(cases)):
                    idxs = cand[k]
                    if len(idxs) == 0:
                        continue
                    pos = int(np.searchsorted(B.e[idxs], cursor, side="right"))
                    if pos < len(idxs):
                        ii = int(idxs[pos])
                        if best is None or B.e[ii] < B.e[best[0]]:
                            best = (ii, k)
                if best is None:
                    break
                ii, k = best
                ci, cs, sg, xs = cases[k]
                te = int(B.e[ii]) + G["delay"] * int(D.base)          # delay>0: দেরিতে এন্ট্রি (স্ট্রেস টেস্ট)
                cutoff=(_daily_portfolio_cutoffs or {}).get(d)
                if cutoff and te>cutoff["minute"]:
                    skipped["Daily portfolio realized limit: later single entry blocked"]=skipped.get("Daily portfolio realized limit: later single entry blocked",0)+1
                    break
                if now is not None and (te > now or (getattr(D,"_strict_paper",False) and te==now)):
                    break
                if te >= day_end:
                    break
                ex=case_expiry_for_day(D,base_expiry,d,expiry_role(cs["legs"][0]))
                if ex is None or ex-d>G["max_dte"] or (G["skip_expiry_day"] and ex==d):
                    reason="Selected/next expiry coverage or DTE unavailable"
                    skipped[reason]=skipped.get(reason,0)+1
                    cursor=te
                    continue
                pk = pick(cs, ex, te, float(B.c[ii]))
                if pk is None or pk == "nostrike":
                    skipped["ডেটা নেই (কন্ট্র্যাক্টে বার নেই)" if pk is None else "স্ট্রাইক পাওয়া যায়নি"] += 1
                    cursor = te
                    continue
                ct, j, stk = pk
                if ct[1][j] <= 0:
                    cursor = te
                    continue
                spot_px = float(B.c[ii])
            key=(ex,cs["opt"],float(stk))
            lot=D.exp_lot.get(ex,1)
            if getattr(D,"_strict_paper",False) and (ex,cs["opt"]) in getattr(D,"_basket_catalog_strikes",{}):
                exact_lot=getattr(D,"opt_contract_lot",{}).get(key)
                if not exact_lot:raise ValueError("Exact single-leg contract lot unavailable")
                lot=int(exact_lot)
            elif now is None and (getattr(D,"historical_input",{}) or {}).get("source") in ("sqlite_archive","csv_archive"):
                # Local raw historical archives have exact contract lots as
                # well as a legacy expiry-wide lot. Never persist a modeled
                # fill with an absent or contradictory selected lot. Secure
                # Desk already rejects this before invoking the evaluator.
                exact_lot=getattr(D,"opt_contract_lot",{}).get(key)
                expiry_lot=D.exp_lot.get(ex)
                if (type(exact_lot) is not int or exact_lot<=0 or
                        type(expiry_lot) is not int or expiry_lot<=0 or exact_lot!=expiry_lot):
                    raise ValueError("Exact selected historical contract lot is unavailable or conflicts with the expiry lot. Review archive metadata.")
                lot=exact_lot
            r = evaluate_leg_trade(cs,xs,ct,j,te,day_end,lot,G,size_state,now,sq,slip,sl_first)
            if PM:
                cached=PS[key][ci]
                unknown_exit=cached[3] if len(cached)>3 else set()
            else:
                unknown_exit=case_formula_exits.get(ci,set())
            if "state" not in r:
                formula_exit_evidence(unknown_exit,te,r["exit_t"],cs)
            elif r.get("entry_occurred"):
                formula_exit_evidence(unknown_exit,te,min(now if now is not None else day_end,day_end),cs)
            if "state" in r:
                reason = r["state"]
                skipped[reason] = skipped.get(reason, 0) + 1
                if r.get("entry_occurred"):
                    # An entered but unresolved trade cannot release the
                    # serial single-leg lane to another signal that day.
                    break
                cursor = te
                continue
            entry_evidence=option_liquidity(D,key,min(te,int(ct[0][j])),r["qty"],lot,slip)
            exit_details=[]
            for event in r["exit_events"]:
                evidence=option_liquidity(D,key,event["minute"],event["quantity"],lot,slip)
                exit_details.append({**event,"time":hm_str(event["minute"]),"liquidity":evidence})
            trades.append({
                "date": day_str(d), "case": cs["name"], "side": "%s %s %d" % (cs["action"], cs["opt"], stk),
                "expiry": day_str(ex), "in": hm_str(te), "out": hm_str(r["exit_t"]),
                "option_type":cs["opt"],"option_strike":float(stk),"entry_minute":int(te),"case_index":int(ci),
                "entry": round(r["entry_eff"], 2), "exit": round(r["exit_eff"], 2),
                "reason": r["reason"], "lots": int(r["qty"] // max(lot, 1)), "qty": r["qty"],
                "lot_size": int(lot), "liquidity": entry_evidence, "exit_details":exit_details,
                "gross": round(r["gross"], 2), "costs": round(r["costs"], 2), "net": round(r["net"], 2),
                "ret": round(r["ret"], 2), "spot": round(spot_px, 2), "bars": r["bars"],
                "hold": max(int(D.base), int(r["exit_t"] - te)), "ib": int(ii), "mae": round(r["mae"], 2), "mfe": round(r["mfe"], 2),
                "rret": round(r["rret"], 2), "excursion_basis":"single_entry_premium_pct",
                "r": round(r["net"] / r["risk"], 2) if r["risk"] else None,
                "dte": int(ex - d), "dow": DOWN[(d + 3) % 7], "legs": r["legs"],
                "deployed": round((float(G["margin_naked"]) * (r["qty"] // max(lot, 1))) if cs["action"] == "SELL" else r["entry_eff"] * r["qty"], 0),
                "open": bool(r["is_open"]), "rem": r["rem"], "slx": r.get("sl_now"), "tpx": r.get("tp_now"),
                "slh": [[hm_str(a), round(b, 2)] for a, b in r.get("slh", [])], "sl0": r.get("sl_init"),
                **({"exit_evidence_state":"scheduled_exit_unavailable"} if r.get("missing_exit_evidence") else {})})
            ntr += 1
            if r.get("missing_exit_evidence"):
                reason = "Scheduled single-leg exit bar unavailable"
                skipped[reason] = skipped.get(reason, 0) + 1
            if r["is_open"]:
                # A mark is not realized P&L and does not release the serial
                # lane for another entry. Retain it only as open evidence.
                break
            dpnl += r["net"]
            cursor = r["exit_t"]
            size_state["cum"] += model_realized_amount(round(r["net"],2))
            if _daily_portfolio_cutoffs is None and ((G["day_loss"] > 0 and dpnl <= -G["day_loss"]) or
                    (G["day_profit"] > 0 and dpnl >= G["day_profit"])):
                break

    unsupported_baskets=sum(c["on"] and len(c["legs"])>1 for c in st["cases"]) if PM else 0
    if unsupported_baskets:
        skipped["প্রিমিয়াম-চার্ট মোডে মাল্টি-লেগ বাদ"]=unsupported_baskets
    for (ci, cs, sg, xs) in mcases:
        etimes = {}
        for d, ex in eligible:
            i0, i1 = int(np.searchsorted(B.day, d, "left")), int(np.searchsorted(B.day, d, "right"))
            idx = np.flatnonzero(sg[i0:i1])
            if len(idx):
                te_ = int(B.e[i0 + int(idx[0])]) + G["delay"] * int(D.base)
                cutoff=(_daily_portfolio_cutoffs or {}).get(d)
                if cutoff and te_>cutoff["minute"]:
                    reason="Daily portfolio realized limit: later basket entry blocked"
                    skipped[reason]=skipped.get(reason,0)+1
                elif te_ < (d + 1) * 1440:
                    etimes[d] = te_
        if not etimes:
            continue
        try:
            rb = sell_backtest(D, unified_to_sell_cfg(st, cs), etimes=etimes, xset=xs,
                               time_stop=cs["time_stop"],now=now,prior_realized=(prior_basket_pnl or {}).get(ci,0),trades_only=True)
        except ValueError as e_:
            skipped["বাস্কেট: %s" % e_] = 1
            continue
        for k_, v_ in rb["meta"].get("skipped", {}).items():
            skipped["[%s] %s" % (cs["name"], k_)] = skipped.get("[%s] %s" % (cs["name"], k_), 0) + v_
        for t in rb["trades"]:
            te_ = t.pop("te_abs")
            formula_exit_evidence(case_formula_exits.get(ci,set()),te_,te_+int(t["hold"]),cs)
            mg = t.get("margin")
            margin_known=_finite_number(mg) and mg>0
            adverse,favorable=basket_excursion_values(t)
            t.update(case=cs["name"], side="BASKET %d লেগ" % len(cs["legs"]),
                     ret=round(100.0 * t["net"] / mg, 2) if margin_known else None, bars=int(t["hold"] // max(int(D.base), 1)),
                     ib=max(int(np.searchsorted(B.e, te_, side="right")) - 1, 0), mae=adverse, mfe=favorable, excursion_basis="basket_model_margin_pct", rem=0, slx=None, tpx=None, slh=[], sl0=None, basket=True,
                     rret=round(100.0 * t["gross"] / mg, 2) if margin_known else None,
                     case_index=int(ci),entry_minute=int(te_))
            trades.append(t)
    if mcases:
        trades.sort(key=lambda t: (t["date"], t["in"]))
    if _daily_portfolio_expected is not None and trades!=_daily_portfolio_expected:
        raise ValueError("Daily portfolio full-report recomputation disagreed with accepted model receipts")
    days_list = [day_str(d) for d, _ in eligible]
    cut = int(len(days_list) * G["split"] / 100.0)
    split_date = days_list[cut] if 0 < cut < len(days_list) else None
    meta = {"days": len(days_list), "from": days_list[0] if days_list else None,
            "to": days_list[-1] if days_list else None, "split_date": split_date,
            "skipped": skipped, "cases_active": (len(pcases) if PM else len(cases) + len(mcases)),
            "warn": (["আংশিক প্রফিট বুকিং চালু, কিন্তু লট ১ — ভাগ করা যায় না। লট কমপক্ষে ২ দিন।"]
                     if G["lots"] < 2 and any(c["on"] and c["tg"]["on"] for c in st["cases"]) else [])}
    if _daily_portfolio_expected is not None:
        meta["daily_portfolio_realized_limit"]={"basis":"closed_model_trade_net_by_completed_minute",
            "same_minute_entries":"not_retroactively_blocked",
            "entry_scope":"new_case_or_serial_trade_start_only",
            "existing_basket_actions":"continue_saved_exit_roll_reentry_rules",
            "account_exposure_gate":False,
            "plan_mode":"fixed_full_prepass" if G["size_mode"]=="fixed" else "exact_daily_recomputation",
            "cutoffs":[_daily_portfolio_cutoffs[d] for d in sorted(_daily_portfolio_cutoffs)],
            "execution_eligible":False,"live_orders_enabled":False}
        meta["warn"].append("Model closed-trade daily cutoff: %d observed session(s); later new case/trade starts gated. Existing basket exit, roll and re-entry rules continue. Not a no-new-exposure, MTM or broker risk stop."%
                            len(_daily_portfolio_cutoffs))
    if light == "trades":
        validate_model_trade_pnl(trades)
        if original_formula_audit is not None:
            original_formula_audit[:]=closed_rule_observations
        return {"trades": trades, "meta": meta}
    tr_tr = [t for t in trades if split_date and t["date"] < split_date] if split_date else trades
    tr_te = [t for t in trades if split_date and t["date"] >= split_date] if split_date else []
    cap = G["capital"]
    out = {"stats": {"all": calc_stats(trades, cap), "train": calc_stats(tr_tr, cap), "test": calc_stats(tr_te, cap)},"meta":meta}
    if light:
        return out
    out["trades"] = trades
    out["an"] = analyze(trades, cap, getattr(D, "base", BASE_TF))
    try:
        out["an"]["adv"] = advanced_stats(trades, cap, days_list, (SRC_CACHE.get("v") or (None,))[0] if SRC_CACHE.get("D") is D else None, D)
    except Exception as e:
        out["an"]["adv"] = {"err": str(e)}
    eq, cum = [], 0.0
    for t in trades:
        cum += t["net"]
        eq.append(round(cum, 2))
    out["equity"] = eq
    yr, mo = {}, {}
    for t in trades:
        yr.setdefault(t["date"][:4], []).append(t)
        mo.setdefault(t["date"][:7], []).append(t)
    out["yearly"] = [dict(k=k, **calc_stats(v, cap)) for k, v in sorted(yr.items())]
    out["monthly"] = [dict(k=k, **calc_stats(v, cap)) for k, v in sorted(mo.items())]
    return out



def advanced_stats(trades, cap, days_list, Sx=None, D=None):
    """Sharpe/Sortino/Calmar/SQN, E-ratio, আন্ডারওয়াটার, রেজিম, মার্জিন-ROI"""
    if not trades:
        return {}
    by = {}
    for t in trades:
        by[t["date"]] = by.get(t["date"], 0.0) + t["net"]
    days = sorted(set(days_list or ()) | set(by))
    dp = np.array([by.get(d, 0.0) for d in days], float)
    # This is the selected dataset's eligible-day ledger, not evidence that
    # every exchange session or historical contract was acquired.
    nd = len(dp)
    mu, sd = float(dp.mean()), float(dp.std(ddof=1)) if nd > 1 else 0.0
    dn = dp[dp < 0]
    dsd = float(np.sqrt((np.minimum(dp, 0) ** 2).mean())) if nd else 0.0
    sharpe = mu / sd * np.sqrt(252) if sd > 0 else 0.0
    sortino = mu / dsd * np.sqrt(252) if dsd > 0 else 0.0
    eq = np.cumsum(dp)
    pk = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    ddv = eq - pk
    mdd = float(ddv.min())
    yrs = max(nd / 252.0, 1e-9)
    ann = float(eq[-1]) / yrs
    calmar = ann / abs(mdd) if mdd < 0 else 0.0
    # আন্ডারওয়াটার
    uw = best = 0
    for x in ddv:
        uw = uw + 1 if x < 0 else 0
        best = max(best, uw)
    # SQN (R না থাকলে নেট ব্যবহার)
    rs = np.array([t["r"] for t in trades if t.get("r") is not None], float)
    base_r = rs if len(rs) >= max(10, 0.8 * len(trades)) else np.array([t["net"] for t in trades], float)
    sqn = float(np.sqrt(len(base_r)) * base_r.mean() / base_r.std(ddof=1)) if len(base_r) > 1 and base_r.std(ddof=1) > 0 else 0.0
    excursions=excursion_summary(trades)
    eratio=excursions.get("eratio")
    # Do not substitute a signed basket credit or an assumed margin for
    # missing deployment evidence. A zero or unknown denominator is not ROI.
    deployment = []
    for t in trades:
        v = t.get("deployed")
        if v is None and not t.get("basket") and str(t.get("side","")).startswith("BUY "):
            v = t["entry"] * t["qty"]
        deployment.append(float(v) if v is not None and np.isfinite(v) and v > 0 else None)
    dep = np.array([v for v in deployment if v is not None], float)
    complete_deployment = len(dep) == len(trades)
    out = {"sharpe": float(sharpe), "sortino": float(sortino), "calmar": float(calmar), "sqn": sqn, "eratio": eratio,
           "ann_net": ann, "ann_pct": 100.0 * ann / cap if cap else 0.0, "uw_max": int(best), "uw_now": int(uw), "days": nd,
           "avg_deployed": float(dep.mean()) if len(dep) else None,
           "roi_deployed": float(100.0 * sum(t["net"] for t in trades) / dep.sum()) if complete_deployment and len(dep) else None,
           "deployment_coverage":{"observed":len(dep),"total":len(trades)},
           "daily_win": float(100.0 * sum(v>0 for v in by.values()) / len(by)),
           "sample_scope":{"eligible_days":nd,"traded_days":len(by),"zero_trade_days":nd-len(by),
                           "exchange_calendar_certified":False,"annualization_sessions":252,
                           "equity_basis":"daily_net_model_pnl","regime_basis":"entry_observation"}}
    # রেজিম
    reg = {}
    if Sx is not None:
        def bucket(name, cuts, labels):
            a = Sx.get(name)
            if a is None:
                return None
            g = {}
            for t in trades:
                try:
                    idx = int(t["ib"])
                    if idx < 0 or idx >= len(a):
                        continue
                    v = float(a[idx])
                except Exception:
                    continue
                if not np.isfinite(v):
                    continue
                k = labels[int(np.searchsorted(cuts, v, side="right"))]
                g.setdefault(k, []).append(t)
            rows = []
            for k in labels:
                if k in g:
                    st = calc_stats(g[k], cap)
                    rows.append({"k": k, "n": st["n"], "win": st["win"], "net": st["net"], "pf": st["pf"], "exp": st["exp"]})
            return rows
        try:
            reg["adx"] = bucket("adx", [20, 30], ["ADX<20 (রেঞ্জ)", "ADX 20-30", "ADX>30 (ট্রেন্ড)"])
            a = Sx.get("atr")
            if a is not None:
                # Expanding historical thresholds use only values preceding
                # the entry index; never fit regimes on future trades.
                groups = {}
                labels = ["কম অস্থিরতা (ATR)", "মাঝারি অস্থিরতা", "বেশি অস্থিরতা"]
                for t in trades:
                    idx = int(t["ib"])
                    if idx < 9 or idx >= len(a) or not np.isfinite(a[idx]):
                        continue
                    prior = np.asarray(a[max(0,idx-252):idx], float)
                    prior = prior[np.isfinite(prior)]
                    if len(prior) < 9:
                        continue
                    q1,q2 = np.percentile(prior,[33.3,66.7])
                    label = labels[int(np.searchsorted([q1,q2],float(a[idx]),side="right"))]
                    groups.setdefault(label,[]).append(t)
                reg["atr"] = []
                for label in labels:
                    if label in groups:
                        st = calc_stats(groups[label],cap)
                        reg["atr"].append({k:st[k] for k in ("n","win","net","pf","exp")} | {"k":label})
            reg["rsi"] = bucket("rsi", [40, 60], ["RSI<40", "RSI 40-60", "RSI>60"])
        except Exception:
            pass
    # গ্যাপ রেজিম ও টাইম-ডিকে E-ratio ও টপ-৫ DD (স্পট ডেটা D লাগে)
    try:
        if D is not None:
            gg = {}
            for t in trades:
                j = int(np.searchsorted(D.du, day_int(t["date"])))
                if j <= 0 or j >= len(D.du) or int(D.du[j]) != day_int(t["date"]):
                    continue
                if not np.isfinite(D.dO[j]) or not np.isfinite(D.dC[j-1]) or D.dC[j-1] <= 0:
                    continue
                gp = (D.dO[j] / D.dC[j - 1] - 1) * 100
                k = "Gap-Up (>0.3%)" if gp > 0.3 else ("Gap-Down (<-0.3%)" if gp < -0.3 else "Flat গ্যাপ")
                gg.setdefault(k, []).append(t)
            rows = []
            for k in ("Gap-Up (>0.3%)", "Flat গ্যাপ", "Gap-Down (<-0.3%)"):
                if k in gg:
                    st_ = calc_stats(gg[k], cap)
                    rows.append({"k": k, "n": st_["n"], "win": st_["win"], "net": st_["net"], "pf": st_["pf"], "exp": st_["exp"]})
            reg["gap"] = rows
            ed = []
            for h_ in (5, 15, 30, 60):
                fav, adv, n_ = [], [], 0
                for t in trades:
                    sp_ = t["side"].split()
                    if len(sp_) < 3:
                        continue
                    ct = D.opt.get((day_int(t["expiry"]), sp_[1], float(sp_[2])))
                    if ct is None:
                        continue
                    te = day_int(t["date"]) * 1440 + hm(t["in"])
                    j0 = int(np.searchsorted(ct[0], te))
                    if j0 >= len(ct[0]) or ct[0][j0] != te:
                        continue
                    # Forward excursion is descriptive counterfactual
                    # research, not actual post-exit strategy P&L. Require a
                    # complete contiguous observed horizon within the session.
                    base = int(getattr(D,"base",BASE_TF))
                    if base <= 0 or h_ % base or te % 1440 + h_ > 930:
                        continue
                    j1 = int(np.searchsorted(ct[0], te + h_, "left"))
                    expected = np.arange(te,te+h_,base)
                    if not np.array_equal(ct[0][j0:j1],expected):
                        continue
                    e0 = float(ct[1][j0])
                    high,low = ct[2][j0:j1],ct[3][j0:j1]
                    if not np.isfinite(e0) or e0 <= 0 or not np.all(np.isfinite(high)) or not np.all(np.isfinite(low)):
                        continue
                    hh, ll = float(high.max()), float(low.min())
                    sd = 1 if sp_[0] == "BUY" else -1
                    f_, a_ = ((hh - e0), (e0 - ll)) if sd == 1 else ((e0 - ll), (hh - e0))
                    fav.append(100 * max(f_, 0) / e0)
                    adv.append(100 * max(a_, 0) / e0)
                if fav:
                    ed.append({"min":h_,"n":len(fav),"total":len(trades),"mfe":float(np.mean(fav)),
                               "mae":float(np.mean(adv)),"ratio":float(np.mean(fav)/np.mean(adv)) if np.mean(adv)>0 else None})
            out["eratio_decay"] = ed
            # টপ-৫ ড্রডাউন + স্থবিরতা + সিঙ্কড চার্ট
            dts = days
            eqd = np.cumsum(dp)
            pk = np.maximum.accumulate(np.r_[0.0, eqd])[1:]
            ddd = eqd - pk
            per, i = [], 0
            while i < len(ddd):
                if ddd[i] < 0:
                    j = i
                    while j < len(ddd) and ddd[j] < 0:
                        j += 1
                    seg = ddd[i:j]
                    k_ = int(np.argmin(seg)) + i
                    per.append({"from": dts[i - 1] if i > 0 else dts[0], "trough": dts[k_], "to": dts[j] if j < len(dts) else None, "dd": float(seg.min()), "days": int(j - i)})
                    i = j
                else:
                    i += 1
            per.sort(key=lambda x: x["dd"])
            out["top_dd"] = per[:5]
            last_pk = 0
            stag = 0
            for i in range(len(eqd)):
                if eqd[i] >= pk[i] - 1e-9 and eqd[i] > (eqd[last_pk] if last_pk < len(eqd) else -1e18) - 1e-9:
                    stag = max(stag, (day_int(dts[i]) - day_int(dts[last_pk])))
                    last_pk = i
            stag = max(stag, day_int(dts[-1]) - day_int(dts[last_pk]))
            out["stagnation_days"] = int(stag)
            sp0 = None
            spot_b = []
            for dd_ in dts:
                j = int(np.searchsorted(D.du, day_int(dd_)))
                if j >= len(D.du) or int(D.du[j]) != day_int(dd_):
                    spot_b.append(None)
                    continue
                v = float(D.dC[j])
                if not np.isfinite(v) or v <= 0:
                    spot_b.append(None)
                    continue
                sp0 = v if sp0 is None else sp0
                spot_b.append(round(cap*(v/sp0-1),0))
            # Retain the final observation and deepest drawdown when sampling.
            step = max(1,len(dts)//400)
            selected = sorted(set(range(0,len(dts),step)) | {len(dts)-1,int(np.argmin(ddd))})
            out["sync"] = {"dates":[dts[i] for i in selected],
                           "eq":[round(float(eqd[i]),2) for i in selected],
                           "dd":[round(float(ddd[i]),2) for i in selected],
                           "spot":[spot_b[i] for i in selected],
                           "benchmark_observed":sum(v is not None for v in spot_b),
                           "benchmark_base_date":next((d for d,v in zip(dts,spot_b) if v is not None),None)}
    except Exception as e:
        out["adv_err"] = str(e)
    out["regime"] = {k: v for k, v in reg.items() if v}
    # হিটম্যাপ: সময়-স্লট × বার, মাস × বছর
    hmap = {}
    for t in trades:
        _m = int(t["in"][:2]) * 60 + int(t["in"][3:5])
        _b = (_m - OPEN_MIN) // 30 * 30 + OPEN_MIN
        k = (t["dow"], hm_str(_b))
        hmap[k] = hmap.get(k, 0.0) + t["net"]
    out["heat_slot"] = [{"dow": k[0], "slot": k[1], "net": v} for k, v in hmap.items()]
    mh = {}
    for t in trades:
        mh[(t["date"][:4], int(t["date"][5:7]))] = mh.get((t["date"][:4], int(t["date"][5:7])), 0.0) + t["net"]
    out["heat_month"] = [{"y": k[0], "m": k[1], "net": v} for k, v in sorted(mh.items())]
    out["excursion_evidence"]={"state":excursions["state"],"observed":excursions["observed"],
        "unknown":excursions["unknown"],"total":excursions["total"],"groups":excursions["groups"]}
    out["scatter"] = excursions["groups"][0]["scatter"] if excursions["state"]=="available" else []
    return out


def stress_test(D, raw):
    """স্লিপেজ/খরচ/দেরিতে-এন্ট্রি স্ট্রেস: আসল ইঞ্জিনে বাড়িয়ে আবার চালানো"""
    base = norm_settings(raw)
    rows, unavailable = [], []
    g = base["general"]
    for lab, ms, mb, dl in (("এখনকার খরচ", 1, 1, 0), ("স্লিপেজ ×2", 2, 1, 0), ("স্লিপেজ ×3", 3, 1, 0), ("স্লিপেজ ×3 + ব্রোকারেজ ×1.5", 3, 1.5, 0),
                            ("+১ ক্যান্ডেল দেরিতে এন্ট্রি", 1, 1, 1), ("+২ ক্যান্ডেল দেরি + স্লিপেজ ×2", 2, 1, 2)):
        # Like explicit cost scenarios, default delay stresses are relative
        # to the selected strategy. Do not let normalization silently clamp
        # a scenario above the shared five-source-bar limit.
        delay = g["delay"] + dl
        if delay > 5:
            unavailable.append(dict(k=lab, state="total_delay_exceeds_supported_limit",
                                    requested_total_delay_bars=delay, maximum_delay_bars=5))
            continue
        s = copy.deepcopy(base)
        assumed = dict(slip=g["slip"] * ms, brokerage=g["brokerage"] * mb,
                       charges_pct=g["charges_pct"], delay=delay)
        s["general"].update(assumed)
        r = backtest(D, s, light=True)
        a = r["stats"]["all"]
        rows.append({"k": lab, "n": a["n"], "net": a["net"], "pf": a["pf"], "win": a["win"], "dd": a["dd"], "exp": a["exp"],
                     "assumptions": assumed})
    return {"rows": rows, "unavailable": unavailable}



