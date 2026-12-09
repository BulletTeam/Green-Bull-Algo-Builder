"""Frozen historical rule evidence; prospective evaluation, not model accuracy."""
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal as D, localcontext
from .gb_ai_validation import current_rule, HORIZON, COST, RULE, WARMUP
from .instrument_research import summarize


def _validate_bars(rows, *, provenance=False):
    """Require usable rows; do not turn missing or malformed evidence into a result."""
    if not isinstance(rows,(list,tuple)):
        raise ValueError('invalid journal history')
    try:
        summarize(rows)
        if provenance:
            for row in rows:
                stamp=datetime.fromisoformat(row['fetched_at'])
                if stamp.utcoffset() is None:
                    raise ValueError('journal provenance must include a timezone')
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError('invalid journal evidence') from exc


def snapshot(research):
    """Freeze only public stored instrument evidence, not chat or profile context."""
    if (not isinstance(research,dict) or research.get('live') is not False
            or research.get('execution_eligible') is not False
            or research.get('source')!='stored_yahoo_daily'):
        raise ValueError('invalid research scope')
    instrument=research.get('instrument')
    if not isinstance(instrument,dict) or not all(
            isinstance(instrument.get(k),str) and instrument[k].strip() for k in ('id','isin')):
        raise ValueError('invalid instrument identity')
    bars=research.get('bars')
    if not isinstance(bars,(list,tuple)):
        raise ValueError('invalid journal history')
    rows=bars[-WARMUP:]
    _validate_bars(rows,provenance=True)
    rule=current_rule(rows)
    if rule is None:
        raise ValueError('insufficient history')
    evidence=[{k:r[k] for k in ('day','fetched_at','open','high','low','close')} for r in rows]
    payload=dict(rule=rule,evidence=evidence,source='stored_yahoo_daily',
                 instrument={k:instrument[k] for k in ('id','isin')},
                 horizon_observations=HORIZON,cost_bps_per_side=10,execution_eligible=False)
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return payload,digest


def evaluate(payload, recorded_day, rows):
    """Only dates strictly after capture day; latest stored revisions, not frozen outcomes."""
    if type(recorded_day) is not date:raise ValueError('invalid capture day')
    _validate_bars(rows)
    if len(rows)>HORIZON+1 or any(date.fromisoformat(r['day'])<=recorded_day for r in rows):
        raise ValueError('invalid outcome scope')
    if (not isinstance(payload,dict) or payload.get('execution_eligible') is not False
            or payload.get('source')!='stored_yahoo_daily'
            or not isinstance(payload.get('rule'),dict)
            or not isinstance(payload.get('evidence'),list)
            or type(payload.get('horizon_observations')) is not int
            or payload['horizon_observations']!=HORIZON
            or type(payload.get('cost_bps_per_side')) is not int
            or payload['cost_bps_per_side']!=10):
        raise ValueError('unknown rule contract')
    signal = payload['rule'].get('signal')
    evidence=payload['evidence']
    if signal not in ('long','cash') or payload['rule'].get('rule')!=RULE or len(evidence)!=WARMUP:
        raise ValueError('unknown rule contract')
    _validate_bars(evidence,provenance=True)
    if payload['rule'].get('as_of')!=evidence[-1]['day']:
        raise ValueError('journal rule differs from evidence cutoff')
    if date.fromisoformat(evidence[-1]['day'])>recorded_day:
        raise ValueError('journal evidence after capture day')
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
