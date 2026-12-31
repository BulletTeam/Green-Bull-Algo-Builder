"""Live run diagnostics: explicit recipient grants, no delegated execution authority.

Only this service's fixed projection crosses owner scope. No raw snapshot,
broker credentials, account IDs, private strategy configuration or arbitrary
owner-supplied SQL. A viewer never starts/stops a feed or an execution worker.
"""
import hashlib
import secrets
from datetime import datetime
from decimal import Decimal,InvalidOperation,localcontext
from uuid import uuid4
from sqlalchemy import text
from desk_auth import Denied,username
from .shared import q,uid

ACTIVE="s.revoked_at IS NULL AND s.expires_at>clock_timestamp()"

def _digest(code):
    if not isinstance(code,str) or len(code)!=32 or not code.isascii() or not code.isdigit() or code[0]=="0":
        raise Denied("invalid_run_code")
    return hashlib.sha256(code.encode("ascii")).digest()

def _grant(c,viewer,share):
    row=q(c,f"""SELECT s.share_id,s.owner_id,s.run_id,s.expires_at
        FROM gb_private.run_diagnostic_shares s JOIN gb_private.run_diagnostic_imports i
          ON i.share_id=s.share_id AND i.recipient_id=s.recipient_id
        WHERE s.share_id=:s AND s.recipient_id=:u AND {ACTIVE}""",s=share,u=viewer).mappings().first()
    if row is None:raise Denied("not_found")
    return dict(row)

def _metadata(row):
    return {"share_id":str(row["share_id"]),"run_id":str(row["run_id"]),
            "expires_at":row["expires_at"].isoformat(),"permission":"read_only"}

def _fields(row,names):
    return {k:row[k] for k in names if k in row}

def _candle(row,interval):
    """Validate existing Decimal-string OHLC without exposing feed IDs."""
    if not isinstance(row,dict):return None
    start=row.get("start_ms")
    if interval not in (1000,60000) or type(start) is not int or not 946684800000<=start<4102444800000 or start%interval:return None
    values={}
    for key in ("open","high","low","close"):
        raw=row.get(key)
        if type(raw) not in (int,float,str) or len(str(raw))>40:return None
        try:price=Decimal(str(raw))
        except InvalidOperation:return None
        if not price.is_finite() or not 0<price<=1000000000 or price.as_tuple().exponent<-12:return None
        values[key]=price
    if values["low"]>min(values["open"],values["close"]) or values["high"]<max(values["open"],values["close"]):return None
    return {"start_ms":start,**{k:str(v) for k,v in values.items()},
            "interval_ms":interval,"volume":None,"complete":False,"continuity_verified":False}

def _bars(chart):
    if not isinstance(chart,dict) or not isinstance(chart.get("closed"),list):return []
    result=[]
    for raw in chart["closed"][-400:]:
        bar=_candle(raw,60000)
        if bar is not None and (not result or bar["start_ms"]>result[-1]["start_ms"]):
            result.append(bar)
    return result


_DISPATCH={"not_claimed","unknown","acknowledged"}
_CANCEL={"not_requested","unknown","acknowledged","filled_confirmed","cancelled_confirmed","rejected_confirmed"}


def _public_status(value, allowed):
    return value if isinstance(value,str) and value in allowed else "unavailable"


def _public_gross(value):
    if type(value) not in (str,int,float) or len(str(value))>48:
        return None
    try:
        number=Decimal(str(value))
    except InvalidOperation:
        return None
    if not number.is_finite() or abs(number)>Decimal("1e20") or number.as_tuple().exponent<-8:
        return None
    return format(number,"f")


def shared_run_monitor(evidence,stop_requested):
    """Recipient-safe observed run summary; no account-wide or net P&L inference."""
    legs=evidence["legs"]
    pending=len(evidence["pending_bindings"])
    counts={}
    for status in evidence["dispatch_states"].values():
        status=_public_status(status,_DISPATCH)
        counts[status]=counts.get(status,0)+1
    cancels={}
    for receipt in evidence.get("cancel_states",{}).values():
        status=_public_status(receipt.get("state") if isinstance(receipt,dict) else None,_CANCEL)
        cancels[status]=cancels.get(status,0)+1
    observed=bool(legs) and evidence.get("state")!="awaiting_reconciliation"
    gross=_public_gross(evidence.get("realized_gross")) if observed else None
    pnl_state="unavailable" if gross is None else "partial" if pending else "observed_gross"
    return {
        "orders":{"recorded_attempts":evidence["recorded_attempts"],
                  "pending_reconciliation":pending,"dispatch_counts":counts,"cancel_counts":cancels},
        "positions":{"state":"unavailable" if not observed else "partial" if pending else "observed_run_only",
                     "open_legs":sum(l["remaining_quantity"]>0 for l in legs) if observed else None,
                     "account_scope_complete":evidence.get("complete_account_position") is True},
        "pnl":{"state":pnl_state,"realized_gross":gross,
               "unrealized":None,"net":None,"fees_included":evidence.get("fees_included") is True},
        "reconciliation":{"state":"pending" if pending else "unavailable" if not observed else "observed_run_only"},
        "broker_errors":{"state":"unavailable"},"latency":{"state":"unavailable"},
        "emergency":{"stop_requested":stop_requested is True,
                     "worker_acknowledged":None,"account_latch":"unavailable"},
        "execution_eligible":False
    }


EXECUTION_RECEIPT_LIMIT=40


def _execution_stamp(value):
    if isinstance(value,str) and len(value)<=64:
        try:value=datetime.fromisoformat(value)
        except ValueError:return None
    return value if isinstance(value,datetime) and value.utcoffset() is not None else None


def _clock_delta_ms(start,end):
    if start is None or end is None or end<start:return None
    delta=end-start
    return delta.days*86400000+delta.seconds*1000+delta.microseconds//1000


# Explicit presentation names, never raw provider text or a catch-all error
# payload. Waiting states are not evidence that an indicator evaluated false.
_REVIEW_CLASSES={
    "awaiting_entry_signal":"no_entry_candidate",
    "awaiting_exit_signal":"no_exit_trigger",
    "awaiting_basket_exit_signal":"no_exit_trigger",
    "builder_entry_observed":"rule_observed",
    "initial_entry_signal_review":"entry_candidate",
    "exit_signal_review":"exit_candidate",
    "basket_exit_signal_review":"exit_candidate",
    "basket_reentry_signal_review":"entry_candidate",
    "basket_adjustment_signal_review":"adjustment_candidate",
    "candidate_ready":"candidate_observed",
    "pending_reconciliation":"reconciliation_required",
    "builder_signal_unavailable":"evidence_unavailable",
    "flat":"flat",
}
_REVIEW_BLOCKERS=frozenset((
    "saved_revision_unavailable","outside_regular_session","session_changed",
    "one_case_required","initial_fixed_case_required","case_leg_mapping_unavailable",
    "condition_history_incomplete","condition_volume_unavailable",
    "condition_source_requires_warmup","condition_prior_session_required","condition_formula_operands_unknown",
    "condition_timeframe_unavailable","condition_exit_evidence_required",
    "execution_evidence_changed","market_bundle_unavailable","route_binding_changed",
    "account_risk_blocked","execution_preflight_unavailable","broker_evidence_after_review",
    "incomplete_post_fill_bars","incomplete_basket_marks","basket_premium_condition_mapping_unavailable",
    "historical_or_competing_model_trade","initial_entry_model_evidence_unavailable",
))
_BROKER_STATES=frozenset(("accepted","partially_filled","filled","cancelled","rejected","unknown"))


def execution_review_projection(projected):
    """An existing fenced review is run-level; it is never an attempt explanation."""
    out=dict(scope="latest_run_review_not_attempt",state="not_recorded",classification=None,decision_code=None,
             reviewed_at=None,candidate_count=None,condition_results_state="not_recorded",
             computation_inputs_state="not_recorded")
    if not isinstance(projected,dict):return out
    stamp=_execution_stamp(projected.get("reviewed_at"))
    if projected.get("state")=="evidence_changed":
        return dict(out,state="evidence_changed",reviewed_at=stamp.isoformat() if stamp else None)
    if projected.get("state")!="last_review_recorded" or stamp is None:return out
    code=projected.get("decision_state")
    cat=(_REVIEW_CLASSES.get(code,"blocked" if code in _REVIEW_BLOCKERS else None)
         if isinstance(code,str) else None)
    count=projected.get("candidate_count")
    return dict(out,state="recorded",classification=cat or "unclassified",decision_code=code if cat else None,
                candidate_count=count if type(count) is int and 0<=count<=32 else None,
                reviewed_at=stamp.isoformat())


def _attempt_lifecycle(row,claimed):
    outcome=row.get("outcome")
    transport=("acknowledged" if outcome=="acknowledged" else "outcome_unknown" if outcome=="unknown"
               else "outcome_not_recorded" if claimed is not None else "not_claimed")
    broker=row.get("broker_observation_state")
    requested,filled,remaining=(row.get(k) for k in ("requested_quantity","provider_filled_quantity","provider_remaining_quantity"))
    if type(requested) is not int or requested<1:requested=None
    if (not isinstance(broker,str) or broker not in _BROKER_STATES or requested is None
            or type(filled) is not int or type(remaining) is not int
            or not 0<=filled<=requested or remaining!=requested-filled):
        broker="not_observed";filled=remaining=None
    index=row.get("event_index")
    phase=("entry" if index==0 else "exit") if type(index) is int and index>=0 else None
    target=row.get("target_tag")
    plan=row.get("target_quantity")
    if not (phase=="exit" and target in ("T1","T2") and type(plan) is int and requested is not None and 0<requested<=plan):
        target=plan=None
    return dict(phase=phase,transport_state=transport,broker_state=broker,
                requested_quantity=requested,provider_filled_quantity=filled,provider_remaining_quantity=remaining,
                target_tag=target,target_plan_quantity=plan,
                target_source="recorded_reservation" if target is not None else None,
                broker_reason_state="not_recorded",transport_failure_reason_state="not_recorded",
                condition_results_state="not_recorded",computation_inputs_state="not_recorded")


def read_owner_execution_timing(c,owner,run_id,evidence,*,review_checkpoint=None):
    """Use the validated owner run ledger and stored clocks only, never route I/O."""
    from gb_backend.execution.retained_run_evidence import retained_marker_source,run_uncertainty
    source=retained_marker_source(evidence,run_id)
    if source is None:raise ValueError("invalid timing receipt scope")
    uncertainty=run_uncertainty(evidence,run_id)
    rows=q(c,"""SELECT a.attempt_id,a.terms->>'symbol' AS symbol,a.terms->>'side' AS side,
                   a.recorded_at AS reserved_at,d.claimed_at AS claimed_at,
                   o.outcome AS outcome,o.recorded_at AS outcome_recorded_at,
                   a.terms->>'limit_price' AS submitted_limit_price,a.terms->'quantity' AS requested_quantity,
                   a.event_index,a.target_tag,a.target_quantity,latest.broker_observation_state,
                   latest.provider_filled_quantity,latest.provider_remaining_quantity,
                   o.adapter_started_at,o.adapter_returned_at,o.adapter_elapsed_us,
                   latest.observed_at AS gb_fetch_completed_at,latest.recorded_at AS observation_saved_at
        FROM gb_private.broker_run_attempts a
        LEFT JOIN gb_private.broker_dispatch_claims d ON d.owner_id=a.owner_id AND d.attempt_id=a.attempt_id
        LEFT JOIN gb_private.broker_dispatch_outcomes o ON o.owner_id=a.owner_id
          AND o.attempt_id=a.attempt_id AND o.claim_id=d.claim_id
        LEFT JOIN LATERAL (SELECT x.observation->>'observed_at' AS observed_at,x.recorded_at,
                 x.observation->>'state' AS broker_observation_state,
                 x.observation->'filled_quantity' AS provider_filled_quantity,
                 x.observation->'remaining_quantity' AS provider_remaining_quantity
          FROM gb_private.broker_order_observations x
          WHERE x.owner_id=a.owner_id AND x.binding_id=a.attempt_id
          ORDER BY x.version DESC LIMIT 1) latest ON true
        WHERE a.owner_id=:u AND a.run_id=:r AND a.execution_mode='live'
        ORDER BY a.recorded_at DESC,a.attempt_id DESC LIMIT :limit""",
        u=owner,r=run_id,limit=EXECUTION_RECEIPT_LIMIT+1).mappings().all()
    selected=rows[:EXECUTION_RECEIPT_LIMIT]
    fills={str(row["attempt_id"]):[] for row in selected}
    raw=evidence.get("markers")
    source_valid=isinstance(raw,list) and uncertainty["state"]!="unavailable"
    seen=set()
    if source_valid:
        try:
            for fill in raw:
                key=(fill["binding_id"],fill["fill_id"])
                premium=fill["premium"]
                if (fill.get("source")!=source or key[0] not in evidence["dispatch_states"]
                        or not isinstance(key[1],str) or not key[1] or key in seen
                        or type(fill["quantity"]) is not int or fill["quantity"]<=0
                        or _execution_stamp(fill["timestamp"]) is None or type(premium) not in (int,str,float)
                        or len(str(premium))>32 or not Decimal(str(premium)).is_finite()
                        or not 0<Decimal(str(premium))<=10000000):
                    raise ValueError("unqualified retained fill")
                seen.add(key)
        except (ValueError,TypeError,KeyError,AttributeError,InvalidOperation):
            source_valid=False
    if source_valid:
        for fill in raw:
            if fill.get("binding_id") in fills:
                fills[fill["binding_id"]].append(fill)
    def iso(value):return value.isoformat() if value is not None else None
    items=[]
    for row in selected:
        attempt=str(row["attempt_id"])
        reserved,claimed,outcome,saved=(_execution_stamp(row[k]) for k in (
            "reserved_at","claimed_at","outcome_recorded_at","observation_saved_at"))
        fetched=_execution_stamp(row["gb_fetch_completed_at"])
        adapter_start=_execution_stamp(row.get("adapter_started_at"))
        adapter_return=_execution_stamp(row.get("adapter_returned_at"))
        adapter_us=row.get("adapter_elapsed_us")
        if adapter_start is None or adapter_return is None or type(adapter_us) is not int or not 0<=adapter_us<=3_600_000_000:
            adapter_start=adapter_return=adapter_us=None
        reserve_claim_ms=_clock_delta_ms(reserved,claimed)
        roundtrip=format(Decimal(adapter_us).scaleb(-3),".3f") if adapter_us is not None else None
        largest=None
        if reserve_claim_ms is not None and adapter_us is not None:
            largest=("broker_adapter_roundtrip" if adapter_us>reserve_claim_ms*1000
                     else "gb_reservation_to_claim" if adapter_us<reserve_claim_ms*1000 else "tied")
        provider_times=[_execution_stamp(fill["timestamp"]) for fill in fills[attempt]]
        if not all(provider_times):provider_times=[]
        with localcontext() as ctx:
            ctx.prec=40
            units=sum(fill["quantity"] for fill in fills[attempt])
            notional=sum((Decimal(fill["premium"])*fill["quantity"] for fill in fills[attempt]),Decimal(0))
            average=format(notional/units,"f") if units else None
        items.append(dict(attempt_id=attempt,symbol=row["symbol"],side=row["side"],
            gb_reserved_at=iso(reserved),gb_dispatch_claimed_at=iso(claimed),
            gb_outcome_recorded_at=iso(outcome),dispatch_outcome=row["outcome"],
            gb_latest_fetch_completed_at=iso(fetched),gb_latest_observation_saved_at=iso(saved),
            gb_reservation_to_claim_ms=reserve_claim_ms,
            submitted_limit_price=row.get("submitted_limit_price"),largest_measured_segment=largest,
            lifecycle=_attempt_lifecycle(row,claimed),
            gb_claim_to_outcome_persisted_ms=_clock_delta_ms(claimed,outcome),
            provider_first_confirmed_fill_at=iso(min(provider_times)) if provider_times else None,
            provider_last_confirmed_fill_at=iso(max(provider_times)) if provider_times else None,
            confirmed_fill_quantity=units if units else None,confirmed_fill_vwap=average,
            client_submit_at=None,server_receive_at=None,order_decision_at=None,
            gb_processing_before_reservation_ms=None,actual_transport_send_at=None,
            actual_transport_return_at=None,broker_accepted_at=None,
            adapter_call_started_at=iso(adapter_start),adapter_call_returned_at=iso(adapter_return),
            transport_roundtrip_ms=roundtrip,market_wait_ms=None,
            comparable_decision_quote=None,measured_slippage=None,
            measured_slippage_state="decision_quote_not_persisted"))
    return dict(state="observed" if items else "unavailable",attempts=items,
        truncated=len(rows)>len(selected),slippage_state="decision_quote_not_persisted",
        execution_provider=evidence["execution_provider"],confirmed_fill_source=source if source_valid else None,
        confirmed_fill_source_state="qualified_retained_provider" if source_valid else "source_mismatch_or_unavailable",
        run_uncertainty=uncertainty,
        decision_review=execution_review_projection(review_checkpoint),
        stage_availability={
            "ui_submit_and_server_receive":"not_persisted",
            "gb_processing_before_reservation":"not_measured",
            "gb_reservation_to_claim":"ledger_timestamps_when_both_present",
            "gb_claim_to_outcome_persistence":"ledger_timestamps_when_both_present",
            "outbound_transport_and_return":"adapter_boundary_only_when_recorded",
            "broker_api_plus_network_roundtrip":"monotonic_adapter_clock_when_recorded",
            "broker_acceptance_provider_time":"not_persisted",
            "provider_market_wait":"not_measured_without_comparable_provider_acceptance",
            "provider_confirmed_fill":"validated_provider_trade_timestamp_when_present",
            "comparable_decision_quote":"not_persisted",
        },
        method="GB ledger timestamps, monotonic adapter elapsed time, and provider confirmed-fill timestamps are separate. "
               "The adapter duration combines SDK, network and broker/API time; it is not a provider acceptance clock. "
               "The submitted limit is not a comparable decision quote, so measured slippage is unavailable.",
        execution_eligible=False,live_orders_enabled=False)


def _shared_feed(snapshot,authorized):
    """Bounded, entitlement-gated projection. Never return provider identifiers."""
    allowed=authorized is True
    feed=dict(state="unavailable",bars=[],current=None,last_observed_second=None,
              market_data_authorized=allowed,coverage=None)
    if not isinstance(snapshot,dict):return feed
    # State is a bounded operational label, not a broker payload.
    state=snapshot.get("state")
    if isinstance(state,str) and 0<len(state)<=40 and state.isascii() and all(c.islower() or c=="_" for c in state):
        feed["state"]=state
    if not allowed:return feed
    chart=snapshot.get("chart")
    if not isinstance(chart,dict):return feed
    raw=chart.get("closed")
    bars=_bars(chart)
    feed["bars"]=bars
    count=len(raw) if isinstance(raw,list) else 0
    feed["coverage"]=dict(retained=len(bars),discarded=max(0,min(count,400)-len(bars)),
                          truncated=count>400,continuity_verified=False)
    partial=_candle(chart.get("current"),60000)
    if partial is not None and (not bars or partial["start_ms"]>bars[-1]["start_ms"]):
        feed["current"]=partial
    second=_candle(chart.get("last_observed_second"),1000)
    if second is not None and (not bars or second["start_ms"]>=bars[-1]["start_ms"]):
        feed["last_observed_second"]=second
    return feed


def _public_strategy(row,revision):
    """Only an exact active public revision's configuration may cross the grant."""
    if row is None:return None
    from gb_backend.strategy.pg_strategy_library import _validate
    try:
        _,_,digest=_validate(row["name"],row["instrument"],row["settings"])
        if digest!=revision:return None
    except (Denied,TypeError,KeyError,ValueError,RecursionError):
        return None
    return _fields(row,("name","code","settings"))

class RunDiagnosticsMixin:
    def create_run_share(self,token,b):
        run_id=uid(b["run_id"]);name=username(b["recipient"])
        # Resolve the recipient under the existing authenticated identity lock.
        with self.identity.transaction() as identity:
            actor=self.principal(identity,token)
            recipient=identity.execute(text("""SELECT uid FROM gb_identity.users
                WHERE username=:n AND active FOR SHARE"""),{"n":name}).scalar()
            if recipient is None or recipient==actor["uid"]:raise Denied("not_found")
            with self.workspaces.workspace(actor["uid"]) as c:
                if not q(c,"""SELECT 1 FROM gb_private.strategy_runs
                   WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
                   u=actor["uid"],r=run_id).scalar():raise Denied("not_found")
                # Serialize grant allocation for this owner. At most 32 active grants.
                q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:k,0))",k="run-share:"+str(actor["uid"]))
                count=q(c,f"SELECT count(*) FROM gb_private.run_diagnostic_shares s WHERE s.owner_id=:u AND {ACTIVE}",
                        u=actor["uid"]).scalar_one()
                if count>=32:raise Denied("run_share_capacity")
                for _ in range(5):
                    code=str(10**31+secrets.randbelow(9*10**31))
                    row=q(c,"""INSERT INTO gb_private.run_diagnostic_shares
                       (share_id,owner_id,run_id,recipient_id,code_digest,expires_at)
                       VALUES(:s,:u,:r,:v,:h,statement_timestamp()+interval '23 hours 59 minutes')
                       ON CONFLICT DO NOTHING RETURNING share_id,run_id,expires_at""",
                       s=uuid4(),u=actor["uid"],r=run_id,v=recipient,h=_digest(code)).mappings().first()
                    if row is not None:return {**_metadata(row),"code":code,"recipient":name}
                raise Denied("run_code_unavailable")

    def list_run_shares(self,token):
        with self.workspace(token) as (c,owner):
            outgoing=q(c,f"""SELECT s.share_id,s.run_id,s.expires_at FROM gb_private.run_diagnostic_shares s
                WHERE s.owner_id=:u AND {ACTIVE} ORDER BY s.created_at DESC LIMIT 32""",u=owner).mappings().all()
            incoming=q(c,f"""SELECT s.share_id,s.run_id,s.expires_at FROM gb_private.run_diagnostic_shares s
                JOIN gb_private.run_diagnostic_imports i ON i.share_id=s.share_id AND i.recipient_id=s.recipient_id
                WHERE s.recipient_id=:u AND {ACTIVE} ORDER BY i.imported_at DESC LIMIT 100""",u=owner).mappings().all()
            return {"outgoing":[_metadata(x) for x in outgoing],"incoming":[_metadata(x) for x in incoming]}

    def import_run_share(self,token,b):
        digest=_digest(b["code"])
        with self.workspace(token) as (c,viewer):
            row=q(c,f"""SELECT s.share_id,s.run_id,s.expires_at FROM gb_private.run_diagnostic_shares s
                WHERE s.code_digest=:h AND s.recipient_id=:u AND {ACTIVE}""",h=digest,u=viewer).mappings().first()
            if row is None:raise Denied("not_found")
            q(c,"""INSERT INTO gb_private.run_diagnostic_imports(share_id,recipient_id)
                VALUES(:s,:u) ON CONFLICT DO NOTHING""",s=row["share_id"],u=viewer)
            return _metadata(row)

    def revoke_run_share(self,token,b):
        share=uid(b["share_id"])
        with self.workspace(token) as (c,owner):
            changed=q(c,"""UPDATE gb_private.run_diagnostic_shares SET revoked_at=clock_timestamp()
                WHERE share_id=:s AND owner_id=:u AND revoked_at IS NULL RETURNING share_id""",
                s=share,u=owner).scalar()
            if changed is None:raise Denied("not_found")
            return {"share_id":str(share),"revoked":True}

    def read_shared_run(self,token,b):
        share=uid(b["share_id"])
        with self.workspace(token) as (c,viewer):
            grant=_grant(c,viewer,share)
        owner,run=grant["owner_id"],grant["run_id"]
        # Both UUIDs come ONLY from the recipient-bound DB grant, never the request.
        # This trusted owner transaction performs a fixed read projection only.
        with self.paper_worker_workspace(owner) as c:
            row=q(c,"""SELECT strategy_id,strategy_revision,execution_mode,instrument,status,
                version,updated_at,stop_requested,snapshot->>'session_day' AS session_day
                FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
                u=owner,r=run).mappings().first()
            if row is None:raise Denied("not_found")
            from pg_paper_checkpoints import read_chart
            chart=read_chart(c,owner,run)
            evidence=chart["execution_evidence"]
            markers=[_fields(x,("kind","time_ms","contract_label","quantity","premium","source"))
                     for x in chart["markers"]]
            legs=[]
            for leg in evidence["legs"]:
                item=_fields(leg,("entry_side","entry_quantity","remaining_quantity","closed_quantity",
                                  "remaining_cost","realized_gross","average_entry_price","state"))
                item["exit_attempts"]=[_fields(a,("event_index","state","requested_quantity","filled_quantity",
                    "unfilled_requested_quantity","average_fill_price","observation_version","terminal",
                    "target_tag","target_quantity")) for a in leg.get("exit_attempts",[])]
                item["contract"]=_fields(leg["contract_identity"],("exchange","trading_symbol","expiry","lot_size","strike","option_type"))
                legs.append(item)
            strategy=q(c,"""SELECT name,code,instrument,settings FROM gb_private.strategy_library
                WHERE owner_id=:u AND strategy_id=:s AND revision_hash=:h AND is_public AND archived_at IS NULL""",
                u=owner,s=row["strategy_id"],h=row["strategy_revision"]).mappings().first()
            allowed=getattr(self,"diagnostic_feed_sharing_authorized",False) is True
            feed=_shared_feed(None,allowed)
            try:
                key,rev,*_=self._run_observation_scope(c,owner,run)
                current=self.chart_sessions.snapshot(key,rev)
                feed=_shared_feed(current,allowed)
            except (Denied,ValueError,KeyError,TypeError,AttributeError):
                pass
            feed["data_state"]="not_authorized" if not allowed else ("observed" if feed["bars"] or feed["current"] else "unavailable")
            result={**_metadata(grant),"execution_mode":"live","instrument":row["instrument"],
                    "status":row["status"],"checkpoint_version":row["version"],
                    "updated_at":row["updated_at"].isoformat(),"session_day":row["session_day"],
                    "stop_requested":row["stop_requested"],"worker_liveness":evidence["worker_liveness"],
                    "execution":{**_fields(evidence,("source","state","recorded_attempts","fees_included")),
                                 "realized_gross":_public_gross(evidence.get("realized_gross")),
                                 "pending_count":len(evidence["pending_bindings"]),"legs":legs,
                                 "dispatch_states":[_public_status(x,_DISPATCH) for x in evidence["dispatch_states"].values()]},
                    "monitor":shared_run_monitor(evidence,row["stop_requested"]),
                    "markers":markers,"markers_truncated":chart["markers_truncated"],
                    "signals":{"state":"unavailable","items":[]},
                    "feed":feed,"strategy":_public_strategy(strategy,row["strategy_revision"]),
                    "execution_eligible":False,"live_orders_enabled":False}
        # Revalidate after reading; revocation, expiry, logout or recipient changes
        # cannot return new evidence on a stale authorization.
        with self.workspace(token) as (c,after):
            if after!=viewer or _grant(c,viewer,share)!=grant:raise Denied("not_found")
        return result
