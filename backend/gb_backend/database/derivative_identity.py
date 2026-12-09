"""Canonical identities for the existing Dhan/Upstox archive formats.

Relative rolling strikes are not listed contracts; legacy futures volumes are
not exact contract series. Keep provider identity separate from display labels.
"""
from decimal import Decimal,InvalidOperation,ROUND_HALF_EVEN,localcontext
from hashlib import sha256
import json
import re

from .reference_plans import canonical,digest,hash_text,checked_day

ARCHIVES=("dhan","upstox_option","upstox_future_proxy")
INDICES={"N50":"NSE_FNO","BN":"NSE_FNO","FIN":"NSE_FNO","SEN":"BSE_FNO"}
INSTRUMENTS=("OPTIDX","OPTSTK","FUTIDX","FUTSTK","INDEX","EQUITY")
DHAN_FIELDS=("open","high","low","close","volume","iv","oi","strike","spot")
DHAN_SEGMENTS=("NSE_FNO","BSE_FNO","NSE_EQ","BSE_EQ","IDX_I")
STRIKE_LABEL=re.compile(r"ATM(?:[+-][1-9][0-9]?)?\Z")
UPSTOX_KEY=re.compile(r"(NSE_FO|BSE_FO)\|[A-Za-z0-9_.| /:-]{1,220}\Z")
SAFE_SYMBOL=re.compile(r"[A-Za-z0-9][A-Za-z0-9 &()._/-]{0,159}\Z")
MAX_COUNT=9223372036854775807
Q=Decimal("0.00000001")


def integer(v,lo=0,hi=MAX_COUNT):
    if type(v) is not int or not lo<=v<=hi:
        raise ValueError("invalid archive integer")
    return v


def decimal_number(value,*,nullable=False,positive=False):
    if value is None and nullable:return None
    if type(value) not in (str,int,float,Decimal) or len(str(value))>96:
        raise ValueError("invalid archive number")
    try:d=Decimal(str(value))
    except (ValueError,InvalidOperation,TypeError):
        raise ValueError("invalid archive number") from None
    if not d.is_finite() or not 0<=d<Decimal("1000000000000") or positive and d<=0:
        raise ValueError("archive number outside bounds")
    with localcontext() as ctx:
        ctx.prec=40
        d=d.quantize(Q,rounding=ROUND_HALF_EVEN)
    if d>=Decimal("1000000000000") or positive and d<=0:raise ValueError("price precision overflow or underflow")
    if not d:d=Decimal(0).quantize(Q)
    return format(d,"f")


def count(value):
    if value is None:return None
    if type(value) not in (str,int,float,Decimal) or len(str(value))>96:raise ValueError("invalid volume or OI")
    try:v=Decimal(str(value))
    except (ValueError,InvalidOperation,TypeError):
        raise ValueError("invalid volume or OI") from None
    if not v.is_finite() or not 0<=v<=MAX_COUNT or v!=v.to_integral_value():
        raise ValueError("invalid volume or OI")
    return int(v)


def optional_flag(value):
    if value is None:return None
    if type(value) is not int or value not in (0,1):raise ValueError("invalid legacy boolean")
    return bool(value)


def security_id(value):
    if type(value) is int:value=str(value)
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,20}",value) or int(value)<=0:
        raise ValueError("invalid Dhan security identity")
    return value


def series(archive,key,kind,segment,instrument,interval,*,underlying=None,expiry=None,side=None,strike=None,lot=None,metadata):
    if archive not in ARCHIVES:raise ValueError("invalid archive")
    series_id=digest([archive,key])
    row=dict(series_id=series_id,archive=archive,source_key=key,identity_kind=kind,
             underlying=underlying,segment=segment,instrument_kind=instrument,interval_minutes=interval,
             expiry=expiry,option_type=side,strike=strike,lot_size=lot,metadata=metadata)
    return dict(row,metadata_digest=digest(row))


def dhan_identity(key,endpoint,raw):
    hash_text(key)
    if not isinstance(raw,str) or len(raw)>4096:raise ValueError("invalid Dhan source spec")
    if endpoint not in ("intraday","historical","rollingoption"):
        raise ValueError("unsupported Dhan archive endpoint")
    if sha256((endpoint+raw).encode()).hexdigest()!=key:
        raise ValueError("Dhan series digest mismatch")
    spec=json.loads(raw)
    if not isinstance(spec,dict) or json.dumps(spec,sort_keys=True,separators=(",",":"))!=raw:
        raise ValueError("noncanonical Dhan source spec")
    required={"securityId","exchangeSegment","instrument"}
    allowed=required|{"oi","interval"}
    rolling=endpoint=="rollingoption"
    if rolling:
        extra={"expiryFlag","expiryCode","strike","drvOptionType","requiredData"}
        required|=extra|{"interval"}
        allowed|=extra
    elif endpoint=="intraday":required.add("interval")
    if not required<=set(spec)<=allowed:
        raise ValueError("unexpected Dhan spec fields")
    sid=security_id(spec["securityId"])
    segment=spec["exchangeSegment"];instrument=spec["instrument"]
    if segment not in DHAN_SEGMENTS or instrument not in INSTRUMENTS:
        raise ValueError("invalid Dhan segment or instrument")
    if "oi" in spec and type(spec["oi"]) is not bool:raise ValueError("invalid Dhan OI flag")
    if instrument.startswith(("OPT","FUT")) and segment not in ("NSE_FNO","BSE_FNO"):
        raise ValueError("invalid derivative segment")
    if instrument=="INDEX" and segment!="IDX_I" or instrument=="EQUITY" and segment not in ("NSE_EQ","BSE_EQ"):
        raise ValueError("invalid spot segment")
    if endpoint=="historical":
        if "interval" in spec:raise ValueError("daily source has no minute interval")
        interval=0
    else:
        if spec["interval"] not in ("1","5","15","25","60"):raise ValueError("unsupported Dhan interval")
        interval=int(spec["interval"])
    side=None
    if rolling:
        if instrument not in ("OPTIDX","OPTSTK") or spec["expiryFlag"] not in ("WEEK","MONTH"):
            raise ValueError("invalid rolling expiry selector")
        integer(spec["expiryCode"],1,24)
        if not isinstance(spec["strike"],str) or not STRIKE_LABEL.fullmatch(spec["strike"]):
            raise ValueError("invalid rolling strike selector")
        if spec["drvOptionType"] not in ("CALL","PUT") or spec["requiredData"]!=list(DHAN_FIELDS):
            raise ValueError("invalid rolling option fields")
        side="CE" if spec["drvOptionType"]=="CALL" else "PE"
    # Numeric security IDs alone do not identify a current NSE symbol or expiry.
    return series("dhan",key,"rolling_relative" if rolling else "provider_security",
                  segment,instrument,interval,side=side,
                  metadata=dict(endpoint=endpoint,spec=spec,security_id=sid))


def dhan_contract_master(evidence,*,source_series=None,now=None):
    """Normalize observed contract metadata, not candles or permission to trade.

    A master row may enrich a matching explicit-security archive. It must
    never turn a relative rolling selector into a fixed contract identity.
    """
    from ..brokers.dhan.dhan_manifest import (
        evidence_digest, future_terms, option_terms, validate_future_evidence,
        validate_option_evidence,
    )
    if not isinstance(evidence,dict):
        raise ValueError("invalid Dhan contract metadata")
    instrument=evidence.get("instrument")
    if instrument not in ("FUTIDX","FUTSTK","OPTIDX","OPTSTK"):
        raise ValueError("unsupported Dhan contract metadata")
    spec=dict(exchangeSegment=evidence.get("exchange_segment"),
              securityId=evidence.get("security_id"),instrument=instrument)
    source_id=None
    if source_series is not None:
        verify_identity(source_series)
        if source_series["archive"]!="dhan" or source_series["identity_kind"]!="provider_security":
            raise ValueError("rolling or proxy observations cannot bind exact contract metadata")
        spec=source_series["metadata"]["spec"]
        source_id=source_series["series_id"]
    is_option=instrument.startswith("OPT")
    checked=(validate_option_evidence if is_option else validate_future_evidence)(evidence,spec,now=now)
    terms=(option_terms if is_option else future_terms)(checked)
    return dict(contract_id=digest(["dhan","observed_contract",*terms]),
                source_series_id=source_id,provider="dhan",instrument_kind=instrument,
                exchange_segment=checked["exchange_segment"],security_id=checked["security_id"],
                underlying_security_id=checked["underlying_security_id"],expiry=checked["expiry"],
                strike=checked.get("strike_price"),option_type=checked.get("option_type"),
                lot_size=checked["lot_size"],tick_size=None,source=dict(checked["source"]),
                evidence_digest=evidence_digest(checked),bars_verified=False,order_authority=False)


def upstox_option_identity(key,underlying,expiry,strike,side,weekly,lot,symbol):
    if not isinstance(key,str) or not UPSTOX_KEY.fullmatch(key):
        raise ValueError("invalid archived Upstox contract key")
    if underlying not in INDICES or side not in ("CE","PE"):
        raise ValueError("invalid option contract metadata")
    segment=INDICES[underlying]
    if not key.startswith(("BSE_FO|" if segment=="BSE_FNO" else "NSE_FO|")):
        raise ValueError("option key/underlying segment mismatch")
    expiry=checked_day(expiry)
    strike=decimal_number(strike,positive=True)
    weekly=optional_flag(weekly)
    if lot is not None:integer(lot,1,1000000)
    if symbol is not None and not isinstance(symbol,str):raise ValueError("invalid trading symbol")
    if symbol is not None and not SAFE_SYMBOL.fullmatch(symbol):raise ValueError("invalid trading symbol")
    return series("upstox_option",key,"expired_option",segment,"OPTIDX",1,
                  underlying=underlying,expiry=expiry,side=side,strike=strike,lot=lot,
                  metadata=dict(weekly=weekly,trading_symbol=symbol,price_unit="paise_to_inr",
                                selection="legacy_spot_band",identity_certified=False))


def upstox_future_identity(code):
    if code not in INDICES:raise ValueError("invalid legacy futures identity")
    return series("upstox_future_proxy",code,"continuous_future_proxy",INDICES[code],"FUTIDX",1,
                  underlying=code,metadata=dict(selection="legacy_nearest_monthly_volume",
                                                contract_expiry_retained=False,prices_retained=False))


def verify_identity(row):
    if not isinstance(row,dict) or not isinstance(row.get("metadata"),dict):
        raise ValueError("invalid archive identity")
    archive=row["archive"]
    if archive=="dhan":
        meta=row["metadata"]
        expected=dhan_identity(row["source_key"],meta["endpoint"],
                               json.dumps(meta["spec"],sort_keys=True,separators=(",",":")))
    elif archive=="upstox_option":
        meta=row["metadata"]
        weekly=meta["weekly"]
        if weekly is not None and type(weekly) is not bool:raise ValueError("invalid weekly metadata")
        expected=upstox_option_identity(row["source_key"],row["underlying"],row["expiry"],row["strike"],
                                        row["option_type"],int(weekly) if weekly is not None else None,
                                        row["lot_size"],meta["trading_symbol"])
    elif archive=="upstox_future_proxy":
        expected=upstox_future_identity(row["source_key"])
    else:raise ValueError("invalid source identity")
    # Python equality treats booleans and integer values as interchangeable.
    # The retained digest and import schema do not: verify the actual canonical
    # bytes, including nested metadata and exact integer/boolean types.
    if canonical(expected)!=canonical(row):raise ValueError("archive identity mismatch")
    return row
