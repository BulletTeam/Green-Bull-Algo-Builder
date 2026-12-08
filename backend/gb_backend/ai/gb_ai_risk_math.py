"""Position sizing and reward/risk arithmetic for GB AI answers.

Pure functions. Missing or invalid inputs return an explicit state, never a
guessed size. Nothing here places or routes an order.
"""
import math


def _num(v, *, positive=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    if positive and v <= 0:
        return None
    return float(v)


def risk_reward(entry, stop, target):
    """Direction and reward:risk of a planned trade; target must be on the profit side."""
    e, s, t = _num(entry, positive=True), _num(stop, positive=True), _num(target, positive=True)
    if None in (e, s, t) or e == s:
        return {"state": "invalid_input", "rr": None, "direction": None}
    direction = "long" if e > s else "short"
    risk = abs(e - s)
    reward = (t - e) if direction == "long" else (e - t)
    if reward <= 0:
        return {"state": "target_on_loss_side", "rr": None, "direction": direction}
    return {"state": "ok", "rr": round(reward / risk, 4), "direction": direction,
            "risk_per_unit": round(risk, 4), "reward_per_unit": round(reward, 4)}


def breakeven_win_rate_pct(rr):
    """Win rate at which expectancy is zero (ignores costs)."""
    r = _num(rr, positive=True)
    return None if r is None else round(100.0 / (1.0 + r), 2)


def position_size(capital, risk_pct, entry, stop, lot_size=1, max_exposure_pct=None):
    """Fixed-fractional size: risk capital*risk_pct% between entry and stop, rounded down to lots."""
    cap, rp = _num(capital, positive=True), _num(risk_pct, positive=True)
    e, s = _num(entry, positive=True), _num(stop, positive=True)
    if None in (cap, rp, e, s) or e == s or rp > 100:
        return {"state": "invalid_input", "quantity": None}
    if isinstance(lot_size, bool) or not isinstance(lot_size, int) or lot_size < 1:
        return {"state": "invalid_input", "quantity": None}
    risk_amount = cap * rp / 100.0
    per_unit = abs(e - s)
    lots = math.floor(risk_amount / per_unit / lot_size)
    capped_by = None
    if max_exposure_pct is not None:
        mx = _num(max_exposure_pct, positive=True)
        if mx is None:
            return {"state": "invalid_input", "quantity": None}
        cap_lots = math.floor(cap * mx / 100.0 / e / lot_size)
        if cap_lots < lots:
            lots, capped_by = cap_lots, "max_exposure"
    if lots < 1:
        return {"state": "zero_size", "quantity": 0, "lots": 0,
                "reason": "risk budget or exposure cap is below one lot", "capped_by": capped_by}
    qty = lots * lot_size
    return {"state": "ok", "quantity": qty, "lots": lots, "risk_amount": round(qty * per_unit, 2),
            "risk_pct_of_capital": round(qty * per_unit / cap * 100.0, 4),
            "notional": round(qty * e, 2), "capped_by": capped_by,
            "direction": "long" if e > s else "short"}
