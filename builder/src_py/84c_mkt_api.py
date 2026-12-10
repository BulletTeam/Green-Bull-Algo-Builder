# ============================================================
# মার্কেট API: Intelligence / Fundamental / Portfolio Analytics / Screen AI + /api/mkt/* ডিসপ্যাচ
# ============================================================
def mkt_global():
    today = db_market_today()
    epoch = dt.date(1970,1,1)
    def one(x):
        sym, name = x
        source = "db" if sym in _DB_INDEX else "web"
        base = dict(sym=sym,name=name,ltp=None,pct=None,spark=[],demo=False,asof=None,source=None)
        try:
            rows, demo, error = md_daily(sym)
            if demo:
                return dict(base,state="demo_blocked",error="Demo data not displayed")
            if error or len(rows)<2:
                raise ValueError("missing daily observations")
            days, closes = [], []
            for row in rows[-30:]:
                stamp, close = row[0], row[4]
                if type(stamp) is not int or type(close) not in (int,float) or not 0<close<10**12:
                    raise ValueError("invalid daily index observation")
                day = epoch + dt.timedelta(days=stamp//86400)
                if day>today or (days and day<=days[-1]):
                    raise ValueError("unordered or future daily index observation")
                days.append(day)
                closes.append(close)
            asof = days[-1].isoformat()
            if (today-days[-1]).days>7:
                return dict(base,state="stale",asof=asof,source=source,error="Stored date is stale")
            return dict(base,state="observed",asof=asof,source=source,ltp=closes[-1],
                        pct=(closes[-1]/closes[-2]-1)*100,spark=[round(v,2) for v in closes])
        except (ValueError,TypeError,OverflowError,IndexError,KeyError,OSError):
            return dict(base,state="unavailable",error="Price unavailable")
    with ThreadPoolExecutor(5) as ex:
        out = list(ex.map(one, GLOBAL_IDX))
    # Price dates alone never verify an exchange is open or closed.
    return {"items": out, "demo": False, "market_status": "unverified"}

def mkt_news(q):
    v, demo, err = md_get("news", q or "Indian stock market", "news", q or "Indian stock market")
    return {"items": v, "demo": demo, "error": err}


def mkt_fund(sym):
    v, demo, err = md_get("info", sym, "quote_info", sym)
    return {"sym": sym, "info": v, "demo": demo, "error": err}


def _portfolio_analytics_core(uid):
    """হোল্ডিং × ডেইলি ক্লোজ → মূল্য, P&L, অ্যালোকেশন; ইকুইটি-কার্ভ = বর্তমান পজিশন ধরে পেছনের ১ বছর (আনুমানিক, লেবেলসহ)"""
    hs = [h for h in STORE.list_holdings(uid) if (h.get("status") or "OPEN") == "OPEN" and (h.get("qty") or 0) > 0]
    if not hs:
        return {"empty": True}
    syms = sorted({h["symbol"] for h in hs})
    data = md_daily_many(syms)
    demo = any(data[s][1] for s in syms)
    rows, tot_v, tot_c, sec = [], 0.0, 0.0, {}
    series = None
    for h in hs:
        rr = data[h["symbol"]][0]
        c = np.array([r[4] for r in rr], dtype=float)
        ltp = float(c[-1])
        val, cost = ltp * h["qty"], h["avg_price"] * h["qty"]
        tot_v += val
        tot_c += cost
        sc = SECTOR_OF.get(h["symbol"], "Other")
        sec[sc] = sec.get(sc, 0) + val
        rows.append({"sym": h["symbol"], "qty": h["qty"], "avg": h["avg_price"], "ltp": ltp, "value": val, "pnl": val - cost, "pnl_pct": (val / cost - 1) * 100 if cost else 0,
                     "day_pct": float((c[-1] / c[-2] - 1) * 100), "sector": sc, "target": h.get("target"), "sl": h.get("sl")})
        s = c[-250:] * h["qty"]
        series = s if series is None else (series[-len(s):] + s[-len(series):] if len(s) != len(series) else series + s)
    n = min(len(series), 250)
    series = np.asarray(series[-n:], dtype=float)
    ret = np.diff(series) / series[:-1]
    cagr = (series[-1] / series[0]) ** (252.0 / max(len(series) - 1, 1)) - 1 if series[0] > 0 else 0
    sharpe = float(ret.mean() / ret.std() * np.sqrt(252)) if ret.std() > 0 else 0
    pk = np.maximum.accumulate(series)
    dd = float(((series - pk) / pk).min() * 100)
    day = sum(r["value"] * r["day_pct"] / (100 + r["day_pct"]) for r in rows)
    bench = None
    try:
        br, bdm, _be = md_daily("^NSEI")
        bc = np.array([r[4] for r in br], dtype=float)[-n:]
        if len(bc) == n:
            bret = np.diff(bc) / bc[:-1]
            var = float(np.var(bret))
            beta = float(np.cov(ret, bret)[0, 1] / var) if var > 0 else 0.0
            alpha = float((ret.mean() - beta * bret.mean()) * 252 * 100)
            bench = {"curve": [round(float(x / bc[0] * series[0]), 2) for x in bc[::max(1, len(bc) // 120)]], "ret_pct": float((bc[-1] / bc[0] - 1) * 100), "beta": beta, "alpha": alpha, "demo": bool(bdm),
                     "corr": float(np.corrcoef(ret, bret)[0, 1])}
    except Exception:
        bench = None
    for r in rows:
        r["weight"] = r["value"] / tot_v * 100
    return {"demo": demo, "value": tot_v, "cost": tot_c, "pnl": tot_v - tot_c, "pnl_pct": (tot_v / tot_c - 1) * 100 if tot_c else 0, "day": day,
            "cagr": cagr * 100, "sharpe": sharpe, "maxdd": dd, "win_days": float((ret > 0).mean() * 100),
            "holdings": sorted(rows, key=lambda r: -r["value"]), "alloc": [{"name": k, "value": v, "pct": v / tot_v * 100} for k, v in sorted(sec.items(), key=lambda kv: -kv[1])],
            "curve": [round(float(x), 2) for x in series[::max(1, len(series) // 120)]],
            "bench": bench, "vol_ann": float(ret.std() * np.sqrt(252) * 100), "total_ret_1y": float((series[-1] / series[0] - 1) * 100), "curve_note": "বর্তমান হোল্ডিং পেছনের ১ বছরে ধরে রাখলে কেমন হতো (আনুমানিক; আসল ট্রেড-ইতিহাস নয়)"}


def _market_ai_core(b, key):
    """Screen AI — গণনা-করা ডেটা প্রসঙ্গ হিসেবে দিয়ে LLM; Key না থাকলে নিয়ম-ভিত্তিক উত্তর"""
    mode, q, sym, lang = b.get("mode") or "ask", str(b.get("q") or "")[:600], (b.get("sym") or "").upper(), b.get("lang") or "bn"
    ctx = []
    if sym:
        cd = mkt_chart_data(sym, lang)
        d = cd["diag"]
        ctx.append("%s সিগন্যাল=%s | বলছে: %s | ভালো: %s | খারাপ: %s" % (sym, d["signal"], "; ".join(d["say"]), "; ".join(d["good"]), "; ".join(d["bad"])))
    else:
        sc = scan({})
        ctx.append("বাজার: " + " | ".join(sc["insight"]))
        ctx.append("টপ গেইনার: " + ", ".join("%s %+.1f%%" % (r["sym"], r["pct"]) for r in sc["gainers"]))
        ctx.append("টপ লুজার: " + ", ".join("%s %+.1f%%" % (r["sym"], r["pct"]) for r in sc["losers"]))
    role = {"ask": "প্রশ্নের উত্তর দাও", "chart": "চার্টটি ব্যাখ্যা করো", "ideas": "২-৩টি ট্রেডিং আইডিয়া দাও (এন্ট্রি/স্টপ/লক্ষ্য শর্তসহ)", "doctor": "স্ট্র্যাটেজির দুর্বলতা খুঁজে সংশোধন প্রস্তাব করো"}.get(mode, "উত্তর দাও")
    if mode == "doctor" and LAST_RUN_SUMMARY.get("txt"):
        ctx.append("শেষ ব্যাকটেস্ট: " + LAST_RUN_SUMMARY["txt"])
    if not key:
        return {"text": "(Key নেই — নিয়ম-ভিত্তিক সারাংশ)\n" + "\n".join(ctx), "rule_based": True}
    sys_ = "তুমি বাংলায় সংক্ষিপ্ত মার্কেট অ্যানালিস্ট। শুধু দেওয়া ডেটা ব্যবহার করো, সংখ্যা বানাবে না, এটি বিনিয়োগ পরামর্শ নয় — কাজ: " + role
    return {"text": llm_call(sys_, "ডেটা:\n" + "\n".join(ctx) + "\n\nব্যবহারকারী: " + q, key, 900), "rule_based": False}


LAST_RUN_SUMMARY = {"txt": ""}


def _market_api_dispatch(path, b, uid):
    if path == "scan":
        return scan(b)
    if path == "chart":
        return mkt_chart_data((b.get("sym") or "RELIANCE").upper(), b.get("lang") or "bn")
    if path == "global":
        return mkt_global()
    if path == "news":
        return mkt_news(b.get("q"))
    if path == "fund":
        return mkt_fund((b.get("sym") or "RELIANCE").upper())
    if path == "portfolio":
        return mkt_portfolio_analytics(uid)
    if path == "source":
        if b.get("pref"):
            md_set_pref(b["pref"])
            MD_CACHE.clear()
        return mdata_status()
    if path == "universe":
        return {"items": [{"sym": s, "sector": c} for s, c in UNIVERSE], "sectors": sorted(set(c for _, c in UNIVERSE))}
    if path == "ai":
        key = llm_key(b.get("key"))
        LLM_OPTS["model"] = (b.get("model") or "").strip() or profile_model(key)
        return mkt_ai(b, key)
    raise ValueError("অজানা API: mkt/" + path)
