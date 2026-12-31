"""Append/read stopped, non-executable case review reasons.

No orders, market downloads, credentials, or active scheduler authority.
The case digest binds the exact retained confirmed-fill state; the market
digest binds the already-observed completed OHLC actually used by review.
"""
from datetime import date, datetime
from hashlib import sha256
import json
import re
from uuid import UUID
from groww_paper_candles import IST

MAX_CASE_REVIEWS=1500


def _digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()


def _hash(value):
    return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value) is not None


def case_projection_digest(group,actual):
    # Run-wide review blockers affect every case. Other cases' independent
    # fills must not make this case falsely stale, but an account/run/session
    # or global abort fence change must invalidate the prior reason.
    scope={k:actual.get(k) for k in ("run_id","account_id","session_day","checkpoint_status",
        "stop_requested","multicase_observation_only","basket_abort_requested")}
    return _digest(dict(scope=scope,case=group))


def completed_market_digest(samples):
    """Exact ordered contract-key/completed-OHLC input, not live quotes."""
    return _digest([dict(contract=list(key),completed_ohlc=rows)
                    for key,rows in sorted(samples.items())])


def _groups(actual):
    raw=actual.get("confirmed_case_groups")
    if not isinstance(raw,list) or len(raw)>32:raise ValueError("invalid journal case scope")
    result={}
    for group in raw:
        index=group.get("case_index") if isinstance(group,dict) else None
        if type(index) is not int or not 0<=index<32 or index in result:
            raise ValueError("invalid journal case scope")
        result[index]=group
    if list(result)!=sorted(result):raise ValueError("invalid journal case order")
    return result


def prepare_review_events(owner,run_id,run,actual,review,stamp):
    """Validate the COMPLETE current case review, with no side/qty/price fields.

    The owner-lock caller has independently verified actual == sampled state.
    No row is written here; invalid groups fail before checkpoint mutation.
    """
    enabled=run["snapshot"].get("_multicase_observation_only") is True
    if review.get("state")!="multicase_observation_review":
        if "case_reviews" in review:raise ValueError("unexpected case review journal")
        return None
    if (not all(isinstance(v,UUID) for v in (owner,run_id,run["strategy_id"]))
            or not enabled or actual.get("multicase_observation_only") is not True
            or actual.get("checkpoint_status")!="interrupted" or actual.get("stop_requested") is not True
            or review.get("multicase_observation_only") is not True
            or actual.get("run_id")!=str(run_id) or review.get("run_id")!=str(run_id)
            or actual.get("account_id")!=review.get("account_id")
            or review.get("source")!="confirmed_run_exit_review"
            or review.get("strategy_revision")!=run["strategy_revision"]
            or not _hash(run["strategy_revision"]) or review.get("candidates")!=[]
            or review.get("execution_eligible") is not False or review.get("live_orders_enabled") is not False
            or not isinstance(stamp,datetime) or stamp.utcoffset() is None
            or stamp.astimezone(IST).date().isoformat()!=actual.get("session_day")):
        raise ValueError("invalid observation journal scope")
    groups=_groups(actual)
    reviews=review.get("case_reviews")
    if not isinstance(reviews,list) or len(reviews)!=len(groups):
        raise ValueError("incomplete observation journal review")
    keys={"case_index","strategy_id","strategy_revision","case_evidence_sha256","market_evidence_sha256",
          "state","candidates","execution_eligible","live_orders_enabled"}
    local=stamp.astimezone(IST)
    minute=(local.date()-date(1970,1,1)).days*1440+local.hour*60+local.minute
    run_digest=_digest(actual);rows=[]
    for expected,case in zip(groups,reviews):
        group=groups[expected]
        digest=case_projection_digest(group,actual)
        if (not isinstance(case,dict) or set(case)-keys-{"reason","trigger_minute"} or not keys<=set(case)
                or type(case["case_index"]) is not int or case["case_index"]!=expected
                or group.get("strategy_id")!=str(run["strategy_id"]) or case["strategy_id"]!=group["strategy_id"]
                or group.get("strategy_revision")!=run["strategy_revision"] or case["strategy_revision"]!=group["strategy_revision"]
                or case["case_evidence_sha256"]!=digest or case["candidates"]!=[]
                or case["execution_eligible"] is not False or case["live_orders_enabled"] is not False
                or not isinstance(case["state"],str) or not re.fullmatch(r"[a-z_]{1,100}",case["state"])
                or (case["market_evidence_sha256"] is not None and not _hash(case["market_evidence_sha256"]))):
            raise ValueError("invalid case journal identity or provenance")
        reason=case.get("reason");trigger=case.get("trigger_minute")
        if case["state"]=="observed_case_exit_signal":
            if (not _hash(case["market_evidence_sha256"]) or not isinstance(reason,str)
                    or not reason.strip() or len(reason)>100 or type(trigger) is not int
                    or trigger//1440!=minute//1440 or not 0<trigger<minute):
                raise ValueError("invalid observed case journal trigger")
        elif "reason" in case or "trigger_minute" in case:
            raise ValueError("unexpected case journal trigger")
        rows.append(dict(owner_id=owner,run_id=run_id,strategy_id=run["strategy_id"],
            strategy_revision=run["strategy_revision"],case_index=expected,reviewed_at=stamp,
            run_evidence_sha256=run_digest,case_evidence_sha256=digest,
            market_evidence_sha256=case["market_evidence_sha256"],decision_state=case["state"],
            reason=reason,trigger_minute=trigger))
    return rows


_MEANINGFUL=("strategy_id","strategy_revision","case_evidence_sha256","market_evidence_sha256",
            "decision_state","reason","trigger_minute")


def append_review_events(c,rows):
    """Append once per changed case evidence/decision, never revise history.

    The caller owns the scoped run lock and enclosing checkpoint transaction.
    Repeating an equivalent case result on unchanged completed inputs does
    not append, even when the other case's fill or check timestamp changes.
    """
    from .pg_order_lifecycle import q
    for row in rows:
        p=dict(u=row["owner_id"],r=row["run_id"],i=row["case_index"])
        prior=q(c,"""SELECT owner_id,run_id,strategy_id,strategy_revision,case_index,reviewed_at,
            run_evidence_sha256,case_evidence_sha256,market_evidence_sha256,decision_state,reason,trigger_minute
            FROM gb_private.multicase_observation_review_events
            WHERE owner_id=:u AND run_id=:r AND case_index=:i ORDER BY reviewed_at DESC LIMIT 1""",**p).mappings().first()
        if prior is not None:
            if row["reviewed_at"]<prior["reviewed_at"]:raise ValueError("case journal time regressed")
            if row["reviewed_at"]==prior["reviewed_at"]:
                if any(row[k]!=prior[k] for k in _MEANINGFUL):raise ValueError("case journal review conflict")
                continue
            if all(row[k]==prior[k] for k in _MEANINGFUL):continue
        count=q(c,"""SELECT count(*) FROM gb_private.multicase_observation_review_events
            WHERE owner_id=:u AND run_id=:r AND case_index=:i""",**p).scalar_one()
        if count>=MAX_CASE_REVIEWS:raise DeniedCaseJournalCapacity()
        # The owner lock serializes service calls. Database PK independently
        # prevents a conflicting timestamp even if a caller races the lock.
        q(c,"""INSERT INTO gb_private.multicase_observation_review_events
            (owner_id,run_id,strategy_id,strategy_revision,case_index,reviewed_at,run_evidence_sha256,
             case_evidence_sha256,market_evidence_sha256,decision_state,reason,trigger_minute)
            VALUES(:owner_id,:run_id,:strategy_id,:strategy_revision,:case_index,:reviewed_at,:run_evidence_sha256,
             :case_evidence_sha256,:market_evidence_sha256,:decision_state,:reason,:trigger_minute)""",**row)


class DeniedCaseJournalCapacity(ValueError):
    def __init__(self):super().__init__("case observation journal capacity reached")


def project_latest_reviews(actual,rows):
    """Current refers only to unchanged confirmed CASE evidence, not market freshness."""
    groups=_groups(actual);latest={}
    for row in rows:
        index=row["case_index"]
        if index not in groups or index in latest:raise ValueError("invalid persisted case journal scope")
        group=groups[index]
        if (str(row["strategy_id"])!=group["strategy_id"] or row["strategy_revision"]!=group["strategy_revision"]
                or not _hash(row["case_evidence_sha256"]) or not _hash(row["run_evidence_sha256"])
                or (row["market_evidence_sha256"] is not None and not _hash(row["market_evidence_sha256"]))):
            raise ValueError("invalid persisted case journal provenance")
        latest[index]=row
    out=[]
    for index,group in groups.items():
        digest=case_projection_digest(group,actual);row=latest.get(index)
        base=dict(case_index=index,strategy_id=group["strategy_id"],strategy_revision=group["strategy_revision"],
                  current_case_evidence_sha256=digest,execution_eligible=False,live_orders_enabled=False)
        if row is None:out.append(dict(base,evidence_state="not_reviewed"));continue
        out.append(dict(base,evidence_state="current" if row["case_evidence_sha256"]==digest else "stale",
            reviewed_at=row["reviewed_at"].isoformat(),run_evidence_sha256=row["run_evidence_sha256"],
            case_evidence_sha256=row["case_evidence_sha256"],market_evidence_sha256=row["market_evidence_sha256"],
            decision_state=row["decision_state"],reason=row["reason"],trigger_minute=row["trigger_minute"]))
    return out


def latest_observation_reviews(c,owner,run_id,actual):
    """Read the latest append-only row per original case, owner-scoped."""
    from .pg_order_lifecycle import q
    if actual.get("multicase_observation_only") is not True or actual.get("run_id")!=str(run_id):
        raise ValueError("invalid observation journal scope")
    rows=q(c,"""SELECT DISTINCT ON (case_index) strategy_id,strategy_revision,case_index,reviewed_at,
        run_evidence_sha256,case_evidence_sha256,market_evidence_sha256,decision_state,reason,trigger_minute
        FROM gb_private.multicase_observation_review_events WHERE owner_id=:u AND run_id=:r
        ORDER BY case_index,reviewed_at DESC LIMIT 33""",u=owner,r=run_id).mappings().all()
    if len(rows)>32:raise ValueError("invalid observation journal capacity")
    return project_latest_reviews(actual,rows)
