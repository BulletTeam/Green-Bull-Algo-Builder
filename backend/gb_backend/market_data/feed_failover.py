"""Read-only primary/backup selector for explicitly mapped same-owner feeds."""
from dataclasses import dataclass
from uuid import UUID
import math
import re


@dataclass(frozen=True)
class Source:
    owner: UUID
    account: UUID
    provider: str
    revision: str
    segment: str
    token: str

    def __post_init__(self):
        if not isinstance(self.owner,UUID) or not isinstance(self.account,UUID):
            raise ValueError('invalid source identity')
        if self.provider not in ('kotak','groww') or self.segment not in ('nse_cm','nse_fo','bse_cm','bse_fo'):
            raise ValueError('invalid source provider or segment')
        if not isinstance(self.revision,str) or not re.fullmatch('[a-f0-9]{64}',self.revision):
            raise ValueError('invalid source revision')
        if not isinstance(self.token,str) or not re.fullmatch('[0-9]{1,20}',self.token):
            raise ValueError('invalid source token')


def select_observation(registry, primary, backup, max_age_ms=500):
    """Trusted caller supplies independently verified equivalent instrument mapping.

    Selection uses local receipt age only, never an exchange freshness guarantee.
    No credentials are fetched here, and no connection is started or switched.
    """
    from dedicated_feed_worker import FeedKey
    if not isinstance(primary, Source) or (backup is not None and not isinstance(backup, Source)):
        raise ValueError('invalid source')
    if type(max_age_ms) is not int or not 1<=max_age_ms<=60000:
        raise ValueError('invalid age limit')
    if backup is not None and (primary.owner != backup.owner or primary.account==backup.account or primary.segment!=backup.segment):
        raise ValueError('invalid backup scope')
    for role, source in (('primary',primary), ('backup',backup)):
        if source is None:
            continue
        key = FeedKey(source.owner, source.account, source.provider)
        # Revision mismatch deliberately propagates rather than bypassing revocation.
        row = registry.latest(key, source.revision, source.segment, source.token, max_age_ms)
        if row is not None:
            age=row.get('local_receipt_age_ms') if isinstance(row,dict) else None
            generation=row.get('feed_generation') if isinstance(row,dict) else None
            if (not isinstance(row,dict) or row.get('execution_eligible') is not False
                    or row.get('segment')!=source.segment or row.get('token')!=source.token
                    or type(age) not in (int,float) or not math.isfinite(age) or not 0<=age<=max_age_ms
                    or type(generation) is not int or generation<1):
                raise ValueError('invalid observation provenance')
            return {'role':role, 'provider':source.provider, 'tick':row,
                    'continuity_verified':False, 'execution_eligible':False}
    return {'role':'unavailable', 'tick':None, 'continuity_verified':False,
            'execution_eligible':False}
