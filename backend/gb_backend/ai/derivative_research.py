"""Historical option research using exact provider candles and canonical pricing.

A completed candle close is not a tick LTP or executable quote. OI is a reported
contract-level observation, not the direction of either side of an open trade.
"""
from datetime import date,datetime,time,timedelta
from decimal import Decimal as D,localcontext
from pathlib import Path
import sys
from .market_workbench import decimal,fmt,seal,IST

EPOCH=date(1970,1,1)


def _engine():
    builder=str(Path(__file__).resolve().parents[3]/'builder')
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder
    return algo_builder


def historical_research(bundle,assumptions,engine=None):
    if not isinstance(assumptions,dict) or set(assumptions)!={'rate_pct','iv_pct'}:
        raise ValueError('explicit replay assumptions required')
    rate=decimal(assumptions['rate_pct'],-10,30)
    iv=decimal(assumptions['iv_pct'],'.01',500)
    engine=engine or _engine()
    day=date.fromisoformat(bundle['day']);expiry=date.fromisoformat(bundle['expiry'])
    if expiry<day:raise ValueError('historical expiry precedes session')
    base=(day-EPOCH).days*1440
    def timestamp(minute):
        return datetime.combine(day,time.min,tzinfo=IST)+timedelta(minutes=minute-base+1)
    def validate_rows(rows,option):
        if len(rows)>375:raise ValueError('historical minute bound')
        prev=None;out={}
        for r in rows:
            if len(r)!=(7 if option else 6) or type(r[0]) is not int or not base+555<=r[0]<=base+929 or prev is not None and r[0]<=prev:
                raise ValueError('invalid historical minute identity')
            prev=r[0];out[r[0]]=r
        return out
    spot=validate_rows(bundle['spot']['rows'],False)
    if not 1<=len(bundle['items'])<=4:raise ValueError('historical contract bound')
    series=[];series_by_strike={};contracts=set()
    with localcontext() as ctx:
        ctx.prec=40
        for item in bundle['items']:
            contract=item['contract'];name=contract['symbol'];side=contract['option_type'];strike=decimal(contract['strike'],'.01',10000000)
            if contract['expiry']!=bundle['expiry'] or side not in ('CE','PE') or name in contracts or (strike,side) in series_by_strike:
                raise ValueError('ambiguous historical contract scope')
            contracts.add(name);rows=validate_rows(item['sample']['rows'],True)
            previous=None;points=[];errors=[]
            for minute,r in rows.items():
                close=D(str(r[4]));oi=r[6];s=spot.get(minute);mark=None;error=None;delta=None;change=None
                if oi is not None and previous is not None and previous[0]+1==minute and previous[6] is not None:
                    delta=oi-previous[6];change=fmt(100*D(delta)/previous[6]) if previous[6] else None
                if s:
                    # Completed minute close and nominal expiry cutoff. Fixed
                    # user assumptions, never calibrated from the target candle.
                    remaining=(datetime.combine(expiry,time(15,30),tzinfo=IST)-timestamp(minute)).total_seconds()
                    price=D(str(s[4]));years=max(remaining,0)/(365*86400)
                    value=max(D(0),price-strike if side=='CE' else strike-price) if not years else D(str(engine.bs_price(float(price),float(strike),years,float(iv/100),side,r=float(rate/100))))
                    if not value.is_finite() or value<0:raise ValueError('nonfinite canonical pricing result')
                    mark=value;error=value-close;errors.append(error)
                points.append(dict(minute=minute,close_time=timestamp(minute).isoformat(),observed_close=str(close),spot_close=str(s[4]) if s else None,
                    volume=r[5],oi=oi,oi_delta=delta,oi_change_pct=change,model_close=fmt(mark),model_minus_observed=fmt(error)))
                previous=r
            stats=dict(paired=len(errors),mean_error=fmt(sum(errors)/len(errors)) if errors else None,
                       mae=fmt(sum(abs(x) for x in errors)/len(errors)) if errors else None,
                       rmse=fmt((sum(x*x for x in errors)/len(errors)).sqrt()) if errors else None)
            result=dict(contract=contract,points=points,observations=len(points),oi_observations=sum(p['oi'] is not None for p in points),
                expected_minutes=item['sample']['expected_minutes'],missing_minutes=item['sample']['missing_minutes'],accuracy=stats)
            series.append(result);series_by_strike[(strike,side)]={p['minute']:p for p in points}
        straddles=[]
        for strike in sorted({k for k,_ in series_by_strike}):
            ce=series_by_strike.get((strike,'CE'));pe=series_by_strike.get((strike,'PE'))
            if ce is None or pe is None:continue
            points=[]
            for minute in sorted(ce.keys()&pe.keys()&spot.keys()):
                c,p=ce[minute],pe[minute];s=D(str(spot[minute][4]));call=D(c['observed_close']);put=D(p['observed_close'])
                remaining=(datetime.combine(expiry,time(15,30),tzinfo=IST)-timestamp(minute)).total_seconds()
                years=D(str(max(remaining,0)/(365*86400)));theory=s-strike*(-rate/100*years).exp()
                points.append(dict(minute=minute,close_time=c['close_time'],spot_close=str(s),observed_straddle=fmt(call+put),
                    observed_difference=fmt(call-put),model_straddle=fmt(D(c['model_close'])+D(p['model_close'])) if c['model_close'] is not None and p['model_close'] is not None else None,
                    theoretical_difference=fmt(theory),parity_residual=fmt(call-put-theory),
                    call_oi=c['oi'],put_oi=p['oi'],put_call_oi_ratio=fmt(D(p['oi'])/c['oi']) if c['oi'] and p['oi'] is not None else None))
            straddles.append(dict(strike=str(strike),points=points,matched=len(points)))
        # Retrospective candidate levels only from simultaneous selected strikes.
        # The level is fixed at the prior observation; an outcome is recorded
        # only when the next consecutive spot close is actually present.
        levels=[];reversals=[]
        for minute in sorted(spot):
            s=D(str(spot[minute][4]));puts=[];calls=[]
            for (strike,side),sample in series_by_strike.items():
                row=sample.get(minute)
                if row is None or row['oi'] is None or row['oi']<=0:continue
                if side=='PE' and strike<=s:puts.append((row['oi'],strike))
                if side=='CE' and strike>=s:calls.append((row['oi'],strike))
            # Tied maxima remain explicit instead of choosing arbitrary levels.
            def candidates(items):
                if not items:return []
                best=max(v for v,_ in items)
                return [dict(strike=str(k),oi=v) for v,k in sorted(items) if v==best]
            support=candidates(puts);resistance=candidates(calls)
            levels.append(dict(minute=minute,close_time=timestamp(minute).isoformat(),spot_close=str(s),support_candidates=support,
                               resistance_candidates=resistance,put_samples=len(puts),call_samples=len(calls)))
            touch=spot.get(minute+1);outcome=spot.get(minute+2)
            if not touch or not outcome:continue
            for kind,choices in [('support',support),('resistance',resistance)]:
                if len(choices)!=1:continue
                level=D(choices[0]['strike']);low,high,close=D(str(touch[3])),D(str(touch[2])),D(str(touch[4]))
                if not low<=level<=high:continue
                result=D(str(outcome[4]));reversals.append(dict(kind=kind,level=str(level),source_minute=minute,touch_minute=minute+1,outcome_minute=minute+2,
                    touch_close=str(close),next_close=str(result),next_return_pct=fmt(100*(result/close-1)),
                    reversed=(result>close if kind=='support' else result<close)))
        # Selected-contract coverage only. Missing OI and gaps cannot be zero-filled.
        oi_coverage=[]
        for s in series:
            known=[p for p in s["points"] if p["oi"] is not None]
            changes=[p["oi_delta"] for p in s["points"] if p["oi_delta"] is not None]
            oi_coverage.append(dict(contract=s["contract"]["symbol"],known=len(known),missing=s["expected_minutes"]-len(known),
                first_oi=known[0]["oi"] if known else None,last_oi=known[-1]["oi"] if known else None,
                consecutive_pairs=len(changes),consecutive_net_change=sum(changes) if changes else None))
        outcome_summary=[]
        for kind in ("support","resistance"):
            selected=[r for r in reversals if r["kind"]==kind]
            count=sum(r["reversed"] for r in selected)
            outcome_summary.append(dict(kind=kind,samples=len(selected),reversed=count,
                observed_fraction_pct=fmt(100*D(count)/len(selected)) if selected else None))
        parity_summary=[]
        for pair in straddles:
            residuals=[D(p["parity_residual"]) for p in pair["points"]]
            parity_summary.append(dict(strike=pair["strike"],matched=len(residuals),
                mean_residual=fmt(sum(residuals)/len(residuals)) if residuals else None,
                mean_absolute_residual=fmt(sum(abs(v) for v in residuals)/len(residuals)) if residuals else None,
                simultaneous_executable_quotes=False))
        return seal(dict(underlying=bundle['underlying'],day=bundle['day'],expiry=bundle['expiry'],source=bundle['source'],
            assumptions={'rate_pct':str(rate),'iv_pct':str(iv)},calendar_verified=False,observed_tick_ltp_available=False,
            spot_observations=len(spot),series=series,straddles=straddles,levels=levels,reversals=reversals,
            oi_coverage=oi_coverage,outcome_summary=outcome_summary,parity_summary=parity_summary,
            method='Exact provider-listed contracts; completed minute closes, not ticks. Model uses canonical European zero-dividend pricing, fixed user IV/rate and nominal expiry time. Same-minute close parity is descriptive, not simultaneous executable quotes. OI changes require consecutive minutes; OI maxima over selected strikes are candidate levels, not market-wide exposure or buyer/seller direction. Prior-level touch and next-close outcomes are retrospective, not a calibrated reversal forecast. Missing inputs remain unavailable.'))
