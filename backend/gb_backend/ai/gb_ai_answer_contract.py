"""Evidence contract for GB AI answers: a verdict is only as strong as its sourced claims.

Claims without a source or value are rejected. A confidence figure is allowed
only with its sample size and lower bound; otherwise it is None. With no valid
claim the verdict is forced to no_view.
"""
import math

VERDICTS = ("take", "wait", "avoid", "no_view")


def _confidence(c):
    if not isinstance(c, dict):
        return None
    n, low = c.get("sample_size"), c.get("wilson_low_pct")
    if (isinstance(n, int) and not isinstance(n, bool) and n >= 30 and isinstance(low, (int, float))
            and not isinstance(low, bool) and math.isfinite(low) and 0 <= low <= 100):
        return {"sample_size": n, "wilson_low_pct": float(low), "basis": "historical_outcomes"}
    return None


def build_answer(verdict, claims, invalidation, risk, data_gaps=()):
    """Assemble a checked answer dict; never raises on weak input, degrades to no_view instead."""
    valid, rejected = [], []
    for claim in claims or []:
        ok = (isinstance(claim, dict) and isinstance(claim.get("text"), str) and claim["text"].strip()
              and isinstance(claim.get("source"), str) and claim["source"].strip()
              and claim.get("value") is not None)
        (valid if ok else rejected).append(
            {k: claim[k] for k in ("text", "source", "value")} if ok else claim)
    gaps = [g for g in (data_gaps or ()) if isinstance(g, str) and g.strip()]
    forced = None
    if verdict not in VERDICTS:
        forced = "unknown_verdict"
    elif not valid:
        forced = "no_sourced_claims"
    elif verdict == "take" and not (isinstance(invalidation, str) and invalidation.strip()):
        forced = "take_without_invalidation"
    elif verdict == "take" and not risk:
        forced = "take_without_risk"
    final = "no_view" if forced else verdict
    return {"verdict": final, "downgraded_because": forced, "claims": valid,
            "rejected_claims": len(rejected), "invalidation": invalidation if final == "take" or invalidation else None,
            "risk": risk, "data_gaps": gaps,
            "confidence": _confidence(risk.get("confidence")) if isinstance(risk, dict) else None}
