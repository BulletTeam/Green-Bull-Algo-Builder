"""Stop/target suggestions from ATR and confirmed swing levels (suggestions, never orders).

Uses only bars supplied by the caller. ATR is the simple mean of true range over
`period` bars. Swing stops use confirmed swings only (no look-ahead).
"""
import math
from .gb_ai_swing_levels import swings, _ok, _price, MAX_BARS, MAX_WIDTH
from .gb_ai_risk_math import risk_reward


def atr(bars, period=14):
    """bars: [(high, low, close)]. None unless period+1 valid bars are available."""
    if not _ok(bars) or type(period) is not int or not 1<=period<MAX_BARS:
        raise ValueError("invalid bars or ATR period")
    if len(bars) < period + 1:
        return None
    tr = [max(bars[i][0] - bars[i][1], abs(bars[i][0] - bars[i - 1][2]), abs(bars[i][1] - bars[i - 1][2]))
          for i in range(len(bars) - period, len(bars))]
    return sum(tr) / period


def suggest(bars, side, entry, atr_period=14, atr_mult=2.0, rr_target=2.0, swing_n=2):
    def positive(value):
        try:return type(value) in (int,float) and math.isfinite(value) and value>0
        except OverflowError:return False
    if (side not in ("BUY", "SELL") or not _price(entry)
            or not positive(atr_mult) or not positive(rr_target)
            or type(swing_n) is not int or not 1<=swing_n<=MAX_WIDTH):
        raise ValueError("invalid side, entry, multipliers or swing width")
    a = atr(bars, atr_period)
    if a is None:
        return {"state": "insufficient_bars", "needed": atr_period + 1}
    long_ = side == "BUY"
    out = {"state": "ok", "atr": round(a, 4)}
    stop = entry - atr_mult * a if long_ else entry + atr_mult * a
    out["atr_stop"] = None
    if a>0 and _price(stop) and stop!=entry:
        target = entry + rr_target * abs(entry - stop) if long_ else entry - rr_target * abs(entry - stop)
        if _price(target):
            # Round for display only if the rounded levels still represent
            # a valid stop and target on their intended sides of the entry.
            shown_stop,shown_target=round(stop,4),round(target,4)
            risk=risk_reward(entry,shown_stop,shown_target)
            direction="long" if long_ else "short"
            if risk["state"]!="ok" or risk["direction"]!=direction:
                shown_stop,shown_target=stop,target
                risk=risk_reward(entry,stop,target)
            if risk["state"]=="ok" and risk["direction"]==direction:
                out["atr_stop"]={"stop":shown_stop,"target":shown_target,"rr":risk["rr"]}
    sw = [s for s in swings(bars, swing_n) if s[1] == ("low" if long_ else "high")]
    candidates = [s for s in sw if (s[2] < entry if long_ else s[2] > entry)]
    if candidates:
        idx, _, price = max(candidates, key=lambda s: s[0])  # most recent confirmed swing beyond entry
        out["swing_stop"] = {"stop": price, "swing_index": idx, "risk_per_unit": round(abs(entry - price), 4),
                             "atr_multiples": round(abs(entry - price) / a, 2) if a else None}
    else:
        out["swing_stop"] = None
    return out
