"""Canonical, bounded historical input for the existing Builder engine.

GB-01-11: no SQLite runtime connection, no provider requests, no data writes.
The caller explicitly selects the spot source and archived exact option source.
The result is research/backtest input only, never a live quote or order binding.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
import sys

from sqlalchemy import text
from .pg_index_minutes import INSTRUMENTS, SOURCES, EPOCH
from .derivative_plans import IST, WALL_EPOCH, completed_range, wall_bounds, epoch_bounds
from .derivative_identity import verify_identity
from .derivative_reader import series_row
from .reference_plans import digest

MAX_DAYS = 31
MAX_OPTION_ROWS = 250000
MAX_CONTRACTS = 1000
MAX_EXACT_FLOAT_INT = 2**53


def q(c,statement,**params):
    return c.execute(text(statement),params)


def request_scope(body,*,today=None):
    if not isinstance(body,dict) or set(body)!={"instrument","first","last","spot_source","option_archive"}:
        raise ValueError("invalid historical dataset scope")
    if body["instrument"] not in INSTRUMENTS or body["spot_source"] not in SOURCES:
        raise ValueError("explicit supported instrument and spot source required")
    if body["option_archive"] not in (None,"upstox_option"):
        raise ValueError("only retained exact option keys supported; no rolling-strike substitution")
    first,last=completed_range(body["first"],body["last"],today)
    if (last-first).days>=MAX_DAYS:
        raise ValueError("historical dataset window exceeds 31 calendar days")
    return dict(body),first,last


def _spot_rows(c,scope,first,last):
    lo,hi=wall_bounds(first,last)
    cap=((last-first).days+1)*375
    rows=q(c,"""SELECT minute,open,high,low,close,volume
        FROM gb_market.index_minute_bars WHERE instrument=:instrument AND source=:source
        AND minute>=:lo AND minute<:hi ORDER BY minute LIMIT :cap""",
        instrument=scope["instrument"],source=scope["spot_source"],lo=lo,hi=hi,cap=cap+1).mappings().all()
    if len(rows)>cap or any(not 555<=r["minute"]%1440<930 for r in rows):
        raise ValueError("historical window includes unsupported non-nominal session minutes")
    return [dict(r) for r in rows]


def _option_rows(c,scope,first,last):
    if scope["option_archive"] is None:return [],[]
    lo,hi=epoch_bounds(first,last)
    # Selection mirrors the existing Builder expiry horizon, but reads only
    # exact retained source keys, never Dhan rolling or nearest-future proxies.
    params=dict(instrument=scope["instrument"],first=first,expiry_limit=last+timedelta(days=45),lo=lo,hi=hi)
    raw=q(c,"""SELECT s.* FROM gb_market.derivative_series s
        WHERE s.archive='upstox_option' AND s.identity_kind='expired_option'
          AND s.underlying=:instrument AND s.interval_minutes=1
          AND s.expiry BETWEEN :first AND :expiry_limit
          AND EXISTS(SELECT 1 FROM gb_market.derivative_observations b
            WHERE b.series_id=s.series_id AND b.ts>=:lo AND b.ts<:hi)
        ORDER BY s.expiry,s.option_type,s.strike,s.series_id LIMIT :cap""",
        **params,cap=MAX_CONTRACTS+1).mappings().all()
    if len(raw)>MAX_CONTRACTS:raise ValueError("historical contract budget exceeded")
    contracts=[verify_identity(series_row(r)) for r in raw]
    keys=set()
    for item in contracts:
        key=(item["expiry"],item["option_type"],Decimal(item["strike"]))
        if key in keys:raise ValueError("ambiguous retained option identity for Builder strike key")
        keys.add(key)
    if not contracts:return [],[]
    rows=q(c,"""SELECT b.series_id,b.ts,b.trade_day,b.open,b.high,b.low,b.close,b.volume,b.oi,
            b.volume_zero_ambiguous,b.oi_zero_ambiguous,b.revision_epoch,b.batch_digest
        FROM gb_market.derivative_observations b
        WHERE b.series_id=ANY(:ids) AND b.ts>=:lo AND b.ts<:hi
        ORDER BY b.series_id,b.ts,b.revision_epoch LIMIT :cap""",
        ids=[r["series_id"] for r in contracts],lo=lo,hi=hi,cap=MAX_OPTION_ROWS+1).mappings().all()
    if len(rows)>MAX_OPTION_ROWS:raise ValueError("historical option candle budget exceeded")
    previous=None
    for r in rows:
        local=datetime.fromtimestamp(r["ts"],IST)
        identity=(r["series_id"],r["ts"])
        if (r["revision_epoch"]!=0 or identity==previous or local.second or local.microsecond
                or local.date()!=r["trade_day"] or not 555<=local.hour*60+local.minute<930):
            raise ValueError("unsupported exact archived option observation")
        previous=identity
    return contracts,[dict(r) for r in rows]


def _canonical_row(row):
    return {k:(str(v) if isinstance(v,Decimal) else v.isoformat() if isinstance(v,date) else v)
            for k,v in row.items()}


def read_dataset(pool,body,*,today=None):
    if pool.service!="reader":raise ValueError("market reader required")
    scope,first,last=request_scope(body,today=today)
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        spot=_spot_rows(c,scope,first,last)
        contracts,options=_option_rows(c,scope,first,last)
    # Preserve exact integers and unknown fields in the evidence digest, even
    # when the existing numeric engine cannot exactly represent those values.
    data=dict(scope=scope,spot=[_canonical_row(r) for r in spot],
              contracts=contracts,options=[_canonical_row(r) for r in options])
    receipt=dict(scope=scope,spot_rows=len(spot),option_contracts=len(contracts),option_rows=len(options),
                 state="no_spot_history" if not spot else "no_option_history" if scope["option_archive"] and not options else "stored_history",
                 dataset_sha256=digest(data),spot_volume_unknown=sum(r["volume"] is None for r in spot),
                 option_volume_unknown=sum(r["volume"] is None or r["volume_zero_ambiguous"] for r in options),
                 option_oi_unknown=sum(r["oi"] is None or r["oi_zero_ambiguous"] for r in options),
                 option_volume_precision_limited=sum(r["volume"] is not None and r["volume"]>MAX_EXACT_FLOAT_INT for r in options),
                 option_oi_precision_limited=sum(r["oi"] is not None and r["oi"]>MAX_EXACT_FLOAT_INT for r in options),
                 live=False,execution_eligible=False,coverage_verified=False,calendar_verified=False)
    return data,receipt


def engine_count(value,ambiguous=False):
    # Do not round bigint volume/OI or encode unknown as observed zero.
    if value is None or ambiguous or value>MAX_EXACT_FLOAT_INT:return float("nan")
    return float(value)


def builder_input(data,engine):
    """Construct the existing Data object without a SQLite file or another engine.

    No global timeframe mutation. Caller uses the existing RUN_LOCK and normal
    engine timeframe handling for evaluation. No completeness/validity claims.
    """
    np=engine.np
    if not data["spot"]:raise ValueError("historical spot data unavailable")
    D=engine.Data()
    D._bars,D._cache={},{}
    D.t=np.array([r["minute"] for r in data["spot"]],dtype="int64")
    D.o,D.h,D.l,D.c=(np.array([float(r[k]) for r in data["spot"]],dtype="float64")
                      for k in ("open","high","low","close"))
    D.v=np.array([engine_count(r["volume"]) for r in data["spot"]],dtype="float64")
    D.opt,D.opt_liq,D.opt_contract_lot,D.strikes,D.exp_lot,D.exp_range={},{},{},{},{},{}
    D.expiries=[]
    grouped={}
    for row in data["options"]:grouped.setdefault(row["series_id"],[]).append(row)
    expiry_lots={}
    for contract in data["contracts"]:
        rows=grouped[contract["series_id"]]
        ex=engine.day_int(contract["expiry"])
        key=(ex,contract["option_type"],float(contract["strike"]))
        if key in D.opt:raise ValueError("option strike precision collision")
        times=np.array([int((datetime.fromtimestamp(r["ts"],IST)-WALL_EPOCH).total_seconds()//60)
                        for r in rows],dtype="int64")
        D.opt[key]=(times,*(np.array([float(r[k]) for r in rows],dtype="float64")
                             for k in ("open","high","low","close")))
        D.opt_liq[key]=(np.array([engine_count(r["volume"],r["volume_zero_ambiguous"]) for r in rows]),
                        np.array([engine_count(r["oi"],r["oi_zero_ambiguous"]) for r in rows]),1)
        lot=contract["lot_size"]
        if lot is not None:D.opt_contract_lot[key]=lot
        expiry_lots.setdefault(ex,set()).add(lot)
        lo,hi=int(times[0]),int(times[-1])
        if ex in D.exp_range:lo,hi=min(lo,D.exp_range[ex][0]),max(hi,D.exp_range[ex][1])
        D.exp_range[ex]=(lo,hi)
    for ex,lots in expiry_lots.items():
        if len(lots)==1 and None not in lots:D.exp_lot[ex]=next(iter(lots))
    engine._spot_finish(D,lambda *args:None,view=True)
    D.base=1
    engine._opt_finish(D,lambda *args:None)
    return D


def load_builder_dataset(pool,body,*,today=None,engine=None):
    data,receipt=read_dataset(pool,body,today=today)
    if engine is None:
        builder=str(Path(__file__).resolve().parents[3]/"builder")
        if builder not in sys.path:sys.path.insert(0,builder)
        import algo_builder as engine
    return engine,builder_input(data,engine),receipt
