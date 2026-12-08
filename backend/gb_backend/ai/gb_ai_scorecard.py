"""Descriptive summary of saved-rule outcomes, not independent prediction accuracy."""
from decimal import Decimal as D, DecimalException, localcontext

LIMIT = 100


def summarize_outcomes(outcomes):
    if not isinstance(outcomes,(list,tuple)) or len(outcomes)>LIMIT:
        raise ValueError('too many outcomes')
    counts = dict(saved=len(outcomes),pending=0,completed=0,active=0,cash=0,
                  profitable_active=0,nonprofitable_active=0)
    returns=[];excess=[]
    with localcontext() as ctx:
        ctx.prec=40
        for o in outcomes:
            if (not isinstance(o,dict) or o.get('execution_eligible') is not False
                    or o.get('point_in_time_verified') is not False or o.get('live',False) is not False):
                raise ValueError('invalid outcome scope')
            if o.get('status')=='awaiting_observations' and 'metrics' in o and o['metrics'] is None:
                counts['pending']+=1
                continue
            if o.get('status')!='historical_outcome' or not isinstance(o.get('metrics'),dict):
                raise ValueError('invalid outcome status')
            m=o['metrics']
            if 'active_profitable' not in m:raise ValueError('missing outcome classification')
            win=m['active_profitable']
            if win is not None and type(win) is not bool:
                raise ValueError('invalid outcome classification')
            try:a,b,c=(D(str(m[k])) for k in ('rule_return_pct','benchmark_return_pct','excess_return_pp'))
            except (DecimalException,KeyError,TypeError,ValueError) as exc:
                raise ValueError('invalid outcome metric') from exc
            if not all(v.is_finite() and abs(v)<=D('1e18') for v in (a,b,c)):
                raise ValueError('invalid outcome metric')
            if a<-100 or b<-100 or abs(a-b-c)>D('0.00015'):
                raise ValueError('inconsistent rounded outcome returns')
            if win is None and a!=0:
                raise ValueError('invalid cash return')
            if win is not None and (abs(a-b)>D('0.0001') or (a>0 and not win) or (a<0 and win)):
                raise ValueError('inconsistent active outcome classification')
            returns.append(a);excess.append(c);counts['completed']+=1
            if win is None:
                counts['cash']+=1
            else:
                counts['active']+=1
                counts['profitable_active' if win else 'nonprofitable_active']+=1
        def fmt(v):return format(v.quantize(D('0.0001')),'f')
        return dict(counts=counts,active_profit_rate_pct=fmt(D(counts['profitable_active'])*100/counts['active']) if counts['active'] else None,
                    mean_rule_return_pct=fmt(sum(returns)/len(returns)) if returns else None,
                    mean_excess_return_pp=fmt(sum(excess)/len(excess)) if excess else None,
                    execution_eligible=False,point_in_time_verified=False,live=False,
                    independent_sample_verified=False,
                    limitations=['Latest 100 saved entries at most; pending outcomes excluded from means and rates.',
                                 'Per-entry arithmetic means of rounded outcome metrics, not portfolio return.',
                                 'Active profitability rate is descriptive, not AI prediction accuracy; cash is abstention.',
                                 'Entries can overlap and be correlated; no independent confidence interval.',
                                 'Latest stored revisions, illustrative costs and unverified session coverage.'])
