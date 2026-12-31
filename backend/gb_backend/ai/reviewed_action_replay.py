"""Owner-reviewed NSE symbol/series corporate-action replay, no causal claim."""
from decimal import Decimal as D
from .market_workbench import fmt

METHOD=('Reviewed NSE archived exact symbol/EQ series and ex-date only; historical ISIN, announcement time, '
        'corporate-action adjustment, causation and point-in-time certification are not inferred. '
        'Strictly prior/after completed stored close days; same-day close timing ambiguous. '
        'Comparable auto_adjust_false closes are raw price differences, not economic/adjusted returns.')


def unavailable(status):
    return dict(status=status,events=[],retained_observations=0,unknown_ex_date_observations=0,
                truncated=False,identity_verified=False,point_in_time_verified=False,
                adjusted_return_verified=False,live=False,execution_eligible=False,method=METHOD)


def reviewed_action_replay(bars,sample):
    if sample['status']!='available':
        return dict(unavailable(sample['status']),**{k:sample[k] for k in ('window_first','window_last','cutoff') if k in sample})
    data=sample['observations'];events={};unknown=0
    observed={b['day']:b for b in bars};days=sorted(observed)
    for r in data:
        if r['ex_day'] is None:unknown+=1;continue
        group=events.setdefault(r['event_digest'],[])
        group.append(r)
    items=[]
    for digest,evidence in sorted(events.items(),key=lambda item:(item[1][0]['ex_day'],item[0])):
        event=evidence[0];day=event['ex_day']
        identity=(event['symbol'],event['series'],day,event['record_day'],event['purpose'],event['categories'])
        if any((x['symbol'],x['series'],x['ex_day'],x['record_day'],x['purpose'],x['categories'])!=identity for x in evidence):
            raise ValueError('conflicting reviewed action event metadata')
        before=[d for d in days if d<day];after=[d for d in days if d>day]
        prior=observed[before[-1]] if before else None
        later=[]
        for d in after[:20]:
            b=observed[d];comparable=bool(prior and prior.get('price_basis')=='auto_adjust_false' and b.get('price_basis')=='auto_adjust_false' and D(prior['close'])>0)
            later.append(dict(day=d,close=b['close'],fetched_at=b['fetched_at'],price_basis=b.get('price_basis','unknown'),
                raw_close_change_pct=fmt(100*(D(b['close'])/D(prior['close'])-1)) if comparable else None))
        items.append(dict(event_digest=digest,symbol=event['symbol'],series=event['series'],ex_day=day,
            record_day=event['record_day'],purpose=event['purpose'],categories=event['categories'],
            references=[{k:r[k] for k in ('report_digest','source_url','observed_at','batch_digest','imported_at')} for r in evidence],
            pre_event=prior,same_day=observed.get(day),after=later,status='retrospective_raw_close' if prior and later else 'insufficient_observations'))
    return dict(unavailable('available'),source='reviewed_sqlite_actions',exchange='NSE',series='EQ',window_first=sample['window_first'],window_last=sample['window_last'],cutoff=sample['cutoff'],
                events=items,retained_observations=len(data),unknown_ex_date_observations=unknown,truncated=sample['truncated'])
