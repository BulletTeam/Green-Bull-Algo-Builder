"""Multi-timeframe agreement of already-computed structure readings.

Input readings come from existing structure/trend engines; this module only
measures agreement. Missing or unknown bias is never counted as neutral support.
"""
BIAS = {"bull": 1, "bear": -1, "neutral": 0}
DEFAULT_WEIGHT = {"1m": 1, "5m": 1, "15m": 2, "1h": 3, "1d": 4, "1w": 5}


def confluence(readings, min_valid=2):
    """readings: [{'timeframe','bias'}]. Returns direction, score (-1..1), agreement and gaps."""
    invalid = {"state":"invalid_input","direction":None,"score":None}
    if (not isinstance(readings,(list,tuple)) or len(readings)>len(DEFAULT_WEIGHT)
            or type(min_valid) is not int or not 1<=min_valid<=len(DEFAULT_WEIGHT)):
        return invalid
    valid, missing, conflicts = [], [], []
    seen = set()
    for r in readings or []:
        tf = r.get("timeframe") if isinstance(r, dict) else None
        if not isinstance(tf, str) or tf not in DEFAULT_WEIGHT or tf in seen:
            return {"state": "invalid_input", "direction": None, "score": None}
        seen.add(tf)
        b = r.get("bias")
        if not isinstance(b,str) or b not in BIAS:
            missing.append(tf)
            continue
        valid.append((tf, BIAS[b], DEFAULT_WEIGHT[tf]))
    if len(valid) < min_valid:
        return {"state": "insufficient", "direction": None, "score": None,
                "valid": len(valid), "missing_timeframes": missing}
    total = sum(w for _, _, w in valid)
    score = sum(v * w for _, v, w in valid) / total
    dirs = {v for _, v, _ in valid if v != 0}
    if len(dirs) > 1:
        conflicts = [tf for tf, v, _ in valid if v != 0]
    direction = "bull" if score > 0.25 else "bear" if score < -0.25 else "mixed"
    # Agreement with the reported direction; a mixed result must not
    # masquerade as bullish/bearish consensus because its score is nonzero.
    consensus = BIAS.get(direction)
    agree = None if consensus is None else sum(v==consensus for _,v,_ in valid)/len(valid)
    weighted = {name:sum(w for _,v,w in valid if v==sign) for name,sign in BIAS.items()}
    return {"state": "ok", "direction": direction, "score": round(score, 4),
            "agreement_pct": None if agree is None else round(agree * 100, 1), "valid": len(valid),
            "weighted_bias":weighted,"total_weight":total,"live":False,"execution_eligible":False,
            "conflicting_timeframes": conflicts, "missing_timeframes": missing}
