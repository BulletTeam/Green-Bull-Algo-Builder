# =====================================================================
#  GB-QAI v4 · এক্সিকিউশন-প্ল্যান ইঞ্জিন
#  ইকুইটি (swing / longterm) ও F&O (buy / sell) — Entry, SL, T1, T2, TG, Breakeven,
#  Trail, Hold, Time-Stop, Exit-trigger ও ঝুঁকি-ভিত্তিক সাইজ। সব সংখ্যা আসল বার/ভোল-সারফেস থেকে।
#  এটি নিয়ম-ভিত্তিক পরিকল্পনা; রিটার্নের নিশ্চয়তা নয় এবং কোনো অর্ডার পাঠানো হয় না।
# =====================================================================

import datetime as _ai_dt
from zoneinfo import ZoneInfo as _ai_zone

AI_DISCLAIMER = "নিয়ম-ভিত্তিক পরিমাণগত পরিকল্পনা; রিটার্নের নিশ্চয়তা নয়। এটি বিনিয়োগ পরামর্শ নয়, অর্ডার স্বয়ংক্রিয়ভাবে পাঠানো হয় না।"


def _ai_px(x, tick=0.05):
    try:
        x = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(x):
        return None
    return round(round(x / tick) * tick, 2)


def _ai_num(d, k, default=None):
    try:
        raw=d.get(k)
        if isinstance(raw,bool):return default
        v=float(raw)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError, OverflowError, AttributeError):
        return default


def _ai_risk_budget(capital,risk_pct):
    capital=_ai_num({"v":capital},"v")
    risk_pct=_ai_num({"v":risk_pct},"v")
    return (capital,risk_pct) if capital is not None and 0<capital<=1e15 and risk_pct is not None and 0<risk_pct<=100 else (None,None)


def _ai_advisory_meta(state):
    return {"analysis_only":True,"execution_eligible":False,"live":False,"evidence_state":state}


def _ai_positive_sequence(bars):
    return (all(v.ndim==1 and np.all(np.isfinite(v)) and np.all((v>0)&(v<1e12)) for v in bars)
            and len({len(v) for v in bars})==1)


def _ai_levels(smc,key):
    values=smc.get(key)
    levels=(_ai_num(value,"p") for value in values) if isinstance(values,(list,tuple)) else ()
    return [v for v in levels if v is not None and 0<v<1e12]


def _ai_local_ema(rows,key,closes,n):
    try:
        values=np.asarray(rows.get(key,()),float)
        if values.shape==closes.shape and np.isfinite(values[-1]) and 0<values[-1]<1e12:
            return float(values[-1])
    except (ValueError,TypeError,OverflowError):
        pass
    return float(closes[-n:].mean()) if len(closes)>=n else None


def _ai_bar_date(ts):
    ts = float(ts)
    if ts > 1e11:
        ts /= 1000.0
    return _ai_dt.datetime.fromtimestamp(ts,_ai_zone("Asia/Kolkata")).date()


def _ai_weekly_atr(h, l, c, n=14):
    """৫-দিনের ব্লক (শেষ থেকে) করে সাপ্তাহিক ATR; ব্লক কম হলে None"""
    m = len(c) // 5
    if m < n + 2:
        return None
    k = m * 5
    hh = h[-k:].reshape(m, 5).max(axis=1)
    ll = l[-k:].reshape(m, 5).min(axis=1)
    cc = c[-k:].reshape(m, 5)[:, -1]
    tr = np.maximum(hh[1:] - ll[1:], np.maximum(np.abs(hh[1:] - cc[:-1]), np.abs(ll[1:] - cc[:-1])))
    return float(tr[-n:].mean())


def build_equity_plan(symbol, rows_a, smc, stats, quant_scores, horizon="swing", capital=500000, risk_pct=1.0, holding=None):
    """ইকুইটির সম্পূর্ণ প্ল্যান। rows_a = analyze_rows(..), smc = smc_zones(..), stats = stock_stats(..),
    quant_scores = {ou_half_life, vcp, regime, ...}। holding দিলে চলমান পজিশনের লাইভ রায়।"""
    horizon = "longterm" if str(horizon).lower().startswith("l") else "swing"
    out = {"ok":False,"symbol":symbol,"horizon":horizon,"disclaimer":AI_DISCLAIMER,
           **_ai_advisory_meta("unavailable")}
    try:
        c = np.asarray(rows_a["c"], float)
        h = np.asarray(rows_a["h"], float)
        l = np.asarray(rows_a["l"], float)
    except (KeyError,TypeError,ValueError,OverflowError):
        out["error"] = "দৈনিক বার অনুপস্থিত"
        return out
    if not _ai_positive_sequence((c,h,l)) or len(c)<30 or np.any(l>c) or np.any(c>h):
        out["error"] = "প্ল্যানের জন্য অন্তত ৩০টি বৈধ দৈনিক বার দরকার"
        return out
    n=len(c)
    capital,risk_pct=_ai_risk_budget(capital,risk_pct)
    if capital is None:
        out["error"]="মূলধন বা ঝুঁকি-সীমা অবৈধ"
        return out
    quant_scores=quant_scores if isinstance(quant_scores,dict) else {}
    stats=stats if isinstance(stats,dict) else {}
    smc=smc if isinstance(smc,dict) else {}
    px = float(c[-1])
    atr = float(tr_calc(h,l,c)[-14:].mean())
    if not atr or atr <= 0:
        out["error"] = "ATR নির্ণয় করা যায়নি"
        return out
    e20 = _ai_local_ema(rows_a,"e20",c,20)
    e50 = _ai_local_ema(rows_a,"e50",c,50)
    sma200 = float(c[-200:].mean()) if n >= 200 else None
    t_half = _ai_num(quant_scores, "ou_half_life")
    vcp = _ai_num(quant_scores, "vcp")
    vol_ratio = _ai_num(stats, "vol_ratio")
    regime = quant_scores.get("regime") or "UNKNOWN"
    sup,res=_ai_levels(smc,"support"),_ai_levels(smc,"resistance")
    fvg=smc.get("fvg")
    bull_fvg=[v for x in fvg if isinstance(x,dict) and x.get("dir")=="bull"
              and (v:=_ai_num(x,"hi")) is not None and 0<v<=px*1.002] if isinstance(fvg,(list,tuple)) else []

    hh20 = float(h[-21:-1].max()) if n > 21 else float(h[:-1].max())
    lvl = min(res) if res else hh20
    # ---- এন্ট্রি মোড ----
    mode, notes = None, []
    brk_ok = vcp is not None and vcp < 0.75 and vol_ratio is not None and vol_ratio >= 1.5
    if brk_ok and ((0 <= lvl - px <= 1.0 * atr) or (0 < px - lvl <= 1.5 * atr)):
        mode = "BREAKOUT"
        entry = max(px, lvl + 0.1 * atr)
        zone = [lvl, lvl + 0.5 * atr]
        notes.append("ভলিউম-সমর্থিত ব্রেকআউট (VCP %.2f, RVOL %.2f)" % (vcp, vol_ratio))
    elif t_half is not None and 3 <= t_half <= 18:
        mode = "PULLBACK"
        cand = [v for v in (e20,e50) if v is not None and v<=px*1.002]
        cand += bull_fvg
        cand += [v for v in sup if v <= px and px - v <= 3.0 * atr]
        cand = [v for v in cand if px - v <= 3.0 * atr]
        if cand:
            entry = max(cand)
            zone = [entry - 0.3 * atr, entry + 0.3 * atr]
            notes.append("OU অর্ধায়ু %.1f দিন: মিন-রিভার্সন পুলব্যাক-জোন (EMA/FVG/সাপোর্ট)" % t_half)
        else:
            entry = px
            zone = [px - 0.3 * atr, px + 0.3 * atr]
            notes.append("পুলব্যাক-জোন পাওয়া যায়নি; বর্তমান দামই রেফারেন্স")
    elif e50 is not None and e20>e50 and px>e20:
        mode = "TREND_CONTINUATION"
        entry = px
        zone = [e20, px]
        notes.append("EMA20 > EMA50 এবং দাম EMA20-এর উপরে: ট্রেন্ড-কন্টিনিউয়েশন")
    else:
        mode = "NO_SETUP"
        entry = max([v for v in (e20,e50) if v is not None and v<=px] or [px])
        zone = [entry - 0.3 * atr, entry + 0.3 * atr]
        notes.append("সেটআপ অনুপস্থিত: ট্রেন্ড/ব্রেকআউট/পুলব্যাক কোনো শর্তই পূর্ণ নয়")
    entry = float(entry)

    # ---- স্টপ-লস ----
    thesis = []
    if horizon == "swing":
        under = [v for v in sup if v < entry]
        s0 = max(under) if under else float(l[-10:].min())
        sl = min(s0 - 0.5 * atr, entry - 2.0 * atr)
        R = min(max(entry - sl, 1.0 * atr), 0.08 * entry)
    else:
        watr = _ai_weekly_atr(h, l, c, 14)
        if n >= 200 and watr:
            sl = max(entry - 3.5 * watr, sma200 - 1.5 * atr)
        else:
            sl = entry * 0.88
            notes.append("২০০টির কম বার: SL = এন্ট্রির ১২% নিচে (SMA200 অনুপলব্ধ)")
        R = min(max(entry - sl, 1.5 * atr), 0.25 * entry)
        thesis = ["সাপ্তাহিক ক্লোজ SL (%s) এর নিচে গেলে থিসিস বাতিল" % _ai_px(entry - R),
                  "২ সপ্তাহ টানা SMA200 (%s) এর নিচে ক্লোজ হলে ট্রেন্ড-ভঙ্গ" % (_ai_px(sma200) if sma200 else "প্রযোজ্য নয়"),
                  "ফান্ডামেন্টাল স্কোর সেক্টর-মিডিয়ানের নিচে নামলে বা ধারাবাহিক আয়-হ্রাসে পুনর্মূল্যায়ন"]
    sl = entry - R

    # ---- টার্গেট ----
    t1 = entry + 1.5 * R
    near_res = [v for v in res if v > entry]
    if near_res and min(near_res) - entry >= 1.2 * R and min(near_res) < t1:
        t1 = min(near_res)
    t2 = entry + 2.5 * R
    tg = entry + 4.0 * R if horizon == "swing" else None
    tg_ref = entry + 6.0 * R if horizon == "longterm" else None
    rounded=[_ai_px(v) for v in (sl,entry,t1,t2)]
    if not (0<rounded[0]<rounded[1]<rounded[2]<=rounded[3]):
        out["error"]="টিক-সাইজে এন্ট্রি, স্টপ ও টার্গেট আলাদা নয়"
        return out
    rr1 = (t1 - entry) / R
    rr2 = (t2 - entry) / R
    gate_ok = (rr1 >= 1.5 - 1e-9) if horizon == "swing" else (rr2 >= 2.5 - 1e-9)
    better = (t1 + 1.5 * sl) / 2.5 if horizon == "swing" else None

    # ---- ট্রেইল / সময় ----
    hh22 = float(h[-22:].max())
    hh60 = float(h[-60:].max()) if n >= 60 else float(h.max())
    atr14 = float(tr_calc(h, l, c)[-14:].mean())
    trail_now = (hh22 - 2.5 * atr14) if horizon == "swing" else (hh60 - 3.5 * atr14)
    th = t_half if (t_half is not None and t_half > 0) else 8.0
    time_stop = int(max(10, round(1.5 * th)))
    hold = (["দৈনিক ক্লোজ EMA20 (%s) এর উপরে থাকা" % _ai_px(e20), "দাম SL (%s) এর উপরে থাকা" % _ai_px(sl),
             "T1 (%s) এর আগে ভলিউম ক্রমাগত শুকিয়ে না যাওয়া" % _ai_px(t1)] if horizon == "swing" else
            ["সাপ্তাহিক ক্লোজ SL (%s) এর উপরে" % _ai_px(sl), "ত্রৈমাসিক পর্যালোচনায় আয়/মার্জিন ট্রেন্ড অক্ষুণ্ণ", "দাম SMA200-এর উপরে বা তার কাছাকাছি"])
    exit_trig = ["দৈনিক ক্লোজ SL (%s) এর নিচে" % _ai_px(sl),
                 "Chandelier ট্রেইল (%s) ভাঙলে অবশিষ্ট অংশ বন্ধ" % ("HH22−2.5×ATR14" if horizon == "swing" else "HH60−3.5×ATR14"),
                 "%d ট্রেডিং-দিনে লাভ +0.5R (%s) না পেলে সময়-ভিত্তিক প্রস্থান" % (time_stop, _ai_px(entry + 0.5 * R))]
    if horizon == "longterm":
        exit_trig.append("ত্রৈমাসিক পর্যালোচনা: থিসিস-ভঙ্গ নিয়মের যেকোনো একটি ঘটলে প্রস্থান")

    # ---- সাইজিং ----
    eff = risk_pct * (0.5 if regime == "BEAR_VOLATILE" else 1.0)
    qty = int(math.floor(capital * eff / 100.0 / R)) if R > 0 else 0
    cap_q = int(math.floor(0.15 * capital / entry))
    capped = qty > cap_q
    qty = max(0, min(qty, cap_q))
    sizing = {"capital": _f(capital, 0), "risk_pct_input": risk_pct, "risk_pct_effective": _f(eff, 3), "risk_per_share": _f(R, 2),
              "qty": qty, "position_value": _f(qty * entry, 0), "risk_amount": _f(qty * R, 0), "capped_at_15pct": capped,
              "note": "BEAR_VOLATILE রেজিমে ঝুঁকি ৫০% কমানো হয়েছে" if regime == "BEAR_VOLATILE" else ""}
    if qty < 1:
        sizing["note"] = (sizing["note"] + " মূলধন/ঝুঁকি-সীমায় ন্যূনতম ১ শেয়ারও হয় না").strip()

    near = abs(px - entry) <= 0.25 * atr
    if mode == "NO_SETUP":
        verdict = "AVOID"
    elif not gate_ok:
        verdict = "WAIT_BETTER_PRICE"
        notes.append("R:R গেট ব্যর্থ (T1 R:R %.2f, T2 R:R %.2f)" % (rr1, rr2))
    elif mode == "BREAKOUT":
        verdict = "BUY_NOW" if px >= lvl else "BUY_ON_PULLBACK"
    else:
        verdict = "BUY_NOW" if near else "BUY_ON_PULLBACK"
    if verdict == "BUY_ON_PULLBACK" and mode == "BREAKOUT":
        verdict = "BUY_ON_BREAKOUT"

    book = [35, 35, 30]
    plan = {
        "ok":True,"symbol":symbol,"horizon":horizon,"disclaimer":AI_DISCLAIMER,"verdict":verdict,"mode":mode,
        **_ai_advisory_meta("historical_unverified"),"basis":"stored_history_not_current_quote",
        "ltp": _ai_px(px), "entry": _ai_px(entry), "entry_zone": [_ai_px(zone[0]), _ai_px(zone[1])], "sl": _ai_px(sl),
        "risk_per_share": _f(R, 2), "atr": _f(atr, 2),
        "t1": _ai_px(t1), "t1_book_pct": book[0], "t2": _ai_px(t2), "t2_book_pct": book[1],
        "tg": _ai_px(tg) if tg else None, "tg_ref": _ai_px(tg_ref) if tg_ref else None,
        "tg_rule": "চূড়ান্ত টার্গেট +4R" if horizon == "swing" else "TRAIL_RUNNER: নির্দিষ্ট টার্গেট নেই; রেফারেন্স +6R (%s), অবশিষ্ট ৩০%% ট্রেইলে" % _ai_px(tg_ref),
        "tg_book_pct": book[2], "rr_t1": _f(rr1, 2), "rr_t2": _f(rr2, 2), "rr_gate_ok": gate_ok,
        "better_entry_below": _ai_px(better) if better else None,
        "breakeven": {"trigger": _ai_px(entry + 1.2 * R), "rule": "T1 ছোঁয়া বা +1.2R হলে SL = এন্ট্রি মূল্য"},
        "trail": {"type": "Chandelier", "rule": "HH22−2.5×ATR14" if horizon == "swing" else "HH60−3.5×ATR14", "trail_sl": _ai_px(max(trail_now, sl)),
                  "active_after": "T1"},
        "hold_conditions": hold, "time_stop_days": time_stop, "time_stop_rule": "%d ট্রেডিং-দিনের মধ্যে লাভ < +0.5R হলে প্রস্থান" % time_stop,
        "exit_triggers": exit_trig, "thesis_break_rules": thesis, "sizing": sizing, "notes": notes,
        "context": {"ema20": _ai_px(e20), "ema50": _ai_px(e50), "sma200": _ai_px(sma200) if sma200 else None, "ou_half_life": _f(t_half, 2),
                    "vcp": _f(vcp, 3), "vol_ratio": _f(vol_ratio, 2), "regime": regime},
    }
    if holding:
        plan["position"] = _ai_equity_holding(plan, holding, px, c, h, l, atr14, e20, time_stop, rows_a)
        plan["verdict_entry"] = verdict
        plan["verdict"] = plan["position"]["verdict"]
    return plan


def _ai_equity_holding(plan, hd, px, c, h, l, atr14, e20, time_stop, rows_a):
    """চলমান হোল্ডিংয়ের লাইভ রায় — সংখ্যাসহ"""
    avg = _ai_num(hd, "avg_price")
    qty = _ai_num(hd, "qty", 0.0)
    if not avg or avg<=0 or qty<=0:
        return {"verdict": "INSUFFICIENT_DATA", "reason": "গড় ক্রয়মূল্য অনুপস্থিত"}
    sl_in = _ai_num(hd, "sl")
    tgt_in = _ai_num(hd, "target")
    alerts = []
    if not sl_in or sl_in >= avg:
        alerts.append("বৈধ SL সেট করা নেই")
    sl_h = sl_in if (sl_in and sl_in < avg) else None
    if tgt_in is None or tgt_in <= avg:
        alerts.append("টার্গেট সেট করা নেই")
    if sl_h is None:
        sl_h = avg - plan["risk_per_share"] if plan["horizon"] == "swing" else avg - plan["risk_per_share"]
        sl_h = float(sl_h)
    R = avg - sl_h
    pnl = (px - avg) * qty
    rm = (px - avg) / R if R > 0 else 0.0
    days = None
    bd = hd.get("buy_date")
    if bd:
        try:
            d0 = _ai_dt.date.fromisoformat(str(bd)[:10])
            days = int(np.busday_count(d0, _ai_bar_date(rows_a["t"][-1])))
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError):
            days = None
    hh = float(h[-22:].max()) if plan["horizon"] == "swing" else float(h[-60:].max())
    trail = hh - (2.5 if plan["horizon"] == "swing" else 3.5) * atr14
    t1 = avg + 1.5 * R
    t2 = avg + 2.5 * R
    if px <= sl_h:
        v, why = "EXIT_NOW", "দাম SL (%s) ভেঙেছে; অবিলম্বে বন্ধ করুন" % _ai_px(sl_h)
    elif days is not None and days >= time_stop and rm < 0.5:
        v, why = "TIME_EXIT", "%d ট্রেডিং-দিন পার, লাভ %.2fR (<0.5R); সময়-ভিত্তিক প্রস্থান" % (days, rm)
    elif px >= t2:
        v, why = "BOOK_PARTIAL", "T2 (%s) অর্জিত; আরও ৩৫%% বুক করে অবশিষ্টাংশ ট্রেইলে রাখুন" % _ai_px(t2)
    elif px >= t1:
        v, why = "BOOK_PARTIAL", "T1 (%s) অর্জিত; ৩৫%% বুক করুন ও SL এন্ট্রিতে (%s) আনুন" % (_ai_px(t1), _ai_px(avg))
    elif rm >= 1.2 and trail > sl_h:
        v, why = "TRAIL_SL", "লাভ %.2fR; SL বাড়িয়ে %s করুন" % (rm, _ai_px(max(trail, avg)))
    else:
        v, why = "HOLD", "SL অক্ষত, লাভ %.2fR; হোল্ড-শর্ত বহাল" % rm
    return {"verdict": v, "reason": why, "ltp": _ai_px(px), "avg_price": _ai_px(avg), "qty": qty, "unrealized_pnl": _f(pnl, 0),
            "unrealized_pct": _f((px / avg - 1) * 100, 2), "r_multiple": _f(rm, 2), "days_held": days, "sl_used": _ai_px(sl_h),
            "new_sl": _ai_px(max(trail, avg)) if v == "TRAIL_SL" else (_ai_px(avg) if (v == "BOOK_PARTIAL" and px >= t1) else None),
            "t1": _ai_px(t1), "t2": _ai_px(t2), "chandelier": _ai_px(trail), "alerts": alerts}


# ---------------------------------------------------------------------
#  F&O
# ---------------------------------------------------------------------

def _ai_strike_for_delta(S, T, sig, typ, target, step):
    """BS-ডেল্টা ≈ target (পরম মান) হয় এমন স্ট্রাইক (step-এ রাউন্ড)"""
    lo, hi = (S, S * 1.25) if typ == "CE" else (S * 0.75, S)
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        dl = abs(float(bs_greeks(S, mid, T, sig, typ)["delta"]))
        if typ == "CE":
            lo, hi = (mid, hi) if dl > target else (lo, mid)
        else:
            lo, hi = (lo, mid) if dl > target else (mid, hi)
    k = 0.5 * (lo + hi)
    return float(round(k / step) * step)


def _ai_hm(s, default=0):
    try:
        a, b = str(s).split(":")
        h,m=int(a),int(b)
        return h*60+m if 0<=h<24 and 0<=m<60 else default
    except (ValueError, AttributeError):
        return default


def build_fno_plan(inst, fno_state, capital=500000, risk_pct=1.0, style="auto", bt_diag=None, open_pos=None):
    """F&O প্ল্যান: regime ∈ {TREND_EXPANSION, MEAN_REVERT_RANGE, VOL_SHOCK, DEAD_CHOP}"""
    out={"ok":False,"inst":inst,"disclaimer":AI_DISCLAIMER,"verdict":"NO_TRADE",
         **_ai_advisory_meta("unavailable")}
    st=fno_state if isinstance(fno_state,dict) else {}
    if st.get("ok") is not True:
        return dict(out,error=st.get("error") or "F&O অবস্থা অনুপলব্ধ")
    regime=st.get("regime")
    if regime not in ("TREND_EXPANSION","MEAN_REVERT_RANGE","VOL_SHOCK","DEAD_CHOP"):
        return dict(out,error="রেজিম অনুপলব্ধ")
    if style not in ("auto","buy","buying","scalp","sell","selling"):
        return dict(out,error="স্টাইল অবৈধ")
    if regime=="DEAD_CHOP":
        return dict(out,regime=regime,reason="ডেড-চপ রেজিমে অপেক্ষা করুন")
    surf=st.get("vol_surface")
    if not isinstance(surf,dict) or surf.get("available") is not True:
        return dict(out,error="ভোল-সারফেস অনুপলব্ধ")
    feat=st.get("features") if isinstance(st.get("features"),dict) else {}
    bt=bt_diag if isinstance(bt_diag,dict) else {}
    capital,risk_pct=_ai_risk_budget(capital,risk_pct)
    spot,lot,dte,T,step=(_ai_num(st,k) for k in ("spot","lot","dte","T_years","strike_step"))
    atm_iv,em,atm_k=(_ai_num(surf,k) for k in ("atm_iv","expected_move","atm_strike"))
    now_m=_ai_hm(st.get("time"),None)
    sq=_ai_num(st,"sqoff_min",915.0)
    if (capital is None or spot is None or not 0<spot<1e12
            or lot is None or not lot.is_integer() or not 1<=lot<=1e6
            or dte is None or not dte.is_integer() or not 0<=dte<=366
            or T is None or not 0<T<=2 or step is None or not 0<step<spot
            or atm_iv is None or not 0<atm_iv<=1000 or em is None or not 0<em<1e12
            or atm_k is None or not 0<atm_k<1e12 or now_m is None or not 0<sq<1440
            or not sq.is_integer()):
        return dict(out,error="সঠিক বাজারদর, মেয়াদ, সময়, লট বা ঝুঁকির তথ্য অনুপলব্ধ")
    lot,dte,sq=int(lot),int(dte),int(sq)
    if now_m>=sq:
        return dict(out,regime=regime,reason="স্কয়ার-অফ সময় পেরিয়েছে")
    base={"ok":True,"inst":inst,"regime":regime,"disclaimer":AI_DISCLAIMER,
          "spot":spot,"dte":dte,"lot":lot,"data_tier":st.get("data_tier"),
          **_ai_advisory_meta("model_only"),
          "price_basis":"ATM IV / BS-মডেল; বর্তমান কোট বা পূরণমূল্য যাচাই হয়নি"}
    atm_iv/=100.0
    kill=_ai_num(bt,"kill_switch")
    if kill is None or kill<=0:kill=0.02*capital
    risk_amt=capital*risk_pct/100.0
    if regime == "VOL_SHOCK":
        risk_amt *= 0.5
    is_sell = style in ("sell", "selling") or (style == "auto" and regime in ("MEAN_REVERT_RANGE", "VOL_SHOCK"))
    is_buy = style in ("buy", "buying", "scalp") or (style == "auto" and regime == "TREND_EXPANSION")
    if style == "scalp":
        is_sell = False
    direction = st.get("direction")
    plan = dict(base)
    kq = _ai_num(bt, "kelly_q")
    if kq is not None and not 0<kq<=1:kq=None

    if is_buy and not is_sell:
        if direction not in ("BULL", "BEAR"):
            plan.update({"verdict": "NO_TRADE", "reason": "দিক অস্পষ্ট (VWAP/ফ্লো/মোমেন্টাম সমন্বিত নয়); কেনার এন্ট্রি নেই"})
            return plan
        typ = "CE" if direction == "BULL" else "PE"
        gk = bs_greeks(spot, atm_k, T, atm_iv, typ)
        d_atm = abs(float(gk["delta"]))
        K = atm_k
        if d_atm < 0.55:
            K2 = atm_k - step if typ == "CE" else atm_k + step
            d2 = abs(float(bs_greeks(spot, K2, T, atm_iv, typ)["delta"]))
            if 0.55 <= d2 <= 0.65:
                K = K2
        if K == atm_k:
            entry = _ai_num(surf,"ce_prem" if typ=="CE" else "pe_prem")
        else:
            entry = float(bs_price(spot, K, T, atm_iv, typ))
        delta = abs(float(bs_greeks(spot,K,T,atm_iv,typ)["delta"]))
        if entry is None or not math.isfinite(entry) or not 0<entry<1e12 or not 0<delta<=1:
            return dict(out,regime=regime,error="বৈধ প্রিমিয়াম বা ডেল্টা অনুপলব্ধ")
        atr_s = _ai_num(feat, "atr", 0.0) or 0.0
        slp = min(0.25 * entry, delta * 1.2 * atr_s) if atr_s > 0 else 0.25 * entry
        slp = max(slp, 0.05 * entry)
        notes = []
        # Historical percentiles describe different modeled outcomes, not an
        # instruction to widen today's stop or change the trailing rule.
        if bt.get("excursion_basis")=="single_entry_premium_pct":
            mae=bt.get("mae_w")
            if isinstance(mae,(list,tuple)) and len(mae)>2:
                p90=_ai_num({"value":mae[2]},"value")
                if p90 is not None and p90>=0:
                    notes.append("Historical premium-based winning-trade P90 MAE %.1f%%; descriptive only, stop unchanged." % p90)
        R = slp
        sl = entry - R
        t1 = entry + 1.2 * R
        t2 = entry + 2.2 * R
        tg_cap = entry + delta * 0.85 * em
        tg = min(entry + 3.5 * R, tg_cap)
        tg = max(tg, t1 + 0.05)
        t2 = min(t2, tg)
        # Giveback is percentage points of modeled return, not a percentage
        # fall from peak premium. Do not translate it into a trailing order.
        trail = 0.12
        sgn = 1 if typ == "CE" else -1
        spot_at = lambda p: spot + sgn * (p - entry) / delta
        tstop = 10 if dte == 0 else 20
        per_lot = R * lot
        lots = int(math.floor(risk_amt / per_lot)) if per_lot > 0 else 0
        lots_cap = int(math.floor(0.20 * capital / (entry * lot)))
        lots = min(lots, lots_cap)
        if kq:
            lots = min(lots, max(0, int(math.floor(kq * capital / per_lot))))
        verdict = "BUY_NOW" if lots >= 1 else "AVOID"
        if lots < 1:
            notes.append("ঝুঁকি/মূলধন-সীমায় ১ লটও হয় না")
        plan.update({
            "verdict": verdict, "strategy": "LONG_%s" % typ, "style": "buy", "leg": {"opt": typ, "strike": K, "action": "BUY", "moneyness": "ATM" if K == atm_k else "1-step ITM", "delta": _f(delta, 3), "premium_model": _ai_px(entry)},
            "entry": _ai_px(entry), "sl": _ai_px(sl), "risk_per_unit": _f(R, 2),
            "t1": _ai_px(t1), "t1_book_pct": 50, "t1_spot": _ai_px(spot_at(t1)), "t2": _ai_px(t2), "t2_book_pct": 25, "tg": _ai_px(tg), "tg_book_pct": 25, "tg_spot": _ai_px(spot_at(tg)),
            "rr_t1": 1.2, "rr_t2": _f((t2 - entry) / R, 2), "rr_tg": _f((tg - entry) / R, 2),
            "breakeven": {"trigger": _ai_px(t1), "rule": "T1 ছুঁলে ৫০% বুক ও SL = এন্ট্রি প্রিমিয়াম"},
            "trail": {"type": "পিক-ট্রেইল", "pct_from_peak": _f(trail * 100, 1), "active_after": "T1", "rule": "T1-এর পর সর্বোচ্চ প্রিমিয়াম থেকে %.0f%% নামলে বাকি অংশ বন্ধ" % (trail * 100)},
            "time_stop_min": tstop, "time_stop_rule": "%d মিনিটের মধ্যে লাভ < +0.5R (%s) হলে প্রস্থান" % (tstop, _ai_px(entry + 0.5 * R)),
            "hold_conditions": ["স্পট VWAP-এর %s থাকা" % ("উপরে" if typ == "CE" else "নিচে"), "রেজিম TREND_EXPANSION বহাল", "প্রিমিয়াম SL (%s) এর উপরে" % _ai_px(sl)],
            "exit_triggers": ["প্রিমিয়াম SL (%s) স্পর্শ" % _ai_px(sl), "রেজিম MEAN_REVERT_RANGE / DEAD_CHOP-এ বদলালে", "স্পট VWAP উল্টো দিকে ক্লোজ", "%s এ বাধ্যতামূলক স্কয়ার-অফ" % ("%02d:%02d" % divmod(sq, 60))],
            "sizing": {"lots": lots, "qty": lots * lot, "premium_outlay": _f(lots * lot * entry, 0), "risk_amount": _f(lots * per_lot, 0), "risk_budget": _f(risk_amt, 0),
                       "cut_vol_shock": regime == "VOL_SHOCK", "quarter_kelly_applied": bool(kq)},
            "notes": notes,
        })
        if open_pos:
            plan["position"] = _ai_fno_buy_pos(plan, open_pos, trail, tstop, regime, now_m, sq, entry, R)
        return plan

    # ---- সেলিং ----
    bf=_ai_num(surf,"bf_25d")
    calm=bf is None or bf<1.0
    ic = regime == "VOL_SHOCK" or not calm
    ivc=_ai_num(surf,"iv_25d_ce")
    ivp=_ai_num(surf,"iv_25d_pe")
    ivc=ivc/100.0 if ivc is not None and 0<ivc<=1000 else atm_iv
    ivp=ivp/100.0 if ivp is not None and 0<ivp<=1000 else atm_iv
    legs = []
    if ic:
        kc = _ai_strike_for_delta(spot, T, ivc, "CE", 0.20, step)
        kp = _ai_strike_for_delta(spot, T, ivp, "PE", 0.20, step)
        wc = _ai_strike_for_delta(spot, T, ivc, "CE", 0.08, step)
        wp = _ai_strike_for_delta(spot, T, ivp, "PE", 0.08, step)
        wc = max(wc, kc + step)
        wp = min(wp, kp - step)
        legs = [("SELL", "CE", kc, ivc), ("SELL", "PE", kp, ivp), ("BUY", "CE", wc, ivc), ("BUY", "PE", wp, ivp)]
        name = "IRON_CONDOR"
    elif regime == "MEAN_REVERT_RANGE" and (dte or 0) <= 1:
        legs = [("SELL", "CE", atm_k, atm_iv), ("SELL", "PE", atm_k, atm_iv)]
        name = "SHORT_STRADDLE"
    else:
        kc = _ai_strike_for_delta(spot, T, ivc, "CE", 0.20, step)
        kp = _ai_strike_for_delta(spot, T, ivp, "PE", 0.20, step)
        legs = [("SELL", "CE", kc, ivc), ("SELL", "PE", kp, ivp)]
        name = "SHORT_STRANGLE"
    lg = []
    for a, typ, K, iv in legs:
        pr = float(bs_price(spot, K, T, iv, typ))
        if not 0<K<1e12 or not 0<pr<1e12:
            return dict(out,regime=regime,error="বৈধ লেগ-মডেল অনুপলব্ধ")
        lg.append({"action":a,"opt":typ,"strike":K,"premium_model":_ai_px(pr),
                   "delta":_f(float(bs_greeks(spot,K,T,iv,typ)["delta"]),3)})
    credit = sum(x["premium_model"] * (1 if x["action"] == "SELL" else -1) for x in lg)
    if credit <= 0:
        plan.update({"verdict": "NO_TRADE", "reason": "নেট ক্রেডিট ধনাত্মক নয়; স্ট্রাকচার অকার্যকর"})
        return plan
    leg_sl = 25.0 if dte == 0 else 30.0
    shorts = [x for x in lg if x["action"] == "SELL"]
    long_ = [x for x in lg if x["action"] == "BUY"]
    pct = 0.13
    side_m = {}
    for s_ in shorts:
        nk = pct * spot * lot
        hedge = next((x for x in long_ if x["opt"] == s_["opt"]), None)
        if hedge:
            w = abs(hedge["strike"] - s_["strike"]) * lot
            nk = min(nk, w + 0.01 * spot * lot)
        side_m[s_["opt"]] = nk
    mv = sorted(side_m.values(), reverse=True)
    margin_lot = mv[0] + (0.3 * mv[1] if len(mv) > 1 else 0.0)
    basket_sl = min(0.015 * capital, kill)
    if regime == "VOL_SHOCK":
        basket_sl *= 0.5
    short_prem = sum(x["premium_model"] for x in shorts)
    per_lot_risk = (leg_sl / 100.0) * short_prem * lot
    lots = int(math.floor(basket_sl / per_lot_risk)) if per_lot_risk > 0 else 0
    lots_m = int(math.floor(0.60 * capital / margin_lot)) if margin_lot > 0 else 0
    lots = min(lots, lots_m)
    if kq:
        lots = min(lots, max(0, int(math.floor(kq * capital / per_lot_risk)))) if per_lot_risk > 0 else lots
    ccred=credit*lot
    widths=[abs(h["strike"]-s_["strike"]) for s_ in shorts for h in long_ if h["opt"]==s_["opt"]]
    max_loss=(max(widths)-credit)*lot if len(widths)==len(shorts)==2 else None
    if max_loss is not None and max_loss<=0:
        return dict(out,regime=regime,error="মডেল ক্রেডিট ও হেজের প্রস্থ মেলে না")
    lots=min(lots,int(math.floor(basket_sl/max_loss))) if max_loss is not None else 0
    t1c, t2c, tgc = 0.40, 0.65, 0.80
    notes = []
    if max_loss is None:
        notes.append("সর্বোচ্চ ক্ষতি সীমাবদ্ধ নয়; স্টপকে ক্ষতির গ্যারান্টি ধরা হয়নি")
    if lots < 1:
        notes.append("মূলধন/মার্জিনে ১ লটও হয় না (অনুমানিক মার্জিন/লট ₹%s)" % format(int(margin_lot), ","))
    plan.update({
        "verdict": "SELL_NOW" if lots >= 1 else "AVOID", "strategy": name, "style": "sell", "legs": lg,
        "net_credit_per_unit": _ai_px(credit), "net_credit_per_lot": _f(ccred, 0),
        "entry": _ai_px(credit), "entry_rule": "নেট ক্রেডিট ≥ %s (প্রতি ইউনিট)" % _ai_px(credit * 0.95),
        "sl": {"leg_sl_pct": leg_sl, "basket_mtm_sl": _f(basket_sl, 0)},
        "leg_sl_pct": leg_sl, "leg_sl_rule": "প্রতি শর্ট লেগে প্রিমিয়াম +%.0f%% এ SL; একটি লেগ SL হলে অপর লেগের SL = কস্ট (SL-to-Cost)" % leg_sl,
        "basket_mtm_sl": _f(basket_sl, 0), "basket_sl_rule": "বাস্কেট MTM লস ₹%s ছুঁলে সব লেগ বন্ধ" % format(int(basket_sl), ","),
        "t1": {"decay_pct": 40, "credit_remaining": _ai_px(credit * (1 - t1c)), "book_pct": 40}, "t2": {"decay_pct": 65, "credit_remaining": _ai_px(credit * (1 - t2c)), "book_pct": 30},
        "tg": {"decay_pct": 80, "credit_remaining": _ai_px(credit * (1 - tgc)), "book_pct": 30},
        "breakeven": {"trigger": "T1 (৪০% ক্ষয়)", "rule": "T1-এ বাস্কেটের SL এন্ট্রি-ক্রেডিটে (ব্রেকইভেন) আনুন"},
        "trail": {"type": "ক্রেডিট-ডিকে ট্রেইল", "rule": "T2-এর পর SL = T1-লাভ লক"},
        "time_stop_rule": "%02d:%02d এ বাধ্যতামূলক স্কয়ার-অফ; ভোল-শক/ট্রেন্ড-ফ্লিপে আগেই প্রস্থান" % divmod(sq, 60),
        "hold_conditions": ["রেজিম MEAN_REVERT_RANGE / ক্যাম রেঞ্জ বহাল", "স্পট ব্রেকইভেন-সীমার মধ্যে", "বাস্কেট MTM SL-এর উপরে"],
        "exit_triggers": ["বাস্কেট MTM SL", "রেজিম TREND_EXPANSION + VOL_SHOCK-এ ফ্লিপ", "%02d:%02d স্কয়ার-অফ" % divmod(sq, 60), "স্পট শর্ট স্ট্রাইকের ০.২Δ সীমা ছুঁলে হেজ/বন্ধ"],
        "breakevens": [_ai_px(min(x["strike"] for x in shorts) - credit), _ai_px(max(x["strike"] for x in shorts) + credit)],
        "max_loss_per_lot":_f(max_loss,2),"loss_bound_state":"modeled_defined_risk" if max_loss is not None else "unbounded",
        "sizing": {"lots": lots, "qty": lots * lot, "margin_per_lot_est": _f(margin_lot, 0), "margin_used_est": _f(lots * margin_lot, 0), "risk_budget": _f(basket_sl, 0),
                   "cut_vol_shock": regime == "VOL_SHOCK", "quarter_kelly_applied": bool(kq), "margin_note": "মার্জিন অনুমানিক (নোশনালের 13%); ব্রোকারের SPAN মার্জিন মিলিয়ে নিন"},
        "notes": notes,
    })
    if open_pos:
        plan["position"] = _ai_fno_sell_pos(plan, open_pos, regime, now_m, sq, basket_sl)
    return plan


def _ai_fno_buy_pos(plan, op, trail, tstop, regime, now_m, sq, entry0, R0):
    ltp = _ai_num(op, "ltp")
    en = _ai_num(op, "entry", entry0)
    sl = _ai_num(op, "sl", plan["sl"])
    peak = max(_ai_num(op, "peak", ltp or en) or en, ltp or en)
    held = _ai_num(op, "minutes_held", 0.0)
    if ltp is None:
        return {"verdict": "INSUFFICIENT_DATA", "reason": "লাইভ প্রিমিয়াম (ltp) অনুপস্থিত"}
    rm = (ltp - en) / R0
    t1, t2 = plan["t1"], plan["t2"]
    if now_m >= sq:
        v, why = "EXIT_NOW", "স্কয়ার-অফ সময় পার"
    elif ltp <= sl:
        v, why = "EXIT_NOW", "প্রিমিয়াম SL (%s) স্পর্শ" % _ai_px(sl)
    elif regime in ("MEAN_REVERT_RANGE", "DEAD_CHOP"):
        v, why = "EXIT_NOW", "রেজিম %s-এ বদলেছে; ট্রেন্ড-বাই-এর ভিত্তি নেই" % regime
    elif ltp >= t1 and ltp <= peak * (1 - trail):
        v, why = "EXIT_NOW", "পিক (%s) থেকে %.0f%% নেমেছে; ট্রেইল ভঙ্গ" % (_ai_px(peak), trail * 100)
    elif ltp >= t2:
        v, why = "BOOK_PARTIAL", "T2 (%s) অর্জিত; ২৫%% বুক করুন" % _ai_px(t2)
    elif ltp >= t1 and sl < en:
        v, why = "MOVE_SL_TO_BE", "T1 (%s) অর্জিত; ৫০%% বুক করে SL = %s" % (_ai_px(t1), _ai_px(en))
    elif ltp >= t1:
        v, why = "TRAIL", "ট্রেইল সক্রিয়: পিক (%s) থেকে %.0f%% নিচে বন্ধ" % (_ai_px(peak), trail * 100)
    elif held >= tstop and rm < 0.5:
        v, why = "EXIT_NOW", "%d মিনিটে লাভ %.2fR (<0.5R); সময়-ভিত্তিক প্রস্থান" % (held, rm)
    else:
        v, why = "HOLD", "SL অক্ষত, লাভ %.2fR" % rm
    return {"verdict": v, "reason": why, "ltp": _ai_px(ltp), "r_multiple": _f(rm, 2), "peak": _ai_px(peak), "trail_exit_below": _ai_px(peak * (1 - trail)) if ltp >= t1 else None}


def _ai_fno_sell_pos(plan, op, regime, now_m, sq, basket_sl):
    mtm = _ai_num(op, "mtm")
    cred = _ai_num(op, "credit_total")
    if mtm is None or not cred or cred <= 0:
        return {"verdict": "INSUFFICIENT_DATA", "reason": "MTM বা মোট ক্রেডিট অনুপস্থিত"}
    decay = mtm / cred
    if now_m >= sq:
        v, why = "EXIT_NOW", "স্কয়ার-অফ সময় পার"
    elif mtm <= -basket_sl:
        v, why = "EXIT_NOW", "বাস্কেট MTM SL (₹%s) ভেঙেছে" % format(int(basket_sl), ",")
    elif regime == "VOL_SHOCK" and plan.get("direction") in ("BULL", "BEAR") or (regime == "TREND_EXPANSION"):
        v, why = "EXIT_NOW", "রেজিম %s-এ ফ্লিপ; শর্ট-প্রিমিয়ামের ভিত্তি নেই" % regime
    elif decay >= 0.80:
        v, why = "EXIT_NOW", "ক্রেডিটের ৮০%% ক্ষয় (TG) অর্জিত"
    elif decay >= 0.65:
        v, why = "BOOK_PARTIAL", "ক্রেডিটের ৬৫%% ক্ষয় (T2); ৩০%% বুক করুন"
    elif decay >= 0.40:
        v, why = "MOVE_SL_TO_BE", "ক্রেডিটের ৪০%% ক্ষয় (T1); ৪০%% বুক করে বাস্কেট SL ব্রেকইভেনে আনুন"
    else:
        v, why = "HOLD", "ক্ষয় %.0f%%, SL অক্ষত" % (decay * 100)
    return {"verdict": v, "reason": why, "decay_pct": _f(decay * 100, 1), "mtm": _f(mtm, 0)}
