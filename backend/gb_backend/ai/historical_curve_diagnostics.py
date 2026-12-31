"""Bounded same-expiry curve diagnostics from exact completed observations.

Model-inverted IV and parity-implied forwards are not provider IV or exchange
forward quotes. No interpolation, missing-leg fill, cross-expiry inference or
point-in-time certification.
"""
from decimal import Decimal as D, localcontext
from .market_workbench import fmt


def historical_curve_diagnostics(series, straddles, expiry, rate_pct, years_at):
    with localcontext() as ctx:
        ctx.prec=40
        skew=[];forwards=[]
        for side in ('CE','PE'):
            contracts=sorted((s for s in series if s['contract']['option_type']==side),
                             key=lambda s:D(str(s['contract']['strike'])))
            for left,right in zip(contracts,contracts[1:]):
                a,b=({p['minute']:p for p in s['points']} for s in (left,right))
                common=sorted(a.keys()&b.keys());known=0;latest=None
                for minute in common:
                    x,y=a[minute],b[minute]
                    if (x['close_time']!=y['close_time'] or x['spot_close'] is None or
                        y['spot_close'] is None or D(x['spot_close'])!=D(y['spot_close']) or
                        x['iv_state']!='model_implied_from_matched_close' or y['iv_state']!='model_implied_from_matched_close' or
                        x['implied_volatility_pct'] is None or y['implied_volatility_pct'] is None or
                        years_at(minute)<=0):continue
                    known+=1;v0=D(x['implied_volatility_pct']);v1=D(y['implied_volatility_pct'])
                    latest=dict(close_time=x['close_time'],spot_close=x['spot_close'],
                        left_observed_close=x['observed_close'],right_observed_close=y['observed_close'],
                        left_model_implied_iv_pct=fmt(v0),right_model_implied_iv_pct=fmt(v1),
                        right_minus_left_iv_pp=fmt(v1-v0))
                skew.append(dict(side=side,left_contract=left['contract'],right_contract=right['contract'],
                    exact_minute_pairs=len(common),model_iv_pairs=known,unavailable_pairs=len(common)-known,latest=latest))
        for pair in straddles:
            # CE and PE exact common-minute rows are constructed by the
            # historical reader, not by interpolating a missing leg.
            known=0;latest=None;strike=D(pair['strike'])
            for p in pair['points']:
                years=D(str(years_at(p['minute'])))
                if years<=0:continue
                growth=(rate_pct/100*years).exp()
                inferred=strike+growth*D(p['observed_difference'])
                if inferred<=0:continue
                known+=1
                spot=None if p['spot_close'] is None else D(p['spot_close'])
                carry=spot*growth if spot is not None else None
                latest=dict(close_time=p['close_time'],observed_ce_minus_pe=p['observed_difference'],
                    years_to_cutoff=fmt(years),spot_close=p['spot_close'],
                    parity_implied_forward=fmt(inferred),model_spot_carry_forward=fmt(carry),
                    implied_minus_spot_carry=fmt(inferred-carry) if carry is not None else None)
            # Explicit exact CE and PE source identities, not just strike.
            call=next(s['contract'] for s in series if s['contract']['option_type']=='CE' and D(str(s['contract']['strike']))==strike)
            put=next(s['contract'] for s in series if s['contract']['option_type']=='PE' and D(str(s['contract']['strike']))==strike)
            forwards.append(dict(strike=pair['strike'],call_contract=call,put_contract=put,exact_minute_pairs=len(pair['points']),
                                 positive_preexpiry_pairs=known,unavailable_pairs=len(pair['points'])-known,latest=latest))
        return dict(expiry=expiry,rate_pct=str(rate_pct),skew=skew,parity_implied_forward=forwards,
            method='Selected same-expiry adjacent strike IV differences use only exact minute pairs with verified model inversions. Forward is K + exp(rT)(CE−PE) from paired completed closes, not a synchronized executable quote. Spot-carry requires exact matched spot. Each latest timestamp is explicit; no interpolation or multi-expiry term structure.',
            provider_iv=False,observed_forward_quote=False,multi_expiry_term_structure=False,
            point_in_time_verified=False,live=False,execution_eligible=False)
