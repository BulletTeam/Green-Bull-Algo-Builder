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
        if self.provider not in ('kotak','groww','upstox') or self.segment not in ('nse_cm','nse_fo','bse_cm','bse_fo'):
            raise ValueError('invalid source provider or segment')
        if not isinstance(self.revision,str) or not re.fullmatch('[a-f0-9]{64}',self.revision):
            raise ValueError('invalid source revision')
        if not isinstance(self.token,str):
            raise ValueError('invalid source token')
        if self.provider=='upstox':
            prefix={'nse_cm':('NSE_EQ','NSE_INDEX'),'nse_fo':('NSE_FO',),
                    'bse_cm':('BSE_EQ','BSE_INDEX'),'bse_fo':('BSE_FO',)}[self.segment]
            parts=self.token.split('|')
            if (len(self.token)>64 or len(parts)!=2 or parts[0] not in prefix or
                    not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._&-]*',parts[1])):
                raise ValueError('invalid Upstox mapped instrument key')
        elif not re.fullmatch('[0-9]{1,20}',self.token):
            raise ValueError('invalid source token')


def select_observation(registry, primary, backup, max_age_ms=500):
    """Trusted caller supplies independently verified equivalent instrument mapping.

    Selection uses local receipt age only, never an exchange freshness guarantee.
    No credentials are fetched here, and no connection is started or switched.
    """
    return select_sources(registry,(primary,) if backup is None else (primary,backup),max_age_ms)


def _mapped_sources(sources):
    if not isinstance(sources,(tuple,list)) or not 1<=len(sources)<=64 or any(not isinstance(s,Source) for s in sources):
        raise ValueError('invalid source')
    first=sources[0]
    if (any(s.owner!=first.owner or s.segment!=first.segment for s in sources) or
            len({s.account for s in sources})!=len(sources)):
        raise ValueError('invalid backup scope')
    return tuple(sources)


def select_sources(registry,sources,max_age_ms=500):
    """Read only from separately authorized, already subscribed exact mappings."""
    from dedicated_feed_worker import FeedKey
    sources=_mapped_sources(sources)
    if type(max_age_ms) is not int or not 1<=max_age_ms<=60000:
        raise ValueError('invalid age limit')
    for index,source in enumerate(sources):
        role='primary' if index==0 else 'backup'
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


def allocate_subscriptions(owner, mappings, capacities, *, priority=()):
    """Compute one primary assignment per verified canonical instrument.

    capacities are measured/authorized account-level slots for the selected
    feed mode, not advertised broker maxima. Missing or offline accounts get
    no slots. Call again with updated capacities to reassign after a failure.
    Mapping order is caller preference; a bounded augmenting search preserves
    already covered high-priority instruments while maximizing coverage.
    This is a plan, not a subscription, credential or execution authorization.
    """
    from dedicated_feed_worker import FeedKey
    if not isinstance(owner,UUID) or not isinstance(mappings,dict) or len(mappings)>10000:
        raise ValueError('invalid instrument mapping')
    if not isinstance(capacities,dict) or len(capacities)>64:
        raise ValueError('invalid capacity map')
    for key,n in capacities.items():
        if not isinstance(key,FeedKey) or key.owner!=owner or type(n) is not int or not 0<=n<=10000:
            raise ValueError('invalid account capacity')
    if len({key.account for key in capacities})!=len(capacities):
        raise ValueError('ambiguous account capacity')
    if not isinstance(priority,(tuple,list,set,frozenset)) or any(not isinstance(i,UUID) or i not in mappings for i in priority):
        raise ValueError('invalid priority instruments')
    revisions={}; native={}; options={}
    for instrument,sources in mappings.items():
        if not isinstance(instrument,UUID):raise ValueError('invalid canonical instrument')
        if sources==() or sources==[]:
            options[instrument]=()
            continue
        choices=[]
        for source in _mapped_sources(sources):
            if source.owner!=owner:raise ValueError('invalid mapping owner')
            key=FeedKey(owner,source.account,source.provider)
            account=source.account
            identity=(key,source.revision)
            if account in revisions and revisions[account]!=identity:
                raise ValueError('mixed account identity or credential revision')
            revisions[account]=identity
            token=(key,source.segment,source.token)
            if token in native and native[token]!=instrument:
                raise ValueError('ambiguous native instrument mapping')
            native[token]=instrument
            if capacities.get(key,0):choices.append((key,source))
        options[instrument]=tuple(choices)
    used={key:{} for key in capacities}
    assignments={}
    def move(instrument,seen):
        for key,source in options[instrument]:
            if key in seen:continue
            seen.add(key)
            if len(used[key])>=capacities[key]:
                # Relocate an already assigned instrument only if a free slot
                # is reachable. Never discard its coverage to admit another.
                for old in tuple(used[key]):
                    if move(old,seen):
                        break
                else:continue
            old=assignments.get(instrument)
            if old is not None:
                old_key=FeedKey(owner,old.account,old.provider)
                del used[old_key][instrument]
            used[key][instrument]=source
            assignments[instrument]=source
            return True
        return False
    important=set(priority)
    for instrument in sorted(options,key=lambda i:(i not in important,len(options[i]),str(i))):
        move(instrument,set())
    return dict(assignments=assignments,
                unassigned=tuple(sorted(set(mappings)-set(assignments),key=str)),
                usage={key:len(rows) for key,rows in used.items()},
                coverage_verified=False,execution_eligible=False)
