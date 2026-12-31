"""Owner-pinned retained option term comparison; no provider or latest-data access."""
from datetime import date, datetime, time
from decimal import Decimal as D,localcontext
import math
import re
from zoneinfo import ZoneInfo
from .lab_layout import ident
from .market_workbench import decimal,fmt,seal
from .research_evidence import canonical
from .option_archive_snapshot import KIND,MAX_BYTES,MAX_MINUTES
from .derivative_research import _engine

IST=ZoneInfo('Asia/Kolkata')


def _digest(value):
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{64}',value):raise ValueError('invalid pinned archive digest')
    return value


def _receipt(ref,read):
    if not isinstance(ref,dict) or set(ref)!={'report_id','evidence_sha256'}:raise ValueError('explicit owned archive receipt required')
    rid=ident(ref['report_id']);digest=_digest(ref['evidence_sha256']);saved=read(rid)
    if not isinstance(saved,dict) or saved.get('report_id')!=rid or saved.get('evidence_sha256')!=digest or saved.get('private') is not True:
        raise ValueError('private option snapshot scope mismatch')
    a=saved.get('report');raw,actual=canonical(a)
    if actual!=digest or saved.get('canonical_json')!=raw or len(raw.encode())>MAX_BYTES:raise ValueError('immutable option snapshot integrity failure')
    if not isinstance(a,dict) or a.get('snapshot_kind')!=KIND or any(a.get(k) is not False for k in ('point_in_time_verified','live','execution_eligible')):raise ValueError('retained central option snapshot required')
    s=a['source_scope']
    if a.get('source')!='central_upstox_option_archive' or s.get('source_acquisition_available') is not False or s.get('interval_seconds')!=60 or s.get('spot_source')!='legacy_gb_spot':
        raise ValueError('incompatible retained source')
    if canonical(dict(scope=s,spot=a['bars'],series=a['series'],pairs=a['pairs']))[1]!=_digest(a['source_snapshot_sha256']):
        raise ValueError('retained option source integrity failure')
    if not 1<=len(a['timeline'])<=MAX_MINUTES or len(a['series'])>4 or s['retained_union_observations']!=len(a['timeline']):raise ValueError('invalid retained option scope')
    return saved,a


def compare(body,read,engine=None):
    if not isinstance(body,dict) or set(body)!={'reports','strike','side','rate_pct','expiry_cutoff'}:raise ValueError('invalid retained term comparison fields')
    refs=body['reports'];side=body['side'];strike=decimal(body['strike'],'.01','10000000');rate=decimal(body['rate_pct'],-10,30)
    if side not in ('CE','PE') or body['expiry_cutoff']!='15:30':raise ValueError('explicit nominal 15:30 IST expiry assumption required')
    if not isinstance(refs,list) or not 2<=len(refs)<=4:raise ValueError('select two to four owned retained option snapshots')
    values=[];seen=set();expiries=set();context=None
    for ref in refs:
        saved,a=_receipt(ref,read);s=a['source_scope']
        expiry=date.fromisoformat(s['expiry']);day=date.fromisoformat(s['day'])
        scope=(s['underlying'],day)
        if context is None:context=scope
        if context!=scope or expiry in expiries or saved['report_id'] in seen or expiry<day:
            raise ValueError('same underlying/session with distinct expiries required')
        seen.add(saved['report_id']);expiries.add(expiry)
        selected=[x for x in a['series'] if D(str(x['contract']['strike']))==strike and x['contract']['option_type']==side]
        if len(selected)!=1:raise ValueError('exact selected strike and side required in every retained expiry')
        contract=selected[0]['contract']
        if contract['expiry']!=s['expiry'] or contract['series_id'] not in s['contract_ids'] or contract['identity_certified'] is not False:
            raise ValueError('invalid retained exact contract identity')
        spot={p['close_ms']:D(p['close']) for p in a['bars']}
        rows={p['close_ms']:p for p in selected[0]['points'] if p['spot_close'] is not None and p['close_ms'] in spot and D(p['spot_close'])==spot[p['close_ms']]}
        cutoff=datetime.combine(expiry,time(15,30),tzinfo=IST)
        rows={ms:p for ms,p in rows.items() if datetime.fromtimestamp(ms/1000,IST)<cutoff}
        values.append(dict(saved=saved,report=a,scope=s,expiry=expiry,cutoff=cutoff,contract=contract,rows=rows,spot=spot))
    common=set.intersection(*(set(v['rows']) for v in values))
    if not common:raise ValueError('no exact common retained pre-expiry close with matched spot')
    ms=max(common);prices={v['spot'][ms] for v in values}
    if len(prices)!=1:raise ValueError('retained spot closes disagree at latest exact common minute; select consistent snapshots')
    spot=next(iter(prices));clock=datetime.fromtimestamp(ms/1000,IST);engine=engine or _engine();rows=[]
    with localcontext() as ctx:
        ctx.prec=40
        for v in sorted(values,key=lambda v:v['expiry']):
            a,s=v['report'],v['scope'];p=v['rows'][ms];premium=D(p['close']);years=(v['cutoff']-clock).total_seconds()/(365*86400)
            discounted=strike*(-rate/100*D(str(years))).exp()
            lower=max(D(0),spot-discounted if side=='CE' else discounted-spot);upper=spot if side=='CE' else discounted
            iv=None;state='unavailable_model_bounds'
            if lower<premium<upper:
                sigma=float(engine.bs_iv([float(premium)],[float(spot)],float(strike),[years],side,r=float(rate/100))[0])
                state='unavailable_model_inversion'
                if math.isfinite(sigma) and .005<sigma<4:
                    mark=float(engine.bs_price(float(spot),float(strike),years,sigma,side,r=float(rate/100)))
                    if math.isfinite(mark) and abs(mark-float(premium))<=max(1e-6,float(premium)*1e-6):
                        iv=fmt(D(str(sigma))*100);state='model_implied_from_matched_close'
            growth=(rate/100*D(str(years))).exp();carry=spot*growth;forward=None;pair_state='exact_retained_pair_unavailable'
            pairs=[pair for pair in a['pairs'] if D(pair['strike'])==strike]
            if len(pairs)==1:
                matches=[q for q in pairs[0]['points'] if q['close_ms']==ms]
                if len(matches)==1:
                    q=matches[0];value=strike+growth*(D(q['call_close'])-D(q['put_close']))
                    if value>0:forward=fmt(value);pair_state='parity_implied_from_completed_closes'
                    else:pair_state='nonpositive_parity_implied_forward'
            rows.append(dict(report_id=v['saved']['report_id'],report_sha256=v['saved']['evidence_sha256'],
                source_snapshot_sha256=a['source_snapshot_sha256'],contract=v['contract'],expiry=s['expiry'],
                nominal_expiry_cutoff=v['cutoff'].isoformat(),years_to_cutoff=fmt(D(str(years))),
                observed_close=p['close'],source_batch_sha256=p['source_batch_sha256'],spot_close=str(spot),
                model_implied_iv_pct=iv,iv_state=state,model_spot_carry_forward=fmt(carry),
                parity_implied_forward=forward,pair_state=pair_state,
                archive_union_observations=s['archive_union_observations'],retained_union_observations=s['retained_union_observations'],
                retention_reason=s['retention_reason'],first_retained_close_ms=s['first_retained_close_ms'],last_retained_close_ms=s['last_retained_close_ms']))
    return seal(dict(kind='retained_option_term_compare_v1',underlying=context[0],day=context[1].isoformat(),side=side,strike=str(strike),
        rate_pct=str(rate),expiry_cutoff_assumption='15:30 IST nominal, not reviewed exchange expiry time',close_ms=ms,close_time=clock.isoformat(),
        common_retained_preexpiry_minutes=len(common),rows=rows,point_in_time_verified=False,observed_forward_quote=False,
        provider_iv=False,live=False,execution_eligible=False,method='Latest exact common retained minute for explicit same-strike/side owned archive snapshots. Verified model inversion of completed closes and fixed rate under zero-dividend European model, nominal 15:30 IST expiry. Parity forward only if exact CE and PE closes retained. No latest data read, interpolation, source acquisition chronology, provider IV/forward quote, executable price or point-in-time proof.'))
