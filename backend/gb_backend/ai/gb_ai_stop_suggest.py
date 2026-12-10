"""Stop/target suggestions from ATR and confirmed swing levels (suggestions, never orders).

Uses only bars supplied by the caller. ATR is the simple mean of true range over
`period` bars. Swing stops use confirmed swings only (no look-ahead).
"""
import math
from .gb_ai_swing_levels import swings, _ok
from .gb_ai_risk_math import risk_reward


def atr(bars, period=14):
    """bars: [(high, low, close)]. None unless period+1 valid bars are available."""
    if not _ok(bars) or not isinstance(period, int) or isinstance(period, bool) or period < 1:
        raise ValueError("invalid bars or ATR period")
    if len(bars) < period + 1:
        return None
    tr = [max(bars[i][0] - bars[i][1], abs(bars[i][0] - bars[i - 1][2]), abs(bars[i][1] - bars[i - 1][2]))
          for i in range(len(bars) - period, len(bars))]
    return sum(tr) / period


def suggest(bars, side, entry, atr_period=14, atr_mult=2.0, rr_target=2.0, swing_n=2):
    if side not in ("BUY", "SELL") or isinstance(entry, bool) or not isinstance(entry, (int, float)) \
            or not math.isfinite(entry) or entry <= 0 or not atr_mult or atr_mult <= 0 or not rr_target or rr_target <= 0:
        raise ValueError("invalid side, entry or multipliers")
    a = atr(bars, atr_period)
    if a is None:
        return {"state": "insufficient_bars", "needed": atr_period + 1}
    long_ = side == "BUY"
    out = {"state": "ok", "atr": round(a, 4)}
    stop = entry - atr_mult * a if long_ else entry + atr_mult * a
    if stop > 0:
        target = entry + rr_target * abs(entry - stop) if long_ else entry - rr_target * abs(entry - stop)
        out["atr_stop"] = {"stop": round(stop, 4), "target": round(target, 4),
                           "rr": risk_reward(entry, stop, target)["rr"]}
    else:
        out["atr_stop"] = None
    sw = [s for s in swings(bars, swing_n) if s[1] == ("low" if long_ else "high")]
    candidates = [s for s in sw if (s[2] < entry if long_ else s[2] > entry)]
    if candidates:
        idx, _, price = max(candidates, key=lambda s: s[0])  # most recent confirmed swing beyond entry
        out["swing_stop"] = {"stop": price, "swing_index": idx, "risk_per_unit": round(abs(entry - price), 4),
                             "atr_multiples": round(abs(entry - price) / a, 2) if a else None}
    else:
        out["swing_stop"] = None
    return out
