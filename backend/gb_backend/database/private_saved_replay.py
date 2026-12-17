"""Server-internal authenticated saved-revision replay, not an HTTP endpoint.

An independently reviewed contract-universe and session-clock attestation
must be supplied by the server's resolver. Neither a browser dictionary,
segment hours alone, nor a private row's existence is that attestation.
No resolver is configured by this module; existing routes remain unchanged.
"""
from bisect import bisect_left
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
import json
from time import monotonic
from uuid import UUID

from sqlalchemy import text

from . import continuous_replay_input as replay
from .builder_history import engine_count
from .derivative_plans import IST, epoch_bounds
from .market_inspector import INDEX_SEGMENTS, calendar_rows
from .private_upstox_archive import minute_batch, selected_account
from .private_upstox_backtest import route
from .private_replay_result import seal_private_result
from .reference_plans import digest, hash_text
from ..market_data.chart_sessions import reviewed_calendar_day
from ..strategy.revision_review import owned_revision
from desk_auth import Denied


_PAGE = text("""SELECT b.owner_id,b.account_id,b.instrument,b.kind,b.series_key,b.trade_day,b.digest,b.payload
    FROM jsonb_to_recordset(CAST(:requested AS jsonb)) AS want(trade_day date,kind text,series_key text)
    JOIN gb_private.upstox_minute_batches b USING(trade_day,kind,series_key)
    WHERE b.owner_id=:owner AND b.account_id=:account AND b.instrument=:instrument
      AND (b.kind='spot' OR (b.kind='expired_option'
            AND b.payload->'identity'->'metadata'->>'selection'=:option_family))
    ORDER BY b.trade_day,b.kind,b.series_key LIMIT :cap""")
OPTION_FAMILIES = frozenset(("private_provider_exact", "private_legacy_sqlite_paise"))
_MAX_SECONDS = 900
_MAX_CONTRACTS_PER_DAY = 32
_MAX_LISTED_EXPIRIES_PER_DAY = 128


@dataclass(frozen=True)
class ContractWindow:
    series_id: str
    spans: tuple
    exact_clock_sha256: str  # contract+date-specific reviewed session artifact
    batch_sha256: str


@dataclass(frozen=True)
class AttestedDay:
    day: date
    spot_calendar_sha256: str
    option_segment_sha256: str
    spot_spans: tuple
    spot_batch_sha256: str | None
    options: tuple[ContractWindow, ...]
    listed_expiries: tuple[date, ...]  # complete point-in-time listing, independent of candles
    listing_sha256: str | None  # day-specific listing evidence, including a reviewed empty list


@dataclass(frozen=True)
class Attestation:
    owner: UUID
    account: UUID
    route_revision: int
    strategy_id: str
    revision_hash: str
    instrument: str
    first: date
    last: date
    catalog_sha256: str  # independently reviewed exact point-in-time strategy contract universe
    contracts: tuple[replay.Contract, ...]
    days: tuple[AttestedDay, ...]
    option_family: str = "private_provider_exact"


def _binding(c, owner):
    routed=route(c,owner)
    if routed is None:
        raise Denied("private_upstox_account_unavailable")
    account,rev=routed
    state=selected_account(c,owner,account)
    if state is None or state[0]!=rev or state[1] is None:
        raise Denied("archive_coverage_changed")
    return (account,rev,state[1])


def _window(first,last,today):
    if (type(first) is not date or type(last) is not date or type(today) is not date
            or not date(1990,1,1)<=first<=last<today or (last-first).days>=1827):
        raise replay.ReplayInputError("invalid completed historical window")


def _manifest(attest, owner, saved, first, last, binding, today):
    a=attest
    if not isinstance(owner,UUID) or type(a) is not Attestation:
        raise Denied("exact_backtest_attestation_unavailable")
    if (a.owner,a.account,a.route_revision,a.strategy_id,a.revision_hash,a.instrument,a.first,a.last)!=(
            owner,binding[0],binding[1],saved["strategy_id"],saved["snapshot_hash"],saved["instrument"],first,last):
        raise Denied("archive_coverage_changed")
    if type(a.days) is not tuple or len(a.days)!=(last-first).days+1 or type(a.contracts) is not tuple:
        raise Denied("exact_backtest_attestation_unavailable")
    if type(a.option_family) is not str or a.option_family not in OPTION_FAMILIES:
        raise Denied("exact_backtest_attestation_unavailable")
    hash_text(a.catalog_sha256)
    contracts={c.series_id:c for c in a.contracts if type(c) is replay.Contract}
    if (len(contracts)!=len(a.contracts) or len(contracts)>replay.MAX_CONTRACTS
            or any(type(c.expiry) is not date or c.expiry>=today for c in contracts.values())):
        raise Denied("exact_backtest_attestation_unavailable")
    all_days={}
    calendar_inputs=[]
    claim=digest(dict(version=2,owner=str(owner),account=str(a.account),route=a.route_revision,
        credential_updated=binding[2].isoformat(),revision=a.revision_hash,strategy=a.strategy_id,
        instrument=a.instrument,first=first.isoformat(),last=last.isoformat(),catalog=a.catalog_sha256,
        option_family=a.option_family,
        contracts=[(c.series_id,c.expiry.isoformat(),c.right,str(c.strike),c.lot) for c in a.contracts]))
    for i,d in enumerate(a.days):
        day=first+timedelta(days=i)
        if (type(d) is not AttestedDay or d.day!=day or type(d.options) is not tuple
                or len(d.options)>_MAX_CONTRACTS_PER_DAY or type(d.listed_expiries) is not tuple
                or len(d.listed_expiries)>_MAX_LISTED_EXPIRIES_PER_DAY
                or not all(type(exp) is date and day<=exp for exp in d.listed_expiries)
                or d.listed_expiries!=tuple(sorted(set(d.listed_expiries)))):
            raise Denied("exact_backtest_attestation_unavailable")
        hash_text(d.spot_calendar_sha256)
        hash_text(d.option_segment_sha256)
        replay._count(day,d.spot_spans)
        if d.spot_spans:
            hash_text(d.spot_batch_sha256)
            hash_text(d.listing_sha256)
            if d.listing_sha256 in (d.spot_calendar_sha256,d.option_segment_sha256):
                raise Denied("exact_backtest_attestation_unavailable")
        elif d.options or d.spot_batch_sha256 is not None or d.listed_expiries or d.listing_sha256 is not None:
            raise Denied("exact_backtest_attestation_unavailable")
        options={}
        for o in d.options:
            if (type(o) is not ContractWindow or o.series_id in options or o.series_id not in contracts
                    or contracts[o.series_id].expiry not in d.listed_expiries
                    or o.exact_clock_sha256==d.option_segment_sha256):
                raise Denied("exact_contract_session_unavailable")
            hash_text(o.exact_clock_sha256)
            hash_text(o.batch_sha256)
            if not replay._count(day,o.spans):
                raise Denied("exact_contract_session_unavailable")
            options[o.series_id]=o
        all_days[day]=(d,options)
        calendar_inputs.append(replay.Session(day,d.spot_spans,tuple((sid,p.spans) for sid,p in options.items()),
                                              reviewed_spot_only=bool(d.spot_spans and not options)))
        claim=digest(dict(previous=claim,day=day.isoformat(),s_calendar=d.spot_calendar_sha256,
            d_calendar=d.option_segment_sha256,spot=d.spot_batch_sha256,spot_spans=d.spot_spans,
            listing=d.listing_sha256,listed_expiries=[exp.isoformat() for exp in d.listed_expiries],
            options=[(sid,p.spans,p.exact_clock_sha256,p.batch_sha256) for sid,p in sorted(options.items())]))
    return contracts,all_days,tuple(calendar_inputs),claim


def _calendar(reader, symbol, first, last, days):
    segment=INDEX_SEGMENTS.get(symbol)
    if getattr(reader,"service",None)!="reader" or segment is None:
        raise Denied("market_service_unavailable")
    with reader.transaction() as c:
        rows=calendar_rows(c,first.isoformat(),last.isoformat())
    for day,(d,options) in days.items():
        eq=reviewed_calendar_day(rows,segment,day.isoformat())
        fo=reviewed_calendar_day(rows,segment.replace("_EQ","_FNO"),day.isoformat())
        status="open" if d.spot_spans else "closed"
        if (eq["status"]!=status or fo["status"]!=status or eq["evidence_digest"]!=d.spot_calendar_sha256
                or fo["evidence_digest"]!=d.option_segment_sha256
                or tuple(map(tuple,eq["spans"]))!=d.spot_spans):
            raise Denied("archive_coverage_changed")
        if options:
            outer={i for a,b in fo["spans"] for i in range(a,b)}
            for option in options.values():
                if any(i not in outer for a,b in option.spans for i in range(a,b)):
                    raise Denied("exact_contract_session_unavailable")


def _strategy_coverage(engine,saved,days,contracts):
    st=engine.norm_settings(saved["settings"],source_interval=1)
    g=st["general"]
    enabled=[c for c in st["cases"] if c["on"]]
    if (not enabled or not 1<=g["max_trades"]<=100 or
            any(c["trigger"]!="time" and not any(rule["on"] for rule in c["entry"]) for c in enabled)):
        raise Denied("invalid_strategy")
    # The canonical Builder still selects from the resident candle dataset.
    # Disallow any run where that selection differs from the reviewed listing.
    # In particular, absent bars do not turn the following expiry into "near".
    resident=sorted({c.expiry for c in contracts.values()})
    legs={(leg["exp"] if len(case["legs"])>1 else "near",leg["opt"])
          for case in enabled for leg in case["legs"]}
    need_iv=g["ivp_min"]>0 or g["ivp_max"]<100

    def candidate(expiries,day):
        i=bisect_left(expiries,day+timedelta(days=g["min_dte"]))
        near=expiries[i] if i<len(expiries) else None
        nxt=expiries[i+1] if i+1<len(expiries) else None
        return near,nxt

    def trades(near,day):
        return (day.weekday() in g["dows"] and near is not None
                and (near-day).days<=g["max_dte"]
                and not (near==day and g["skip_expiry_day"]))

    for day,(item,options) in days.items():
        if not item.spot_spans:
            continue
        near,nxt=candidate(item.listed_expiries,day)
        engine_near,engine_next=candidate(resident,day)
        have={(contracts[sid].expiry,contracts[sid].right) for sid in options}
        if trades(near,day):
            if any(((nxt if role=="next" else near),right) not in have for role,right in legs):
                raise replay.ReplayInputError(f"{day}: missing exact strategy expiry archive")
            if (near!=engine_near or (any(role=="next" for role,_ in legs) and nxt!=engine_next)):
                raise replay.ReplayInputError(f"{day}: Builder expiry selection differs from reviewed listing")
        elif trades(engine_near,day):
            raise replay.ReplayInputError(f"{day}: Builder expiry selection differs from reviewed listing")
        if need_iv and (near!=engine_near or (near is not None and
                          any((near,right) not in have for right in ("CE","PE")))):
            raise replay.ReplayInputError(f"{day}: missing exact IV lookback archive")


def _to_columns(engine, day, values, is_option):
    np=engine.np
    lo,_=epoch_bounds(day,day)
    base=(day.toordinal()-719163)*1440
    n=len(values)
    prices=tuple(np.fromiter((float(row[i]) for row in values),dtype="float64",count=n)
                 for i in (1,2,3,4))
    counts=tuple(np.fromiter((engine_count(row[i]) for row in values),dtype="float64",count=n)
                 for i in ((5,6) if is_option else (5,)))
    return (np.fromiter((base+(row[0]-lo)//60 for row in values),dtype="int64",count=n),*prices,*counts)


def _page(c,engine,owner,account,symbol,claim,wanted,days,contracts,today,option_family):
    needed={}
    for d in wanted:
        pinned,ops=days[d.day]
        needed[d.day,"spot",symbol]=(pinned.spot_spans,pinned.spot_calendar_sha256,pinned.spot_batch_sha256)
        for sid,w in ops.items():
            needed[d.day,"expired_option",sid]=(w.spans,pinned.option_segment_sha256,w.batch_sha256)
    params=dict(owner=owner,account=account,instrument=symbol,cap=len(needed)+1,
                option_family=option_family,
                requested=json.dumps([dict(trade_day=d.isoformat(),kind=k,series_key=s) for d,k,s in needed]))
    spot,options={},{}
    for r in c.execution_options(yield_per=8).execute(_PAGE,params).mappings():
        key=r["trade_day"],r["kind"],r["series_key"]
        if ((r["owner_id"],r["account_id"],r["instrument"])!=(owner,account,symbol)
                or key not in needed):
            raise Denied("archive_coverage_changed")
        spans,evidence,sha=needed.pop(key)
        is_option=key[1]=="expired_option"
        payload=r["payload"]
        if type(payload) is not dict or r["digest"]!=sha or digest(payload)!=sha:
            raise Denied("archive_coverage_changed")
        valid=minute_batch(symbol,key[0].isoformat(),evidence,spans,payload["rows"],
                           identity=payload["identity"],today=today)
        if digest(valid)!=sha or (valid["kind"],valid["series_key"])!=key[1:]:
            raise Denied("archive_coverage_changed")
        if is_option:
            identity=valid["identity"]
            contract=contracts[key[2]]
            if (identity["metadata"]["selection"]!=option_family or
                    (identity["expiry"],identity["option_type"],Decimal(identity["strike"]),identity["lot_size"])
                    !=(contract.expiry.isoformat(),contract.right,contract.strike,contract.lot)):
                raise Denied("archive_coverage_changed")
            options[key[0],key[2]]=_to_columns(engine,key[0],valid["rows"],True)
        else:
            spot[key[0]]=_to_columns(engine,key[0],valid["rows"],False)
    if needed:
        day,_,_=next(iter(needed))
        raise replay.ReplayInputError(f"{day}: missing attested owner-private candles")
    return replay.Page(claim,spot,options)


def run_private_saved_replay(service,token,strategy_id,revision,first,last,*,resolve_attestation,
                             engine,today=None):
    """Authenticate exact saved scope before admission, every page, and result.

    This internal worker accepts one server-attested option provenance per replay.
    Per-batch content pins and repeated role/identity checks allow short
    transactions: no read is trusted merely because a snapshot label matches.
    The trusted resolver may return None when catalog/session evidence is not
    retained. No fallback or mixing between storage families or private accounts.
    """
    today=today or datetime.now(IST).date()
    _window(first,last,today)
    ends=monotonic()+_MAX_SECONDS
    with service.workspace(token) as (c,owner):
        saved=owned_revision(c,owner,strategy_id,revision)
        binding=_binding(c,owner)

    attestation=resolve_attestation(owner,binding[0],binding[1],deepcopy(saved),first,last)
    contracts,days,sessions,claim=_manifest(attestation,owner,saved,first,last,binding,today)
    _strategy_coverage(engine,saved,days,contracts)
    _calendar(service.market_reader,saved["instrument"],first,last,days)
    last_open=max((s.day for s in sessions if s.spot_spans),default=None)

    def recheck(c,principal):
        if principal!=owner:
            raise Denied("not_found")
        owned_revision(c,owner,strategy_id,revision)
        if _binding(c,owner)!=binding:
            raise Denied("archive_coverage_changed")

    def read_page(pin,wanted):
        if pin!=claim or monotonic()>=ends:
            raise Denied("archive_coverage_changed")
        with service.workspace(token) as (c,principal):
            recheck(c,principal)
            page=_page(c,engine,owner,binding[0],saved["instrument"],claim,wanted,days,contracts,today,attestation.option_family)
        if monotonic()>=ends:
            raise Denied("archive_coverage_changed")
        if wanted[-1].day==last_open:
            _calendar(service.market_reader,saved["instrument"],first,last,days)
        return page

    result=replay.replay(engine,saved["settings"],first,last,sessions,attestation.contracts,claim,read_page)
    _calendar(service.market_reader,saved["instrument"],first,last,days)
    with service.workspace(token) as (c,principal):
        recheck(c,principal)
    if any(count and reason.split("] ")[-1] not in ("IV ফিল্টার","গ্যাপ ফিল্টার")
           for reason,count in result["meta"]["skipped"].items()):
        raise Denied("strategy_inputs_incomplete")
    return seal_private_result(saved,first,last,sessions,len(attestation.contracts),claim,result,option_family=attestation.option_family)
