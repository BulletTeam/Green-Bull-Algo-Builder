"""Owner-pinned, explicitly assumed model IV from exact retained matched closes."""
from datetime import date,datetime,time
from decimal import Decimal as D,DecimalException
import math,re
from zoneinfo import ZoneInfo
from .lab_layout import ident
from .research_evidence import canonical
from .derivative_research import _engine
from .market_workbench import decimal,fmt
from .option_archive_snapshot import KIND as ARCHIVE_KIND

KIND="option_sheet_model_iv_v1"
EXCHANGE="OPTION_MODEL_IV"
TIMEFRAME="model_iv"
IST=ZoneInfo("Asia/Kolkata")
_HASH=re.compile(r"[0-9a-f]{64}")

def _hash(x):
    if not isinstance(x,str) or not _HASH.fullmatch(x):raise ValueError("invalid exact source digest")
    return x

def parse_scope(body):
    if not isinstance(body,dict) or set(body)!={"report_id","series_id","close_ms","rate_pct","expiry_cutoff_ist","expected_sha256"}:
        raise ValueError("explicit saved option source and model assumptions required")
    ident(body["report_id"]);_hash(body["series_id"])
    if type(body["close_ms"]) is not int or not 0<body["close_ms"]<2**53 or body["close_ms"]%60000:
        raise ValueError("select an exact retained completed minute")
    if not isinstance(body["expiry_cutoff_ist"],str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]",body["expiry_cutoff_ist"]):
        raise ValueError("explicit nominal expiry cutoff HH:MM IST required")
    if body["expected_sha256"] is not None:_hash(body["expected_sha256"])
    rate=decimal(body["rate_pct"],-10,30)
    if rate.as_tuple().exponent < -8:raise ValueError("rate precision exceeds eight decimal places")
    return dict(body,rate_pct=fmt(rate))

def _exact(receipt,rid):
    if (not isinstance(receipt,dict) or receipt.get("private") is not True or receipt.get("report_id")!=rid
            or not isinstance(receipt.get("report"),dict)):
        raise ValueError("exact owner saved evidence required")
    r=receipt["report"];digest=_hash(receipt.get("evidence_sha256"))
    if canonical(r)[1]!=digest or r.get("live") is not False or r.get("execution_eligible") is not False:
        raise ValueError("saved evidence integrity mismatch")
    return r,digest

def prepare(receipt,body,engine=None):
    scope=parse_scope(body);r,report_hash=_exact(receipt,scope["report_id"])
    if (r.get("snapshot_kind")!=ARCHIVE_KIND or r.get("exchange")!="OPTION_ARCHIVE" or r.get("timeframe")!="intraday"
        or r.get("source")!="central_upstox_option_archive" or r.get("point_in_time_verified") is not False):
        raise ValueError("exact retained central option archive snapshot required")
    source=r["source_scope"];source_hash=_hash(r["source_snapshot_sha256"])
    if source_hash!=canonical(dict(scope=source,spot=r["bars"],series=r["series"],pairs=r["pairs"]))[1]:
        raise ValueError("archive source scope digest mismatch")
    if source.get("source_acquisition_available") is not False:raise ValueError("unexpected archived acquisition semantics")
    series=[x for x in r["series"] if x["contract"]["series_id"]==scope["series_id"]]
    if len(series)!=1:raise ValueError("exact archived contract not selected")
    series=series[0];contract=series["contract"]
    close_ms=scope["close_ms"]
    option=[row for row in series["points"] if row["close_ms"]==close_ms]
    spot=[row for row in r["bars"] if row["close_ms"]==close_ms]
    if len(option)!=1 or len(spot)!=1:raise ValueError("exact synchronized retained close unavailable")
    option=option[0];spot=spot[0]
    stamp=datetime.fromtimestamp(close_ms/1000,IST)
    if (stamp.isoformat()!=spot["close_time"] or spot["close_time"]!=option["close_time"] or spot["minute"]!=option["minute"]
            or stamp.date().isoformat()!=source["day"] or contract["expiry"]!=source["expiry"]
            or contract.get("identity_certified") is not False or contract["option_type"] not in ("CE","PE")):
        raise ValueError("exact archive contract/time evidence mismatch")
    try:premium,spot_price,strike=(D(str(v)) for v in (option["close"],spot["close"],contract["strike"]))
    except (ValueError,DecimalException):raise ValueError("invalid retained price evidence") from None
    if not all(v.is_finite() and 0<=v<D("1e12") for v in (premium,spot_price,strike)) or spot_price<=0 or strike<=0:
        raise ValueError("invalid retained price evidence")
    if option.get("spot_close") is not None and D(option["spot_close"])!=spot_price:raise ValueError("paired spot identity mismatch")
    expiry=date.fromisoformat(source["expiry"])
    hh,mm=map(int,scope["expiry_cutoff_ist"].split(":"))
    cutoff=datetime.combine(expiry,time(hh,mm),IST)
    remaining_seconds=int((cutoff-stamp).total_seconds());years=remaining_seconds/(365*86400);rate=D(scope["rate_pct"])
    side=contract["option_type"];value=None;repriced=None;state="unavailable_expired_or_model_bounds"
    if years>0 and premium>0:
        discounted=strike*(-rate/100*D(str(years))).exp()
        lower=max(D(0),spot_price-discounted if side=="CE" else discounted-spot_price)
        upper=spot_price if side=="CE" else discounted
        if lower<premium<upper:
            engine=engine or _engine()
            sigma=float(engine.bs_iv([float(premium)],[float(spot_price)],float(strike),[years],side,r=float(rate/100))[0])
            if math.isfinite(sigma) and .005<sigma<4:
                price=float(engine.bs_price(float(spot_price),float(strike),years,sigma,side,r=float(rate/100)))
                if math.isfinite(price) and abs(price-float(premium))<=max(1e-6,float(premium)*1e-6):
                    value=fmt(D(str(sigma))*100);repriced=fmt(D(str(price)));state="model_implied_from_matched_close"
    source_receipt=dict(report_id=scope["report_id"],evidence_sha256=report_hash,archive_scope_sha256=source_hash,
        source="central_upstox_option_archive",underlying=source["underlying"],day=source["day"],expiry=source["expiry"],
        contract=contract,close_ms=close_ms,closed_at=stamp.isoformat(),
        option_row=option,option_row_sha256=canonical(option)[1],spot_row=spot,spot_row_sha256=canonical(spot)[1],
        source_batch_sha256=_hash(option["source_batch_sha256"]),source_acquired_at=None,point_in_time_verified=False)
    return dict(snapshot_kind=KIND,exchange=EXCHANGE,symbol=source["underlying"]+" "+side+" "+str(strike)+" "+source["expiry"],
        timeframe=TIMEFRAME,as_of=stamp.isoformat(),bars=[],source="model_inversion_of_exact_retained_completed_closes",
        state=state,implied_volatility_pct=value,repriced_premium=repriced,unit="model_IV_percent",
        assumptions=dict(risk_free_rate_pct=scope["rate_pct"],nominal_expiry_cutoff_ist=cutoff.isoformat(),
                         remaining_seconds=remaining_seconds,year_fraction=str(max(years,0)),year_basis=365,dividend_yield_assumed_zero=True),
        source_receipt=source_receipt,provider_reported=False,point_in_time_verified=False,live=False,execution_eligible=False,
        method="European Black-Scholes inversion of exact matched retained minute closes; nominal user-assumed expiry cutoff and fixed risk-free rate; strict discounted bounds and repricing tolerance; not a provider IV, forecast, quote or fill.")

def pinned_value(receipt):
    rid=ident(receipt.get("report_id"))
    r,digest=_exact(receipt,rid)
    if (r.get("snapshot_kind")!=KIND or r.get("exchange")!=EXCHANGE or r.get("timeframe")!=TIMEFRAME
            or r.get("unit")!="model_IV_percent" or r.get("provider_reported") is not False
            or r.get("point_in_time_verified") is not False):
        raise ValueError("exact modeled IV pin required")
    s=r["source_receipt"];ident(s["report_id"]);_hash(s["evidence_sha256"]);_hash(s["archive_scope_sha256"])
    if canonical(s["option_row"])[1]!=s["option_row_sha256"] or canonical(s["spot_row"])[1]!=s["spot_row_sha256"]:
        raise ValueError("modeled IV source row digest mismatch")
    value=r.get("implied_volatility_pct")
    if value is not None:
        if r["state"]!="model_implied_from_matched_close" or not D("0.5")<D(value)<400:raise ValueError("invalid modeled IV value")
    elif r["state"]!="unavailable_expired_or_model_bounds":raise ValueError("invalid modeled IV state")
    evidence=dict(symbol=r["symbol"],exchange=EXCHANGE,field="IV",unit=r["unit"],day=s["day"],fetched_at=None,as_of=r["as_of"],provider_reported=False,
      report_id=rid,evidence_sha256=digest,source_report_id=s["report_id"],source_report_sha256=s["evidence_sha256"],
      source_archive_sha256=s["archive_scope_sha256"],contract_series_id=s["contract"]["series_id"],
      close_ms=s["close_ms"],source_batch_sha256=s["source_batch_sha256"],source_acquired_at=None,
      option_row_sha256=s["option_row_sha256"],spot_row_sha256=s["spot_row_sha256"],assumptions=r["assumptions"])
    return dict(exchange=EXCHANGE,symbol=rid,bars=[],model_iv=value,model_iv_evidence=evidence,report_id=rid,evidence_sha256=digest)
