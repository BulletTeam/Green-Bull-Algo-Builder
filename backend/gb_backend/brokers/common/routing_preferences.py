"""Validate stored desk routing preferences; no feed or order activation."""
from collections.abc import Mapping
from dataclasses import dataclass, asdict
from hashlib import sha256
import json
import re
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
    result = {key:row[key] for key in sorted(FIELDS)} if row is not None else dict(data_mode='own', data_account_id=None,
        backup_account_id=None, execution_account_id=None, revision=0)
    for k in ('data_account_id', 'backup_account_id', 'execution_account_id'):
        result[k] = str(result[k]) if result[k] is not None else None
    return {**result, 'central_provider': 'groww' if result['data_mode'] == 'central_groww' else None,
            'central_feed_enabled': False, 'routing_active': False, 'live_orders_enabled': False}


OVERRIDE_FIELDS={'data_account_id','backup_account_id','execution_account_id'}

def resolve_probe_route(saved, revision, override=None):
    """One read-only run preflight; does not write or activate a route."""
    if type(revision) is not int or saved is None or type(saved.get("revision")) is not int or saved["revision"]!=revision:
        raise ValueError("stale_or_missing")
    fields = {key: saved[key] for key in FIELDS if key in saved}
    validated = parse({key: str(value) if isinstance(value, UUID) else value
                       for key, value in fields.items()})
    if override is None:
        return validated
    if not isinstance(override,dict) or set(override)!=OVERRIDE_FIELDS:
        raise ValueError("invalid_route_override")
    return parse({**override,"data_mode":"own","revision":revision})


@dataclass(frozen=True, slots=True)
class PinnedRunRoute:
    owner: UUID
    run: UUID
    strategy: UUID
    strategy_revision: str
    mode: str
    revision: int
    scope: str
    role: str
    data_account: UUID
    data_provider: str
    backup_account: UUID | None
    backup_provider: str | None
    execution_account: UUID
    execution_provider: str

    @property
    def source_account(self):
        return self.data_account if self.role=="primary" else self.backup_account

    def describe(self):
        fields={key:str(value) if isinstance(value,UUID) else value for key,value in asdict(self).items()}
        return dict(**fields,routing_active=False,live_orders_enabled=False)

    @property
    def digest(self):
        return sha256(json.dumps(self.describe(),sort_keys=True,separators=(",",":")).encode()).hexdigest()


def pin_run_route(*,owner,run,mode,strategy,strategy_revision,saved,revision,role,
                  owned_accounts,override=None,expected_source=None):
    """Freeze an owner-verified route. A binding is never a dispatch permit."""
    if (not all(isinstance(x,UUID) and x.int for x in (owner,run,strategy))
            or mode not in ("paper","live") or role not in ("primary","backup")
            or not isinstance(strategy_revision,str) or not re.fullmatch("[0-9a-f]{64}",strategy_revision)
            or not isinstance(owned_accounts,Mapping)):
        raise ValueError("invalid run route identity")
    selected=resolve_probe_route(saved,revision,override)
    if selected["data_mode"]!="own" or revision<1:
        raise ValueError("private saved route required")
    primary,backup,execution=(selected[k] for k in ("data_account_id","backup_account_id","execution_account_id"))
    accounts=(primary,backup,execution)
    providers=tuple(owned_accounts.get(account) if account is not None else None for account in accounts)
    if any(account is not None and (not isinstance(provider,str) or not re.fullmatch("[a-z][a-z0-9_]{0,39}",provider))
           for account,provider in zip(accounts,providers)):
        raise ValueError("unverified route account")
    source=primary if role=="primary" else backup
    if source is None or (expected_source is not None and source!=expected_source):
        raise ValueError("selected route source mismatch")
    return PinnedRunRoute(owner,run,strategy,strategy_revision,mode,revision,
                          "temporary_override" if override is not None else "saved_default",
                          role,primary,providers[0],backup,providers[1],execution,providers[2])
