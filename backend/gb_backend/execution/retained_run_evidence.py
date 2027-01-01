"""Read-only retained-run provider and uncertainty evidence, never a retry permit."""
from uuid import UUID

PROVIDERS=("groww","kotak","dhan","upstox")
DISPATCH=("not_claimed","unknown","acknowledged")
CANCEL=("unknown","acknowledged","filled_confirmed","cancelled_confirmed","rejected_confirmed")
TERMINAL_CANCEL=("filled_confirmed","cancelled_confirmed","rejected_confirmed")


OBSERVATION_CLASSES=("unobserved","pending_observed","terminal_observed")
CANCEL_CLASSES=("no_receipt","pending_receipt","terminal_receipt")


def _review_partition(dispatch,versions,pending,cancels):
    """Classify each retained binding once; review reasons may overlap.

    Absence of these three retained binding reasons is not account clearance,
    nor recovery or retry permission. Position/leg evidence stays separate.
    """
    cells={d:{o:dict.fromkeys(CANCEL_CLASSES,0) for o in OBSERVATION_CLASSES} for d in DISPATCH}
    reasons=dict(unknown_dispatch=0,unobserved=0,pending_observed=0,pending_cancel=0)
    distinct=overlap=0
    for bid,d in dispatch.items():
        o=("unobserved" if versions[bid] is None else
           "pending_observed" if bid in pending else "terminal_observed")
        c=("no_receipt" if bid not in cancels else
           "terminal_receipt" if cancels[bid]["state"] in TERMINAL_CANCEL else "pending_receipt")
        cells[d][o][c]+=1
        flags=(d=="unknown",o=="unobserved",o=="pending_observed",c=="pending_receipt")
        for key,flag in zip(reasons,flags):reasons[key]+=int(flag)
        distinct+=int(any(flags));overlap+=int(sum(flags)>1)
    return dict(scope="retained_binding_review_reasons_not_recovery_authority",
                classified_bindings=len(dispatch),distinct_review_bindings=distinct,
                multiple_reason_bindings=overlap,no_listed_reason_bindings=len(dispatch)-distinct,
                reason_counts=reasons,cells=cells,account_position_verified=False,
                fresh_broker_verification=False,recovery_authority=False,retry_authority=False,
                execution_eligible=False,live_orders_enabled=False)


def retained_marker_source(evidence, run_id):
    if (not isinstance(evidence,dict) or evidence.get("run_id")!=str(run_id)
            or evidence.get("execution_mode")!="live" or evidence.get("source")!="live_run_broker_evidence"
            or evidence.get("execution_eligible") is not False or evidence.get("live_orders_enabled") is not False
            or evidence.get("execution_provider") not in PROVIDERS):
        return None
    return evidence["execution_provider"]+"_order_trade_observation"


def _binding(value):
    try:return isinstance(value,str) and str(UUID(value))==value
    except (ValueError,TypeError,AttributeError):return False


def _unavailable():
    return dict(state="unavailable",scope="retained_selected_run_only",recorded_attempts=None,
                account_position_verified=False,fresh_broker_verification=False,
                recovery_authority=False,retry_authority=False,execution_eligible=False,live_orders_enabled=False,
                binding_review_partition=None)


def run_uncertainty(evidence,run_id):
    """Partition the full validated retained ledger, not the recent receipt page.

    Terminal independent observations do not turn an unknown local dispatch
    into an acknowledged one. No claim about current broker position or recovery
    eligibility is supported by this retained run-only projection.
    """
    out=_unavailable()
    try:
        if retained_marker_source(evidence,run_id) is None or evidence.get("complete_account_position") is not False:
            return out
        count=evidence["recorded_attempts"];dispatch=evidence["dispatch_states"]
        legs=evidence["legs"];pending=evidence["pending_bindings"];cancels=evidence.get("cancel_states",{})
        if (type(count) is not int or not 0<=count<=512 or not isinstance(dispatch,dict)
                or len(dispatch)!=count or any(not _binding(k) or v not in DISPATCH for k,v in dispatch.items())
                or not isinstance(legs,list) or len(legs)>32 or not isinstance(pending,list)
                or len(pending)>count or any(not _binding(b) for b in pending)
                or len(set(pending))!=len(pending) or not set(pending)<=set(dispatch)
                or not isinstance(cancels,dict) or not set(cancels)<=set(dispatch)):
            return out
        versions={};leg_pending=set();leg_ids=set();open_legs=0
        for leg in legs:
            if not isinstance(leg,dict):return out
            lid=leg["leg_id"];remaining=leg["remaining_quantity"]
            per=leg["observation_versions"];lp=leg["pending_bindings"]
            if (not _binding(lid) or lid in leg_ids or type(remaining) is not int or remaining<0
                    or not isinstance(per,dict) or not per or set(per)&set(versions)
                    or not isinstance(lp,list) or any(not _binding(b) for b in lp)
                    or len(set(lp))!=len(lp) or not set(lp)<=set(per)):
                return out
            leg_ids.add(lid)
            for bid,version in per.items():
                if (not _binding(bid) or (version is not None and (type(version) is not int or not 1<=version<=2048))
                        or (version is None and bid not in lp)):
                    return out
            versions.update(per);leg_pending.update(lp);open_legs+=int(remaining>0)
        if set(versions)!=set(dispatch) or leg_pending!=set(pending):return out
        cancel_counts=dict.fromkeys(CANCEL,0)
        for bid,receipt in cancels.items():
            if (not isinstance(receipt,dict) or receipt.get("state") not in CANCEL
                    or receipt.get("execution_eligible") is not False or receipt.get("live_orders_enabled") is not False):
                return out
            state=receipt["state"]
            if state in TERMINAL_CANCEL and (bid in leg_pending or versions[bid] is None):return out
            cancel_counts[state]+=1
        dispatch_counts=dict.fromkeys(DISPATCH,0)
        unseen=dict.fromkeys(DISPATCH,0)
        for bid,state in dispatch.items():
            dispatch_counts[state]+=1
            if versions[bid] is None:unseen[state]+=1
        unobserved=sum(unseen.values())
        pending_observed=len(pending)-unobserved
        terminal=count-len(pending)
        unknown_terminal=sum(dispatch[bid]=="unknown" for bid in versions if bid not in leg_pending)
        cancel_pending=cancel_counts["unknown"]+cancel_counts["acknowledged"]
        state=("no_recorded_attempts" if not count else
               "retained_run_review_required" if pending or open_legs or cancel_pending or dispatch_counts["unknown"]
               or evidence.get("state")=="awaiting_observation" else "retained_terminal_orders_only")
        return dict(out,state=state,recorded_attempts=count,dispatch_counts=dispatch_counts,
                    unobserved_by_dispatch=unseen,unobserved_attempts=unobserved,
                    pending_observed_attempts=pending_observed,terminal_observed_attempts=terminal,
                    transport_unknown_with_terminal_observation=unknown_terminal,
                    cancel_counts=cancel_counts,pending_cancel_receipts=cancel_pending,
                    observed_open_legs=open_legs,complete_run_attempt_partition=True,
                    binding_review_partition=_review_partition(dispatch,versions,leg_pending,cancels),
                    method="Retained selected-run evidence only. Open legs and unknown dispatch remain separate from independently terminal orders; no account reconciliation or recovery permit.")
    except (KeyError,TypeError,ValueError,AttributeError):
        return out
