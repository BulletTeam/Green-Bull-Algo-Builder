"""GB AI read-only command foundation; no model, microphone or order execution."""
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo
from gb_ai_validation import current_rule, replay
from gb_ai_quant import features
from gb_ai_walkforward import MAX_HISTORY, walkforward
from gb_ai_regime import MAX_REGIME_BARS, analyze as regime_analysis
from gb_ai_structure import structure
from .gb_ai_swing_levels import levels as swing_levels
from .gb_ai_gap_stats import gap_fill_stats
from .instrument_research import MAX_BARS
from .prepared_math import prepared_daily_metrics

# One grammar for the read-only backend and the browser's scope check.
RESEARCH_TASKS = ("research", "risk", "backtest", "walkforward", "regime", "structure", "levels", "gaps")
SYMBOL = r"[A-Za-z0-9][A-Za-z0-9&._-]{0,39}"
NEWS_ALIASES = {
    "রিলায়েন্স": "RELIANCE", "রিলায়েন্স": "RELIANCE",
    "রিলায়েন্স ইন্ডাস্ট্রিজ": "RELIANCE", "রিলায়েন্স ইন্ডাস্ট্রিজ": "RELIANCE",
    "reliance industries": "RELIANCE",
}
PROMPT_PATTERNS = {
    "command": r"^(help|news|" + "|".join(RESEARCH_TASKS) + r")(?: (NSE|BSE):(" + SYMBOL + r"))?$",
    "prefix": r"^(?:hey gb)(?:[ ,:]+|$)",
    "bn_news": r"^(.{1,64}?)(?:\s*এর|ের)?\s+(?:খবর(?:\s+(?:কি|কী))?|(?:কি|কী)\s+খবর|আপডেট(?:\s+(?:কি|কী))?)[?।!]*$",
    "en_news": r"^(?:latest )?news(?: (?:on|for|about))? (.{1,64}?)[?!]*$",
    "bn_strategy": r"^(?:আমার\s+)?(?:স্ট্র্যাটেজি|স্ট্রাটেজি)(?:টা|টি|\s+টা)?\s+(?:চেক|রিভিউ|বিশ্লেষণ)\s*(?:করো?|করুন)?[?।!,]*$",
    "en_strategy": r"^(?:check|review) (?:my |the |selected )?strategy[?!,]*$",
    "bn_tune": r"^(?:backtest|ব্যাকটেস্ট)\s+(?:রিপোর্ট|report)(?:টা|টি|\s+টা)?\s*(?:টা\s*)?(?:বিশ্লেষণ|anyalisis|analysis|analyze|দেখে)?\s*(?:করে\s*)?(?:স্ট্র্যাটেজি|স্ট্রাটেজি|strategy)(?:টা|টি|\s+টা)?\s+(?:টিউন|tune)\s*(?:করো?|করুন)?[?।!,]*$",
    "en_tune": r"^(?:analyze|analyse|review) (?:the |my )?backtest report and tune (?:the |my )?strategy[?!,]*$",
    "swing_review": r"^(?:এখানে\s+)?(?:কি\s+|কী\s+)?(?:কোনো\s+)?(?:সুইং|swing)\s+(?:সেটআপ|setup|এন্ট্রি|entry|স্ট্র্যাটেজি|strategy)(?:\s*/\s*(?:সেটআপ|setup|এন্ট্রি|entry|স্ট্র্যাটেজি|strategy)){0,3}(?:\s+(?:নেওয়া|নেওয়া)\s+যেতে\s+পারে|\s+আছে|\s+দেখাও)?[?।!]*$",
    "swing_en": r"^(?:is there (?:any |a )?|any |show (?:a |the )?)?swing (?:setup|entry|strategy)(?: here| on this chart)?[?!]*$",
    "ticker": r"^(?:(NSE|BSE):)?(" + SYMBOL + r")$",
}
HELP = ("help", "Hey GB help", "রিলায়েন্সের খবর কী?", "আমার স্ট্র্যাটেজি টা চেক করো",
        "ব্যাকটেস্ট রিপোর্টটা দেখে স্ট্র্যাটেজি টিউন করো") + tuple(
    command for task in (*RESEARCH_TASKS, "news")
    for command in (task, task + " NSE:RELIANCE"))
RE = {key: re.compile(pattern, re.IGNORECASE) for key, pattern in PROMPT_PATTERNS.items()}


def _prompt_text(command):
    cleaned=RE["prefix"].sub("", command.strip(), count=1).strip()
    return re.sub(r" +", " ", re.sub(r" +([?।!,])", r"\1", cleaned))


def classify_prompt(command):
    """Parse specified phrases only. Never interpret an imperative as a broker action."""
    if any(ord(c) < 32 or ord(c) == 127 for c in command.strip()):
        return "unsupported", None
    command = _prompt_text(command)
    if not command:
        return "help", None
    for pattern, state in (("swing_review", "swing_review"), ("swing_en", "swing_review"),
                           ("bn_strategy", "strategy_review"), ("en_strategy", "strategy_review"),
                           ("bn_tune", "backtest_tune"), ("en_tune", "backtest_tune")):
        if RE[pattern].fullmatch(command):
            return state, None
    match = RE["command"].fullmatch(command)
    if match and command.isascii():
        task, exchange, symbol = match.groups()
        task = task.lower()
        if task == "help" and symbol:
            return "unsupported", None
        return task, dict(exchange=exchange.upper(), symbol=symbol.upper()) if symbol else None
    match = RE["bn_news"].fullmatch(command) or RE["en_news"].fullmatch(command)
    if match:
        raw = match[1].strip()
        aliased = NEWS_ALIASES.get(raw.lower())
        if aliased:
            return "news", dict(exchange="NSE", symbol=aliased)
        ticker = RE["ticker"].fullmatch(raw)
        if ticker and raw.isascii():
            exchange, symbol = ticker.groups()
            return "news", dict(exchange=(exchange or "NSE").upper(), symbol=symbol.upper())
        return "news", None
    return "unsupported", None


def parse_command(command, context):
    if not isinstance(command, str) or not 1 <= len(command) <= 160:
        raise ValueError('invalid_command')
    if context is not None:
        if not isinstance(context, dict) or set(context) != {'symbol','exchange'}:
            raise ValueError('invalid_context')
        if context['exchange'] not in ('NSE','BSE') or not isinstance(context['symbol'],str) or not re.fullmatch(r'[A-Z0-9][A-Z0-9&._-]{0,39}',context['symbol'],re.ASCII):
            raise ValueError('invalid_context')
    task, explicit = classify_prompt(command)
    if explicit is not None:
        return task, explicit
    if task in ("unsupported", "help", "strategy_review", "backtest_tune", "swing_review"):
        return task, None
    if task == "news" and not RE["command"].fullmatch(_prompt_text(command)):
        return task, None  # Do not substitute the open symbol for an unrecognized name.
    return task, dict(context) if context else None


def reply(task, selection, research=None, *, news=None):
    result = dict(brand='GB AI', mode='deterministic_read_only', model_connected=False,
                  voice_enabled=False, live=False, execution_eligible=False, commands=list(HELP),
                  task=task, instrument=selection, evidence=[], source=None, as_of=None,
                  research_version='v5_foundation', rule_analysis=None, validation=None,
                  quant_features=None, walkforward=None, regime_analysis=None, structure_analysis=None,
                  levels_analysis=None, gap_analysis=None)
    if task == 'unsupported' or task not in ('help', 'news', 'strategy_review', 'backtest_tune', 'swing_review', *RESEARCH_TASKS):
        result['task']='unsupported'
        result['instrument']=None
        result['message'] = 'Unsupported command. No orders or settings changes.'
    elif task == 'help':
        result['message'] = 'Choose a read-only command below. Local model review is optional; voice is unavailable.'
    elif task == 'strategy_review':
        result['message'] = 'কোন স্ট্র্যাটেজি দেখব? Trading-এ সেভ করা স্ট্র্যাটেজিটা নির্বাচন করো।'
    elif task == 'swing_review':
        result['message'] = 'শেয়ারের Advanced Chart খুলে এই প্রশ্নটা করো। একই চার্টের যাচাই করা বন্ধ ক্যান্ডেল দরকার।'
    elif task == 'backtest_tune':
        result['message'] = 'কোন রিপোর্ট দেখব? সেভ করা স্ট্র্যাটেজির সম্পন্ন ব্যাকটেস্ট রিপোর্টটা খোলো।'
    elif task == 'news':
        report = news if news is not None else dict(state='unavailable', items=[])
        result['news_state'] = report['state'] if selection else 'select_instrument'
        result['headlines'] = report['items'] if selection else []
        result['message'] = {
            'available':'উৎসে প্রকাশিত সাম্প্রতিক শিরোনাম। এগুলো ট্রেডিং সিগন্যাল নয়।',
            'empty':'এই উৎসে গত সাত দিনের মেলানো খবর পাওয়া যায়নি।',
            'unavailable':'এই মুহূর্তে খবরের উৎস থেকে যাচাইযোগ্য ফল পাওয়া যায়নি।',
            'unknown_instrument':'এই শেয়ারের সক্রিয় টিকার বা কোম্পানির নাম মেলেনি।',
            'select_instrument':'কোন শেয়ারের খবর? নাম বা NSE:RELIANCE-এর মতো টিকার লিখো।',
        }[result['news_state']]
    elif selection is None:
        result['message'] = 'Select an instrument or enter exchange:symbol.'
    else:
        if (not isinstance(research,dict) or research.get('symbol') != selection['symbol'] or
                research.get('exchange') != selection['exchange'] or research.get('live') is not False or
                research.get('execution_eligible') is not False or research.get('source')!='stored_yahoo_daily'):
            raise ValueError('invalid_research_scope')
        result['source'] = research['source']
        bars = research.get('bars')
        bound = {'walkforward': MAX_HISTORY, 'regime': MAX_REGIME_BARS}.get(task, MAX_BARS)
        if not isinstance(bars, (list, tuple)) or len(bars) > bound:
            raise ValueError('invalid research observation bound')
        # Only observed completed days with a valid retained acquisition clock
        # may be represented as historical evidence. Metrics supplied alongside
        # the rows are not authoritative and may belong to a different sample.
        status = research.get('status')
        if not isinstance(status, str) or not status or bool(bars) != (status == 'stored_history'):
            raise ValueError('invalid research observation status')
        now = datetime.now(ZoneInfo('Asia/Kolkata'))
        prior = None
        for row in bars:
            try:
                day = date.fromisoformat(row['day'])
                fetched = datetime.fromisoformat(row['fetched_at'])
                if (day.isoformat() != row['day'] or day >= now.date()
                        or prior is not None and day <= prior
                        or fetched.utcoffset() is None or fetched > now
                        or fetched.astimezone(now.tzinfo).date() < day):
                    raise ValueError('invalid research chronology')
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
                raise ValueError('invalid research chronology') from exc
            prior = day
        # Reuse the canonical shared exact-sample scheduler, the same latest
        # MAX_BARS slice as the instrument read. Longer replay/regime histories
        # retain their original bounds and are validated by their own engines.
        metrics = prepared_daily_metrics(bars[-MAX_BARS:]) if bars else {}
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
            result['message'] = 'Stored history unavailable: '+status+'.'
        else:
            result['as_of'] = bars[-1]['day']
            result['fetched_at'] = bars[-1]['fetched_at']
            result['message'] = 'Historical observations only. No forecast or recommendation.'
            fields = (('atr14','ATR 14'),('return_volatility20_pct','20-return volatility %'),
                      ('sample_max_drawdown_pct','Sample max drawdown %')) if task == 'risk' else (
                      ('latest_close','Stored close'),('sma20','SMA 20'),('sma50','SMA 50'),('rsi14','RSI 14'),
                      ('change_20_observations_pct','20-observation return %'))
            result['evidence'] = [{'label':label,'value':metrics.get(key)} for key,label in fields]
            result['limitations'] = ['Corporate actions and session coverage unverified',
                                     'Broker mapping and live quotes unverified',
                                     'Deterministic result. No model output or execution authority']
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
