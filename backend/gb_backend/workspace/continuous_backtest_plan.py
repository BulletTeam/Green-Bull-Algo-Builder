"""Internal authenticated saved-revision admission for continuous history.

Not a web endpoint. The archive resolver must supply an immutable contract
candidate catalog from reviewed evidence, not a browser-provided series list.
A plan proves only those exact inputs and is never replay/trading permission.
"""
from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import sys

from ..database.continuous_history_plan import (
    ContinuousHistoryPlan, ExactSeries, HISTORY_PAGE_DAYS, HistoryGap, _anniversary, _is_hash,
)
from ..database.private_history_evidence import seal_private_archive
from ..database.private_upstox_backtest import route
from ..database.reference_plans import digest
from ..strategy.revision_review import owned_revision
from desk_auth import Denied

_PRIVATE_SOURCES={"private_upstox":"private_provider_exact","private_legacy":"private_legacy_sqlite_paise"}


@dataclass(frozen=True)
class ReviewedContractCatalog:
    """Trusted archive snapshot description; no completeness claim."""
    digest: str
    instrument: str
    family: str
    expiry_catalog: tuple[date,...]
    candidates: tuple[tuple[date,tuple[ExactSeries,...]],...]


@dataclass(frozen=True)
class SavedHistoryPlan:
    strategy_id: str
    revision: str
    instrument: str
    archive_source: str
    evidence: ContinuousHistoryPlan
    plan_digest: str

    def pages(self):
        """Iterate immutable descriptors only, never raw candles or sub-runs."""
        size=HISTORY_PAGE_DAYS
        for i in range(0,len(self.evidence.sessions),size):
            yield self.evidence.sessions[i:i+size]


def _settings(saved):
    from ..execution.pg_order_lifecycle import _normalized_review_settings
    builder=str(Path(__file__).resolve().parents[3]/"builder")
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder as engine
    return _normalized_review_settings(engine,saved["settings"])


def _schedule(normalized,enabled,catalog,first,last,today):
    g=normalized["general"]
    if not enabled or not 1<=g["max_trades"]<=100:
        raise ValueError("invalid saved strategy for historical evidence")
    if ((g["from"] and first<date.fromisoformat(g["from"])) or
            (g["to"] and last>date.fromisoformat(g["to"]))):
        raise ValueError("requested history outside saved strategy date bounds")
    legs=[leg for case in enabled for leg in case["legs"]]
    if not legs or any(leg["exp"] not in ("near","next") or leg["opt"] not in ("CE","PE") for leg in legs):
        raise ValueError("unsupported saved option scope")
    # Derive required sides by the existing near/next expiry role. Keep every
    # candidate strike for a required side, not an invented fixed ATM strike.
    rights={role:{leg["opt"] for leg in legs if leg["exp"]==role} for role in ("near","next")}
    expiries=catalog.expiry_catalog
    if (type(expiries) is not tuple or not 1<=len(expiries)<=2000 or
            any(type(day) is not date or day>=today for day in expiries) or
            tuple(sorted(set(expiries)))!=expiries):
        raise ValueError("invalid reviewed expiry catalog")
    if type(catalog.candidates) is not tuple or len(catalog.candidates)>(last-first).days+1:
        raise ValueError("invalid reviewed contract catalog")
    scope={}
    for day,values in catalog.candidates:
        if (type(day) is not date or not first<=day<=last or day in scope or type(values) is not tuple
                or len(values)>256 or not all(type(v) is ExactSeries and _is_hash(v.identity) and
                           type(v.expiry) is date and v.expiry in expiries and v.right in ("CE","PE")
                           for v in values)):
            raise ValueError("invalid reviewed contract candidate")
        k=bisect_left(expiries,day+timedelta(days=g["min_dte"]))
        if k>=len(expiries):raise HistoryGap(day,"saved strategy expiry unavailable")
        near=expiries[k]
        if (near-day).days>g["max_dte"]:
            raise HistoryGap(day,"saved strategy expiry outside retained DTE")
        if rights["next"] and k+1==len(expiries):
            raise HistoryGap(day,"saved strategy next expiry unavailable")
        # Preserve near evidence even if all legs formally select next: existing
        # replay builds its primary expiry grid from retained option series.
        near_rights=rights["near"] or rights["next"]
        required={(near,right) for right in near_rights}
        if rights["next"]:required|={(expiries[k+1],right) for right in rights["next"]}
        retained=tuple(sorted((v for v in values if (v.expiry,v.right) in required),key=lambda v:v.identity))
        if {(v.expiry,v.right) for v in retained}!=required:
            raise HistoryGap(day,"saved strategy expiry or option side lacks candidate evidence")
        scope[day]=retained
    return scope


def plan_saved_private_history(workspace,token,reader,workspaces,strategy_id,revision,
                               source,first,last,today,*,catalog_resolver):
    """Recheck the same authenticated revision and route before returning proof."""
    if type(source) is not str or source not in _PRIVATE_SOURCES:
        # Shared historical source still uses the existing production path.
        raise ValueError("continuous private proof requires an explicit private archive source")
    if (any(type(d) is not date for d in (first,last,today)) or not date(1990,1,1)<=first<=last<today
            or first.year>9994 or last>=_anniversary(first)):
        raise ValueError("invalid completed history window")
    family=_PRIVATE_SOURCES[source]
    with workspace(token) as (c,owner):
        saved=owned_revision(c,owner,strategy_id,revision)
        binding=route(c,owner)
        if binding is None:raise Denied("private_upstox_account_unavailable")
    normalized,enabled=_settings(saved)
    catalog=catalog_resolver(owner,binding,saved["instrument"],family,first,last)
    if (type(catalog) is not ReviewedContractCatalog or not _is_hash(catalog.digest) or
            catalog.instrument!=saved["instrument"] or catalog.family!=family):
        raise ValueError("private catalog evidence unavailable")
    schedule=_schedule(normalized,enabled,catalog,first,last,today)
    proof=seal_private_archive(reader,workspaces,owner,*binding,saved["instrument"],
                               schedule,first,last,today,family=family)
    with workspace(token) as (c,principal):
        if principal!=owner:raise Denied("not_found")
        owned_revision(c,owner,strategy_id,revision)
        if route(c,owner)!=binding:raise Denied("archive_coverage_changed")
    pin=digest(dict(version=1,owner=str(owner),account=str(binding[0]),route_revision=binding[1],
                    strategy=strategy_id,revision=revision,source=source,catalog=catalog.digest,
                    evidence=proof.evidence_digest))
    return SavedHistoryPlan(strategy_id,revision,saved["instrument"],source,proof,pin)
