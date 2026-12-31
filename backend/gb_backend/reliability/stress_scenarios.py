"""Deterministic labelled synthetic stress rehearsal, not actual market truth.

Run `python -m gb_backend.reliability.stress_scenarios` from backend to emit
the fixed fixture report. No provider, credentials, runtime clock, database,
policy mutation, order execution or deployment. Alert delay is a synthetic
bucket-offset only; actual dispatch/delivery wall time is not measured.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import json

from .stress import IST,MINUTE,evaluate_snapshot,additional_alerts

INSTRUMENT=("NSE","CASH","123")
CURRENT=int(datetime(2024,6,3,9,20,tzinfo=IST).timestamp()*1000)
AS_OF=CURRENT+10000


@dataclass
class Scenario:
    name: str
    snapshot: dict | None
    now_ms: int
    expected_state: str
    expected_alerts: tuple
    label_bucket_ms: int | None = None
    expected_reason: str | None = None
    expected_gap: str | None = None
    expected_five: str | None = None
    external_condition: str = "not_labelled"


def _snapshot(*,open="100",high="100.20",low="99.80",close="100",missing=False):
    def bar(stamp,o="100",h="100.20",l="99.80",c="100"):
        return dict(start_ms=stamp,open=o,high=h,low=l,close=c,source="groww_sdk_snapshot",
                    segment="nse_cm",token=INSTRUMENT[2])
    closed=[bar(CURRENT-i*MINUTE) for i in (4,3,2,1) if not(missing and i==1)]
    return dict(state="receiving",interval_seconds=60,mode="bounded_diagnostic",instrument=list(INSTRUMENT),
                chart=dict(closed=closed,current=bar(CURRENT,open,high,low,close),
                           generation=1,execution_eligible=False))


def scenarios():
    """Hand-labelled expected outcomes, independently stated before evaluation."""
    identity_changed=_snapshot()
    identity_changed["chart"]["closed"][0]["token"]="999"
    return (
       Scenario("quiet",_snapshot(),AS_OF,"normal",(),expected_gap="normal",expected_five="normal"),
       Scenario("subthreshold_excursion",_snapshot(low="99.26"),AS_OF,"normal",()),
       Scenario("one_minute_warning",_snapshot(high="100",low="99",close="99"),AS_OF,"warning",
                (("primary","down","warning"),),CURRENT),
       Scenario("flash_fall_recovered_close",_snapshot(low="95"),AS_OF,"critical",
                (("primary","down","critical"),),CURRENT),
       Scenario("adverse_upside_spike",_snapshot(high="105"),AS_OF,"critical",
                (("primary","up","critical"),),CURRENT),
       Scenario("two_sided_excursion",_snapshot(high="104",low="95"),AS_OF,"critical",
                (("primary","down","critical"),("observed_excursion","up","critical")),CURRENT),
       Scenario("observed_contiguous_opening_gap",_snapshot(open="95",high="95.20",low="94.80",close="95"),AS_OF,"critical",
                (("primary","down","critical"),("observed_opening_gap","down","critical")),CURRENT,
                expected_gap="critical",expected_five="critical"),
       Scenario("missing_previous_minute_not_price_gap",_snapshot(missing=True),AS_OF,"normal",(),
                expected_gap="unavailable",expected_five="unavailable"),
       Scenario("stale_bucket",_snapshot(low="95"),CURRENT+62000,"unavailable",(),
                expected_reason="stale_or_future_bucket"),
       Scenario("future_bucket",_snapshot(low="95"),CURRENT-2001,"unavailable",(),
                expected_reason="stale_or_future_bucket"),
       Scenario("observation_identity_changed",identity_changed,AS_OF,"unavailable",(),
                expected_reason="observation_identity_changed"),
       Scenario("invalid_ohlc",_snapshot(high="99.9"),AS_OF,"unavailable",(),
                expected_reason="invalid_observations"),
       Scenario("halt_hypothesis_without_observations",None,AS_OF,"unavailable",(),
                expected_reason="inactive_or_non_minute_feed",external_condition="exchange_halt_unverified"),
       Scenario("broker_outage_hypothesis_without_observations",dict(state="unavailable"),AS_OF,"unavailable",(),
                expected_reason="inactive_or_non_minute_feed",external_condition="broker_outage_unverified"),
    )


def actual_candidates(evidence):
    # Mirror the existing chart notice observer's primary plus supplementary
    # candidates; actual PG fixture also verifies its real durable event set.
    alerts=additional_alerts(evidence)
    if evidence["state"] in ("warning","critical"):
        alerts.insert(0,dict(kind="primary",**{k:evidence[k] for k in
            ("direction","state","return_pct","minutes","last_ms")}))
    return alerts


def evaluate_scenario(case):
    evidence=evaluate_snapshot(case.snapshot,expected_instrument=INSTRUMENT,now_ms=case.now_ms)
    alerts=actual_candidates(evidence)
    expected=Counter(case.expected_alerts)
    actual=Counter((a["kind"],a["direction"],a["state"]) for a in alerts)
    mismatch=[]
    for label,want,got in (
        ("state",case.expected_state,evidence["state"]),
        ("reason",case.expected_reason,evidence.get("reason")),
        ("gap",case.expected_gap,evidence.get("observed_gap",{}).get("state")),
        ("five_minute",case.expected_five,next((w["state"] for w in evidence.get("windows",[]) if w["minutes"]==5),None)),
    ):
        if want is not None and want!=got:mismatch.append(dict(field=label,expected=want,observed=got))
    decisions=[dict(a,synthetic_detection_bucket_delta=None if case.label_bucket_ms is None
                    else (a["last_ms"]-case.label_bucket_ms)//MINUTE) for a in alerts]
    return dict(name=case.name,expected_state=case.expected_state,observed_state=evidence["state"],
                expected_alerts=[list(a) for a in sorted(expected.elements())],observed_alerts=decisions,
                expected_reason=case.expected_reason,observed_reason=evidence.get("reason"),
                expected_gap=case.expected_gap,observed_gap=evidence.get("observed_gap",{}).get("state"),
                expected_five=case.expected_five,observed_five=next((w["state"] for w in evidence.get("windows",[]) if w["minutes"]==5),None),
                external_condition=case.external_condition,unexpected_alert_count=sum((actual-expected).values()),
                missing_alert_count=sum((expected-actual).values()),evidence_mismatches=mismatch,
                execution_eligible=False,live=False)


def run_scenarios():
    rows=[evaluate_scenario(case) for case in scenarios()]
    unexpected=sum(r["unexpected_alert_count"] for r in rows)
    missed=sum(r["missing_alert_count"] for r in rows)
    mismatches=sum(len(r["evidence_mismatches"]) for r in rows)
    return dict(synthetic_only=True,label_scope="fixed_hand_labelled_fixture_not_market_ground_truth",
                actual_detection_latency_measured=False,actual_delivery_latency_measured=False,
                market_false_positive_rate_measured=False,live=False,execution_eligible=False,
                scenario_count=len(rows),expected_alert_count=sum(len(r["expected_alerts"]) for r in rows),
                observed_alert_count=sum(len(r["observed_alerts"]) for r in rows),
                synthetic_unexpected_alert_count=unexpected,synthetic_missing_alert_count=missed,
                evidence_mismatch_count=mismatches,passed=not(unexpected or missed or mismatches),scenarios=rows)


if __name__=="__main__":
    result=run_scenarios()
    print(json.dumps(result,indent=2,sort_keys=True))
    raise SystemExit(0 if result["passed"] else 1)
