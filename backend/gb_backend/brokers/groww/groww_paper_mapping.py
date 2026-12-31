"""Resolve paper option identities from the existing parsed Groww catalog.
No provider/account routing, broker calls or execution permission.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re


def _decimal(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,6})?', value):
        raise ValueError('invalid_contract_number')
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError('invalid_contract_number') from None
    if number <= 0:
        raise ValueError('invalid_contract_number')
    return number


def _resolve_option_groups(catalog, *, exchange, spot_symbol, spot_token, as_of, min_dte=0):
    """Caller explicitly supplies the exact CASH index identity, never a guessed alias.

    Catalog must come from groww_instruments.parse; freshness is not established.
    Group eligible listed expiries with matching underlying symbol AND token.
    """
    if exchange not in ('NSE', 'BSE') or not isinstance(spot_symbol, str) or not spot_symbol or not isinstance(spot_token, str) or not re.fullmatch(r'[0-9]{1,20}', spot_token):
        raise ValueError('invalid_underlying_identity')
    if type(as_of) is not date or type(min_dte) is not int or not 0 <= min_dte <= 365:
        raise ValueError('invalid_expiry_window')
    spots = [r for r in catalog.values() if (r['exchange'], r['segment'], r['exchange_token']) == (exchange, 'CASH', spot_token)]
    if len(spots) != 1 or spots[0]['trading_symbol'] != spot_symbol or spots[0]['instrument_type'] != 'INDEX':
        raise ValueError('unverified_spot_identity')
    eligible = {}
    for row in catalog.values():
        if row['exchange'] != exchange or row['segment'] != 'FNO' or row['instrument_type'] not in ('CE','PE'):
            continue
        symbol_match = row.get('underlying_symbol_raw') == spot_symbol
        token_match = row.get('underlying_exchange_token_raw') == spot_token
        if not (symbol_match or token_match):
            continue
        if not (symbol_match and token_match):
            raise ValueError('conflicting_underlying_identity')
        raw_expiry = row.get('expiry_date_raw', '')
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw_expiry):
            raise ValueError('invalid_expiry')
        expiry = date.fromisoformat(raw_expiry)
        if (expiry-as_of).days < min_dte:
            continue
        strike = _decimal(row.get('strike_price_raw'))
        lot = _decimal(row.get('lot_size_raw'))
        tick = _decimal(row.get('tick_size_raw'))
        if lot != lot.to_integral_value() or lot > 10**7:
            raise ValueError('invalid_lot_size')
        key = (expiry, row['instrument_type'], strike)
        if key in eligible:
            raise ValueError('ambiguous_option_identity')
        eligible[key] = {'groww_symbol':row['groww_symbol'], 'exchange_token':row['exchange_token'],
                         'expiry':expiry.isoformat(), 'option_type':row['instrument_type'],
                         'strike':format(strike,'f'), 'lot_size':int(lot), 'tick_size':format(tick,'f')}
    if not eligible:
        raise ValueError('no_eligible_options')
    groups = {}
    for k in sorted(eligible):
        groups.setdefault(k[0], []).append(eligible[k])
    return spots[0]['groww_symbol'], groups


def resolve_options(catalog, *, exchange, spot_symbol, spot_token, as_of, min_dte=0,
                    expiry_count=1, selected_expiries=()):
    """Resolve near/next plus at most two explicit selected dates without guessing.

    One remains the default for all existing callers. Two is an explicit
    opt-in for a future calendar/diagonal paper basket. A missing or
    incomplete second expiry must not silently become a same-expiry basket.
    Explicit selected dates are Paper-only opt-in; absent dates are errors.
    """
    if type(expiry_count) is not int or expiry_count not in (1, 2):
        raise ValueError('invalid_expiry_count')
    spot, groups = _resolve_option_groups(catalog, exchange=exchange, spot_symbol=spot_symbol,
                                         spot_token=spot_token, as_of=as_of, min_dte=min_dte)
    selected = sorted(groups)[:expiry_count]
    if len(selected) != expiry_count:
        raise ValueError('insufficient_listed_expiries')
    if not isinstance(selected_expiries,(tuple,list)) or len(selected_expiries)>2:
        raise ValueError('invalid_selected_expiries')
    explicit=[]
    for raw in selected_expiries:
        if not isinstance(raw,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw):
            raise ValueError('invalid_selected_expiry')
        expiry=date.fromisoformat(raw)
        if expiry not in groups:raise ValueError('selected_expiry_unavailable')
        explicit.append(expiry)
    if len(set(explicit))!=len(explicit):raise ValueError('duplicate_selected_expiry')
    selected=sorted(set(selected+explicit))
    options = []
    for expiry in selected:
        group = groups[expiry]
        if {x['option_type'] for x in group} != {'CE','PE'}:
            raise ValueError('incomplete_option_sides')
        options.extend(group)
    result = {'spot_groww_symbol':spot, 'expiry':selected[0].isoformat(),
              'options':options, 'master_date_verified':False, 'execution_eligible':False}
    if len(selected)>1:
        result['expiries'] = [expiry.isoformat() for expiry in selected]
    return result


def current_expiry_choices(catalog, *, exchange, spot_symbol, spot_token, now):
    """Catalog-listed expiries, nominal IST close; no live quotes or authorization."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('timezone_required')
    local = now.astimezone(timezone(timedelta(hours=5, minutes=30)))
    as_of = local.date()
    if (local.hour, local.minute) >= (15, 30):
        as_of += timedelta(days=1)
    _, groups = _resolve_option_groups(catalog, exchange=exchange, spot_symbol=spot_symbol,
                                        spot_token=spot_token, as_of=as_of)
    if {x['option_type'] for x in groups[min(groups)]} != {'CE','PE'}:
        raise ValueError('incomplete_option_sides')
    dates = [e.isoformat() for e, options in groups.items()
             if {x['option_type'] for x in options} == {'CE','PE'}]
    return {'expiries':dates, 'default_expiry':dates[0], 'as_of_ist':local.isoformat(),
            'source':'groww_public_csv', 'master_date_verified':False,
            'exchange_calendar_verified':False, 'execution_eligible':False}
