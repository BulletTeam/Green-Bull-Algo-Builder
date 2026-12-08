"""Advisory pre-trade review for GB AI (advises only; never submits or routes an order).

The hard execution gates stay in gb_backend.execution; this layer explains
concrete problems to the user before an order is proposed. Unknown context is
reported as unknown, never treated as passing.
"""
import math
from .gb_ai_risk_math import risk_reward

BLOCK, WARN, OK = "block", "warn", "ok"


def _f(v):
    if type(v) not in (int,float):return None
    try:return float(v) if math.isfinite(v) else None
    except OverflowError:return None


def advise(order, context):
    """Return {'verdict': ok|warn|block, 'findings': [...]} for a planned order and its context."""
    out = []

    def add(code, severity, message):
        out.append({"code": code, "severity": severity, "message": message})

    if not isinstance(order,dict):
        add("invalid_order", BLOCK, "Order must be a structured proposal.")
        return _result(out)
    if context is None:context={}
    if not isinstance(context,dict):
        add("invalid_context", WARN, "Account and market context cannot be verified.")
        context={}
    side = order.get("side")
    qty, entry = _f(order.get("quantity")), _f(order.get("entry"))
    stop, target = _f(order.get("stop")), _f(order.get("target"))
    if side not in ("BUY", "SELL") or not qty or not 0<qty<=9007199254740991 or not qty.is_integer() or not entry or entry <= 0:
        add("invalid_order", BLOCK, "Side, quantity and entry price must be valid.")
        return _result(out)
    if stop is None:
        add("no_stop", BLOCK, "No stop-loss: the maximum loss is undefined.")
    elif stop<=0 or stop==entry or (side == "BUY") != (stop < entry):
        add("stop_wrong_side", BLOCK, "Stop is on the wrong side of entry for this direction.")
    capital = _f(context.get("capital"))
    if stop is not None and capital and capital > 0:
        risk_pct = abs(entry - stop) * qty / capital * 100
        limit = _f(context.get("risk_pct_limit"))
        if limit is None or not 0<limit<=100:
            add("unknown_risk_limit", WARN, "No per-trade risk limit is set to compare against.")
        elif risk_pct > limit:
            add("risk_over_limit", BLOCK, f"Risk {risk_pct:.2f}% of capital exceeds the {limit:.2f}% limit.")
    elif stop is not None:
        add("unknown_capital", WARN, "Account capital is unknown, so risk size cannot be checked.")
    if stop is not None and target is not None:
        rr = risk_reward(entry, stop, target)
        min_rr = _f(context.get("min_rr"))
        if rr["state"] != "ok":
            add("target_invalid", WARN, "Target is not on the profit side of entry.")
        elif min_rr is None or min_rr<=0:
            add("unknown_min_rr", WARN, "Minimum reward:risk policy is unknown.")
        elif rr["rr"] < min_rr:
            add("low_rr", WARN, f"Reward:risk {rr['rr']:.2f} is below the {min_rr:.2f} minimum.")
    elif stop is not None:
        add("no_target", WARN, "No target set; reward:risk cannot be judged.")
    age, max_age = _f(context.get("data_age_seconds")), _f(context.get("max_data_age_seconds"))
    if age is None or age<0:
        add("unknown_data_age", WARN, "Freshness of the price data is unknown.")
    elif max_age is None or max_age<=0:
        add("unknown_data_age_limit", WARN, "Maximum permitted quote age is unknown.")
    elif age > max_age:
        add("stale_data", BLOCK, f"Price data is {age:.0f}s old (limit {max_age:.0f}s).")
    market_open = context.get("market_open")
    if market_open is False:
        add("market_closed", BLOCK, "The market is closed.")
    elif market_open is not True:
        add("unknown_market_state", WARN, "Market open/closed state is unknown.")
    pnl, loss_limit = _f(context.get("day_pnl")), _f(context.get("daily_loss_limit"))
    if pnl is None or loss_limit is None or loss_limit<=0:
        add("unknown_daily_loss", WARN, "Daily loss-limit evidence is unavailable.")
    elif pnl <= -loss_limit:
        add("daily_loss_limit", BLOCK, "Today's loss limit is already reached.")
    typical = _f(context.get("typical_quantity"))
    if (typical and (_f(context.get("loss_streak")) or 0) >= 1 and qty > 1.5 * typical):
        add("size_up_after_loss", WARN, "Size is well above your usual right after a loss: possible revenge sizing.")
    recent=context.get("recent_orders")
    if recent is None:recent=[]
    if not isinstance(recent,list) or len(recent)>10000:
        add("unknown_recent_orders", WARN, "Recent-order evidence is invalid.")
        recent=[]
    for prior in recent:
        if not isinstance(prior,dict):
            add("unknown_recent_orders", WARN, "Recent-order evidence is invalid.")
            break
        ago=_f(prior.get("seconds_ago"))
        if (order.get("symbol") and prior.get("symbol") == order.get("symbol") and prior.get("side") == side
                and ago is not None and 0<=ago<60):
            add("duplicate_order", WARN, "Same symbol and side was ordered under a minute ago.")
            break
    return _result(out)


def _result(findings):
    sev = {f["severity"] for f in findings}
    return {"verdict": BLOCK if BLOCK in sev else WARN if WARN in sev else OK,
            "findings": findings, "advisory_only": True, "execution_eligible": False}
