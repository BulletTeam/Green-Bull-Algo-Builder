"""Exact piecewise-linear, same-expiry hypothetical payoff envelope.

This module computes the terminal intrinsic-value payoff, not another option
pricing engine. Mixed-expiry positions cannot share a single terminal payoff.
"""
from decimal import Decimal, localcontext
from .option_risk_terms import total_cost

ZERO=Decimal(0)


def fmt(v,places=6):
    if v is None:return None
    if not v:return format(ZERO,f".{places}f")
    return format(v,f".{places}f")


def signed(leg):
    return Decimal(leg["quantity"])*(1 if leg["side"]=="BUY" else -1)


def intrinsic(leg,spot):
    strike=Decimal(str(leg["strike"]))
    return max(ZERO,spot-strike if leg["option_type"]=="CE" else strike-spot)


def payoff(legs,spot,cost):
    return sum((signed(l)*(intrinsic(l,spot)-Decimal(str(l["entry"]))) for l in legs),ZERO)-cost


def envelope(legs,cost):
    """Extrema and all break-even points/intervals on the nonnegative spot domain."""
    if not legs:raise ValueError("select at least one leg")
    with localcontext() as ctx:
        ctx.prec=48
        knots=sorted({ZERO,*[Decimal(str(l["strike"])) for l in legs]})
        points=[(s,payoff(legs,s,cost)) for s in knots]
        # Beyond the highest strike only call slopes survive.
        tail=sum((signed(l) for l in legs if l["option_type"]=="CE"),ZERO)
        roots=set()
        flat=[]
        for a,b in zip(points,points[1:]):
            s0,p0=a;s1,p1=b
            if p0==0 and p1==0:
                flat.append((s0,s1))
            else:
                if p0==0:roots.add(s0)
                if p1==0:roots.add(s1)
                if p0*p1<0:roots.add(s0-p0*(s1-s0)/(p1-p0))
        s,p=points[-1]
        if tail:
            root=s-p/tail
            if root>=s:roots.add(root)
        elif p==0:
            flat.append((s,None))
        # Adjacent identically zero segments form a single continuous interval.
        merged=[]
        for lo,hi in flat:
            if merged and merged[-1][1]==lo:
                merged[-1]=(merged[-1][0],hi)
            else:merged.append((lo,hi))
        roots={r for r in roots if not any(lo<=r and (hi is None or r<=hi) for lo,hi in merged)}
        minimum=min(p for _,p in points)
        maximum=max(p for _,p in points)
        segments=[]
        for (s0,p0),(s1,p1) in zip(points,points[1:]):
            segments.append(dict(from_spot=fmt(s0),to_spot=fmt(s1),from_pnl=fmt(p0),
                                 to_pnl=fmt(p1),slope=fmt((p1-p0)/(s1-s0))))
        segments.append(dict(from_spot=fmt(s),to_spot=None,from_pnl=fmt(p),
                             to_pnl=None,slope=fmt(tail)))
        return dict(net_entry_cash=fmt(-sum((signed(l)*Decimal(str(l["entry"])) for l in legs),ZERO)),
                    round_trip_cost=fmt(cost),
                    maximum_pnl=None if tail>0 else fmt(maximum),
                    minimum_pnl=None if tail<0 else fmt(minimum),
                    maximum_profit=None if tail>0 else fmt(max(ZERO,maximum)),
                    maximum_loss=None if tail<0 else fmt(max(ZERO,-minimum)),
                    upside_unbounded=tail>0,downside_loss_unbounded=tail<0,
                    tail_slope=fmt(tail),
                    break_even_spots=[fmt(r) for r in sorted(roots)],
                    zero_intervals=[dict(from_spot=fmt(lo),to_spot=fmt(hi)) for lo,hi in merged],
                    vertices=[dict(spot=fmt(s),pnl=fmt(p)) for s,p in points],
                    segments=segments)


def expiry_report(draft,terms):
    legs=draft["legs"]
    expiries=sorted({l["expiry"] for l in legs})
    groups=[]
    for expiry in expiries:
        indices=[i for i,l in enumerate(legs) if l["expiry"]==expiry]
        selected=[legs[i] for i in indices]
        cost=total_cost(dict(legs=[terms["legs"][i] for i in indices]))
        groups.append(dict(expiry=expiry,leg_indices=indices,
                           standalone_only=len(expiries)>1,**envelope(selected,cost)))
    same=len(expiries)==1
    return dict(state="available" if same else "mixed_expiry_unavailable" if expiries else "empty",
                basket=groups[0] if same else None,expiry_groups=groups,
                method="Exact piecewise-linear terminal intrinsic payoff for nonnegative underlying price, net of assumed entry and exit costs. Mixed expiries are isolated groups, never a combined terminal payoff. No margin, probability, assignment or settlement guarantee.")
