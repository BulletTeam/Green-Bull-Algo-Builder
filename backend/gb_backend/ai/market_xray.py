"""Explicit selected-observation context from one exact authorized report.

Canonical descriptive prefix metrics only. Never compute every candle eagerly,
use later rows, fetch provider data, infer session studies or make forecasts.
"""
from datetime import date
import re
from .instrument_research import summarize,MAX_BARS
from .research_risk import risk_metrics
from .gb_ai_quant import features
from .research_evidence import canonical

METRICS=(
 ('technical','latest_close','Stored close','price'),
 ('technical','last_observation_change_pct','Last observation return','%'),
 ('technical','change_5_observations_pct','5-observation return','%'),
 ('technical','change_20_observations_pct','20-observation return','%'),
 ('technical','sma20','SMA 20','price'),('technical','sma50','SMA 50','price'),
 ('technical','rsi14','Wilder RSI 14','0–100'),('technical','range20_high','20-observation high','price'),
 ('technical','range20_low','20-observation low','price'),
 ('risk','atr14','ATR 14','price'),('risk','bollinger20_mid','Bollinger 20 middle','price'),
 ('risk','bollinger20_upper','Bollinger 20 upper','price'),('risk','bollinger20_lower','Bollinger 20 lower','price'),
 ('risk','return_volatility20_pct','20-return realized volatility','%'),
 ('risk','sample_max_drawdown_pct','Sample maximum drawdown','%'),
 ('risk','current_drawdown_pct','Current drawdown','%'),
 ('risk','current_underwater_observations','Current underwater duration','observations'),
 ('risk','longest_underwater_observations','Longest underwater duration','observations'),
 ('risk','ulcer_index_pct','Ulcer index','%'),('risk','downside_deviation_pct','Downside deviation','%'),
 ('risk','lower_tail_5pct_boundary_return_pct','Lower-tail 5% boundary return','%'),
 ('risk','lower_tail_5pct_mean_return_pct','Lower-tail 5% mean return','%'),
 ('risk','lower_tail_observations','Lower-tail sample','observations'),
 ('risk','return_observations','Return sample','observations'),
 ('quant','variance_ratio5_60','Variance ratio 5/60','ratio'),('quant','trend90_r2','90-observation log trend R²','ratio'),
 ('quant','trend90_log_slope_pct','90-observation log trend slope','%/observation'),
 ('quant','true_range_ratio10_50','True range ratio 10/50','ratio'),
 ('quant','contracting_ranges30','30-observation contracting ranges','boolean'),
 ('quant','downside_deviation60_pct','60-observation downside deviation','%'),
)


class PrefixUnavailable(ValueError):
    """The exact selected report has no usable matched observation prefix."""

def request_scope(body):
    if not isinstance(body,dict) or set(body)!={'selection','evidence_sha256','report_id','day'}:
        raise ValueError('invalid selected X-Ray request')
    s=body['selection'];digest=body['evidence_sha256'];day=body['day'];rid=body['report_id']
    if (not isinstance(s,dict) or set(s)!={'exchange','symbol','timeframe','window'} or s['exchange'] not in ('NSE','BSE') or
            not isinstance(s['symbol'],str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9&._-]{0,39}',s['symbol']) or
            s['timeframe'] not in ('daily','weekly','monthly') or type(s['window']) is not int or s['window'] not in (20,60,120) or
            not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest) or
            rid is not None and (not isinstance(rid,str) or not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',rid))):
        raise ValueError('invalid selected X-Ray scope')
    try:
        if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day:raise ValueError
    except ValueError:raise ValueError('invalid selected observation date') from None
    return s,digest,rid,day


def selected_prefix(report,body):
    selection,digest,rid,selected=request_scope(body)
    if (not isinstance(report,dict) or report.get('source')!='stored_yahoo_daily' or
            report.get('live') is not False or report.get('execution_eligible') is not False or
            any(report.get(k)!=v for k,v in selection.items())):
        raise ValueError('selected X-Ray report scope mismatch')
    raw={k:v for k,v in report.items() if k!='evidence_sha256'}
    if canonical(raw)[1]!=digest or report.get('evidence_sha256',digest)!=digest:
        raise ValueError('selected X-Ray report digest mismatch')
    bars=report.get('bars');advanced=report.get('advanced_evidence')
    xray=advanced.get('xray') if isinstance(advanced,dict) else None
    if (not isinstance(bars,list) or not 1<=len(bars)<=MAX_BARS or not isinstance(xray,list) or len(xray)!=len(bars)
            or not all(isinstance(r,dict) and isinstance(r.get('day'),str) for r in bars)):
        raise PrefixUnavailable('selected observation evidence unavailable')
    days=[r['day'] for r in bars]
    if len(set(days))!=len(days) or selected not in days:raise PrefixUnavailable('selected observation unavailable in exact report')
    i=days.index(selected);row=xray[i]
    if not isinstance(row,dict) or row.get('day')!=selected or row.get('prefix_observations')!=i+1:
        raise PrefixUnavailable('selected observation prefix identity mismatch')
    prefix=bars[:i+1]
    # Three canonical bounded calculators, one explicitly selected prefix.
    values={**summarize(prefix),**risk_metrics(prefix),**features(prefix)}
    metrics=[]
    for group,key,label,unit in METRICS:
        value=values[key]
        metrics.append(dict(group=group,key=key,label=label,unit=unit,value=value,
                            state='available' if value is not None else 'unavailable',
                            reason=None if value is not None else 'insufficient_or_unusable_observations'))
    result=dict(version='selected_prefix_metrics_v1',**selection,source=report['source'],report_id=rid,
        source_report_sha256=digest,prefix_sha256=canonical(prefix)[1],selected_day=selected,
        first_day=prefix[0]['day'],prefix_observations=len(prefix),source_acquired_at=prefix[-1].get('fetched_at'),
        metrics=metrics,available=sum(x['state']=='available' for x in metrics),
        unavailable=sum(x['state']=='unavailable' for x in metrics),
        session_studies=dict(state='unavailable',reason='requires_reviewed_intraday_observations',
            studies=['Session VWAP','Opening range','Session pivots','Central pivot range','Intraday market structure']),
        context_limits=['Observation-prefix descriptive metrics; horizons are observed bars, not verified trading sessions.',
                        'Latest stored source revisions, not point-in-time verified. No later report row enters calculation.',
                        'No derivative, sector or additional timeframe data is inferred from the selected bar.'],
        method='Canonical summary, risk and quantitative metrics calculated once for the exact selected observation prefix; not independent trade signals or a forecast.',
        live=False,execution_eligible=False)
    result['evidence_sha256']=canonical(result)[1]
    return result
