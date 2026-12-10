"""Frozen historical rule evidence; prospective evaluation, not model accuracy."""
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal as D, localcontext
from .gb_ai_validation import current_rule, RULE, HORIZON, COST, WARMUP
from .instrument_research import summarize


def snapshot(research):
    if not isinstance(research,dict) or (research.get('live') is not False or
            research.get('execution_eligible') is not False or research.get('source')!='stored_yahoo_daily'):
        raise ValueError('invalid research scope')
    instrument=research.get('instrument')
    if not isinstance(instrument,dict) or not isinstance(instrument.get('id'),str) or not instrument['id']:
        raise ValueError('invalid research instrument')
    identity={k:instrument[k] for k in ('id','isin','symbol','exchange')
              if isinstance(instrument.get(k),str) and 0<len(instrument[k])<=96}
    if 'id' not in identity:
        raise ValueError('invalid research instrument')
    bars=research.get('bars')
    if not isinstance(bars,(list,tuple)) or not WARMUP<=len(bars)<=120:
        raise ValueError('insufficient or invalid history')
    evidence=[]
    for row in bars[-WARMUP:]:
        try:
            receipt=row['fetched_at']
            if not isinstance(receipt,str) or len(receipt)>64 or datetime.fromisoformat(receipt).utcoffset() is None:
                raise ValueError('missing dated source receipt')
            evidence.append({k:row[k] for k in ('day','fetched_at','open','high','low','close')})
        except (KeyError,TypeError,ValueError):
            raise ValueError('invalid research observation provenance') from None
    rule=current_rule(evidence)
    if rule is None:
        raise ValueError('insufficient history')
    payload=dict(rule=rule,evidence=evidence,source=research['source'],instrument=identity,
                 horizon_observations=HORIZON,cost_bps_per_side=10,execution_eligible=False)
    digest = hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return payload,digest


def evaluate(payload, recorded_day, rows):
    """Only dates strictly after capture day; latest stored revisions, not frozen outcomes."""
    if type(recorded_day) is not date or not isinstance(rows,(list,tuple)) or len(rows)>HORIZON+1:
        raise ValueError('invalid outcome scope')
    if not isinstance(payload,dict) or payload.get('execution_eligible') is not False or payload.get('source')!='stored_yahoo_daily':
        raise ValueError('unknown rule contract')
    rule=payload.get('rule')
    if not isinstance(rule,dict) or rule.get('rule')!=RULE or rule.get('signal') not in ('long','cash') or (
            payload.get('horizon_observations')!=HORIZON or payload.get('cost_bps_per_side')!=10):
        raise ValueError('unknown rule contract')
    try:
        if date.fromisoformat(rule['as_of'])>recorded_day or any(date.fromisoformat(r['day'])<=recorded_day for r in rows):
            raise ValueError('invalid outcome date')
        summarize(rows)
    except (KeyError,TypeError,ValueError):
        raise ValueError('invalid outcome scope') from None
    signal=rule['signal']
    result = dict(status='awaiting_observations', observed_count=len(rows), required_count=HORIZON+1,
                  execution_eligible=False, point_in_time_verified=False, metrics=None,
                  limitations=['First six stored observations strictly after capture day, not verified consecutive sessions.',
                               'Latest stored revisions; outcomes may change if revised. No live fills or actual model prediction.',
                               'Cash is abstention, not a bearish prediction; costs are illustrative.'])
    if len(rows)<HORIZON+1:
        return result
    with localcontext() as ctx:
        ctx.prec=40
        entry,exit_=D(str(rows[0]['open'])),D(str(rows[-1]['open']))
        factor=exit_*(1-COST)/(entry*(1+COST))
        actual=factor if signal=='long' else D(1)
        def fmt(v):return format(v.quantize(D('0.0001')),'f')
        result.update(status='historical_outcome',entry_day=rows[0]['day'],exit_day=rows[-1]['day'],
                      entry_open=str(entry),exit_open=str(exit_),metrics=dict(
                          rule_return_pct=fmt((actual-1)*100),benchmark_return_pct=fmt((factor-1)*100),
                          excess_return_pp=fmt((actual-factor)*100),
                          active_profitable=(factor>1) if signal=='long' else None))
    return result
