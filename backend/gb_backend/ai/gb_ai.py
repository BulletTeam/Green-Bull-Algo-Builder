"""GB AI read-only command foundation; no model, microphone or order execution."""
import re
from gb_ai_validation import current_rule, replay
from gb_ai_quant import features
from gb_ai_walkforward import walkforward
from gb_ai_regime import analyze as regime_analysis
from gb_ai_structure import structure
from .gb_ai_swing_levels import levels as swing_levels
from .gb_ai_gap_stats import gap_fill_stats
from .instrument_research import _validated_ohlc

# One registry shared by the parser, command help and authenticated reader.
RESEARCH_TASKS=("research","risk","backtest","walkforward","regime","structure","levels","gaps")
HELP=("Hey GB","Hey GB help")+tuple(
    command for task in RESEARCH_TASKS for command in ("Hey GB "+task,"Hey GB "+task+" NSE:RELIANCE"))
PATTERN = re.compile(r'(?i:hey gb)(?: (?P<task>help|'+ '|'.join(RESEARCH_TASKS)+
                     r')(?: (?P<exchange>NSE|BSE):(?P<symbol>[A-Z0-9][A-Z0-9&._-]{0,39}))?)?',
                     re.ASCII | re.IGNORECASE)


def parse_command(command, context):
    if not isinstance(command, str) or not 1 <= len(command) <= 160:
        raise ValueError('invalid_command')
    if context is not None:
        if not isinstance(context, dict) or set(context) != {'symbol','exchange'}:
            raise ValueError('invalid_context')
        if context['exchange'] not in ('NSE','BSE') or not isinstance(context['symbol'],str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9&._-]{0,39}',context['symbol'],re.ASCII):
            raise ValueError('invalid_context')
    match = PATTERN.fullmatch(command.strip())
    if not match:
        return 'unsupported', None
    task = (match['task'] or 'help').lower()
    if task == 'help':
        return ('unsupported' if match['symbol'] else 'help'), None
    if match['symbol']:
        return task, {'exchange':match['exchange'].upper(),'symbol':match['symbol'].upper()}
    return task, dict(context) if context else None


def reply(task, selection, research=None):
    result = dict(brand='GB AI', mode='deterministic_read_only', model_connected=False,
                  voice_enabled=False, live=False, execution_eligible=False, commands=list(HELP),
                  task=task, instrument=selection, evidence=[], source=None, as_of=None,
                  research_version='v5_foundation', rule_analysis=None, validation=None,
                  quant_features=None, walkforward=None, regime_analysis=None, structure_analysis=None,
                  levels_analysis=None, gap_analysis=None)
    if task == 'unsupported' or task not in ('help',*RESEARCH_TASKS):
        result['task']='unsupported'
        result['instrument']=None
        result['message'] = 'Unsupported command. GB AI cannot place orders or change settings.'
    elif task == 'help':
        result['message'] = 'Hey! Use a supported research, risk, backtest, walkforward, regime, structure, levels or gaps command. The AI model and voice service are not connected.'
    elif selection is None:
        result['message'] = 'Select an instrument or include an exact exchange:symbol.'
    else:
        if (not isinstance(research,dict) or research.get('symbol') != selection['symbol'] or
                research.get('exchange') != selection['exchange'] or research.get('live') is not False or
                research.get('execution_eligible') is not False or research.get('source')!='stored_yahoo_daily'):
            raise ValueError('invalid_research_scope')
        result['source'] = research['source']
        bars = research['bars']
        if task in ('levels','gaps'):
            _validated_ohlc(bars)
        if task == 'structure':
            result['structure_analysis'] = structure(bars)
        if task == 'levels':
            result['levels_analysis'] = swing_levels([(float(b['high']),float(b['low']),float(b['close'])) for b in bars]) if bars else None
        if task == 'gaps':
            result['gap_analysis'] = gap_fill_stats([(float(a['close']),float(b['open']),float(b['high']),float(b['low']),float(b['close'])) for a,b in zip(bars,bars[1:])]) if len(bars) > 1 else None
        if task == 'regime':
            result['regime_analysis'] = regime_analysis(bars)
        if task == 'walkforward':
            result['walkforward'] = walkforward(bars)
        if task == 'backtest':
            result['validation'] = replay(bars)
        if task in ('research','backtest'):
            result['rule_analysis'] = current_rule(bars)
            result['quant_features'] = features(bars)
        if not bars:
            result['message'] = 'No usable stored history: '+research['status']+'.'
        else:
            result['as_of'] = bars[-1]['day']
            result['fetched_at'] = bars[-1]['fetched_at']
            result['message'] = 'Historical observations only; no AI forecast or recommendation.'
            fields = (('atr14','ATR 14'),('return_volatility20_pct','20-return volatility %'),
                      ('sample_max_drawdown_pct','Sample max drawdown %')) if task == 'risk' else (
                      ('latest_close','Stored close'),('sma20','SMA 20'),('sma50','SMA 50'),('rsi14','RSI 14'),
                      ('change_20_observations_pct','20-observation return %'))
            result['evidence'] = [{'label':label,'value':research['metrics'].get(key)} for key,label in fields]
            result['limitations'] = ['Corporate actions and session coverage unverified',
                                     'No broker mapping or live quote verification',
                                     'No AI model output or execution authority']
    return result

def workspace_copilot(context_version, authorized_panels, selected_panels, receipts):
    """Prepare a review-only note from exact, authorized research evidence.

    The caller MUST obtain authorized_panels and receipts from its authenticated
    server-side Lab reader, never a client-provided trust assertion. A digest
    is content identity, not permission. Imported notes, arbitrary prompts and
    model-generated commands are not accepted or executed by this function.
    """
    from datetime import datetime,timezone
    from decimal import Decimal,InvalidOperation
    from .research_evidence import canonical

    def token(v):
        return isinstance(v,str) and bool(re.fullmatch(r'[a-f0-9]{64}',v))
    def label(v):
        return isinstance(v,str) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9:._&|/-]{0,127}',v,re.ASCII))
    def stamp(v):
        if not isinstance(v,str) or len(v)>48:raise ValueError('invalid evidence timestamp')
        d=datetime.fromisoformat(v.replace('Z','+00:00'))
        if d.utcoffset() is None:raise ValueError('evidence timestamp requires timezone')
        return d.astimezone(timezone.utc).isoformat()
    if not token(context_version) or not isinstance(authorized_panels,dict) or len(authorized_panels)>8:
        raise ValueError('invalid authorized context')
    if not isinstance(selected_panels,(list,tuple)) or not 1<=len(selected_panels)<=8 or any(not label(p) or p not in authorized_panels for p in selected_panels):
        raise ValueError('selected panel outside authorized context')
    if len(set(selected_panels))!=len(selected_panels):raise ValueError('duplicate panel selection')
    if not isinstance(receipts,dict) or set(receipts)-set(selected_panels):
        raise ValueError('receipt outside selection')
    claims=[];unknown=[];comparisons={}
    for pid in selected_panels:
        panel=authorized_panels[pid]
        if not isinstance(panel,dict) or not label(panel.get('tool')):
            raise ValueError('invalid authorized panel')
        state=panel.get('state')
        if state!='ready':
            if state not in ('missing_members','missing_contracts','missing_strategy','not_subscribed'):
                raise ValueError('unknown panel state')
            if pid in receipts:raise ValueError('receipt for unavailable panel')
            unknown.append(dict(panel_id=pid,reason=state));continue
        if not token(panel.get('ticket')):raise ValueError('invalid panel generation')
        receipt=receipts.get(pid)
        if receipt is None:
            unknown.append(dict(panel_id=pid,reason='missing_receipt'));continue
        required={'context_version','ticket','tool','status','claims','evidence_sha256'}
        if (not isinstance(receipt,dict) or set(receipt)!=required or receipt['context_version']!=context_version
                or receipt['ticket']!=panel['ticket'] or receipt['tool']!=panel['tool']):
            raise ValueError('stale or mismatched research receipt')
        body={k:v for k,v in receipt.items() if k!='evidence_sha256'}
        if not token(receipt['evidence_sha256']) or canonical(body)[1]!=receipt['evidence_sha256']:
            raise ValueError('research receipt integrity failure')
        status=receipt['status'];rows=receipt['claims']
        if status not in ('observed','modeled','missing','stale','failed','unverified') or not isinstance(rows,list) or len(rows)>32:
            raise ValueError('invalid research receipt state')
        if status not in ('observed','modeled'):
            if rows:raise ValueError('unavailable evidence cannot carry numeric claims')
            unknown.append(dict(panel_id=pid,reason=status));continue
        if not rows:unknown.append(dict(panel_id=pid,reason='empty_evidence'))
        for row in rows:
            if not isinstance(row,dict) or set(row)!={'instrument','metric','unit','value','observed_at'} or not all(label(row[k]) for k in ('instrument','metric','unit')):
                raise ValueError('invalid research claim')
            when=stamp(row['observed_at']);value=row['value']
            if value is None:
                unknown.append(dict(panel_id=pid,reason='missing_value',metric=row['metric']));continue
            if type(value) not in (str,int,float) or len(str(value))>48:
                raise ValueError('invalid claim value')
            try:n=Decimal(str(value))
            except InvalidOperation:raise ValueError('invalid claim value') from None
            if not n.is_finite() or abs(n)>10**18 or n.as_tuple().exponent < -12:
                raise ValueError('claim value outside bounds')
            c=dict(panel_id=pid,tool=panel['tool'],instrument=row['instrument'],metric=row['metric'],unit=row['unit'],
                   value=format(n,'f'),observed_at=when,kind=status,evidence_sha256=receipt['evidence_sha256'])
            claims.append(c)
            key=(c['instrument'],c['metric'],c['unit'],when,status)
            comparisons.setdefault(key,[]).append(c)
    conflicts=[]
    for key,group in sorted(comparisons.items()):
        if len({Decimal(c['value']) for c in group})>1:
            conflicts.append(dict(instrument=key[0],metric=key[1],unit=key[2],observed_at=key[3],
                                  kind=key[4],claims=group))
    # No externally supplied text is interpreted as an instruction, and the
    # proposal is not applied here. Users may review it before any note write.
    note=dict(action='append_research_note',requires_review=True,context_version=context_version,
              title='Selected research evidence',claims=claims,conflicts=conflicts,unknown=unknown)
    result=dict(brand='GB AI',mode='deterministic_read_only',model_connected=False,
                context_version=context_version,state='available' if claims else 'unavailable',
                claims=claims,conflicts=conflicts,unknown=unknown,proposal=note,
                applied=False,live=False,execution_eligible=False)
    return dict(result,evidence_sha256=canonical(result)[1])

