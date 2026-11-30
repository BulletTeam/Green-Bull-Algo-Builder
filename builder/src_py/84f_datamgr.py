# ============================================================
# Data Manager: ডেটা-স্বাস্থ্য (মিসিং/ডুপ্লিকেট/অবৈধ ক্যান্ডেল), স্টোরেজ, প্রোভাইডার স্ট্যাটাস, CSV যাচাই/এক্সপোর্ট
# শুধু পড়ে — লোড-করা ডেটা বদলায় না।
# ============================================================
import shutil as _sh


def _hl(cnt, exp):
    return 100.0 * cnt / exp if exp else 0.0


def dm_health():
    D = DATA.get("D")
    if D is None:
        return {"loaded": False}
    t, day, mod = D.t, D.day, D.mod
    n = len(t)
    exp = max(1, int(round(375.0 / max(BASE_TF, 1))))
    du, first, cnt = np.unique(day, return_index=True, return_counts=True)
    dups = int((np.diff(t) == 0).sum())
    same = np.diff(day) == 0
    gaps_arr = np.diff(mod)[same]
    gap_n = int((gaps_arr > BASE_TF).sum())
    missing_c = int(np.maximum(0, (gaps_arr[gaps_arr > BASE_TF] // BASE_TF) - 1).sum())
    bad = int(((D.h < D.l) | (D.o <= 0) | (D.c <= 0) | (D.h < np.maximum(D.o, D.c) - 1e-9) | (D.l > np.minimum(D.o, D.c) + 1e-9)).sum())
    ret = np.abs(np.diff(D.c) / D.c[:-1])[same]
    jumps = int((ret > 0.05).sum())
    short = [{"day": day_str(du[i]), "n": int(cnt[i]), "exp": exp} for i in np.argsort(cnt)[:8] if cnt[i] < exp * 0.95]
    wk = int(sum(1 for d_ in du if dt.date.fromordinal(int(d_) + 719163).weekday() >= 5))
    score = max(0.0, 100.0 - min(40, dups * 0.5) - min(30, _hl(missing_c, n + missing_c) * 3) - min(20, bad * 2) - min(10, jumps * 2) - min(10, wk * 2))
    return {"loaded": True, "candles": n, "days": int(len(du)), "base_tf": int(BASE_TF), "expected_per_day": exp, "from": day_str(du[0]), "to": day_str(du[-1]),
            "duplicates": dups, "gap_events": gap_n, "missing_candles": missing_c, "invalid_ohlc": bad, "jumps_5pct": jumps, "weekend_days": wk, "short_days": short,
            "has_volume": bool(np.any(D.v > 0)), "score": round(score, 1)}


def _fsize(p):
    try:
        return os.path.getsize(p)
    except Exception:
        return 0


def dm_storage():
    src = DATA.get("src") or {}
    files = []
    roots = [src.get("db_dir")] if src.get("db_dir") else []
    roots.append(app_data_dir_cached())
    for r in roots:
        if r and os.path.isdir(r):
            for f in sorted(os.listdir(r)):
                p = os.path.join(r, f)
                if os.path.isfile(p) and f.endswith((".db", ".json", ".csv", ".pkl")):
                    files.append({"name": f, "dir": os.path.basename(r.rstrip("/")) or r, "bytes": _fsize(p)})
    try:
        du = _sh.disk_usage(roots[-1] or ".")
        disk = {"total": du.total, "free": du.free}
    except Exception:
        disk = None
    return {"files": files, "total_bytes": sum(f["bytes"] for f in files), "disk": disk}


def app_data_dir_cached():
    try:
        return os.path.dirname(STORE.path)
    except Exception:
        return os.environ.get("GB_DATA_DIR") or os.path.expanduser("~/.greenbull_data")


def dm_providers(uid):
    md = mdata_status()
    tok = bool(profile_token(uid))
    ent = [{"name": "Yahoo Finance (দৈনিক OHLCV, গ্লোবাল ইনডেক্স)", "id": "yahoo", "state": ("down" if md["last_errors"].get("daily") and md["pref"] == "yahoo" else ("active" if md["pref"] == "yahoo" else "idle")), "detail": md["last_errors"].get("daily") or "শেষ অনুরোধে ত্রুটি নেই / এখনও অনুরোধ হয়নি", "live": False},
           {"name": "Google News RSS", "id": "news", "state": "down" if md["last_errors"].get("news") else "idle", "detail": md["last_errors"].get("news") or "—", "live": False},
           {"name": "Upstox (লাইভ + হিস্ট্রি)", "id": "upstox", "state": "token" if tok else "none", "detail": "টোকেন প্রোফাইলে সংরক্ষিত — কাজ করছে কি না /api/live/test দিয়ে যাচাই" if tok else "টোকেন নেই — লাইভ ডেটা বন্ধ", "live": tok},
           {"name": "DEMO জেনারেটর", "id": "demo", "state": "active" if md["pref"] == "demo" else "fallback", "detail": "নকল ডেটা — ফলব্যাক/টেস্ট; কখনও LIVE নয়", "live": False}]
    return {"items": ent, "pref": md["pref"], "cache_entries": len(MD_CACHE), "mode": (DATA.get("src") or {}).get("mode"), "store": STORE.__class__.__name__}


def dm_validate_csv(text):
    lines = [l for l in text.replace("\r", "").split("\n") if l.strip()]
    if len(lines) < 2:
        return {"ok": False, "error": "ফাইল ফাঁকা বা এক লাইন"}
    hd = [x.strip().lower() for x in lines[0].split(",")]
    need = ["datetime", "open", "high", "low", "close"]
    miss = [c for c in need if c not in hd]
    if miss:
        return {"ok": False, "error": "কলাম নেই: " + ", ".join(miss), "header": hd}
    ix = {c: hd.index(c) for c in need}
    seen, dup, bad, nan, prev, unsorted = set(), 0, 0, 0, None, 0
    for ln in lines[1:]:
        p = ln.split(",")
        try:
            ts = p[ix["datetime"]].strip()
            o, h_, l_, c_ = (float(p[ix[k]]) for k in ("open", "high", "low", "close"))
        except Exception:
            nan += 1
            continue
        if ts in seen:
            dup += 1
        seen.add(ts)
        if prev and ts < prev:
            unsorted += 1
        prev = ts
        if h_ < l_ or min(o, h_, l_, c_) <= 0 or h_ < max(o, c_) or l_ > min(o, c_):
            bad += 1
    return {"ok": dup == 0 and bad == 0 and nan == 0, "rows": len(lines) - 1, "duplicates": dup, "invalid_ohlc": bad, "unparsable": nan, "out_of_order": unsorted, "has_volume": "volume" in hd, "first": lines[1].split(",")[0], "last": lines[-1].split(",")[0]}


def dm_export_csv():
    D = DATA.get("D")
    if D is None:
        raise ValueError("ডেটা লোড নেই")
    out = ["datetime,open,high,low,close,volume"]
    for i in range(len(D.t)):
        tm = int(D.t[i])
        d_ = dt.date.fromordinal(tm // 1440 + 719163)
        out.append("%s %02d:%02d:00,%.2f,%.2f,%.2f,%.2f,%d" % (d_.isoformat(), (tm % 1440) // 60, tm % 60, D.o[i], D.h[i], D.l[i], D.c[i], D.v[i]))
    return "\n".join(out)


def dm_api(path, b, uid):
    if path == "health":
        return dm_health()
    if path == "storage":
        return dm_storage()
    if path == "providers":
        return dm_providers(uid)
    if path == "validate":
        return dm_validate_csv(str(b.get("text", ""))[:20_000_000])
    if path == "logs":
        return {"update": UPD["log"][-80:], "market": mdata_status()["last_errors"]}
    raise ValueError("অজানা API: dm/" + path)
