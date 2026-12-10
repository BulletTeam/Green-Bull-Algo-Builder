"""Read-only research analytics using existing Builder pricing and research math.

Catalog metadata is not a quote or order authority. Model prices and entry prices
are user assumptions, not observed premiums. Nothing here can execute a trade.
"""
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from threading import Lock
from time import monotonic
from pathlib import Path
import math
import sys
import hashlib
import json
from copy import deepcopy
from .research_evidence import relationships
from .lab_layout import portfolio

_LOCK=Lock()
_CACHE=None
IST=timezone(timedelta(hours=5,minutes=30))
INDEXES={"NIFTY":("NSE","NIFTY"),"BANKNIFTY":("NSE","BANKNIFTY"),"SENSEX":("BSE","SENSEX")}

def catalog_groups(underlying,catalog,now):
    from groww_paper_mapping import _resolve_option_groups
    if underlying not in INDEXES:raise ValueError("unsupported index")
    exchange,symbol=INDEXES[underlying]
    spots=[x for x in catalog.values() if (x["exchange"],x["segment"],x["trading_symbol"],x["instrument_type"])==(exchange,"CASH",symbol,"INDEX")]
    if len(spots)!=1:raise ValueError("ambiguous underlying")
    local=now.astimezone(IST)
    day=local.date()+timedelta(days=int((local.hour,local.minute)>=(15,30)))
    _,groups=_resolve_option_groups(catalog,exchange=exchange,spot_symbol=symbol,spot_token=spots[0]["exchange_token"],as_of=day)
    return {k.isoformat():v for k,v in groups.items() if {x["option_type"] for x in v}=={"CE","PE"}}

def expiry_intelligence(groups,as_of):
    """Counts from the full exact catalog group, not the currently paginated rows."""
    result=[]
    for expiry,rows in sorted(groups.items()):
        sides={}
        for row in rows:sides.setdefault(Decimal(row["strike"]),set()).add(row["option_type"])
        strikes=sorted(sides)
        result.append(dict(expiry=expiry,nominal_dte=(date.fromisoformat(expiry)-as_of).days,
            contracts=len(rows),strikes=len(strikes),paired_strikes=sum(s=={"CE","PE"} for s in sides.values()),
            lowest_strike=str(strikes[0]) if strikes else None,highest_strike=str(strikes[-1]) if strikes else None,
            strike_gaps=sorted({str(b-a) for a,b in zip(strikes,strikes[1:])},key=Decimal),observed_quotes_available=False))
    return result

def current_catalog(underlying,expiry=None,prefix="",after=0):
    global _CACHE
    if underlying not in INDEXES or not isinstance(prefix,str) or len(prefix)>20 or (prefix and not all(c in "0123456789." for c in prefix)):
        raise ValueError("invalid catalog query")
    if type(after) is not int or not 0<=after<=10000:raise ValueError("invalid cursor")
    if expiry is not None and (not isinstance(expiry,str) or date.fromisoformat(expiry).isoformat()!=expiry):raise ValueError("invalid expiry")
    from groww_instruments import download,parse
    import requests
    if not _LOCK.acquire(blocking=False):raise ValueError("catalog busy; retry")
    try:
        if _CACHE is None or monotonic()-_CACHE[0]>=120:
            # Failed download is also throttled; never serve stale metadata as fresh.
            _CACHE=(monotonic(),None,None)
            with requests.Session() as session:
                session.trust_env=False
                catalog,_=parse(download(session))
            _CACHE=(monotonic(),catalog,datetime.now(timezone.utc).isoformat())
        _,catalog,acquired=_CACHE
        if catalog is None:raise ValueError("catalog unavailable; retry after cache interval")
        now=datetime.now(timezone.utc);groups=catalog_groups(underlying,catalog,now)
        dates=sorted(groups)
        if not dates:raise ValueError("no complete expiry")
        selected=expiry or dates[0]
        if selected not in groups:raise ValueError("expiry unavailable")
        rows=[r for r in groups[selected] if r["strike"].startswith(prefix)]
        return dict(underlying=underlying,exchange=INDEXES[underlying][0],expiry=selected,expiries=dates,
                    contracts=rows[after:after+100],next=after+100 if len(rows)>after+100 else None,
                    expiry_summary=expiry_intelligence(groups,now.astimezone(IST).date()),
                    source="groww_public_csv",acquired_at=acquired,master_date_verified=False,
                    quotes_available=False,execution_eligible=False)
    finally:_LOCK.release()

def number(v,lo,hi):
    if type(v) not in (str,int,float) or len(str(v))>32:raise ValueError("invalid model value")
    try:d=Decimal(str(v))
    except InvalidOperation:raise ValueError("invalid model value") from None
    if not d.is_finite() or not Decimal(str(lo))<=d<=Decimal(str(hi)):raise ValueError("model value outside bounds")
    return float(d)

def validate_draft(draft):
    if not isinstance(draft,dict) or set(draft)!={"underlying","spot","valuation_day","rate_pct","legs"}:raise ValueError("invalid option draft")
    underlying=draft["underlying"]
    if underlying not in INDEXES:raise ValueError("invalid underlying")
    day=date.fromisoformat(draft["valuation_day"])
    if day.isoformat()!=draft["valuation_day"]:raise ValueError("invalid valuation day")
    spot=number(draft["spot"],.01,10000000);rate=number(draft["rate_pct"],-10,30)
    if not isinstance(draft["legs"],list) or len(draft["legs"])>8:raise ValueError("invalid legs")
    legs=[]
    for r in draft["legs"]:
        if not isinstance(r,dict) or set(r)!={"expiry","option_type","strike","quantity","side","entry","iv_pct","exchange_token"}:
            raise ValueError("invalid leg")
        expiry=date.fromisoformat(r["expiry"])
        if not 0<=(expiry-day).days<=730 or r["option_type"] not in ("CE","PE") or r["side"] not in ("BUY","SELL"):raise ValueError("invalid leg scope")
        qty=r["quantity"]
        if type(qty) is not int or not 1<=qty<=1000000:raise ValueError("invalid unit quantity")
        token=r["exchange_token"]
        if token is not None and (not isinstance(token,str) or not token.isascii() or not token.isdigit() or not 1<=len(token)<=20):raise ValueError("invalid catalog reference")
        legs.append(dict(expiry=expiry.isoformat(),option_type=r["option_type"],strike=number(r["strike"],.01,10000000),
                         quantity=qty,side=r["side"],entry=number(r["entry"],0,10000000),iv_pct=number(r["iv_pct"],.01,500),exchange_token=token))
    return dict(underlying=underlying,spot=spot,valuation_day=day.isoformat(),rate_pct=rate,legs=legs)

def selected_contracts(draft, catalog=None, *, catalog_acquired_at=None, as_of=None):
    """Resolve each selected token against a server-supplied parsed catalog.

    Catalog identity is not exchange master certification or a premium. Keep
    unresolved legs in the research basket, but never attach guessed metadata.
    No broker request, authorization or order side effect occurs here.
    """
    d=validate_draft(draft)
    groups=None
    catalog_state="missing"
    acquired=None
    if catalog is not None:
        if not isinstance(as_of,datetime) or as_of.utcoffset() is None:
            raise ValueError("catalog comparison requires an explicit aware clock")
        if not isinstance(catalog_acquired_at,str):
            raise ValueError("catalog acquisition time required")
        stamp=datetime.fromisoformat(catalog_acquired_at.replace("Z","+00:00"))
        if stamp.utcoffset() is None or stamp>as_of:
            raise ValueError("invalid catalog acquisition chronology")
        acquired=stamp.astimezone(timezone.utc).isoformat()
        if (as_of-stamp).total_seconds()>120:
            catalog_state="stale"
        elif d["valuation_day"]!=as_of.astimezone(IST).date().isoformat():
            catalog_state="historical_catalog_unavailable"
        else:
            try:
                groups=catalog_groups(d["underlying"],catalog,as_of)
                catalog_state="available"
            except (ValueError,KeyError,TypeError):
                catalog_state="failed"
    rows=[]
    for idx,leg in enumerate(d["legs"]):
        row=dict(leg=idx+1,exchange=INDEXES[d["underlying"]][0],
                 expiry=leg["expiry"],option_type=leg["option_type"],
                 strike=leg["strike"],exchange_token=leg["exchange_token"],
                 signed_units=leg["quantity"]*(1 if leg["side"]=="BUY" else -1),
                 state=catalog_state,lot_size=None,lots=None,
                 observed_premium=None,observed_premium_state="missing",
                 entry_premium=leg["entry"],entry_premium_source="user_assumption",
                 execution_eligible=False)
        if groups is not None:
            choices=[c for c in groups.get(leg["expiry"],[])
                     if c["exchange_token"]==leg["exchange_token"] and
                     c["option_type"]==leg["option_type"] and
                     Decimal(c["strike"])==Decimal(str(leg["strike"]))]
            if len(choices)!=1:
                row["state"]="unresolved_contract"
            else:
                c=choices[0]
                lot=c["lot_size"]
                row.update(state="catalog_matched" if leg["quantity"]%lot==0 else "quantity_not_whole_lots",
                           lot_size=lot,lots=leg["quantity"]//lot if leg["quantity"]%lot==0 else None,
                           groww_symbol=c["groww_symbol"])
        rows.append(row)
    return dict(legs=rows,catalog_state=catalog_state,acquired_at=acquired,
                master_date_verified=False,quotes_available=False,
                execution_eligible=False,live=False)


def inverse_model_value(engine, *, target, spot, strike, years, iv, kind, rate, variable):
    """Invert the canonical European price, not a broker quote or future price.
    Refuse unreachable/flat roots and values outside documented search bounds.
    """
    if variable == "spot":
        lo, hi = .01, 10000000.0
        price = lambda v: float(engine.bs_price(v,strike,years,iv,kind,r=rate))
        increasing = kind == "CE"
    elif variable == "iv":
        lo, hi = .0001, 5.0
        price = lambda v: float(engine.bs_price(spot,strike,years,v,kind,r=rate))
        increasing = True
    else:
        raise ValueError("unsupported inverse variable")
    p0,p1=price(lo),price(hi)
    tolerance=max(1e-7,abs(target)*1e-9)
    if not all(map(math.isfinite,(p0,p1,target))) or target<=0 or not min(p0,p1)+tolerance<target<max(p0,p1)-tolerance:
        return dict(value=None,reason="target outside identifiable model range")
    for _ in range(70):
        mid=(lo+hi)/2
        p=price(mid)
        if not math.isfinite(p):
            return dict(value=None,reason="nonfinite model price")
        if (p<target)==increasing:lo=mid
        else:hi=mid
    root=(lo+hi)/2
    achieved=price(root)
    # Near-flat sensitivities can produce numerically indistinguishable roots.
    step=max(root*1e-5,1e-7)
    low=price(max(.01 if variable=="spot" else .0001,root-step))
    high=price(min(10000000.0 if variable=="spot" else 5.0,root+step))
    if abs(achieved-target)>tolerance or abs(high-low)<=tolerance:
        return dict(value=None,reason="inverse not numerically identifiable")
    return dict(value=round(root*(100 if variable=="iv" else 1),8),reason=None,
                repriced_premium=round(achieved,8))

def option_exposure(legs, spot, day, rate):
    """Selected hypothetical positions, not exchange OI or observed quotes."""
    groups={}
    for l in legs:
        groups.setdefault((l["expiry"],l["strike"]),[]).append(l)
    exposure=[];comparisons=[]
    for (expiry,strike),items in sorted(groups.items()):
        def signed(l):return l["quantity"]*(1 if l["side"]=="BUY" else -1)
        years=((date.fromisoformat(expiry)-day).days+.25)/365
        forward=spot*math.exp(rate*years)
        exposure.append(dict(expiry=expiry,strike=strike,
            ce_units=sum(signed(l) for l in items if l["option_type"]=="CE"),
            pe_units=sum(signed(l) for l in items if l["option_type"]=="PE"),
            signed_model_value=round(sum(signed(l)*l["model_price"] for l in items),4),
            greeks={k:round(sum(l["greeks"][k] for l in items),6) for k in ("delta","gamma","vega","theta","rho")},
            model_forward=round(forward,6),days_to_nominal_expiry=(date.fromisoformat(expiry)-day).days))
        calls=[l for l in items if l["option_type"]=="CE"]
        puts=[l for l in items if l["option_type"]=="PE"]
        if len(calls)!=1 or len(puts)!=1:
            comparisons.append(dict(expiry=expiry,strike=strike,state="unavailable",reason="requires one unambiguous selected CE and PE"))
            continue
        call,put=calls[0],puts[0]
        parity=spot-strike*math.exp(-rate*years)
        comparisons.append(dict(expiry=expiry,strike=strike,state="modeled",reason=None,
            assumed_straddle=round(call["entry"]+put["entry"],6),
            model_straddle=round(call["model_price"]+put["model_price"],6),
            assumed_parity_residual=round(call["entry"]-put["entry"]-parity,6),
            model_parity_residual=round(call["model_price"]-put["model_price"]-parity,6),
            same_iv=call["iv_pct"]==put["iv_pct"],theoretical_difference=round(parity,6)))
    return dict(exposure=exposure,comparisons=comparisons)

def option_surface(legs,spot,day,rate):
    """Discrete exact selected-contract model points; no observed IV or interpolated surface."""
    expiries=sorted({l["expiry"] for l in legs});points=[];groups={}
    for l in legs:
        groups.setdefault((l["expiry"],l["strike"],l["option_type"],l["exchange_token"]),[]).append(l)
    for key,items in sorted(groups.items(),key=lambda x:(x[0][0],x[0][1],x[0][2],x[0][3] or "")):
        expiry,strike,side,token=key;days=(date.fromisoformat(expiry)-day).days
        assumed={x["iv_pct"] for x in items};inverses={x["inverse_iv_pct"]["value"] for x in items}
        forward=spot*math.exp(rate*(days+.25)/365)
        points.append(dict(expiry=expiry,days=days,strike=strike,option_type=side,exchange_token=token,
            forward=round(forward,6),log_moneyness=round(math.log(strike/forward),8),
            assumed_iv_pct=next(iter(assumed)) if len(assumed)==1 else None,
            inverse_assumed_entry_iv_pct=next(iter(inverses)) if len(inverses)==1 else None,
            observed_iv_pct=None,observed_premium=None,reason="Conflicting selected-leg assumptions" if len(assumed)>1 else "Model only; no synchronized verified quote"))
    term=[]
    for strike,side in sorted({(p["strike"],p["option_type"]) for p in points}):
        series=[p for p in points if p["strike"]==strike and p["option_type"]==side]
        series=[p for p in series if p["exchange_token"] and sum(x["expiry"]==p["expiry"] for x in series)==1]
        for x,y in zip(series,series[1:]):
            # Never compare ambiguously identified contracts or conflicting IV assumptions.
            if x["expiry"]==y["expiry"]:continue
            delta=None if x["assumed_iv_pct"] is None or y["assumed_iv_pct"] is None else round(y["assumed_iv_pct"]-x["assumed_iv_pct"],6)
            term.append(dict(strike=strike,option_type=side,near_expiry=x["expiry"],far_expiry=y["expiry"],assumed_iv_difference_pp=delta))
    skew=[]
    for expiry,side in sorted({(p["expiry"],p["option_type"]) for p in points}):
        series=[p for p in points if p["expiry"]==expiry and p["option_type"]==side]
        series=[p for p in series if p["exchange_token"] and sum(x["strike"]==p["strike"] for x in series)==1]
        for x,y in zip(series,series[1:]):
            if x["strike"]==y["strike"]:continue
            delta=None if x["assumed_iv_pct"] is None or y["assumed_iv_pct"] is None else round(y["assumed_iv_pct"]-x["assumed_iv_pct"],6)
            skew.append(dict(expiry=expiry,option_type=side,left_strike=x["strike"],right_strike=y["strike"],assumed_iv_difference_pp=delta))
    return dict(valuation_day=day.isoformat(),forward_curve=[dict(expiry=e,days=(date.fromisoformat(e)-day).days,
        model_forward=round(spot*math.exp(rate*((date.fromisoformat(e)-day).days+.25)/365),6),observed_forward=None) for e in expiries],
        points=points,term=term,skew=skew,observed=False,method="Discrete selected contracts only; zero-dividend cost-of-carry and user IV or inverse assumed premium, not an exchange curve. No interpolation or extrapolation.")

def strike_comparison(legs,spot,day):
    """Unit-premium and signed basket data are distinct; no exchange-wide estimate."""
    rows=[]
    for i,l in enumerate(legs):
        k=l["strike"];side=l["option_type"];m=(spot-k) if side=="CE" else (k-spot)
        rows.append(dict(leg=i+1,expiry=l["expiry"],nominal_dte=(date.fromisoformat(l["expiry"])-day).days,
            strike=k,option_type=side,exchange_token=l["exchange_token"],moneyness="ATM" if m==0 else "ITM" if m>0 else "OTM",
            distance_pct=round(100*(k/spot-1),6),assumed_entry=l["entry"],model_price=l["model_price"],
            model_time_value=l["model_time_value"],intrinsic=l["intrinsic"],iv_pct=l["iv_pct"],
            observed_premium=None,observed_oi=None,signed_units=l["signed_units"],signed_model_pnl=l["model_pnl"]))
    return dict(valuation_day=day.isoformat(),assumed_spot=spot,rows=sorted(rows,key=lambda r:(r["expiry"],r["strike"],r["option_type"],r["leg"])),
                observed=False,method="Selected research legs only; per-unit model premiums and signed position P&L. No observed quotes, OI, settlement calendar or fill guarantee.")

def depth_impact(depth,contract,side,quantity,now):
    """Read-only cost-to-mid from an independently verified fresh top-of-book.

    Deeper execution price and actual trade flow are not available from this projection.
    """
    from groww_quotes import validate_sdk_depth
    if side not in ("BUY","SELL") or type(quantity) is not int or not 1<=quantity<=1000000:raise ValueError("invalid research quantity")
    b=validate_sdk_depth(depth,contract,now);bid=Decimal(b["bid"]);ask=Decimal(b["ask"]);mid=(bid+ask)/2
    bq,aq=b["bid_quantity"],b["ask_quantity"];top_qty=aq if side=="BUY" else bq
    top=ask if side=="BUY" else bid
    return dict(state="observed_top_book",source=b["source"],exchange=b["exchange"],segment=b["segment"],exchange_token=b["exchange_token"],
                broker_time_ms=b["broker_time_ms"],received_time_ms=b["received_time_ms"],bid=b["bid"],ask=b["ask"],bid_quantity=bq,ask_quantity=aq,
                mid=str(mid),spread=str(ask-bid),spread_bps=str(round((ask-bid)/mid*10000,6)),
                displayed_book_imbalance_pct=str(round(Decimal(bq-aq)/(bq+aq)*100,6)),side=side,quantity=quantity,top_quantity=top_qty,
                covered_by_displayed_top=quantity<=top_qty,estimated_top_price=str(top) if quantity<=top_qty else None,
                estimated_cost_to_mid=str(abs(top-mid)*quantity) if quantity<=top_qty else None,
                executed_order_flow=None,deeper_market_impact=None,live=False,execution_eligible=False,
                method="Fresh displayed top book only. Imbalance is quoted size, not executed order flow. Conditional cost-to-mid is not a fill or execution guarantee; deeper impact unavailable.")

def model(draft,engine=None,*,catalog=None,catalog_acquired_at=None,as_of=None):
    d=validate_draft(draft)
    contract_evidence=selected_contracts(d,catalog,catalog_acquired_at=catalog_acquired_at,as_of=as_of)
    if not d["legs"]:return dict(legs=[],curve=[],greeks=None,net_entry_cash=None,model_only=True,execution_eligible=False,quotes_available=False,contract_evidence=contract_evidence)
    if engine is None:
        builder=str(Path(__file__).resolve().parents[3]/"builder")
        if builder not in sys.path:sys.path.insert(0,builder)
        import algo_builder as engine
    S=d["spot"];day=date.fromisoformat(d["valuation_day"]);rate=d["rate_pct"]/100
    out=[];totals={k:0.0 for k in ("delta","gamma","vega","theta","rho")};cash=0;mtm=0
    def finite(v):
        x=float(v)
        if not math.isfinite(x):raise ValueError("nonfinite model result")
        return x
    for l in d["legs"]:
        T=((date.fromisoformat(l["expiry"])-day).days+0.25)/365
        sign=1 if l["side"]=="BUY" else -1
        signed=sign*l["quantity"]
        g=engine.bs_greeks(S,l["strike"],T,l["iv_pct"]/100,l["option_type"],r=rate)
        price=finite(engine.bs_price(S,l["strike"],T,l["iv_pct"]/100,l["option_type"],r=rate))
        # Rho: central derivative of the existing pricing function per +1 rate percentage point.
        bump=.0001
        rho=(finite(engine.bs_price(S,l["strike"],T,l["iv_pct"]/100,l["option_type"],r=rate+bump))-
             finite(engine.bs_price(S,l["strike"],T,l["iv_pct"]/100,l["option_type"],r=rate-bump)))/(2*bump*100)
        greeks={k:finite(g[k])*signed for k in totals if k!="rho"}
        greeks["rho"]=rho*signed
        for k in totals:totals[k]+=greeks[k]
        pnl=signed*(price-l["entry"]);cash-=signed*l["entry"];mtm+=pnl
        intrinsic=max(0,S-l["strike"]) if l["option_type"]=="CE" else max(0,l["strike"]-S)
        args=dict(target=l["entry"],spot=S,strike=l["strike"],years=T,iv=l["iv_pct"]/100,kind=l["option_type"],rate=rate)
        out.append(dict(l,signed_units=signed,signed_entry_value=round(signed*l["entry"],4),signed_model_value=round(signed*price,4),model_price=round(price,6),model_pnl=round(pnl,4),intrinsic=round(intrinsic,6),
                        model_time_value=round(price-intrinsic,6),assumed_entry_minus_intrinsic=round(l["entry"]-intrinsic,6),
                        inverse_spot=inverse_model_value(engine,**args,variable="spot"),
                        inverse_iv_pct=inverse_model_value(engine,**args,variable="iv"),
                        greeks={k:round(v,6) for k,v in greeks.items()}))
    same=len({l["expiry"] for l in d["legs"]})==1
    curve=[]
    for i in range(-20,21):
        s=S*(1+i/100);pnl=0;expiry_pnl=0
        for l in d["legs"]:
            signed=l["quantity"]*(1 if l["side"]=="BUY" else -1)
            T=((date.fromisoformat(l["expiry"])-day).days+.25)/365
            p=finite(engine.bs_price(s,l["strike"],T,l["iv_pct"]/100,l["option_type"],r=rate))
            pnl+=signed*(p-l["entry"])
            intrinsic=max(0,s-l["strike"]) if l["option_type"]=="CE" else max(0,l["strike"]-s)
            expiry_pnl+=signed*(intrinsic-l["entry"])
        curve.append(dict(spot=round(s,4),model_pnl=round(pnl,4),expiry_pnl=round(expiry_pnl,4) if same else None))
    iv_scenarios=[];time_scenarios=[]
    for shift in (-10,-5,0,5,10):
        if any(l["iv_pct"]+shift<=0 for l in d["legs"]):
            iv_scenarios.append(dict(shift_pp=shift,pnl=None,reason="nonpositive IV assumption"));continue
        pnl=sum((1 if l["side"]=="BUY" else -1)*l["quantity"]*(
            finite(engine.bs_price(S,l["strike"],((date.fromisoformat(l["expiry"])-day).days+.25)/365,(l["iv_pct"]+shift)/100,l["option_type"],r=rate))-l["entry"]) for l in d["legs"])
        iv_scenarios.append(dict(shift_pp=shift,pnl=round(pnl,4),reason=None))
    remaining=min((date.fromisoformat(l["expiry"])-day).days for l in d["legs"])
    for elapsed in (0,1,3,7,14,30):
        if elapsed>remaining:
            time_scenarios.append(dict(elapsed_days=elapsed,pnl=None,reason="past first nominal expiry"));continue
        pnl=sum((1 if l["side"]=="BUY" else -1)*l["quantity"]*(
            finite(engine.bs_price(S,l["strike"],((date.fromisoformat(l["expiry"])-day).days-elapsed+.25)/365,l["iv_pct"]/100,l["option_type"],r=rate))-l["entry"]) for l in d["legs"])
        time_scenarios.append(dict(elapsed_days=elapsed,pnl=round(pnl,4),reason=None))
    exposure=option_exposure(out,S,day,rate)
    straddle_curves=[]
    for expiry,strike in sorted({(l['expiry'],l['strike']) for l in d['legs']}):
        ce=[l for l in d['legs'] if l['expiry']==expiry and l['strike']==strike and l['option_type']=='CE']
        pe=[l for l in d['legs'] if l['expiry']==expiry and l['strike']==strike and l['option_type']=='PE']
        if len(ce)!=1 or len(pe)!=1:continue
        T=((date.fromisoformat(expiry)-day).days+.25)/365
        points=[]
        for row in curve:
            spot=row['spot'];premium=sum(finite(engine.bs_price(spot,strike,T,l['iv_pct']/100,l['option_type'],r=rate)) for l in (ce[0],pe[0]))
            points.append(dict(spot=spot,model=round(premium,6),expiry_value=round(abs(spot-strike),6)))
        straddle_curves.append(dict(expiry=expiry,strike=strike,points=points))
    return dict(**exposure,contract_evidence=contract_evidence,straddle_curves=straddle_curves,surface=option_surface(out,S,day,rate),strike_comparison=strike_comparison(out,S,day),signed_model_value=round(mtm-cash,4),iv_scenarios=iv_scenarios,time_scenarios=time_scenarios,legs=out,curve=curve,greeks={k:round(v,6) for k,v in totals.items()},net_entry_cash=round(cash,4),model_pnl=round(mtm,4),
                same_expiry=same,model_only=True,execution_eligible=False,quotes_available=False,
                assumptions="European Black-Scholes, zero dividends, nominal date plus quarter-day, user-entered IV/rate/spot/entry and unit quantity; excludes costs, liquidity and fills. Mixed expiries have no common expiry payoff. Rho per rate percentage point, vega per IV percentage point, theta per calendar day. Inverse spot/IV matches assumed entry premium with all other inputs fixed, not a prediction or observed implied volatility.")

def _scenario_receipt(result, source_as_of):
    """Detach scenario branches and version the complete reproducible result.

    A caller-supplied timestamp is an assumption, not verified market evidence.
    No current market observations are implicitly loaded.
    """
    if source_as_of is not None:
        if not isinstance(source_as_of, str):
            raise ValueError("invalid scenario timestamp")
        stamp=datetime.fromisoformat(source_as_of.replace("Z","+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("scenario timestamp requires timezone")
        source_as_of=stamp.astimezone(timezone.utc).isoformat()
    result=deepcopy(result)
    result.update(mode="hypothetical",source_as_of=source_as_of,
                  source_state="missing" if source_as_of is None else "user_assumed",
                  observed=False,receipt_schema=1)
    result["version"]=hashlib.sha256(json.dumps(
        result,sort_keys=True,separators=(",",":"),allow_nan=False
    ).encode("utf-8")).hexdigest()
    return result


def _option_branch(base, assumptions):
    """Apply explicitly hypothetical strike/size edits; never reuse changed identity."""
    changed=deepcopy(base)
    changed["spot"]*=1+number(assumptions["spot_shift_pct"],-90,200)/100
    changed["rate_pct"]+=number(assumptions["rate_shift_pp"],-20,20)
    changed["valuation_day"]=(date.fromisoformat(base["valuation_day"])+
                              timedelta(days=assumptions["elapsed_days"])).isoformat()
    for leg in changed["legs"]:
        leg["iv_pct"]+=number(assumptions["iv_shift_pp"],-100,100)
    overrides=assumptions.get("option_overrides",[])
    if not isinstance(overrides,list) or len(overrides)>len(changed["legs"]):
        raise ValueError("invalid option overrides")
    seen=set()
    for override in overrides:
        if (not isinstance(override,dict) or "leg" not in override or
                not set(override)-{"leg"} or set(override)-{"leg","strike","quantity","entry"}):
            raise ValueError("invalid option override")
        idx=override["leg"]
        if type(idx) is not int or not 1<=idx<=len(changed["legs"]) or idx in seen:
            raise ValueError("invalid or duplicate leg override")
        seen.add(idx)
        leg=changed["legs"][idx-1]
        if "strike" in override and number(override["strike"],.01,10000000)!=leg["strike"]:
            if "entry" not in override:
                raise ValueError("changed strike requires explicit hypothetical entry premium")
            leg["strike"]=override["strike"]
            leg["exchange_token"]=None
        for field in ("quantity","entry"):
            if field in override:
                leg[field]=override[field]
    return validate_draft(changed)


def _equity_branch(selected, shift, inputs):
    """EPS × multiple is an explicit valuation scenario, not a price prediction."""
    allowed={"eps","pe","volume","earnings_shift_pct","multiple_shift_pct","volume_shift_pct"}
    if not isinstance(inputs,dict) or set(inputs)-allowed or len(selected)!=1:
        raise ValueError("equity valuation scenario requires exactly one selected instrument")
    eps=number(inputs["eps"],.000001,10000000) if "eps" in inputs else None
    pe=number(inputs["pe"],.000001,10000000) if "pe" in inputs else None
    volume=number(inputs["volume"],0,1000000000000) if "volume" in inputs else None
    es=number(inputs.get("earnings_shift_pct",0),-90,200)
    vs=number(inputs.get("multiple_shift_pct",0),-90,200)
    vol_shift=number(inputs.get("volume_shift_pct",0),-100,1000)
    if (es or vs) and (eps is None or pe is None):
        raise ValueError("earnings and valuation shocks require explicit positive EPS and PE")
    if vol_shift and volume is None:
        raise ValueError("volume shock requires explicit baseline volume")
    if shift and (es or vs):
        raise ValueError("direct price shock and valuation-derived price shock cannot be combined")
    before=eps*pe if eps is not None and pe is not None else None
    after_eps=eps*(1+es/100) if eps is not None else None
    after_pe=pe*(1+vs/100) if pe is not None else None
    change=100*((1+es/100)*(1+vs/100)-1) if (es or vs) else shift
    return dict(before_return_pct=0,after_return_pct=round(change,8),delta_return_pct=round(change,8),
                valuation=dict(baseline_eps=eps,scenario_eps=after_eps,baseline_pe=pe,scenario_pe=after_pe,
                               baseline_model_price=before,scenario_model_price=before*(1+change/100) if before is not None else None,
                               baseline_volume=volume,scenario_volume=volume*(1+vol_shift/100) if volume is not None else None,
                               source="user_assumptions",currency="INR",volume_unit="units",
                               price_method="EPS times PE" if es or vs else "explicit price shock",
                               volume_affects_price=False),
                method="Positive EPS and PE valuation model or direct price shock; volume is independent, not causal; no forecast.")


def _portfolio_branch(selected, shift, inputs):
    allowed={"member_shocks","member_weights","cash_weight_pct","cash_shock_pct"}
    if not isinstance(inputs,dict) or set(inputs)-allowed:
        raise ValueError("invalid portfolio scenario inputs")
    keys=[m["exchange"]+":"+m["symbol"] for m in selected]
    shocks=inputs.get("member_shocks",{})
    weights=inputs.get("member_weights",{})
    if (not isinstance(shocks,dict) or set(shocks)-set(keys) or
            not isinstance(weights,dict) or set(weights)-set(keys)):
        raise ValueError("scenario member outside selected portfolio")
    cash=Decimal(str(number(inputs.get("cash_weight_pct",0),0,100)))/100
    cash_shock=Decimal(str(number(inputs.get("cash_shock_pct",0),-100,200)))
    with localcontext() as ctx:
        ctx.prec=40
        w=[Decimal(str(number(weights[k],0,100))) if k in weights else Decimal(m["weight"])
           for k,m in zip(keys,selected)]
        total=sum(w)
        if total==0 and cash!=1:
            raise ValueError("noncash allocation requires positive member weight")
        parts=[]
        for key,weight in zip(keys,w):
            fraction=weight/total*(1-cash) if total else Decimal(0)
            shock=Decimal(str(number(shocks.get(key,shift),-90,200)))
            parts.append(dict(instrument=key,weight_pct=float(fraction*100),shock_pct=float(shock),
                              contribution_pp=float(fraction*shock)))
        parts.append(dict(instrument="CASH",weight_pct=float(cash*100),shock_pct=float(cash_shock),
                          contribution_pp=float(cash*cash_shock)))
        change=sum(p["contribution_pp"] for p in parts)
    return dict(before_return_pct=0,after_return_pct=round(change,8),delta_return_pct=round(change,8),
                contributions=parts,rebalance="none; hypothetical initial allocation only",
                correlation_state="unavailable_without_synchronized_return_or_covariance_inputs",
                method="Independent instantaneous member shocks and explicit cash weight; no actual portfolio changes, correlation forecast or rebalancing.")


def scenario_compare(kind, members, draft, assumptions, engine=None, *, source_as_of=None):
    """Explicit bounded what-if; independent of the master selection."""
    required={"spot_shift_pct","iv_shift_pp","elapsed_days","rate_shift_pp","cost"}
    extra={"option_overrides"} if kind=="options" else {"equity_inputs"} if kind=="stock" else {"portfolio_inputs"}
    if (kind not in ("stock","portfolio","options") or not isinstance(assumptions,dict)
            or not required<=set(assumptions) or set(assumptions)-required-extra):
        raise ValueError("invalid scenario fields")
    shift=number(assumptions["spot_shift_pct"],-90,200)
    iv=number(assumptions["iv_shift_pp"],-100,100)
    rate=number(assumptions["rate_shift_pp"],-20,20)
    cost=number(assumptions["cost"],0,1000000000)
    elapsed=assumptions["elapsed_days"]
    if type(elapsed) is not int or not 0<=elapsed<=365:raise ValueError("invalid elapsed days")
    if kind=="options":
        base=validate_draft(draft)
        if members or not base["legs"]:raise ValueError("select option legs")
        changed=_option_branch(base,assumptions)
        old,new=model(base,engine),model(changed,engine)
        before,after=old["model_pnl"],new["model_pnl"]-cost
        waterfall=[dict(leg=i+1,before_pnl=a["model_pnl"],after_pnl=b["model_pnl"],
                        delta_pnl=round(b["model_pnl"]-a["model_pnl"],4),
                        before_quantity=a["quantity"],after_quantity=b["quantity"],
                        before_strike=a["strike"],after_strike=b["strike"])
                   for i,(a,b) in enumerate(zip(old["legs"],new["legs"]))]
        waterfall.append(dict(leg=None,component="scenario_cost",delta_pnl=-cost))
        return _scenario_receipt(dict(kind=kind,baseline=base,scenario=changed,assumptions=assumptions,
                    before_pnl=before,after_pnl=round(after,4),delta_pnl=round(after-before,4),
                    before_greeks=old["greeks"],after_greeks=new["greeks"],waterfall=waterfall,
                    sensitivity=dict(spot=new["curve"],iv=new["iv_scenarios"],time=new["time_scenarios"],
                                     cost_included=False),
                    method="Existing European model; altered legs are hypothetical positions at explicit entry assumptions, not trades; scenario costs only; no quotes, fills or forecast.",
                    live=False,execution_eligible=False),source_as_of)
    from .lab_layout import selection
    selected,_=selection(kind,members,None)
    if draft is not None or not selected or iv or elapsed or rate or cost:
        raise ValueError("equity scenario supports price shocks only; use capital stress for INR")
    result=dict(before_return_pct=0,after_return_pct=shift,delta_return_pct=shift,
                method="Fixed initial research weights; uniform instantaneous price shock; no trades or actual holdings.")
    if "equity_inputs" in assumptions:
        result=_equity_branch(selected,shift,assumptions["equity_inputs"])
    if "portfolio_inputs" in assumptions:
        result=_portfolio_branch(selected,shift,assumptions["portfolio_inputs"])
    return _scenario_receipt(dict(kind=kind,baseline=deepcopy(selected),scenario=deepcopy(selected),assumptions=assumptions,
                                  **result,live=False,execution_eligible=False),source_as_of)


def _aligned_histories(members,results):
    """Never zip different instrument identities or silently discard missing members.

    Legacy symbol-only results are permitted only for a unique selected symbol,
    and are explicitly identified as lacking exchange evidence.
    """
    if not isinstance(results,list) or len(members)!=len(results):
        raise ValueError("incomplete portfolio history")
    remaining=list(results)
    ordered=[]
    identity_verified=True
    for member in members:
        same_symbol=sum(m["symbol"]==member["symbol"] for m in members)
        matches=[r for r in remaining if r.get("symbol")==member["symbol"]
                 and (r.get("exchange")==member["exchange"] or
                      ("exchange" not in r and same_symbol==1))]
        if len(matches)!=1:
            raise ValueError("missing or ambiguous portfolio history identity")
        item=matches[0]
        remaining.remove(item)
        if "exchange" not in item:
            identity_verified=False
        seen=set()
        for bar in item["bars"]:
            day=bar["day"]
            if date.fromisoformat(day).isoformat()!=day or day in seen:
                raise ValueError("invalid or duplicate portfolio observation date")
            seen.add(day)
            price=Decimal(str(bar["close"]))
            if not price.is_finite() or price<=0:
                raise ValueError("invalid portfolio observation close")
        ordered.append(item)
    return ordered,identity_verified


def portfolio_extras(members,results):
    results,identity_verified=_aligned_histories(members,results)
    base=portfolio(members,results)
    pairs=[]
    for i,a in enumerate(results):
        for j in range(i+1,len(results)):
            b=results[j];r=relationships(a["bars"],b["bars"])
            pairs.append(dict(left=a["symbol"],right=b["symbol"],left_exchange=members[i]["exchange"],right_exchange=members[j]["exchange"],pairs=r["pairs"],correlation=r["correlation"],relative_strength=r["relative_strength"],lags=r["lags"],matched_fit=r["matched_fit"],trailing_fits=r["trailing_fits"]))
    allocation=base["allocation"]
    total=sum(Decimal(m["weight"]) for m in members)
    weights=[Decimal(m["weight"])/total for m in members] if total else []
    hhi=sum(w*w for w in weights)
    scenarios=[]
    for shock in (-20,-10,-5,5,10,20):
        scenarios.append(dict(shock_pct=shock,basket_return_pct=str(shock),basis="uniform instantaneous shock; no fees or rebalancing"))
    isolated=[dict(symbol=m["symbol"],exchange=m["exchange"],shock_pct=shock,basket_return_pct=format(w*shock,".4f"))
              for m,w in zip(members,weights) for shock in (-20,-10,10)]
    return dict(history_identity_state="matched" if identity_verified else "exchange_unverified",
                coverage_state="available" if base["common_days"]>=2 else "insufficient_common_history",
                common_days=base["common_days"],isolated_stress=isolated,correlation=pairs,concentration=dict(hhi=str(hhi),effective_members=str(round(1/hhi,4)) if hhi else None),
                scenarios=scenarios if weights else [],method="Normalized initial weight concentration, exact matched observed returns, and user-independent uniform stress illustrations")

def context_snapshot(layout, *, owner_id, lab_id, revision, timeframe, as_of=None,
                     scenario_version=None):
    """Resolve a single authorized Lab to immutable, generation-fenced read scopes.

    Caller must authenticate the owner and authorize saved references before
    supplying the layout. This function neither fetches data nor grants access.
    Links form a bounded star (Lab/group to panel), never panel-to-panel edges.
    The revision fence is separate from the semantic subscription key so equal
    contexts can reuse computation, but obsolete responses cannot be accepted.
    """
    from .lab_layout import validate,context,ident
    import re
    ident(owner_id);ident(lab_id)
    if type(revision) is not int or not 0<=revision<2**63:
        raise ValueError("invalid context revision")
    if timeframe not in ("1m","3m","5m","10m","15m","30m","1h","2h","4h","1d","1w","1mo"):
        raise ValueError("invalid context timeframe")
    if as_of is not None:
        if not isinstance(as_of,str):raise ValueError("invalid context clock")
        stamp=datetime.fromisoformat(as_of.replace("Z","+00:00"))
        if stamp.utcoffset() is None:raise ValueError("context clock requires timezone")
        as_of=stamp.astimezone(timezone.utc).isoformat()
    if scenario_version is not None and (not isinstance(scenario_version,str) or
            not re.fullmatch("[a-f0-9]{64}",scenario_version)):
        raise ValueError("invalid scenario version")
    labs=validate(layout)["labs"]
    lab=next((v for v in labs if v["id"]==lab_id),None)
    if lab is None:raise ValueError("lab outside authorized layout")
    def digest(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),
                                         allow_nan=False).encode("utf-8")).hexdigest()
    fields={"members","strategy","draft","engine_scope","benchmark","book"}
    master=context(lab["kind"],{k:v for k,v in lab.items() if k in fields})
    groups={g["id"]:g["context"] for g in lab.get("groups",[])}
    panels={}
    subscriptions={}
    for panel in lab["panels"]:
        pid=panel["id"];tool=panel["tool"]
        if tool=="notes":
            panels[pid]=dict(tool=tool,mode="explicit_reference",state="not_subscribed",
                             subscription=None,ticket=None)
            continue
        selected=panel.get("context",groups.get(panel.get("group_id"),master))
        mode="pinned" if "context" in panel else "group" if "group_id" in panel else "follow"
        state="ready"
        if lab["kind"]=="options":
            if tool=="strategy":
                if selected["strategy"] is None:state="missing_strategy"
            elif not selected.get("draft",{}).get("legs"):
                state="missing_contracts"
        elif not selected["members"]:
            state="missing_members"
        scope=dict(kind=lab["kind"],selection=deepcopy(selected),timeframe=timeframe,
                   as_of=as_of,scenario_version=scenario_version,
                   units=dict(price="INR",quantity="units",weight="relative",iv="percent"),
                   mode="historical_request" if as_of else "current_request")
        # Owner and Lab boundaries are part of every reusable key.
        # Different tools may share a scope; the computation itself must
        # additionally key by canonical tool/operation and source revision.
        key=digest(dict(owner=owner_id,lab=lab_id,scope=scope)) if state=="ready" else None
        ticket=digest(dict(owner=owner_id,lab=lab_id,revision=revision,panel=pid,
                           tool=tool,mode=mode,subscription=key,state=state,scope=scope))
        panels[pid]=dict(tool=tool,mode=mode,state=state,scope=scope,
                         subscription=key,ticket=ticket)
        if key is not None:
            subscriptions.setdefault(key,[]).append(pid)
    return dict(lab_id=lab_id,revision=revision,panels=panels,subscriptions=subscriptions,
                context_version=digest(dict(owner=owner_id,lab=lab_id,revision=revision,
                                            panels=panels)),
                live=False,execution_eligible=False)


def accepts_context_result(snapshot, panel_id, ticket):
    """Only the current ready panel generation may display an async result."""
    panel=snapshot["panels"].get(panel_id)
    return bool(panel and panel["state"]=="ready" and isinstance(ticket,str)
                and ticket==panel["ticket"])
