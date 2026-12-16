"""Project an exact historical Advisor run into the Builder's draft contract.

Internal adapter only. The authenticated replay caller must provide the
dataset receipt and input from the same verified read under the engine lock.
Never call this with request JSON masquerading as an engine result.
"""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
import math
import re
from uuid import UUID

_PROFILES = ("safe", "bal", "agg")
_HASH = re.compile(r"[0-9a-f]{64}")
_MAX_DRAFT_BYTES = 131072
_MIN_TRADES = 20
_MIN_DAYS = 10


def _sha(value):
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def _metrics(value):
    if not isinstance(value, dict):
        return None
    n, days, net, dd = (value.get(k) for k in ("trades", "trade_days", "net", "drawdown"))
    if (type(n) is not int or type(days) is not int or
            not _MIN_DAYS <= days <= n or n < _MIN_TRADES or
            any(type(v) not in (int, float) or not math.isfinite(v) for v in (net, dd)) or dd < 0):
        return None
    return dict(trades=n, trade_days=days, net=net, drawdown=dd)


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def project_advisor_profiles(*, owner, saved, dataset, expected_dataset_sha256, research, normalize):
    """Expose at most three drafts, never generic mutations or raw research."""
    owner = str(UUID(str(owner)))
    sid = str(UUID(str(saved["strategy_id"])))
    snapshot = saved["snapshot_hash"]
    instrument = saved["instrument"]
    if not _sha(snapshot) or instrument not in ("BN", "N50", "FIN", "SEN"):
        raise ValueError("invalid saved Advisor scope")
    digest = dataset.get("dataset_sha256")
    if (dataset.get("state") != "stored_history" or dataset.get("calendar_verified") is not True or
            dataset.get("gaps") != [] or not _sha(digest) or
            digest != expected_dataset_sha256 or dataset.get("scope", {}).get("instrument") != instrument):
        raise ValueError("Advisor history changed")
    original = saved["settings"]
    if sha256(_canonical(original).encode("utf-8")).hexdigest() != snapshot:
        raise ValueError("Advisor revision changed")
    normalized = normalize(deepcopy(original))
    # The direct replay changes only dates. When a draft is emitted, restore
    # the actual saved date controls (including blanks) without changing any
    # other saved general setting.
    replay = deepcopy(original)
    scope = dataset["scope"]
    try:
        first, last = (scope[k] for k in ("first", "last"))
        if date.fromisoformat(first).isoformat() != first or date.fromisoformat(last).isoformat() != last or first > last:
            raise ValueError
    except (KeyError, ValueError, TypeError):
        raise ValueError("invalid exact Advisor history dates") from None
    replay["general"].update({"from": first, "to": last})
    replay_general = normalize(replay)["general"]
    identity = dict(owner_id=owner, strategy_id=sid, snapshot_hash=snapshot,
                    instrument=instrument, dataset_sha256=digest, historical_only=True,
                    execution_eligible=False, live_orders_enabled=False)
    indexed = {}
    rows = research.get("profiles")
    if not isinstance(rows, list) or len(rows) > len(_PROFILES):
        return dict(identity, profiles=[])
    active = [i for i, c in enumerate(normalized["cases"]) if c.get("on", True) is True]
    for row in rows:
        if not isinstance(row, dict) or row.get("key") not in _PROFILES or row["key"] in indexed:
            return dict(identity, profiles=[])
        indexed[row["key"]] = row
    profiles = []
    for key in _PROFILES:
        row = indexed.get(key, {})
        comparison, draft = row.get("apply_comparison"), row.get("builder_draft")
        if (not isinstance(comparison, dict) or comparison.get("eligible") is not True or
                comparison.get("reason") != "strict_pareto_on_test" or
                comparison.get("basis") != "same_untouched_test_after_modeled_costs" or
                not isinstance(draft, dict)):
            continue
        try:
            old, new = (_metrics(comparison.get(k)) for k in ("baseline", "candidate"))
            if (old is None or new is None or new["net"] < old["net"] or
                    new["drawdown"] > old["drawdown"] or
                    (new["net"], new["drawdown"]) == (old["net"], old["drawdown"])):
                continue
            case_index = draft.get("case_index")
            settings = draft.get("settings")
            if (type(case_index) is not int or active != [case_index] or draft.get("profile") != key or
                    draft.get("scope") != "selected_case_only" or draft.get("historical_only") is not True or
                    draft.get("execution_eligible") is not False or not isinstance(settings, dict) or
                    set(settings) != {"general", "cases", "ind"} or
                    not isinstance(settings["cases"], list) or not 0 <= case_index < len(settings["cases"]) or
                    len(settings["cases"]) != len(normalized["cases"]) or
                    not isinstance(settings["cases"][case_index], dict) or
                    settings["cases"][case_index].get("on") is not True):
                continue
            if (_canonical(settings["general"]) != _canonical(replay_general) or
                    any(_canonical(c) != _canonical(normalized["cases"][i])
                        for i, c in enumerate(settings["cases"]) if i != case_index) or
                    (_canonical(settings["cases"][case_index]) == _canonical(normalized["cases"][case_index]) and
                     _canonical(settings["ind"]) == _canonical(normalized["ind"]))):
                continue
            canonical = _canonical(settings)
            encoded = canonical.encode("utf-8")
            if len(encoded) > _MAX_DRAFT_BYTES:
                continue
            actual = sha256(encoded).hexdigest()
            if actual != draft.get("settings_sha256"):
                continue
            staged = dict(settings, general=original["general"])
            canonical = _canonical(staged)
            encoded = canonical.encode("utf-8")
            if len(encoded) > _MAX_DRAFT_BYTES:
                continue
            actual = sha256(encoded).hexdigest()
        except (ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
            continue
        profiles.append(dict(identity, candidate_validated=True, test_comparison=dict(baseline=old, candidate=new),
                             builder_draft=dict(profile=key, case_index=case_index, settings_json=canonical,
                                                settings_sha256=actual, scope="selected_case_only",
                                                historical_only=True, execution_eligible=False)))
    return dict(identity, profiles=profiles)
