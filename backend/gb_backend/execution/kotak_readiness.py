"""Host-only Kotak readiness review for a dedicated flat intraday account."""
import datetime as dt
from uuid import UUID
from zoneinfo import ZoneInfo

from gb_backend.brokers.kotak.kotak_account_risk import reconcile_intraday_basis
from gb_backend.brokers.kotak.kotak_egress import recheck_bound_account_egress
from gb_backend.brokers.kotak.kotak_instruments import verify_nse_index_option_tick
from gb_backend.brokers.kotak.kotak_preflight import read_limit_preflight
from gb_backend.execution.execution_safety import evaluate_account_risk
from kotak_readonly import NeoError, base_url, request, secret

IST=ZoneInfo("Asia/Kolkata")
BOOKS={"orders":"/quick/user/orders","trades":"/quick/user/trades","positions":"/quick/user/positions"}


def _now(clock):
    current=clock()
    if not isinstance(current,dt.datetime) or current.utcoffset() is None:
        raise NeoError("invalid_kotak_review_clock")
    return current


def review_flat_limit_candidate(session,base,consumer,trade_headers,*,account_id,account_ucc,
                                observations,catalog,terms,policy,verify_account,clock):
    """Compose tick, broker books, depth, margin and shared policy without sending.

    Inputs are trusted-host, current immutable order terms and saved account/catalog
    bindings. The actor must prove the same authorized session on both sides of
    the reads. This intentionally cannot review nonflat exposure or unlock Live.
    """
    if (not isinstance(account_id,UUID) or not isinstance(account_ucc,str)
            or not isinstance(terms,dict) or not isinstance(policy,dict)
            or not isinstance(catalog,dict) or not isinstance(trade_headers,dict)
            or not callable(verify_account)):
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
    if before[0]:raise NeoError("kotak_review_requires_flat_account")
    evidence=read_limit_preflight(session,host,consumer,headers,account=account_ucc,
        contract=contract,terms=terms,maximum_spread_bps=cap,verify_account=verify_account,clock=clock)
    after=reconcile_intraday_basis(account_id,day,observations,catalog,**books())
    check_binding()
    now=_now(clock)
    broker_time=dt.datetime.fromisoformat(evidence["broker_observed_at"])
    if (after!=before or not 0<=(now-started).total_seconds()<=5
            or not 0<=(now-broker_time).total_seconds()<=2 or now.astimezone(IST).date()!=day):
        raise NeoError("kotak_review_evidence_changed_or_stale")
    candidate=dict(contract=dict(exchange=key[0],trading_symbol=key[1]),
                   side=terms["side"],quantity=terms["quantity"])
    quote=dict(bid=evidence["best_bid"],ask=evidence["best_ask"],limit_price=evidence["limit_price"])
    try:
        risk=evaluate_account_risk(policy,before,{},candidate,quote)
    except (KeyError,TypeError,ValueError):
        raise NeoError("kotak_review_risk_or_limit_unverified") from None
    return dict(source="kotak_read_only_flat_review",account_id=str(account_id),
                session_day=day.isoformat(),contract=contract,preflight=evidence,risk=risk,
                state="blocked" if risk["blockers"] else "review_passed",
                observed_at=now.isoformat(),execution_eligible=False,live_orders_enabled=False)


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
