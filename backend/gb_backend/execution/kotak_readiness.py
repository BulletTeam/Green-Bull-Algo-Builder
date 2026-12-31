"""Host-only Kotak readiness review for a dedicated flat intraday account."""
import datetime as dt
from uuid import UUID
from zoneinfo import ZoneInfo

from gb_backend.brokers.kotak.kotak_account_risk import reconcile_intraday_basis
from gb_backend.brokers.kotak.kotak_egress import recheck_bound_account_egress
from gb_backend.brokers.kotak.kotak_instruments import verify_nse_index_option_tick
from gb_backend.brokers.kotak.kotak_preflight import (
    read_bounded_limit_candidate,read_limit_preflight,read_verified_liquidation_mark,
)
from gb_backend.execution.execution_safety import evaluate_account_risk
from kotak_readonly import NeoError, base_url, request, secret

IST=ZoneInfo("Asia/Kolkata")
BOOKS={"orders":"/quick/user/orders","trades":"/quick/user/trades","positions":"/quick/user/positions"}


def _now(clock):
    current=clock()
    if not isinstance(current,dt.datetime) or current.utcoffset() is None:
        raise NeoError("invalid_kotak_review_clock")
    return current


def kotak_broker_evidence_fresh(report,now):
    """Recheck the source exchange clock, not only the enclosing review clock.

    The oldest timestamp is captured from the actual candidate quote and
    all verified held-position liquidation marks. Never refresh or infer it.
    """
    try:
        if not isinstance(now,dt.datetime) or now.utcoffset() is None:
            return False
        raw=(report["observed_at"],report["preflight"]["broker_observed_at"],
             report["oldest_broker_observed_at"])
        if any(not isinstance(v,str) or len(v)>64 for v in raw):
            return False
        reviewed,quote,oldest=map(dt.datetime.fromisoformat,raw)
        if any(stamp.utcoffset() is None for stamp in (reviewed,quote,oldest)):
            return False
        day=report["session_day"]
        if not all(stamp.astimezone(IST).date().isoformat()==day for stamp in (now,reviewed,quote,oldest)):
            return False
        return (oldest<=quote<=reviewed and
                0<=(reviewed-oldest).total_seconds()<=2 and
                0<=(now-reviewed).total_seconds()<=5 and
                0<=(now-oldest).total_seconds()<=5)
    except (KeyError,TypeError,ValueError,OverflowError):
        return False


def review_flat_limit_candidate(session,base,consumer,trade_headers,*,account_id,account_ucc,
                                observations,catalog,terms,policy,verify_account,clock,select_bounded_limit=False,allow_position_risk=False):
    """Compose tick, broker books, depth, margin and shared policy without sending.

    Inputs are trusted-host, current immutable order terms and saved account/catalog
    bindings. The actor must prove the same authorized session on both sides of
    the reads. This intentionally cannot review nonflat exposure or unlock Live.
    """
    if (not isinstance(account_id,UUID) or not isinstance(account_ucc,str)
            or not isinstance(terms,dict) or not isinstance(policy,dict)
            or not isinstance(catalog,dict) or not isinstance(trade_headers,dict)
            or not callable(verify_account) or type(select_bounded_limit) is not bool
            or type(allow_position_risk) is not bool):
        raise NeoError("invalid_kotak_candidate_review")
    started=_now(clock)
    day=started.astimezone(IST).date()
    try:
        key=(terms["exchange"],terms["symbol"])
        cap=policy["max_spread_bps"]
        contract=verify_nse_index_option_tick(catalog[key],day,limit_price=terms["limit_price"])
    except (KeyError,TypeError):
        raise NeoError("kotak_candidate_contract_unverified") from None
    if contract["exchange"]!=key[0] or terms.get("session_day")!=day.isoformat():
        raise NeoError("kotak_candidate_contract_unverified")
    host=base_url(base)
    headers={"Auth":secret(trade_headers.get("Auth")),"Sid":secret(trade_headers.get("Sid")),
             "neo-fin-key":"neotradeapi","Content-Type":"application/x-www-form-urlencoded",
             "Accept":"application/json"}
    def check_binding():
        try:verified=verify_account(session,host,dict(headers),account_ucc) is True
        except Exception:raise NeoError("kotak_review_account_unverified") from None
        if not verified:raise NeoError("kotak_review_account_unverified")

    def books():
        return {kind:request(session,"GET",host+path,headers) for kind,path in BOOKS.items()}

    check_binding()
    before=reconcile_intraday_basis(account_id,day,observations,catalog,**books())
    if before[0] and not allow_position_risk:raise NeoError("kotak_review_requires_flat_account")
    if len(before[0])>8:raise NeoError("kotak_account_contract_evidence_capacity")
    marks={}
    for position,units in sorted(before[0].items()):
        try:verified=verify_nse_index_option_tick(catalog[position],day)
        except (KeyError,TypeError):
            raise NeoError("kotak_account_contract_mismatch") from None
        if verified["exchange"]!=position[0]:raise NeoError("kotak_account_contract_mismatch")
        marks[position]=read_verified_liquidation_mark(session,host,consumer,contract=verified,
            net_quantity=units,maximum_spread_bps=cap,clock=clock)
    proposal=None
    if select_bounded_limit:
        proposal=read_bounded_limit_candidate(session,host,consumer,contract=contract,terms=terms,
            maximum_spread_bps=cap,clock=clock)
        terms=dict(terms,limit_price=proposal["limit_price"])
    evidence=read_limit_preflight(session,host,consumer,headers,account=account_ucc,
        contract=contract,terms=terms,maximum_spread_bps=cap,verify_account=verify_account,clock=clock)
    after=reconcile_intraday_basis(account_id,day,observations,catalog,**books())
    check_binding()
    now=_now(clock)
    broker_time=dt.datetime.fromisoformat(evidence["broker_observed_at"])
    marks_time=[dt.datetime.fromisoformat(mark["broker_observed_at"]) for mark in marks.values()]
    if (after!=before or not 0<=(now-started).total_seconds()<=5
            or any(stamp.utcoffset() is None or not 0<=(now-stamp).total_seconds()<=2
                for stamp in [broker_time,*marks_time]) or now.astimezone(IST).date()!=day):
        raise NeoError("kotak_review_evidence_changed_or_stale")
    candidate=dict(contract=dict(exchange=key[0],trading_symbol=key[1]),
                   side=terms["side"],quantity=terms["quantity"])
    quote=dict(bid=evidence["best_bid"],ask=evidence["best_ask"],limit_price=evidence["limit_price"])
    try:
        risk=evaluate_account_risk(policy,before,marks,candidate,quote)
    except (KeyError,TypeError,ValueError):
        raise NeoError("kotak_review_risk_or_limit_unverified") from None
    source="kotak_read_only_position_review" if allow_position_risk else "kotak_read_only_flat_review"
    return dict(source=source,account_id=str(account_id),
                session_day=day.isoformat(),contract=contract,preflight=evidence,risk=risk,
                state="blocked" if risk["blockers"] else "review_passed",
                observed_at=now.isoformat(),
                oldest_broker_observed_at=min([broker_time,*marks_time]).isoformat(),
                execution_eligible=False,live_orders_enabled=False,
                **({"bounded_proposal":proposal} if proposal is not None else {}))


def review_executor_bound_candidate(lease,session,consumer,registered_ip,*,account_id,account_ucc,
                                    observations,catalog,terms,policy,verify_account,clock):
    """Review one candidate on the exact executor/account without an order.

    An IP probe proves only what egress Kotak observes. It never proves the
    broker allowlist or satisfies the separate operator execution gate.
    """
    before=recheck_bound_account_egress(lease,session,consumer,registered_ip,account_ucc,clock=clock)
    review=review_flat_limit_candidate(session,lease.base,consumer,dict(lease.headers),
        account_id=account_id,account_ucc=account_ucc,observations=observations,
        catalog=catalog,terms=terms,policy=policy,verify_account=verify_account,clock=clock)
    after=recheck_bound_account_egress(lease,session,consumer,registered_ip,account_ucc,clock=clock)
    now=_now(clock)
    try:observed=dt.datetime.fromisoformat(review["observed_at"])
    except (KeyError,ValueError,TypeError):
        raise NeoError("kotak_executor_candidate_stale") from None
    if (before!=after or observed.utcoffset() is None
            or not 0<=(now-observed).total_seconds()<=5
            or now.astimezone(IST).date().isoformat()!=review.get("session_day")):
        raise NeoError("kotak_executor_candidate_stale")
    return dict(review,configured_ip_matches=True,session_opened_by_this_executor=True,
                broker_whitelist_verified=False,execution_eligible=False,live_orders_enabled=False)


def review_saved_kotak_strategy_candidate(auth,owner,run_id,*,canonical_contract,terms,clock):
    """Review a trusted strategy candidate against the stored execution account.

    Never infer execution identity from a market-data symbol or a browser
    account field. A completed read-only review cannot claim/submit an order.
    """
    from copy import deepcopy
    from desk_auth import Denied
    from .live_reconciliation import _active_execution_provider
    from .order_intents import execution_binding,ExecutionTermsError
    from .pg_order_lifecycle import _live_run,live_account_risk_scope
    if not isinstance(owner,UUID) or not isinstance(run_id,UUID):
        raise ValueError("trusted Kotak run identity required")
    if (not isinstance(canonical_contract,dict) or not isinstance(terms,dict)
            or "order_id" in terms or canonical_contract.get("trading_symbol")!=terms.get("symbol")
            or canonical_contract.get("exchange")!=terms.get("exchange")):
        raise Denied("kotak_strategy_contract_mismatch")
    canonical=deepcopy(canonical_contract)
    try:
        expected=execution_binding(dict(terms,order_id="UNRESOLVED"))
    except ExecutionTermsError:
        raise Denied("kotak_strategy_terms_invalid") from None
    expected.pop("order_id")
    day=expected["session_day"]
    if _now(clock).astimezone(IST).date().isoformat()!=day:
        raise Denied("kotak_strategy_session_changed")

    def read_scope(c):
        run=_live_run(c,owner,run_id)
        if _active_execution_provider(c,owner,run)!="kotak":
            raise Denied("kotak_strategy_execution_account_required")
        account=run["execution_account_id"]
        risk=live_account_risk_scope(c,owner,account,run_id,day)
        return account,deepcopy(run["route_binding"]),deepcopy(risk)

    with auth.paper_worker_workspace(owner) as c:
        account,route,risk=read_scope(c)
    position_contracts=risk.get("canonical_contracts")
    position_options=({"canonical_contracts":position_contracts,"allow_position_risk":True}
                      if isinstance(position_contracts,list) else {})
    review=auth.review_bound_kotak_candidate(owner,account,observations=risk["observations"],
        terms=expected,policy=risk["policy"],canonical_contract=canonical,clock=clock,**position_options)
    with auth.paper_worker_workspace(owner) as c:
        if read_scope(c)!=(account,route,risk):
            raise Denied("kotak_strategy_account_evidence_changed")
    now=_now(clock)
    if (not isinstance(review,dict) or review.get("account_id")!=str(account)
            or review.get("session_day")!=day or review.get("execution_eligible") is not False
            or review.get("live_orders_enabled") is not False):
        raise Denied("kotak_strategy_review_unverified")
    try:observed=dt.datetime.fromisoformat(review["observed_at"])
    except (KeyError,TypeError,ValueError):
        raise Denied("kotak_strategy_review_unverified") from None
    if (observed.utcoffset() is None or not 0<=(now-observed).total_seconds()<=5
            or now.astimezone(IST).date().isoformat()!=day):
        raise Denied("kotak_strategy_review_stale")
    return dict(review,run_id=str(run_id),account_risk_digest=risk["digest"],
                execution_eligible=False,live_orders_enabled=False)
