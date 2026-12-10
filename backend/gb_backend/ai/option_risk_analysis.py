"""Cost-aware option sensitivity research using the canonical Builder pricer."""
from datetime import date,timedelta
from decimal import Decimal,localcontext
from pathlib import Path
import math
import sys
from .lab_analytics import validate_draft
from .option_risk_terms import validate_terms,decimal_draft,total_cost,identity
from .option_expiry_risk import expiry_report,signed,fmt
from .research_evidence import canonical

ZERO=Decimal(0)
HUNDRED=Decimal(100)


def builder():
    path=str(Path(__file__).resolve().parents[3]/"builder")
    if path not in sys.path:sys.path.insert(0,path)
    import algo_builder
    return algo_builder


def price(engine,spot,leg,days,iv,rate):
    result=float(engine.bs_price(float(spot),leg["strike"],(days+.25)/365,
                                 float(iv)/100,leg["option_type"],r=float(rate)/100))
    if not math.isfinite(result) or result<0:
        raise ValueError("nonfinite or negative theoretical premium")
    return Decimal(str(result))


def state_inputs(draft,spot_shift,elapsed,rate_shift,iv_shifts):
    origin=date.fromisoformat(draft["valuation_day"])
    try:day=origin+timedelta(days=elapsed)
    except OverflowError:day=None
    spot=Decimal(str(draft["spot"]))*(1+Decimal(str(spot_shift))/HUNDRED)
    rate=Decimal(str(draft["rate_pct"]))+Decimal(str(rate_shift))
    days=[(date.fromisoformat(l["expiry"])-origin).days-elapsed for l in draft["legs"]]
    ivs=[Decimal(str(l["iv_pct"]))+Decimal(str(shift)) for l,shift in zip(draft["legs"],iv_shifts)]
    reason=None
    if any(x<0 for x in days):reason="past_first_nominal_expiry"
    elif not Decimal("0.01")<=spot<=Decimal("10000000"):reason="spot_outside_model_bounds"
    elif not Decimal("-10")<=rate<=Decimal("30"):reason="rate_outside_model_bounds"
    elif any(not Decimal("0.01")<=iv<=500 for iv in ivs):reason="iv_outside_model_bounds"
    return day,spot,rate,days,ivs,reason


def evaluate(engine,draft,terms,spot_shift,elapsed,rate_shift,iv_shifts,baseline=None,detail=True):
    day,spot,rate,days,ivs,reason=state_inputs(draft,spot_shift,elapsed,rate_shift,iv_shifts)
    state=dict(spot_shift_pct=str(spot_shift),elapsed_days=elapsed,rate_shift_pp=str(rate_shift),
               iv_shifts_pp=[str(x) for x in iv_shifts],spot=fmt(spot),rate_pct=fmt(rate),
               valuation_day=day.isoformat() if day is not None else None,state="unavailable" if reason else "modeled",reason=reason,
               gross_pnl=None,net_pnl=None,change_from_baseline=None,legs=[])
    if reason:return state,None
    gross=ZERO
    rows=[]
    for i,(leg,term,remaining,iv) in enumerate(zip(draft["legs"],terms["legs"],days,ivs)):
        try:premium=price(engine,spot,leg,remaining,iv,rate)
        except (ValueError,OverflowError,FloatingPointError):
            state.update(state="unavailable",reason="canonical_price_unavailable")
            return state,None
        pnl=signed(leg)*(premium-Decimal(str(leg["entry"])))
        cost=Decimal(term["entry_cost"])+Decimal(term["exit_cost"])
        gross+=pnl
        if detail:
            rows.append(dict(leg_index=i,identity=identity(leg),role=term["role"],
                             nominal_dte=remaining,iv_pct=fmt(iv),model_premium=fmt(premium),
                             signed_model_value=fmt(signed(leg)*premium),
                             gross_pnl=fmt(pnl),cost=fmt(cost),net_pnl=fmt(pnl-cost)))
    net=gross-total_cost(terms)
    state.update(gross_pnl=fmt(gross),net_pnl=fmt(net),legs=rows,
                 change_from_baseline=fmt(net-baseline) if baseline is not None else None)
    return state,net


def scenario_grid(engine,draft,terms,baseline):
    g=terms["grid"]
    spots=list(range(g["spot_min_pct"],g["spot_max_pct"]+1,g["spot_step_pct"]))
    shifts=g["iv_shifts_pp"]
    rows=[]
    maximum=None;minimum=None;known=0
    for shift in shifts:
        cells=[]
        for spot in spots:
            cell,value=evaluate(engine,draft,terms,spot,g["elapsed_days"],g["rate_shift_pp"],
                                [shift]*len(draft["legs"]),baseline,detail=False)
            if value is not None:
                known+=1
                maximum=value if maximum is None else max(maximum,value)
                minimum=value if minimum is None else min(minimum,value)
            cells.append(dict(spot_shift_pct=spot,spot=cell["spot"],net_pnl=cell["net_pnl"],
                              change_from_baseline=cell["change_from_baseline"],reason=cell["reason"]))
        rows.append(dict(iv_shift_pp=shift,cells=cells))
    return dict(spot_shifts_pct=spots,iv_shifts_pp=shifts,elapsed_days=g["elapsed_days"],
                rate_shift_pp=g["rate_shift_pp"],rows=rows,known_cells=known,
                unknown_cells=len(spots)*len(shifts)-known,
                sampled_minimum_net_pnl=fmt(minimum),sampled_maximum_net_pnl=fmt(maximum),
                method="Bounded user-selected spot/IV sensitivity points. Extrema are sampled, not global maximum profit or loss.")


def role_attribution(baseline):
    groups={}
    for row in baseline["legs"]:
        group=groups.setdefault(row["role"],dict(legs=0,gross=ZERO,net=ZERO,cost=ZERO,signed_value=ZERO))
        group["legs"]+=1
        for k,field in (("gross","gross_pnl"),("net","net_pnl"),("cost","cost"),("signed_value","signed_model_value")):
            group[k]+=Decimal(row[field])
    return [dict(role=role,legs=g["legs"],gross_pnl=fmt(g["gross"]),net_pnl=fmt(g["net"]),
                 costs=fmt(g["cost"]),signed_model_value=fmt(g["signed_value"])) for role,g in sorted(groups.items())]


def analyze(draft,terms=None,engine=None):
    draft=validate_draft(draft)
    terms=validate_terms(terms,draft)
    if not draft["legs"]:raise ValueError("select at least one research leg")
    engine=engine or builder()
    with localcontext() as ctx:
        ctx.prec=48
        baseline,value=evaluate(engine,draft,terms,0,0,0,[0]*len(draft["legs"]))
        if value is None:raise ValueError("baseline model unavailable")
        baseline["change_from_baseline"]=fmt(ZERO)
        branches=[]
        for branch in terms["branches"]:
            state,_=evaluate(engine,draft,terms,branch["spot_shift_pct"],branch["elapsed_days"],
                             branch["rate_shift_pp"],branch["iv_shifts_pp"],value)
            branches.append(dict(name=branch["name"],**state))
        identities=[]
        for i,(leg,t) in enumerate(zip(draft["legs"],terms["legs"])):
            identities.append(dict(leg_index=i,**identity(leg),role=t["role"],
                assumed_lot_size=t["lot_size"],assumed_lots=leg["quantity"]//t["lot_size"] if t["lot_size"] else None,
                entry_premium=str(leg["entry"]),iv_pct=str(leg["iv_pct"]),
                entry_cost=t["entry_cost"],exit_cost=t["exit_cost"],contract_verified=False,
                observed_premium=None))
        normalized=decimal_draft(draft)
        result=dict(draft=normalized,terms=terms,identities=identities,baseline=baseline,
                    role_attribution=role_attribution(baseline),expiry=expiry_report(draft,terms),
                    branches=branches,grid=scenario_grid(engine,draft,terms,value),
                    total_assumed_cost=fmt(total_cost(terms)),model_only=True,live=False,
                    execution_eligible=False,contract_verified=False,quotes_available=False,
                    margin_available=False,
                    limitations=["Canonical Builder European Black-Scholes pricing; zero dividends and nominal days plus quarter day.",
                    "All spot, IV, premiums, rates, lot sizes and costs are assumptions, not observed executable quotes.",
                    "Expiry envelope uses intrinsic value at one common nominal expiry; no mixed-expiry combined terminal payoff.",
                    "Sensitivity scenarios beyond earliest expiry are unavailable; no assumed settlement or roll.",
                    "No actual fees, fills, exercise probability, margin or order routing; no automatic optimization."])
        result["input_sha256"]=canonical([normalized,terms])[1]
        result["evidence_sha256"]=canonical(result)[1]
        return result
