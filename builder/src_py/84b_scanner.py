# ============================================================
# স্ক্যানার + ইন্ডিকেটর + ডায়াগনসিস (শুধু numpy/pandas; কোনো look-ahead নেই — সব মান বন্ধ বারের)
# ============================================================
def _ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()


def macd_calc(c, f=12, s=26, g=9):
    m = _ema(c, f) - _ema(c, s)
    sg = pd.Series(m).ewm(span=g, adjust=False, min_periods=g).mean().to_numpy()
    return m, sg, m - sg


def bb_calc(c, n=20, k=2.0):
    s = pd.Series(c)
    mid = s.rolling(n).mean()
    sd = s.rolling(n).std(ddof=0)
    return (mid + k * sd).to_numpy(), mid.to_numpy(), (mid - k * sd).to_numpy()


def _arr(rows):
    a = np.array(rows, dtype=float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]


def _last(a):
    v = a[-1]
    return None if v != v else float(v)


def analyze_rows(rows):
    t, o, h, l, c, v = _arr(rows)
    e20, e50 = _ema(c, 20), _ema(c, 50)
    rsi = rsi_calc(c, 14)
    m, sg, hist = macd_calc(c)
    adx = dmi_calc(h, l, c, 14, 14)[0]
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": v, "e20": e20, "e50": e50, "rsi": rsi, "macd": m, "sig": sg, "hist": hist, "adx": adx}


def signal_of(a):
    """BUY: EMA20>EMA50 + RSI>50 + MACD হিস্টোগ্রাম>0 ; SELL: তিনটিই উল্টো ; নইলে NEUTRAL"""
    i = len(a["c"]) - 1
    e20, e50, r, hh = a["e20"][i], a["e50"][i], a["rsi"][i], a["hist"][i]
    if any(x != x for x in (e20, e50, r, hh)):
        return "NA"
    if e20 > e50 and r > 50 and hh > 0:
        return "BUY"
    if e20 < e50 and r < 50 and hh < 0:
        return "SELL"
    return "NEUTRAL"


def scan(p):
    """p: {syms?, sector?, signal?, rsi_min, rsi_max, adx_min, above_ema(0/20/50), q?}"""
    syms = [s for s, sec in UNIVERSE if (not p.get("sector") or p["sector"] == "All" or sec == p["sector"])]
    data = md_daily_many(syms)
    rows, demo, errs = [], False, []
    for s in syms:
        rr, dm, er = data[s]
        demo = demo or dm
        if er:
            errs.append(er)
        if len(rr) < 60:
            continue
        a = analyze_rows(rr)
        c = a["c"]
        sg = signal_of(a)
        adx = a["adx"]
        row = {"sym": s, "sector": SECTOR_OF.get(s, "—"), "ltp": float(c[-1]), "chg": float(c[-1] - c[-2]), "pct": float((c[-1] / c[-2] - 1) * 100),
               "vol": float(a["v"][-1]), "rsi": _last(a["rsi"]), "macd_h": _last(a["hist"]), "adx": _last(adx) if adx is not None else None,
               "ema20": _last(a["e20"]), "ema50": _last(a["e50"]), "signal": sg, "trend": "UP" if (a["e20"][-1] > a["e50"][-1]) else "DOWN",
               "spark": [round(float(x), 2) for x in c[-30:]]}
        rows.append(row)

    def ok(r):
        if p.get("signal") and p["signal"] != "ALL" and r["signal"] != p["signal"]:
            return False
        if p.get("q") and p["q"].upper() not in r["sym"]:
            return False
        if r["rsi"] is not None:
            if p.get("rsi_min") not in (None, "") and r["rsi"] < float(p["rsi_min"]):
                return False
            if p.get("rsi_max") not in (None, "") and r["rsi"] > float(p["rsi_max"]):
                return False
        if p.get("adx_min") not in (None, "") and (r["adx"] is None or r["adx"] < float(p["adx_min"])):
            return False
        ae = int(p.get("above_ema") or 0)
        if ae and (r.get("ema%d" % ae) is None or r["ltp"] <= r["ema%d" % ae]):
            return False
        return True
    res = [r for r in rows if ok(r)]
    sec = {}
    for r in rows:
        sec.setdefault(r["sector"], []).append(r["pct"])
    srt = sorted(rows, key=lambda r: r["pct"])
    nb = sum(1 for r in rows if r["signal"] == "BUY")
    ns = sum(1 for r in rows if r["signal"] == "SELL")
    return {"rows": res, "total": len(rows), "demo": demo, "errors": errs[:3],
            "sectors": [{"name": k, "pct": float(np.mean(v)), "n": len(v)} for k, v in sorted(sec.items(), key=lambda kv: -np.mean(kv[1]))],
            "gainers": srt[::-1][:5], "losers": srt[:5], "breadth": {"adv": sum(1 for r in rows if r["pct"] > 0), "dec": sum(1 for r in rows if r["pct"] < 0), "buy": nb, "sell": ns},
            "insight": scan_insight(rows, nb, ns)}


def scan_insight(rows, nb, ns):
    if not rows:
        return []
    n = len(rows)
    out = []
    up = sum(1 for r in rows if r["pct"] > 0)
    out.append("%d/%d স্টকে আজ বাড়তি (%.0f%%)" % (up, n, up * 100.0 / n))
    out.append("BUY সিগন্যাল %d টি, SELL %d টি (EMA20/50 + RSI + MACD)" % (nb, ns))
    ob = [r["sym"] for r in rows if r["rsi"] is not None and r["rsi"] > 70]
    os_ = [r["sym"] for r in rows if r["rsi"] is not None and r["rsi"] < 30]
    if ob:
        out.append("RSI>70 (ওভারবট): " + ", ".join(ob[:6]))
    if os_:
        out.append("RSI<30 (ওভারসোল্ড): " + ", ".join(os_[:6]))
    return out


DIAG_T = {
    "bn": {"say": "এটি কী বলছে", "good": "ভালো সংকেত", "bad": "খারাপ সংকেত"},
    "en": {"say": "What it says", "good": "Good signals", "bad": "Bad signals"},
    "hi": {"say": "यह क्या कहता है", "good": "अच्छे संकेत", "bad": "बुरे संकेत"},
}


def diagnose(a, lang="bn"):
    """নিয়ম-ভিত্তিক ব্যাখ্যা (LLM নয়) — প্রতিটি লাইনের পেছনে গণনা-করা মান আছে"""
    i = len(a["c"]) - 1
    c, e20, e50, r, hh, ad = a["c"][i], a["e20"][i], a["e50"][i], a["rsi"][i], a["hist"][i], (a["adx"][i] if a["adx"] is not None else float("nan"))
    L = {
        "bn": {"up": "ট্রেন্ড ঊর্ধ্বমুখী: EMA20 > EMA50", "dn": "ট্রেন্ড নিম্নমুখী: EMA20 < EMA50", "pa": "দাম EMA20 এর %s", "ab": "উপরে", "be": "নিচে",
               "rs_hi": "RSI %.0f — ওভারবট এলাকা, পুলব্যাকের ঝুঁকি", "rs_lo": "RSI %.0f — ওভারসোল্ড, বাউন্সের সম্ভাবনা", "rs_mid": "RSI %.0f — স্বাভাবিক এলাকা",
               "mc_up": "MACD হিস্টোগ্রাম ধনাত্মক — মোমেন্টাম বুলিশ", "mc_dn": "MACD হিস্টোগ্রাম ঋণাত্মক — মোমেন্টাম বেয়ারিশ",
               "ad_hi": "ADX %.0f — ট্রেন্ড শক্তিশালী", "ad_lo": "ADX %.0f — ট্রেন্ড দুর্বল/সাইডওয়েজ"},
        "en": {"up": "Uptrend: EMA20 above EMA50", "dn": "Downtrend: EMA20 below EMA50", "pa": "Price %s EMA20", "ab": "above", "be": "below",
               "rs_hi": "RSI %.0f — overbought, pullback risk", "rs_lo": "RSI %.0f — oversold, bounce possible", "rs_mid": "RSI %.0f — neutral zone",
               "mc_up": "MACD histogram positive — bullish momentum", "mc_dn": "MACD histogram negative — bearish momentum",
               "ad_hi": "ADX %.0f — strong trend", "ad_lo": "ADX %.0f — weak / sideways"},
        "hi": {"up": "ट्रेंड ऊपर: EMA20 > EMA50", "dn": "ट्रेंड नीचे: EMA20 < EMA50", "pa": "कीमत EMA20 से %s", "ab": "ऊपर", "be": "नीचे",
               "rs_hi": "RSI %.0f — ओवरबॉट, गिरावट का जोखिम", "rs_lo": "RSI %.0f — ओवरसोल्ड, उछाल संभव", "rs_mid": "RSI %.0f — सामान्य क्षेत्र",
               "mc_up": "MACD हिस्टोग्राम सकारात्मक — बुलिश", "mc_dn": "MACD हिस्टोग्राम नकारात्मक — बेयरिश",
               "ad_hi": "ADX %.0f — मजबूत ट्रेंड", "ad_lo": "ADX %.0f — कमजोर/साइडवेज"},
    }[lang if lang in DIAG_T else "bn"]
    good, bad, say = [], [], []
    if e20 == e20 and e50 == e50:
        (good if e20 > e50 else bad).append(L["up"] if e20 > e50 else L["dn"])
    if e20 == e20:
        (good if c > e20 else bad).append(L["pa"] % (L["ab"] if c > e20 else L["be"]))
    if r == r:
        if r > 70:
            bad.append(L["rs_hi"] % r)
        elif r < 30:
            good.append(L["rs_lo"] % r)
        else:
            say.append(L["rs_mid"] % r)
    if hh == hh:
        (good if hh > 0 else bad).append(L["mc_up"] if hh > 0 else L["mc_dn"])
    if ad == ad:
        say.append((L["ad_hi"] if ad >= 25 else L["ad_lo"]) % ad)
    sg = signal_of(a)
    return {"labels": DIAG_T.get(lang, DIAG_T["bn"]), "signal": sg, "say": say, "good": good, "bad": bad}


def mkt_chart_data(sym, lang="bn", last=160):
    rr, demo, err = md_daily(sym)
    a = analyze_rows(rr)
    bu, bm, bl = bb_calc(a["c"])
    n = len(a["c"])
    s0 = max(0, n - last)
    sl = lambda x: [None if v != v else round(float(v), 4) for v in x[s0:]]
    sma50 = pd.Series(a["c"]).rolling(50).mean().to_numpy()
    candles = [{"t": int(a["t"][i]), "o": float(a["o"][i]), "h": float(a["h"][i]), "l": float(a["l"][i]), "c": float(a["c"][i]), "v": float(a["v"][i])} for i in range(s0, n)]
    return {"sym": sym, "demo": demo, "error": err, "candles": candles,
            "ind": {"ema20": sl(a["e20"]), "ema50": sl(a["e50"]), "sma50": sl(sma50), "bb_u": sl(bu), "bb_l": sl(bl), "rsi": sl(a["rsi"]),
                    "macd": sl(a["macd"]), "sig": sl(a["sig"]), "hist": sl(a["hist"]), "adx": sl(a["adx"]) if a["adx"] is not None else []},
            "diag": diagnose(a, lang), "sector": SECTOR_OF.get(sym, "—")}
