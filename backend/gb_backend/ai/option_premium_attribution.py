"""Retrospective premium movement accounting on exact consecutive close pairs.

Fixed assumed IV/rate model, spot-first then time; not causal Greek attribution,
provider LTP, calibration, or an executable valuation. Unmatched rows and gaps
are excluded rather than bridged or imputed.
"""
from decimal import Decimal as D
from .market_workbench import fmt

_COMPONENTS=('observed_change','model_spot_change','model_time_change','unexplained_change')


def premium_attribution(points, reprice_previous_time):
    totals={k:D(0) for k in _COMPONENTS}
    latest=None; eligible=0; nonconsecutive=0; unavailable=0
    for prev,now in zip(points,points[1:]):
        if now['minute']-prev['minute']!=1:
            nonconsecutive+=1;continue
        if any(p[k] is None for p in (prev,now) for k in ('spot_close','model_close')):
            unavailable+=1;continue
        prior_model=D(prev['model_close']);current_model=D(now['model_close'])
        # Hold previous expiry time and the shared user assumptions; move spot
        # first, then advance the model clock. Use report precision uniformly.
        intermediate=D(fmt(reprice_previous_time(prev['minute'],D(now['spot_close']))))
        observed=D(now['observed_close'])-D(prev['observed_close'])
        spot=intermediate-prior_model;elapsed=current_model-intermediate
        residual=observed-spot-elapsed
        changes=dict(zip(_COMPONENTS,(observed,spot,elapsed,residual)))
        for k,v in changes.items():totals[k]+=D(fmt(v))
        latest=dict(previous_close_time=prev['close_time'],close_time=now['close_time'],
            previous_spot=prev['spot_close'],spot=now['spot_close'],
            previous_option=prev['observed_close'],option=now['observed_close'],
            previous_model_close=prev['model_close'],spot_only_model_close=fmt(intermediate),
            model_close=now['model_close'],**{k:fmt(v) for k,v in changes.items()})
        eligible+=1
    return dict(method='Fixed assumed IV/rate, spot-first repricing then elapsed time; unexplained change is observed minus both model components, not a causal volatility estimate.',
        eligible_pairs=eligible,nonconsecutive_pairs=nonconsecutive,unmatched_spot_pairs=unavailable,
        component_sums={k:fmt(v) if eligible else None for k,v in totals.items()},
        latest_pair=latest,observed_quote=False,calibrated=False,execution_eligible=False)
