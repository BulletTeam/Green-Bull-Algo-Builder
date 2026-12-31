"""Historical option research using exact provider candles and canonical pricing.

A completed candle close is not a tick LTP or executable quote. OI is a reported
contract-level observation, not the direction of either side of an open trade.
"""
from datetime import date,datetime,time,timedelta
import math
from statistics import median
from decimal import Decimal as D,DecimalException,localcontext
from pathlib import Path
import sys
from .market_workbench import decimal,fmt,seal,IST,iso_day
from .model_greeks import GREEK_UNITS,unit_model_greeks
from .research_evidence import canonical
from .option_premium_attribution import premium_attribution
from .historical_curve_diagnostics import historical_curve_diagnostics

EPOCH=date(1970,1,1)
MAX_HISTORICAL_REPORT_BYTES=4*1024*1024


def _engine():
    builder=str(Path(__file__).resolve().parents[3]/'builder')
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder
    return algo_builder


def consecutive_oi_delta(previous_time,current_time,previous_oi,current_oi,interval,*,comparable=True):
    """One shared OI rule: exact source identity, contiguous time, known counts."""
    if not comparable or previous_oi is None or current_oi is None:
        return None
    if any(type(x) is not int for x in (previous_time,current_time,previous_oi,current_oi,interval)):
        raise ValueError('invalid OI observation')
    if previous_oi<0 or current_oi<0 or interval<=0:
        raise ValueError('invalid OI count or interval')
    if current_time-previous_time!=interval:return None
    return current_oi-previous_oi


def historical_research(bundle,assumptions,engine=None):
    if not isinstance(assumptions,dict) or set(assumptions)!={'rate_pct','iv_pct'}:
        raise ValueError('explicit replay assumptions required')
    rate=decimal(assumptions['rate_pct'],-10,30)
    iv=decimal(assumptions['iv_pct'],'.01',500)
    if not isinstance(bundle,dict) or not {'day','expiry','underlying','spot','items','source'}<=set(bundle):
        raise ValueError('invalid historical evidence bundle')
    day=date.fromisoformat(iso_day(bundle['day']));expiry=date.fromisoformat(iso_day(bundle['expiry']))
    if not isinstance(bundle['items'],list) or not 1<=len(bundle['items'])<=4:
        raise ValueError('historical contract bound')
    engine=engine or _engine()
    if expiry<day:raise ValueError('historical expiry precedes session')
    base=(day-EPOCH).days*1440
    archived=bundle.get('archive_session') is True
    end_minute=bundle.get('expiry_end_minute',930) if archived else 930
    if type(end_minute) is not int or not 1<=end_minute<=1440:raise ValueError('invalid expiry session boundary')
    expiry_cutoff=datetime.combine(expiry,time.min,tzinfo=IST)+timedelta(minutes=end_minute)
    def timestamp(minute):
        return datetime.combine(day,time.min,tzinfo=IST)+timedelta(minutes=minute-base+1)
    def validate_rows(rows,option):
        lower,upper=(base,base+1439) if archived else (base+555,base+929)
        if not isinstance(rows,(list,tuple)) or len(rows)>upper-lower+1:raise ValueError('historical minute bound')
        prev=None;out={}
        for r in rows:
            if not isinstance(r,(list,tuple)) or len(r)!=(7 if option else 6) or type(r[0]) is not int or not lower<=r[0]<=upper or prev is not None and r[0]<=prev:
                raise ValueError('invalid historical minute identity')
            try:values=[D(str(v)) for v in r[1:5]]
            except (DecimalException,ValueError,TypeError):raise ValueError('invalid historical OHLC') from None
            if any(not x.is_finite() or x<0 or x>=D('1e12') or not option and x==0 for x in values) or not values[2]<=min(values[0],values[3])<=max(values[0],values[3])<=values[1]:
                raise ValueError('invalid historical OHLC')
            if any(v is not None and (type(v) is not int or v<0) for v in r[5:]):
                raise ValueError('invalid historical volume or OI')
            prev=r[0];out[r[0]]=r
        return out
    def checked_sample(sample,option):
        if not isinstance(sample,dict) or not {'rows','expected_minutes','missing_minutes'}<=set(sample):
            raise ValueError('invalid historical sample')
        observed=validate_rows(sample['rows'],option)
        expected=sample['expected_minutes'];reported=sample['missing_minutes']
        if expected is None:
            if reported is not None:raise ValueError('missing count requires known coverage')
            return observed,None,'unverified'
        if type(expected) is not int or not len(observed)<=expected<=1440:
            raise ValueError('invalid expected historical coverage')
        if reported is not None and (type(reported) is not int or not 0<=reported<=expected):
            raise ValueError('invalid reported missing coverage')
        missing=expected-len(observed)
        return observed,missing,'consistent' if reported==missing else 'reported_count_mismatch'

    spot,spot_missing,spot_coverage=checked_sample(bundle['spot'],False)
    series=[];series_by_strike={};contracts=set()
    with localcontext() as ctx:
        ctx.prec=40
        for item in bundle['items']:
            if not isinstance(item,dict) or not {'contract','sample'}<=set(item) or not isinstance(item['contract'],dict) or not {'symbol','expiry','option_type','strike'}<=set(item['contract']):
                raise ValueError('invalid historical contract')
            contract=item['contract'];name=contract['symbol'];side=contract['option_type'];strike=decimal(contract['strike'],'.01',10000000)
            if not isinstance(name,str) or not name or len(name)>120 or contract['expiry']!=bundle['expiry'] or side not in ('CE','PE') or name in contracts or (strike,side) in series_by_strike:
                raise ValueError('ambiguous historical contract scope')
            contracts.add(name);rows,missing,coverage=checked_sample(item['sample'],True)
            previous=None;points=[];errors=[]
            iv_inputs=[];greek_inputs=[]
            for minute,r in rows.items():
                close=D(str(r[4]));oi=r[6];s=spot.get(minute);mark=None;error=None;delta=None;change=None;years=None
                if previous is not None:
                    delta=consecutive_oi_delta(previous[0],minute,previous[6],oi,1)
                    if delta is not None and previous[6]:change=fmt(100*D(delta)/previous[6])
                if s:
                    # Completed minute close and nominal expiry cutoff. Fixed
                    # user assumptions, never calibrated from the target candle.
                    remaining=(expiry_cutoff-timestamp(minute)).total_seconds()
                    price=D(str(s[4]));years=max(remaining,0)/(365*86400)
                    value=max(D(0),price-strike if side=='CE' else strike-price) if not years else D(str(engine.bs_price(float(price),float(strike),years,float(iv/100),side,r=float(rate/100))))
                    if not value.is_finite() or value<0:raise ValueError('nonfinite canonical pricing result')
                    mark=value;error=value-close;errors.append(error)
                    if years>0:greek_inputs.append((len(points),float(price),years))
                    if years>0 and close>0:
                        # Invert the observed premium using the same explicit
                        # rate, expiry cutoff and matched spot. Enforce the
                        # discounted European bounds before inversion.
                        discounted=strike*(-rate/100*D(str(years))).exp()
                        lower=max(D(0),price-discounted if side=="CE" else discounted-price)
                        upper=price if side=="CE" else discounted
                        if lower<close<upper:iv_inputs.append((len(points),float(close),float(price),years))
                points.append(dict(minute=minute,close_time=timestamp(minute).isoformat(),observed_close=str(close),spot_close=str(s[4]) if s else None,
                    volume=r[5],oi=oi,oi_delta=delta,oi_change_pct=change,model_close=fmt(mark),model_minus_observed=fmt(error),
                    implied_volatility_pct=None,iv_state="spot_unavailable" if s is None else "unavailable_model_bounds_or_expiry",
                    model_greeks=None,model_greeks_state="spot_unavailable" if s is None else "expiry_unavailable" if not years else "model_calculation_unavailable"))
                previous=r
            if greek_inputs and callable(getattr(engine,'bs_greeks',None)):
                # Same exact completed spot close and explicit time-to-expiry as
                # fixed-IV pricing. No Greek at expiry, no inference from OI.
                indices,spots,years=zip(*greek_inputs)
                g=unit_model_greeks(engine,spots,float(strike),years,float(iv/100),side,float(rate/100))
                for offset,idx in enumerate(indices):
                    values={k:float(g[k][offset]) for k in GREEK_UNITS}
                    if all(math.isfinite(v) for v in values.values()):
                        points[idx]["model_greeks"]={k:format(v,".12g") for k,v in values.items()}
                        points[idx]["model_greeks_state"]="fixed_user_assumptions"
            if iv_inputs:
                # Existing vectorized Builder inverter; verify repricing so
                # clipped/saturated solutions cannot become observed IV.
                indices,premiums,spots,years=zip(*iv_inputs)
                solved=engine.bs_iv(premiums,spots,float(strike),years,side,r=float(rate/100))
                for idx,premium,price,years_,sigma in zip(indices,premiums,spots,years,solved):
                    if not math.isfinite(float(sigma)) or not 0.005<float(sigma)<4:continue
                    reconstructed=float(engine.bs_price(price,float(strike),years_,float(sigma),side,r=float(rate/100)))
                    if math.isfinite(reconstructed) and abs(reconstructed-premium)<=max(1e-6,premium*1e-6):
                        points[idx]["implied_volatility_pct"]=fmt(D(str(float(sigma)))*100)
                        points[idx]["iv_state"]="model_implied_from_matched_close"
            ivs=[D(p["implied_volatility_pct"]) for p in points if p["implied_volatility_pct"] is not None]
            iv_summary=dict(known=len(ivs),unavailable=len(points)-len(ivs),
                minimum_pct=fmt(min(ivs)) if ivs else None,median_pct=fmt(median(ivs)) if ivs else None,
                maximum_pct=fmt(max(ivs)) if ivs else None,latest_pct=points[-1]["implied_volatility_pct"] if points else None,
                source="model_inversion_of_matched_completed_closes",provider_reported=False,
                live=False,execution_eligible=False)
            stats=dict(paired=len(errors),mean_error=fmt(sum(errors)/len(errors)) if errors else None,
                       mae=fmt(sum(abs(x) for x in errors)/len(errors)) if errors else None,
                       rmse=fmt((sum(x*x for x in errors)/len(errors)).sqrt()) if errors else None)
            sample=item['sample']
            result=dict(contract=contract,points=points,observations=len(points),oi_observations=sum(p['oi'] is not None for p in points),
                expected_minutes=sample['expected_minutes'],missing_minutes=missing,reported_missing_minutes=sample['missing_minutes'],coverage_state=coverage,accuracy=stats,implied_volatility=iv_summary)
            def reprice_previous_time(minute,price):
                years=max((expiry_cutoff-timestamp(minute)).total_seconds(),0)/(365*86400)
                value=max(D(0),price-strike if side=='CE' else strike-price) if not years else D(str(engine.bs_price(float(price),float(strike),years,float(iv/100),side,r=float(rate/100))))
                if not value.is_finite() or value<0:raise ValueError('nonfinite canonical pricing result')
                return value
            result['premium_attribution']=premium_attribution(points,reprice_previous_time)
            if archived:
                result.update(calendar=sample['calendar'],
                              excluded_outside_reviewed_grid=sample['excluded_outside_reviewed_grid'])
            series.append(result);series_by_strike[(strike,side)]={p['minute']:p for p in points}
        straddles=[];exposure=[]
        for strike in sorted({k for k,_ in series_by_strike}):
            ce=series_by_strike.get((strike,'CE'),{});pe=series_by_strike.get((strike,'PE'),{})
            # Preserve the selected contract observations independently of
            # spot and the opposite leg. OI is not signed position exposure.
            observations=[]
            for minute in sorted(ce.keys()|pe.keys()):
                c,p=ce.get(minute,{}),pe.get(minute,{})
                observations.append(dict(minute=minute,close_time=timestamp(minute).isoformat(),
                    call_oi=c.get('oi'),put_oi=p.get('oi'),call_volume=c.get('volume'),put_volume=p.get('volume'),
                    call_close=c.get('observed_close'),put_close=p.get('observed_close')))
            exposure.append(dict(strike=str(strike),points=observations))
            if (strike,'CE') not in series_by_strike or (strike,'PE') not in series_by_strike:continue
            points=[]
            for minute in sorted(ce.keys()&pe.keys()):
                c,p=ce[minute],pe[minute];s=D(str(spot[minute][4])) if minute in spot else None
                call=D(c['observed_close']);put=D(p['observed_close'])
                remaining=(expiry_cutoff-timestamp(minute)).total_seconds()
                years=D(str(max(remaining,0)/(365*86400)))
                theory=s-strike*(-rate/100*years).exp() if s is not None else None
                points.append(dict(minute=minute,close_time=c['close_time'],spot_close=str(s) if s is not None else None,
                    observed_straddle=fmt(call+put),observed_difference=fmt(call-put),
                    model_straddle=fmt(D(c['model_close'])+D(p['model_close'])) if c['model_close'] is not None and p['model_close'] is not None else None,
                    theoretical_difference=fmt(theory),parity_residual=fmt(call-put-theory) if theory is not None else None,
                    parity_state='descriptive_close_comparison' if theory is not None else 'spot_unavailable',
                    call_oi=c['oi'],put_oi=p['oi'],put_call_oi_ratio=fmt(D(p['oi'])/c['oi']) if c['oi'] and p['oi'] is not None else None))
            straddles.append(dict(strike=str(strike),points=points,matched=len(points),
                                  spot_matched=sum(p['spot_close'] is not None for p in points)))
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
            oi_coverage.append(dict(contract=s["contract"].get("label",s["contract"]["symbol"]),known=len(known),
                missing=s["expected_minutes"]-len(known) if s["expected_minutes"] is not None else None,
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
            residuals=[D(p["parity_residual"]) for p in pair["points"] if p["parity_residual"] is not None]
            parity_summary.append(dict(strike=pair["strike"],matched=len(residuals),
                missing_spot=pair["matched"]-len(residuals),
                mean_residual=fmt(sum(residuals)/len(residuals)) if residuals else None,
                mean_absolute_residual=fmt(sum(abs(v) for v in residuals)/len(residuals)) if residuals else None,
                simultaneous_executable_quotes=False))
        result=dict(underlying=bundle['underlying'],day=bundle['day'],expiry=bundle['expiry'],source=bundle['source'],
            assumptions={'rate_pct':str(rate),'iv_pct':str(iv)},calendar_verified=False,observed_tick_ltp_available=False,
            spot_observations=len(spot),spot_expected_minutes=bundle['spot']['expected_minutes'],spot_missing_minutes=spot_missing,spot_coverage_state=spot_coverage,series=series,straddles=straddles,levels=levels,reversals=reversals,
            oi_coverage=oi_coverage,outcome_summary=outcome_summary,parity_summary=parity_summary,
            volatility_evidence=dict(contracts=[dict(contract=s["contract"],**s["implied_volatility"]) for s in series],
                method="Annualized model-implied IV from matched completed spot and option closes, explicit rate, zero-dividend European model and stated expiry cutoff. Repricing verified; unavailable outside model bounds, at expiry or without matched spot. Not provider IV, contemporaneous tick IV or a trading signal.",
                provider_reported=False,live=False,execution_eligible=False),
            greeks_evidence=dict(units=GREEK_UNITS,assumptions_basis="fixed_user_iv_rate",per_unit=True,provider_reported=False,
                method="Per-option-unit fixed user IV/rate model Greeks using exact matched completed spot close and reviewed-or-nominal expiry cutoff. Values rounded to 12 significant digits. Missing spot or expiry Greeks unavailable. Not observed provider Greeks, signed positions, executable quotes or trade signals.",
                contracts=[dict(contract=s["contract"],known=sum(p["model_greeks"] is not None for p in s["points"]),unavailable=sum(p["model_greeks"] is None for p in s["points"])) for s in series],live=False,execution_eligible=False),
            exposure_map=dict(strikes=exposure,market_wide=False,signed_positions_available=False),
            method='Exact provider-listed contracts; completed minute closes, not ticks. Model uses canonical European zero-dividend pricing, fixed user IV/rate and nominal expiry time. Same-minute close parity is descriptive, not simultaneous executable quotes. OI changes require consecutive minutes; OI maxima over selected strikes are candidate levels, not market-wide exposure or buyer/seller direction. Prior-level touch and next-close outcomes are retrospective, not a calibrated reversal forecast. Missing inputs remain unavailable.')
        if archived:
            from .option_density import retained_probability_evidence
            result["probability_distribution_evidence"]=retained_probability_evidence(bundle,series,spot,rate,expiry_cutoff)
            from .assumed_option_distribution import retained_assumed_terminal
            result["assumed_terminal_price_scenario"]=retained_assumed_terminal(bundle,series,spot,rate,iv,expiry_cutoff)
            result.update(archive_session=True,spot_source=bundle['spot_source'],
                contract_source=bundle['contract_source'],source_acquisition_available=False,
                expiry_end_minute=end_minute,expiry_calendar=bundle['expiry_calendar'],
                spot_calendar=bundle['spot']['calendar'],
                spot_excluded_outside_reviewed_grid=bundle['spot']['excluded_outside_reviewed_grid'],
                batch_digests=bundle['batch_digests'],read_at=bundle['read_at'],
                source_note=bundle['source_note'])
            result['method']=result['method'].replace('Exact provider-listed contracts','Exact archived source keys').replace('nominal expiry time','explicit reviewed-or-nominal expiry cutoff')+' '+bundle['source_note']+' Reviewed session evidence is used when present; expiry cutoff is '+('reviewed' if bundle['expiry_calendar'] else 'nominal assumption')+'.'
        result['selected_curve_diagnostics']=historical_curve_diagnostics(series,straddles,bundle['expiry'],rate,
            lambda minute:max((expiry_cutoff-timestamp(minute)).total_seconds(),0)/(365*86400))
        # JavaScript's Number cannot preserve arbitrary int64 counters.
        # Keep existing small numeric values; transport large quantities as text.
        def exact(value):
            if type(value) is int and abs(value)>9007199254740991:return str(value)
            if isinstance(value,list):return [exact(v) for v in value]
            if isinstance(value,dict):return {k:exact(v) for k,v in value.items()}
            return value
        def measured(value):
            sealed=seal(exact(value))
            return sealed,len(canonical(sealed)[0].encode("utf-8"))
        sealed,size=measured(result)
        if size<=MAX_HISTORICAL_REPORT_BYTES:return sealed
        # The new optional overlay may not cause a previously available
        # canonical report to disappear. Never return a silently truncated
        # subset of modeled rows or a misleading count.
        for contract in result["series"]:
            for point in contract["points"]:
                point.pop("model_greeks",None);point.pop("model_greeks_state",None)
        g=result["greeks_evidence"]
        g.update(state="unavailable_size_limit",method="Model Greek overlay unavailable: adding all exact rows exceeds the bounded historical report response. No partial Greek values are shown; choose a narrower contract selection.",
                 contracts=[dict(contract=x["contract"],known=0,unavailable=len(x["points"])) for x in result["series"]])
        sealed,size=measured(result)
        if size<=MAX_HISTORICAL_REPORT_BYTES:return sealed
        # If even the underlying canonical report is too large, abstain with
        # a typed minimal response, not partial market evidence or adapter work.
        unavailable=dict(state="unavailable_size_limit",reason="historical_report_size_limit",underlying=bundle['underlying'],day=bundle['day'],expiry=bundle['expiry'],source=bundle['source'],
                         contract_symbols=sorted(x["contract"]["symbol"] for x in result["series"]),method="Complete retained historical report exceeds the response budget. No partial data shown; choose fewer contracts.",live=False,execution_eligible=False)
        sealed,size=measured(unavailable)
        if size>MAX_HISTORICAL_REPORT_BYTES:raise ValueError("historical_report_size_limit")
        return sealed
