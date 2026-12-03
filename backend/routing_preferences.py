"""Validate stored desk routing preferences; no feed or order activation."""
from uuid import UUID

FIELDS = {'data_mode', 'data_account_id', 'backup_account_id', 'execution_account_id', 'revision'}


def parse(body):
    if not isinstance(body, dict) or set(body) != FIELDS:
        raise ValueError('invalid routing fields')
    mode = body['data_mode']
    if mode not in ('own', 'central_groww'):
        raise ValueError('invalid data mode')
    revision = body['revision']
    if type(revision) is not int or not 0 <= revision < 2147483647:
        raise ValueError('invalid revision')

    def account(name):
        value = body[name]
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError('invalid account')
        return UUID(value)

    primary, backup, execution = (account(k) for k in
        ('data_account_id', 'backup_account_id', 'execution_account_id'))
    if (mode == 'own') != (primary is not None):
        raise ValueError('invalid primary source')
    if primary is not None and primary == backup:
        raise ValueError('duplicate source')
    if execution is None:
        raise ValueError('execution account required')
    return dict(data_mode=mode, data_account_id=primary, backup_account_id=backup,
                execution_account_id=execution, revision=revision)


def public(row):
    result = dict(row) if row is not None else dict(data_mode='own', data_account_id=None,
        backup_account_id=None, execution_account_id=None, revision=0)
    for k in ('data_account_id', 'backup_account_id', 'execution_account_id'):
        result[k] = str(result[k]) if result[k] is not None else None
    return {**result, 'central_provider': 'groww' if result['data_mode'] == 'central_groww' else None,
            'central_feed_enabled': False, 'routing_active': False, 'live_orders_enabled': False}


OVERRIDE_FIELDS={'data_account_id','backup_account_id','execution_account_id'}

def resolve_probe_route(saved, revision, override=None):
    """One read-only run preflight; does not write or activate a route."""
    if saved is None or saved["revision"]!=revision:
        raise ValueError("stale_or_missing")
    if override is None:
        return dict(saved)
    if not isinstance(override,dict) or set(override)!=OVERRIDE_FIELDS:
        raise ValueError("invalid_route_override")
    return parse({**override,"data_mode":"own","revision":revision})
