"""Read-only selected-provider paper data readiness, never a trade decision."""
from decimal import Decimal
from datetime import datetime, timedelta


def selected_source(route, requested, role="primary"):
    if role not in ("primary","backup"):
        raise ValueError("invalid_source_role")
    field="data_account_id" if role=="primary" else "backup_account_id"
    if route is None or route['data_mode'] != 'own' or requested is None or route.get(field) != requested:
        raise ValueError('select_own_data_account_first')
    return requested


def sample_groww(catalog, *, exchange, spot_symbol, spot_token, now, min_dte, read, resolve, bounds):
    start, end = bounds(now)
    mapping = resolve(catalog, exchange=exchange, spot_symbol=spot_symbol, spot_token=spot_token,
                      as_of=start.date(), min_dte=min_dte)
    spot = read(exchange, 'CASH', mapping['spot_groww_symbol'])
    latest = (end - datetime(1970,1,1)) // timedelta(minutes=1) - 1

    def valid(sample):
        rows = sample['rows']
        return bool(rows and rows[-1][0] == latest and sample['missing_minutes'] == 0)

    result = {'provider':'groww', 'mode':'read_only_paper_probe', 'spot_ready':valid(spot),
              'option_ready':False, 'paper_ready':False, 'execution_eligible':False,
              'live_orders_enabled':False, 'expiry':mapping['expiry'], 'options':[]}
    if not result['spot_ready']:
        return result
    price = Decimal(str(spot['rows'][-1][4]))
    options = mapping['options']
    calls = {Decimal(o['strike']):o for o in options if o['option_type']=='CE'}
    puts = {Decimal(o['strike']):o for o in options if o['option_type']=='PE'}
    common = calls.keys() & puts.keys()
    if not common:
        return result
    strike = min(common, key=lambda s:(abs(s-price),s))
    for contract in (calls[strike],puts[strike]):
        candles = read(exchange,'FNO',contract['groww_symbol'])
        result['options'].append({**contract,'ready':valid(candles),'missing_minutes':candles['missing_minutes']})
    result['option_ready'] = all(o['ready'] for o in result['options'])
    # This is one historical snapshot, never approval to start a strategy.
    return result
