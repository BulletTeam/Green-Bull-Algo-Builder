"""Content-addressed, research-only comparisons; no optimizer or execution route.

Every branch is an explicit hypothetical state. Option valuations reuse the
existing Lab model; portfolio correlations are assumptions, not estimated
from asynchronous prices. A version captures exact inputs and model outputs.
"""
from dataclasses import dataclass
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
import json
import re

METHOD='research_scenarios_v1'
MAX_BRANCHES=16
MAX_MEMBERS=32


def _encode(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()


def _fields(value, names):
    if not isinstance(value,dict) or set(value)!=set(names.split()):
        raise ValueError('invalid scenario fields')


def _number(value, low, high, *, nullable=False):
    if value is None and nullable:return None
    if type(value) not in (str,int,float) or len(str(value))>32:
        raise ValueError('invalid scenario number')
    try:n=Decimal(str(value))
    except InvalidOperation:raise ValueError('invalid scenario number') from None
    if not n.is_finite() or not Decimal(str(low))<=n<=Decimal(str(high)):
        raise ValueError('scenario number outside bounds')
    return n


def _fmt(value):
    return None if value is None else format(value,'.8f')


def _stamp(value):
    if not isinstance(value,str) or len(value)>48:raise ValueError('invalid source timestamp')
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.utcoffset() is None:raise ValueError('source timestamp requires timezone')
    return parsed.astimezone(timezone.utc).isoformat()


def _identity(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9:_./&|\-]{0,127}',value):
        raise ValueError('invalid instrument identity')
    return value


def _equity(state):
    _fields(state,'instrument price eps multiple volume')
    key=_identity(state['instrument'])
    price=_number(state['price'],'.00000001',1000000000)
    eps=_number(state['eps'],-1000000,1000000,nullable=True)
    multiple=_number(state['multiple'],0,1000000,nullable=True)
    volume=_number(state['volume'],0,10**15,nullable=True)
    if volume is not None and volume!=volume.to_integral_value():raise ValueError('fractional equity volume')
    valuation=eps*multiple if eps is not None and eps>0 and multiple is not None else None
    return dict(instrument=key,price=_fmt(price),eps=_fmt(eps),multiple=_fmt(multiple),volume=_fmt(volume),
                valuation=_fmt(valuation),valuation_state='available' if valuation is not None else 'unavailable',
                earnings_yield_pct=_fmt(100*eps/price) if eps is not None else None,
                method='Explicit price, EPS, valuation multiple and volume assumptions. EPS x multiple is hypothetical, not a forecast.')


def _risk(members, correlations):
    # Correlations must be explicit, symmetric, bounded, and positive
    # semidefinite. Cholesky with zero-pivot handling rejects impossible sets.
    n=len(members)
    if correlations is None:return None
    if not isinstance(correlations,list) or len(correlations)!=n or any(not isinstance(r,list) or len(r)!=n for r in correlations):
        raise ValueError('correlation shape does not match member order')
    matrix=[[_number(x,-1,1) for x in r] for r in correlations]
    if any(matrix[i][i]!=1 or any(matrix[i][j]!=matrix[j][i] for j in range(n)) for i in range(n)):
        raise ValueError('invalid correlation symmetry or diagonal')
    l=[[Decimal(0)]*n for _ in range(n)]
    tol=Decimal('1e-20')
    for i in range(n):
        for j in range(i+1):
            d=matrix[i][j]-sum(l[i][k]*l[j][k] for k in range(j))
            if i==j:
                if d < -tol:raise ValueError('correlation matrix is not positive semidefinite')
                l[i][j]=max(Decimal(0),d).sqrt()
            elif l[j][j]>tol:l[i][j]=d/l[j][j]
            elif abs(d)>tol:raise ValueError('correlation matrix is not positive semidefinite')
    if any(m['volatility'] is None for m in members):return None
    exposure=[m['weight']*m['volatility']/100 for m in members]
    variance=sum(exposure[i]*exposure[j]*matrix[i][j] for i in range(n) for j in range(n))
    if variance < -tol:raise ValueError('invalid portfolio variance')
    return max(Decimal(0),variance).sqrt()


def _portfolio(state):
    _fields(state,'capital members cash_weight cash_shock_pct cost correlations rebalance')
    capital=_number(state['capital'],'.01',10**12)
    cash=_number(state['cash_weight'],0,100)
    cash_shock=_number(state['cash_shock_pct'],-100,1000)
    cost=_number(state['cost'],0,capital)
    if state['rebalance'] not in ('none','hypothetical_initial'):
        raise ValueError('explicit rebalancing assumption required')
    raw=state['members']
    if not isinstance(raw,list) or not 1<=len(raw)<=MAX_MEMBERS:raise ValueError('invalid portfolio members')
    members=[];seen=set()
    for r in raw:
        _fields(r,'instrument weight shock_pct volatility_pct')
        key=_identity(r['instrument'])
        if key in seen:raise ValueError('duplicate member')
        seen.add(key)
        members.append(dict(instrument=key,weight=_number(r['weight'],0,100),
                            shock=_number(r['shock_pct'],-100,1000),
                            volatility=_number(r['volatility_pct'],0,1000,nullable=True)))
    if sum(m['weight'] for m in members)+cash!=100:raise ValueError('weights plus cash must total 100 percent')
    vol=_risk(members,state['correlations'])
    parts=[dict(instrument=m['instrument'],weight_pct=_fmt(m['weight']),shock_pct=_fmt(m['shock']),
                pnl=_fmt(capital*m['weight']*m['shock']/10000)) for m in members]
    cash_pnl=capital*cash*cash_shock/10000
    pnl=sum(capital*m['weight']*m['shock']/10000 for m in members)+cash_pnl-cost
    return dict(capital=_fmt(capital),pnl=_fmt(pnl),return_pct=_fmt(100*pnl/capital),
                cash_weight_pct=_fmt(cash),cash_pnl=_fmt(cash_pnl),cost=_fmt(cost),contributions=parts,
                assumed_volatility_pct=_fmt(vol),risk_state='available' if vol is not None else 'unavailable',
                correlation_heatmap=deepcopy(state['correlations']),rebalance=state['rebalance'],
                method='Instantaneous shocks on explicit initial weights; no trade, actual rebalance or forecast. Risk uses only user-assumed covariance.')


def _options(state, option_model):
    _fields(state,'draft cost')
    draft=deepcopy(state['draft'])
    if not isinstance(draft,dict) or not draft.get('legs'):
        raise ValueError('exact hypothetical legs required')
    cost=_number(state['cost'],0,10**9)
    if option_model is None:
        from .lab_analytics import model as option_model
    result=option_model(draft)
    if not isinstance(result,dict) or result.get('execution_eligible') is not False or result.get('model_only') is not True:
        raise ValueError('non-research option result')
    pnl=_number(result['model_pnl'],-10**15,10**15)-cost
    return dict(pnl=_fmt(pnl),cost=_fmt(cost),legs=result['legs'],greeks=result['greeks'],
                sensitivity=dict(spot=result['curve'],iv=result['iv_scenarios'],time=result['time_scenarios'],
                                 surface=result.get('surface')),
                method=result['assumptions'],quotes_available=False,model_only=True)


@dataclass(frozen=True)
class ScenarioVersion:
    payload: bytes
    version: str

    def __post_init__(self):
        if not isinstance(self.payload,bytes) or sha256(self.payload).hexdigest()!=self.version:
            raise ValueError('scenario version integrity failure')

    def open(self):
        return json.loads(self.payload)


def compare_scenarios(kind, baseline, branches, *, source_as_of, evidence_sha256, option_model=None):
    """Evaluate independent complete branches, retaining original source evidence.

    The caller supplies authorized inputs. A digest identifies the source; it
    does not claim source truth or permissions. Results are immutable bytes,
    so caller edits and later market updates cannot change an existing version.
    """
    if kind not in ('stock','options','portfolio'):raise ValueError('unsupported scenario kind')
    if not isinstance(evidence_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',evidence_sha256):
        raise ValueError('source evidence digest required')
    stamp=_stamp(source_as_of)
    if not isinstance(branches,dict) or not 1<=len(branches)<=MAX_BRANCHES or any(not isinstance(k,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _-]{0,63}',k) or k=='baseline' for k in branches):
        raise ValueError('unique named scenario branches required')
    baseline=deepcopy(baseline);branches=deepcopy(branches)
    def evaluate(state):
        return _equity(state) if kind=='stock' else _portfolio(state) if kind=='portfolio' else _options(state,option_model)
    with localcontext() as ctx:
        ctx.prec=48
        base=evaluate(baseline);compared=[]
        for name,state in sorted(branches.items()):
            value=evaluate(state)
            if kind=='stock':
                if value['instrument']!=base['instrument']:raise ValueError('equity scenario changes selected identity')
                delta=Decimal(value['price'])-Decimal(base['price'])
                waterfall=[dict(component='price',delta=_fmt(delta))]
                if value['valuation'] is not None and base['valuation'] is not None:
                    e0,e1=Decimal(base['eps']),Decimal(value['eps']);p0,p1=Decimal(base['multiple']),Decimal(value['multiple'])
                    waterfall.extend([dict(component='valuation_earnings',delta=_fmt((e1-e0)*p0)),
                                      dict(component='valuation_multiple',delta=_fmt(e1*(p1-p0)))])
                metric='price';change=_fmt(100*delta/Decimal(base['price']))
            elif kind=='portfolio':
                if value['capital']!=base['capital']:raise ValueError('portfolio capital changed')
                before={x['instrument']:x for x in base['contributions']};after={x['instrument']:x for x in value['contributions']}
                if set(before)!=set(after):raise ValueError('portfolio selection changed')
                if (value['cash_weight_pct']!=base['cash_weight_pct'] or any(before[k]['weight_pct']!=after[k]['weight_pct'] for k in before)) and value['rebalance']!='hypothetical_initial':
                    raise ValueError('weight change requires explicit hypothetical rebalancing')
                waterfall=[dict(component=k,delta=_fmt(Decimal(after[k]['pnl'])-Decimal(before[k]['pnl']))) for k in sorted(before)]
                waterfall.extend([dict(component='cash',delta=_fmt(Decimal(value['cash_pnl'])-Decimal(base['cash_pnl']))),
                                  dict(component='cost',delta=_fmt(Decimal(base['cost'])-Decimal(value['cost'])))])
                metric='pnl';change=_fmt(Decimal(value['return_pct'])-Decimal(base['return_pct']))
            else:
                if state['draft']['underlying']!=baseline['draft']['underlying']:raise ValueError('option underlying changed')
                if len(state['draft']['legs'])!=len(baseline['draft']['legs']):raise ValueError('option leg count changed')
                for original,changed in zip(baseline['draft']['legs'],state['draft']['legs']):
                    if changed.get('exchange_token') is not None and (changed.get('exchange_token')!=original.get('exchange_token') or any(changed[k]!=original[k] for k in ('expiry','strike','option_type'))):
                        raise ValueError('hypothetical changed contract must not reuse a broker token')
                waterfall=[dict(component=f'leg_{i}',delta=_fmt(Decimal(str(y['model_pnl']))-Decimal(str(x['model_pnl']))))
                           for i,(x,y) in enumerate(zip(base['legs'],value['legs']))]
                waterfall.append(dict(component='cost',delta=_fmt(Decimal(base['cost'])-Decimal(value['cost']))))
                metric='pnl';change=None
            delta=Decimal(value[metric])-Decimal(base[metric])
            compared.append(dict(name=name,inputs=state,result=value,metric=metric,delta=_fmt(delta),
                                 change_pct=change,waterfall=waterfall))
    payload=_encode(dict(method_version=METHOD,kind=kind,source_as_of=stamp,source_evidence_sha256=evidence_sha256,
                         baseline_inputs=baseline,baseline=base,branches=compared,mode='hypothetical_research',
                         live=False,execution_eligible=False,forecast_guarantee=False,actual_holdings_mutated=False))
    return ScenarioVersion(payload,sha256(payload).hexdigest())
