"""GB AI read-only command foundation; no model, microphone or order execution."""
import re
from gb_ai_validation import current_rule, replay
from gb_ai_quant import features
from gb_ai_walkforward import walkforward
from gb_ai_regime import analyze as regime_analysis
from gb_ai_structure import structure
from .gb_ai_swing_levels import levels as swing_levels
from .gb_ai_gap_stats import gap_fill_stats

HELP = ('Hey GB', 'Hey GB help', 'Hey GB research', 'Hey GB risk',
        'Hey GB research NSE:RELIANCE', 'Hey GB risk NSE:RELIANCE', 'Hey GB backtest', 'Hey GB backtest NSE:RELIANCE', 'Hey GB walkforward', 'Hey GB walkforward NSE:RELIANCE', 'Hey GB regime', 'Hey GB regime NSE:RELIANCE', 'Hey GB structure', 'Hey GB levels', 'Hey GB levels NSE:RELIANCE', 'Hey GB gaps', 'Hey GB gaps NSE:RELIANCE', 'Hey GB structure NSE:RELIANCE')
PATTERN = re.compile(r'(?i:hey gb)(?: (?P<task>help|research|risk|backtest|walkforward|regime|structure|levels|gaps)(?: (?P<exchange>NSE|BSE):(?P<symbol>[A-Z0-9][A-Z0-9&._-]{0,39}))?)?', re.ASCII | re.IGNORECASE)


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
    if task == 'unsupported':
        result['message'] = 'Unsupported command. GB AI cannot place orders or change settings.'
    elif task == 'help':
        result['message'] = 'Hey! Use a supported research, risk, backtest, walkforward, regime or structure command. The AI model and voice service are not connected.'
    elif selection is None:
        result['message'] = 'Select an instrument or include an exact exchange:symbol.'
    else:
        if (not isinstance(research,dict) or research.get('symbol') != selection['symbol'] or
                research.get('exchange') != selection['exchange'] or research.get('live') is not False or
                research.get('execution_eligible') is not False):
            raise ValueError('invalid_research_scope')
        result['source'] = research['source']
        bars = research['bars']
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
