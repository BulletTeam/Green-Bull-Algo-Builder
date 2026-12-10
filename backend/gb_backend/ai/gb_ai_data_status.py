"""Plain data-completeness summary for 'what is the database status today'.

Takes counts supplied by the caller (from inspector/receipts). Unknown expected
counts stay unknown; nothing is rounded up to 100%.
"""
import datetime as dt

ORDER = ("unknown", "missing", "stale", "partial", "complete")  # worst first


def _parse(ts):
    try:
        t = dt.datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else None


def dataset_status(datasets, now_iso, stale_after_hours=36):
    now = _parse(now_iso)
    if now is None or not isinstance(stale_after_hours, (int, float)) or stale_after_hours <= 0:
        raise ValueError("now_iso must be an aware ISO timestamp and stale_after_hours positive")
    items = []
    for d in datasets or []:
        name, exp, act = d.get("name"), d.get("expected"), d.get("actual")
        okint = lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0
        last = _parse(d.get("last_ok_iso"))
        if not okint(act) or not okint(exp) or exp == 0:
            state, pct = "unknown", None
        elif act == 0:
            state, pct = "missing", 0.0
        else:
            pct = round(min(act, exp) / exp * 100, 2)
            if last is None or (now - last).total_seconds() > stale_after_hours * 3600:
                state = "stale"
            else:
                state = "complete" if act >= exp else "partial"
        items.append({"name": name, "state": state, "coverage_pct": pct,
                      "missing": exp - act if state in ("partial", "stale", "missing") and okint(exp) and okint(act) and exp > act else 0,
                      "last_ok_iso": d.get("last_ok_iso") if last else None})
    overall = min((i["state"] for i in items), key=ORDER.index, default="unknown")
    return {"overall": overall, "datasets": items}
