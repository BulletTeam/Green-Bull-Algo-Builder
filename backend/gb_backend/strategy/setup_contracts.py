"""Exact selected-expiry, fixed-strike archived option condition evidence.

No contract selection, quote reconstruction, dynamic strike replay, order or
execution authority. Retained observations do not certify exchange metadata.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from gb_backend.ai.research_evidence import canonical
from gb_backend.database.derivative_identity import verify_identity

IST = timezone(timedelta(hours=5, minutes=30))
EPOCH = date(1970,1,1)


def selected_key(leg):
    if leg["exp"] == "selected" and leg["strike"]["mode"] == "fixed":
        return leg["expiry_date"], leg["opt"], Decimal(str(leg["strike"]["fixed"]))
    return None


def selected_keys(settings):
    return sorted({key for c in settings["cases"] if c["on"] for leg in c["legs"]
                   if (key := selected_key(leg)) is not None})


def exact_contracts(instrument, data, first, last, wanted):
    if data is None:
        return {}
    scope = data["scope"]
    if (scope["instrument"] != instrument or scope["option_archive"] != "upstox_option" or
            scope["first"] != first.isoformat() or scope["last"] != last.isoformat()):
        raise ValueError("wrong historical contract archive scope")
    by_key = {}
    by_id = {}
    for original in data["contracts"]:
        c = verify_identity(original)
        if (c["underlying"] != instrument or c["archive"] != "upstox_option" or
                c["identity_kind"] != "expired_option" or c["interval_minutes"] != 1):
            raise ValueError("wrong archived option identity")
        key = c["expiry"], c["option_type"], Decimal(c["strike"])
        if key not in wanted:
            raise ValueError("unexpected exact setup contract")
        if key in by_key or c["series_id"] in by_id:
            raise ValueError("ambiguous archived option identity")
        item = {"identity": c, "days": {}}
        by_key[key] = by_id[c["series_id"]] = item
    for r in data["options"]:
        if r["series_id"] not in by_id or r["revision_epoch"] != 0:
            raise ValueError("wrong archived option observation")
        local = datetime.fromtimestamp(r["ts"], IST)
        if (local.second or local.microsecond or local.date().isoformat() != r["trade_day"] or
                not first<=local.date()<=last or not 555<=local.hour*60+local.minute<930):
            raise ValueError("wrong archived option minute")
        m = (local.date()-EPOCH).days*1440+local.hour*60+local.minute
        bucket = by_id[r["series_id"]]["days"].setdefault(r["trade_day"], [])
        if bucket and m <= bucket[-1]["minute"]:
            raise ValueError("duplicate or unordered archived option minute")
        if r["volume_zero_ambiguous"] and r["volume"] not in (0,"0"):
            raise ValueError("invalid ambiguous volume")
        bucket.append(dict(minute=m,open=r["open"],high=r["high"],low=r["low"],close=r["close"],
                           volume=None if r["volume_zero_ambiguous"] else r["volume"],
                           batch_digest=r["batch_digest"],volume_zero_ambiguous=r["volume_zero_ambiguous"]))
    return by_key


def leg_evidence(engine, leg, contracts, day):
    # Import only after setup_scan module initialization.
    from .setup_scan import complete_data
    key = selected_key(leg)
    if key is None:
        return {"state":"exact_selected_expiry_and_fixed_strike_required"}, None
    expiry, side, strike = key
    base = dict(expiry=expiry,option_type=side,strike=str(strike))
    if day.isoformat() > expiry:
        return dict(base,state="expired_before_day"), None
    binding = contracts.get(key)
    if binding is None:
        return dict(base,state="exact_archived_contract_unavailable"), None
    rows = binding["days"].get(day.isoformat(), [])
    c = binding["identity"]
    data = complete_data(engine,rows,day)
    result = dict(base,series_id=c["series_id"],source_key=c["source_key"],
                  metadata_digest=c["metadata_digest"],observed_minutes=len(rows),
                  observation_sha256=canonical(rows)[1],
                  state="complete_nominal_contract_session" if data is not None else "missing_or_incomplete_contract_session")
    if data is not None:
        data.setup_close_by_minute={r["minute"]+1:str(r["close"]) for r in rows}
    return result, data


def attach_sample_closes(evidence, samples):
    """Use only the minute ending at the signal close, never the next open."""
    for entry, data in evidence:
        if data is None:
            continue
        close_by_minute=data.setup_close_by_minute
        entry["sample_closes"]=[]
        for sample in samples:
            when=datetime.fromisoformat(sample["closed_at"])
            minute=(when.date()-EPOCH).days*1440+when.hour*60+when.minute
            if minute not in close_by_minute:
                raise ValueError("exact closed option sample minute unavailable")
            entry["sample_closes"].append(dict(closed_at=sample["closed_at"],close=close_by_minute[minute]))
