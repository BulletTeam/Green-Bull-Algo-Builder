"""'What changed since yesterday': diff of two status snapshots.

Snapshot shape: {'datasets': {name: {'state','coverage_pct'}}, 'alerts': [ids], 'runs': {id: state}}.
Without a baseline there is no digest, not an empty 'nothing changed'.
"""
from decimal import Decimal

RANK = {"unknown": 0, "missing": 1, "stale": 2, "partial": 3, "complete": 4}


def _snapshot(value):
    if not isinstance(value,dict):raise ValueError("invalid status snapshot")
    datasets=value.get("datasets",{});alerts=value.get("alerts",[]);runs=value.get("runs",{})
    if (not isinstance(datasets,dict) or not isinstance(alerts,(list,tuple))
            or not isinstance(runs,dict) or max(len(datasets),len(alerts),len(runs))>10000):
        raise ValueError("invalid status scope")
    def key(x):return isinstance(x,str) and bool(x.strip()) and len(x)<=160
    if not all(key(x) for x in [*datasets,*alerts,*runs]):
        raise ValueError("invalid status identity")
    for item in datasets.values():
        if not isinstance(item,dict) or item.get("state") not in RANK:
            raise ValueError("invalid dataset state")
        coverage=item.get("coverage_pct")
        if coverage is not None and (type(coverage) not in (int,float) or not 0<=coverage<=100):
            raise ValueError("invalid coverage")
    if not all(key(v) for v in runs.values()):raise ValueError("invalid run state")
    return datasets,set(alerts),runs


def digest(prev, curr):
    cd,ca,cr=_snapshot(curr)
    if prev is None:
        return {"state": "no_baseline", "changes": []}
    changes = []
    pd,pa,pr=_snapshot(prev)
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
            x,y=a.get("coverage_pct"),b.get("coverage_pct")
            if (x is None)!=(y is None):
                changes.append(dict(kind="coverage_unavailable" if y is None else "coverage_available",
                                    name=name,from_pct=x,to_pct=y))
            elif x is not None:
                delta=(Decimal(str(y))-Decimal(str(x))).quantize(Decimal("0.01"))
                if delta:changes.append(dict(kind="coverage_changed",name=name,delta_pct=float(delta)))
    for i in sorted(ca - pa, key=str):
        changes.append({"kind": "alert_new", "id": i})
    for i in sorted(pa - ca, key=str):
        changes.append({"kind": "alert_cleared", "id": i})
    for rid in sorted(set(pr) | set(cr), key=str):
        if pr.get(rid) != cr.get(rid):
            changes.append({"kind": "run_state", "id": rid, "from": pr.get(rid), "to": cr.get(rid)})
    return {"state": "ok", "changes": changes, "worsened": sum(c["kind"] in ("dataset_worsened","dataset_removed","alert_new","coverage_unavailable")
                or c["kind"]=="coverage_changed" and c["delta_pct"]<0 for c in changes)}
