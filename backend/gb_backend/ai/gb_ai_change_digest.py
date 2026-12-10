"""'What changed since yesterday': diff of two status snapshots.

Snapshot shape: {'datasets': {name: {'state','coverage_pct'}}, 'alerts': [ids], 'runs': {id: state}}.
Without a baseline there is no digest, not an empty 'nothing changed'.
"""
RANK = {"unknown": 0, "missing": 1, "stale": 2, "partial": 3, "complete": 4}


def digest(prev, curr):
    if not isinstance(curr, dict):
        raise ValueError("current snapshot required")
    if not isinstance(prev, dict):
        return {"state": "no_baseline", "changes": []}
    changes = []
    pd, cd = prev.get("datasets") or {}, curr.get("datasets") or {}
    for name in sorted(set(pd) | set(cd)):
        a, b = pd.get(name), cd.get(name)
        if a is None:
            changes.append({"kind": "dataset_added", "name": name, "state": b.get("state")})
        elif b is None:
            changes.append({"kind": "dataset_removed", "name": name})
        elif a.get("state") != b.get("state"):
            ra, rb = RANK.get(a.get("state"), 0), RANK.get(b.get("state"), 0)
            changes.append({"kind": "dataset_improved" if rb > ra else "dataset_worsened",
                            "name": name, "from": a.get("state"), "to": b.get("state")})
        else:
            x, y = a.get("coverage_pct"), b.get("coverage_pct")
            if isinstance(x, (int, float)) and isinstance(y, (int, float)) and round(y - x, 2) != 0:
                changes.append({"kind": "coverage_changed", "name": name, "delta_pct": round(y - x, 2)})
    pa, ca = set(prev.get("alerts") or []), set(curr.get("alerts") or [])
    for i in sorted(ca - pa, key=str):
        changes.append({"kind": "alert_new", "id": i})
    for i in sorted(pa - ca, key=str):
        changes.append({"kind": "alert_cleared", "id": i})
    pr, cr = prev.get("runs") or {}, curr.get("runs") or {}
    for rid in sorted(set(pr) | set(cr), key=str):
        if pr.get(rid) != cr.get(rid):
            changes.append({"kind": "run_state", "id": rid, "from": pr.get(rid), "to": cr.get(rid)})
    return {"state": "ok", "changes": changes, "worsened": sum(c["kind"] in ("dataset_worsened", "alert_new") for c in changes)}
