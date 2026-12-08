"""Paired circular block resampling of completed walk-forward test periods."""
from decimal import Decimal as D, localcontext
from random import Random
from hashlib import sha256
import json

MIN_PERIODS = 30
MAX_PERIODS = 190
PATHS = 500
BLOCK = 3
SEED = 2026


def simulate(pairs):
    """Pairs are exact net rule/benchmark growth factors, not rounded returns."""
    if not isinstance(pairs,(list,tuple)) or len(pairs)>MAX_PERIODS:
        raise ValueError('invalid bootstrap sample')
    if any(not isinstance(p,(tuple,list)) or len(p)!=2 or
           any(not isinstance(v,D) or not v.is_finite() or not D('1e-21')<=v<=D('1e21') for v in p)
           for p in pairs):
        raise ValueError('invalid bootstrap sample')
    pairs=tuple(tuple(p) for p in pairs)
    n=len(pairs)
    digest=sha256(json.dumps([[str(a),str(b)] for a,b in pairs],separators=(',',':')).encode()).hexdigest()
    result = dict(status='insufficient_sample', sample_periods=n, minimum_periods=MIN_PERIODS,
                  paths=PATHS, block_periods=BLOCK, seed=SEED, metrics=None,
                  sample_sha256=digest,live=False,execution_eligible=False,
                  limitations=['Paired circular block resampling of historical test factors only.',
                               'Empirical scenario percentiles, not calibrated confidence intervals or future probabilities.',
                               'Regime changes, parameter selection uncertainty and trading frictions are not modeled.',
                               'Endpoint drawdown only; short samples and fixed block length limit reliability.'])
    if n < MIN_PERIODS:
        return result
    rng = Random(SEED)
    returns = []; excess = []; drawdowns = []
    losses = outperform = 0
    with localcontext() as ctx:
        ctx.prec = 50
        for _ in range(PATHS):
            rule = benchmark = peak = D(1)
            dd = D(0)
            for i in range(0,n,BLOCK):
                start = rng.randrange(n)
                for j in range(min(BLOCK,n-i)):
                    a,b = pairs[(start+j)%n]
                    rule *= a; benchmark *= b
                    # Any unrepresentable endpoint means the full scenario
                    # receipt is unavailable. Do not truncate the population.
                    if max(rule,benchmark)>D('1e16'):
                        result['status']='magnitude_unavailable'
                        return result
                    peak = max(peak,rule)
                    dd = max(dd,1-rule/peak)
            returns.append((rule-1)*100)
            excess.append((rule-benchmark)*100)
            drawdowns.append(dd*100)
            losses += int(rule<1)
            outperform += int(rule>benchmark)
        if any(abs(v)>D('1e18') for v in returns+excess):
            result['status']='magnitude_unavailable'
            return result
        def fmt(v):
            return format(v.quantize(D('0.0001')), 'f')
        def percentile(values,p):
            # Nearest rank, p expressed as an integer percent.
            return fmt(sorted(values)[(len(values)*p+99)//100-1])
        result.update(status='historical_resampling',metrics=dict(
            return_p05_pct=percentile(returns,5),return_p50_pct=percentile(returns,50),
            return_p95_pct=percentile(returns,95),excess_p05_pp=percentile(excess,5),
            excess_p95_pp=percentile(excess,95),drawdown_p95_pct=percentile(drawdowns,95),
            loss_path_pct=fmt(D(losses)*100/PATHS),outperform_path_pct=fmt(D(outperform)*100/PATHS)))
    return result
