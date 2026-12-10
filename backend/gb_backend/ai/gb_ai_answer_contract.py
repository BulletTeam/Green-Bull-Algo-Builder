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


def _safe_value(value,depth=0):
    """Bounded JSON evidence, excluding non-finite and empty observations."""
    if depth>6:return False
    if type(value) is bool:return True
    if type(value) is int:return abs(value)<=10**30
    if type(value) is float:return math.isfinite(value)
    if isinstance(value,str):
        stripped=value.strip()
        return bool(stripped) and len(value)<=4096 and stripped.casefold() not in {
            'nan','inf','+inf','-inf','infinity','+infinity','-infinity',
            'n/a','na','null','none','unknown','unavailable','missing','-'
        }
    if isinstance(value,(list,tuple)):
        return 0<len(value)<=128 and all(_safe_value(v,depth+1) for v in value)
    if isinstance(value,dict):
        return 0<len(value)<=128 and all(isinstance(k,str) and 0<len(k)<=160
            and _safe_value(v,depth+1) for k,v in value.items())
    return False


def build_answer(verdict, claims, invalidation, risk, data_gaps=()):
    """Check supplied claim shape, not independent truth or execution authority."""
    from copy import deepcopy
    valid=[];rejected=0
    malformed=not isinstance(claims,(list,tuple)) or len(claims)>128
    if not malformed:
        for claim in claims:
            ok=(isinstance(claim,dict) and isinstance(claim.get("text"),str)
                and 0<len(claim["text"].strip())<=4096
                and isinstance(claim.get("source"),str) and 0<len(claim["source"].strip())<=1024
                and _safe_value(claim.get("value")))
            if ok:valid.append(deepcopy({k:claim[k] for k in ("text","source","value")}))
            else:rejected+=1
    else:rejected=1
    gaps=[g for g in data_gaps if isinstance(g,str) and 0<len(g.strip())<=1024][:128] if isinstance(data_gaps,(list,tuple)) else []
    safe_risk=deepcopy(risk) if isinstance(risk,dict) and _safe_value(risk) else None
    # A confidence figure, label, or arbitrary risk dictionary is not a
    # numerical loss assessment. A conditional take must specify a positive
    # bounded loss percentage or amount in an explicitly named currency.
    loss_risk=False
    if safe_risk is not None:
        pct=safe_risk.get("max_loss_pct")
        amount=safe_risk.get("max_loss_amount")
        pct_valid=type(pct) in (int,float) and 0<pct<=100
        amount_valid=(type(amount) in (int,float) and 0<amount<=10**18
                      and isinstance(safe_risk.get("currency"),str)
                      and len(safe_risk["currency"])==3
                      and safe_risk["currency"].isascii()
                      and safe_risk["currency"].isalpha()
                      and safe_risk["currency"].isupper())
        loss_risk=(pct_valid or amount_valid) and (
            "max_loss_pct" not in safe_risk or pct_valid) and (
            "max_loss_amount" not in safe_risk or amount_valid)
    inv=invalidation if isinstance(invalidation,str) and 0<len(invalidation.strip())<=4096 else None
    forced=None
    if verdict not in VERDICTS:forced="unknown_verdict"
    elif not valid:forced="no_sourced_claims"
    elif verdict=="take" and inv is None:forced="take_without_invalidation"
    elif verdict=="take" and not loss_risk:forced="take_without_risk"
    final="no_view" if forced else verdict
    confidence=_confidence(safe_risk.get("confidence")) if safe_risk else None
    return dict(verdict=final,downgraded_because=forced,claims=valid,rejected_claims=rejected,
                invalidation=inv,risk=safe_risk,data_gaps=gaps,confidence=confidence,
                sources_independently_verified=False,live=False,execution_eligible=False,
                confidence_is_future_probability=False,confidence_independently_verified=False)
