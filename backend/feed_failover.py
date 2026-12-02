"""Read-only primary/backup selector for explicitly mapped same-owner feeds."""
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Source:
    owner: UUID
    account: UUID
    provider: str
    revision: str
    segment: str
    token: str


def select_observation(registry, primary, backup, max_age_ms=500):
    """Trusted caller supplies independently verified equivalent instrument mapping.

    Selection uses local receipt age only, never an exchange freshness guarantee.
    No credentials are fetched here, and no connection is started or switched.
    """
    from dedicated_feed_worker import FeedKey
    if not isinstance(primary, Source) or (backup is not None and not isinstance(backup, Source)):
        raise ValueError('invalid source')
    if backup is not None and (primary.owner != backup.owner or primary == backup):
        raise ValueError('invalid backup scope')
    for role, source in (('primary',primary), ('backup',backup)):
        if source is None:
            continue
        key = FeedKey(source.owner, source.account, source.provider)
        # Revision mismatch deliberately propagates rather than bypassing revocation.
        row = registry.latest(key, source.revision, source.segment, source.token, max_age_ms)
        if row is not None and row.get('execution_eligible') is False:
            return {'role':role, 'provider':source.provider, 'tick':row,
                    'continuity_verified':False, 'execution_eligible':False}
    return {'role':'unavailable', 'tick':None, 'continuity_verified':False,
            'execution_eligible':False}
