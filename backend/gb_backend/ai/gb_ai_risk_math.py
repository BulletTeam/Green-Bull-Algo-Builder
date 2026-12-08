"""Position sizing and reward/risk arithmetic for GB AI answers.

Pure functions. Decimal input spellings are interpreted exactly. Missing or
invalid inputs return an explicit state, never a guessed size. Stop-distance
risk excludes gaps, execution slippage and fees; no order is routed here.
"""
import math
from fractions import Fraction

# Quantities are consumed by JSON/JavaScript; larger integers cannot round-trip.
MAX_SAFE_QUANTITY = 9007199254740991


def _num(v, *, positive=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        if not math.isfinite(v) or (positive and v <= 0):
            return None
        return Fraction(str(v))
    except (OverflowError, ValueError):
        return None


def _rounded(value, digits, *, preserve_nonzero=False):
    """Keep exact calculation separate from finite display conversion."""
    try:
        result = float(round(value, digits))
        if preserve_nonzero and value and not result:
            result = float(value)
            if not result:return None
        return result if math.isfinite(result) else None
    except OverflowError:
        return None


def risk_reward(entry, stop, target):
    """Direction and reward:risk; target must be on the profit side."""
    e, s, t = _num(entry, positive=True), _num(stop, positive=True), _num(target, positive=True)
    if None in (e, s, t) or e == s:
        return {"state": "invalid_input", "rr": None, "direction": None}
    direction = "long" if e > s else "short"
    risk = abs(e - s)
    reward = (t - e) if direction == "long" else (e - t)
    if reward <= 0:
        return {"state": "target_on_loss_side", "rr": None, "direction": direction}
    rr, risk_display, reward_display = (
        _rounded(reward / risk, 4, preserve_nonzero=True),
        _rounded(risk, 4, preserve_nonzero=True), _rounded(reward, 4, preserve_nonzero=True)
    )
    if None in (rr, risk_display, reward_display):
        return {"state": "invalid_input", "rr": None, "direction": direction}
    return {"state": "ok", "rr": rr, "direction": direction,
            "risk_per_unit": risk_display, "reward_per_unit": reward_display}


def breakeven_win_rate_pct(rr):
    """Win rate at which expectancy is zero (ignores costs)."""
    r = _num(rr, positive=True)
    return None if r is None else _rounded(100 / (1 + r), 2, preserve_nonzero=True)


def position_size(capital, risk_pct, entry, stop, lot_size=1, max_exposure_pct=None):
    """Fixed-fractional stop-distance size, rounded DOWN to complete lots."""
    invalid = {"state": "invalid_input", "quantity": None}
    cap, rp = _num(capital, positive=True), _num(risk_pct, positive=True)
    e, s = _num(entry, positive=True), _num(stop, positive=True)
    if None in (cap, rp, e, s) or e == s or rp > 100:
        return invalid
    if isinstance(lot_size, bool) or not isinstance(lot_size, int) or not 1 <= lot_size <= MAX_SAFE_QUANTITY:
        return invalid
    risk_amount = cap * rp / 100
    per_unit = abs(e - s)
    lots = risk_amount // (per_unit * lot_size)
    capped_by = None
    if max_exposure_pct is not None:
        mx = _num(max_exposure_pct, positive=True)
        if mx is None:
            return invalid
        cap_lots = (cap * mx / 100) // (e * lot_size)
        if cap_lots < lots:
            lots, capped_by = cap_lots, "max_exposure"
    if lots < 1:
        return {"state": "zero_size", "quantity": 0, "lots": 0,
                "reason": "risk budget or exposure cap is below one lot", "capped_by": capped_by}
    qty = lots * lot_size
    if qty > MAX_SAFE_QUANTITY:
        return invalid
    risk_display = _rounded(qty * per_unit, 2, preserve_nonzero=True)
    pct_display = _rounded(qty * per_unit / cap * 100, 4, preserve_nonzero=True)
    notional = _rounded(qty * e, 2, preserve_nonzero=True)
    if None in (risk_display, pct_display, notional):
        return invalid
    return {"state": "ok", "quantity": qty, "lots": lots, "risk_amount": risk_display,
            "risk_pct_of_capital": pct_display, "notional": notional, "capped_by": capped_by,
            "direction": "long" if e > s else "short"}
