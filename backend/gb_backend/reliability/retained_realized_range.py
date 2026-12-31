"""Diagnostic-only realized true-range comparison in one retained session.

The window and threshold are fixed reviewed software constants: 15 previous
closed one-minute true-range percentages, median baseline, elevated at >=3x.
This is a descriptive range ratio, not annualized volatility or a prediction.
It must not be consumed by alerts, broker/account risk or execution gates.
"""
from decimal import Decimal, DecimalException, localcontext
from statistics import median

BASELINE_MINUTES=15
THRESHOLD_RATIO=Decimal("3")
MINUTE=60000

def unavailable(reason):
    return dict(state="unavailable",reason=reason,baseline_minutes=BASELINE_MINUTES,
                threshold_ratio=str(THRESHOLD_RATIO),basis="same_reviewed_closed_minute_true_range_pct",
                policy="diagnostic_only",execution_eligible=False)

def evaluate_retained_range(rows):
    if not isinstance(rows,list) or len(rows)<BASELINE_MINUTES+2:
        return unavailable("insufficient_same_session_minutes")
    selected=rows[-(BASELINE_MINUTES+2):]
    validated=[]
    try:
        for row in selected:
            stamp=row["start_ms"]
            if (type(stamp) is not int or stamp%MINUTE
                or validated and stamp!=validated[-1][0]+MINUTE):raise ValueError()
            o,h,l,c=(Decimal(str(row[k])) for k in ("open","high","low","close"))
            if not all(x.is_finite() and Decimal("0.00000001")<=x<Decimal("1e12") for x in (o,h,l,c)):
                raise ValueError()
            if not l<=min(o,c)<=max(o,c)<=h:raise ValueError()
            validated.append((stamp,o,h,l,c))
        with localcontext() as ctx:
            ctx.prec=60
            readings=[]
            for prev,bar in zip(validated,validated[1:]):
                h,l,prior=bar[2],bar[3],prev[4]
                readings.append(100*max(h-l,abs(h-prior),abs(l-prior))/prior)
            base=median(readings[:-1]);current=readings[-1]
            if base<=0:return unavailable("zero_prior_range_baseline")
            ratio=current/base
            output=unavailable("unavailable")
            output.pop("reason")
            return dict(output,state="elevated" if ratio>=THRESHOLD_RATIO else "below_threshold",
                        current_range_pct=format(current,".6f"),median_prior_range_pct=format(base,".6f"),
                        range_ratio=format(ratio,".6f"),last_closed_minute_start_ms=validated[-1][0],
                        first_baseline_minute_start_ms=validated[1][0],prior_close_minute_start_ms=validated[0][0])
    except (DecimalException,ValueError,TypeError,KeyError,OverflowError):
        return unavailable("invalid_contiguous_range_evidence")
