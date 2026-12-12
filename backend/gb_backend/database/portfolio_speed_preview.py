"""Reprice a saved, verified broker holdings book from stored market closes."""
import re
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
import json
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from gb_backend.ai.observed_speed import measure

_LIMIT = 24
_IST = ZoneInfo("Asia/Kolkata")
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&._-]{0,39}", re.ASCII)
_QTY = re.compile(r"[0-9]{1,12}(?:[.][0-9]{1,8})?", re.ASCII)
_VENUE = {"NSE":"NSE","NSE_CM":"NSE","NSE_EQ":"NSE",
          "BSE":"BSE","BSE_CM":"BSE","BSE_EQ":"BSE"}


def _one(row, fields, parse):
    values = set()
    for key in fields:
        value = row.get(key)
        if value is None:
            continue
        valid = parse(value)
        if valid is None:
            return None
        values.add(valid)
    return next(iter(values)) if len(values) == 1 else None


def _parse_symbol(s):
    return s if isinstance(s, str) and _SYMBOL.fullmatch(s) else None


def _parse_quantity(q):
    if type(q) not in (str, int, float, Decimal) or not _QTY.fullmatch(str(q)):
        return None
    x = Decimal(str(q))
    return x if x > 0 else None


def _venue(v):
    return _VENUE.get(v.upper()) if isinstance(v, str) else None


def saved_book(entry):
    """Never fill an unknown venue, quantity or duplicate holding."""
    report = entry.get("reports") or {}
    book = report.get("holdings") or {}
    rows = book.get("data")
    if (entry.get("account_identity_verified") is not True or
        book.get("state") != "reported" or book.get("complete") is not True
        or not isinstance(rows, list) or type(book.get("count")) is not int
        or book["count"] != len(rows)):
        return "incomplete_holdings", {}, 0
    if not rows:
        return "no_holdings", {}, 0
    if len(rows) > _LIMIT:
        return "position_limit", {}, len(rows)
    holdings = {}
    for row in rows:
        if not isinstance(row, dict):
            return "unmapped_holdings", {}, len(rows)
        symbol = _one(row, ("symbol","tradingsymbol","trading_symbol"), _parse_symbol)
        exchange = _one(row, ("exchange","segment"), _venue)
        quantity = _one(row, ("quantity","qty"), _parse_quantity)
        key = (exchange, symbol)
        if any(x is None for x in (*key,quantity)) or key in holdings:
            return "unmapped_holdings", {}, len(rows)
        holdings[key] = quantity
    return "available", holdings, len(rows)


def _stored_marks(pool, markets, today):
    """A bounded batch using the catalog alias active as of the read date."""
    if pool is None or getattr(pool, "service", None) != "reader":
        return None
    lookup = json.dumps([{"exchange":x,"symbol":s} for x,s in sorted(markets)])
    if not markets:
        return {}
    try:
        with pool.transaction() as c:
            prices = c.execute(text("""SELECT h.exchange,h.symbol,o.trade_day,o.close
              FROM jsonb_to_recordset(CAST(:markets AS jsonb)) AS h(exchange text,symbol text)
              LEFT JOIN LATERAL (
                SELECT count(*) AS matches,min(x.instrument_id::text)::uuid AS instrument_id
                FROM (
                  SELECT i.instrument_id
                  FROM gb_market.instruments i
                  LEFT JOIN LATERAL (SELECT symbol FROM gb_market.universe_observations u
                    WHERE u.instrument_id=i.instrument_id AND u.observed_day<=:today
                    ORDER BY u.observed_day DESC LIMIT 1) a ON true
                  WHERE i.exchange=h.exchange AND i.isin IS NOT NULL
                    AND coalesce(a.symbol,i.symbol)=h.symbol LIMIT 2
                ) x
              ) m ON true
              JOIN LATERAL (
                SELECT DISTINCT ON (trade_day) trade_day,close
                FROM gb_market.daily_observations
                WHERE m.matches=1 AND instrument_id=m.instrument_id AND provider='yahoo'
                  AND trade_day>=:start AND trade_day<:today AND observed_at<=now()
                ORDER BY trade_day DESC,observed_at DESC LIMIT 45
              ) o ON true"""),{"markets":lookup,"today":today,"start":today-timedelta(days=110)}).mappings().all()
    except SQLAlchemyError:
        return None
    by_market = defaultdict(dict)
    for r in prices:
        if r["close"] is not None and r["close"] > 0:
            by_market[r["exchange"],r["symbol"]][r["trade_day"]] = r["close"]
    return by_market


def fixed_holdings_speed(holdings, marks, maximum_day):
    """Align actual closes; a covered subset is explicitly not the whole book."""
    sources = {key:{d:v for d,v in marks.get(key,{}).items() if d<=maximum_day} for key in holdings}
    sources = {key:rows for key,rows in sources.items() if len(rows)>=2}
    if not sources:
        return "no_history",0,None
    common = sorted(set.intersection(*(set(r) for r in sources.values())))
    if len(common)<2:
        return "no_common_dates",len(sources),None
    with localcontext() as ctx:
        ctx.prec = 40
        points = [(day.isoformat(),sum(holdings[key]*r[day] for key,r in sources.items())) for day in common]
        try:
            result = measure(points)
        except (ArithmeticError, ValueError):
            return "market_unavailable",len(sources),None
    return ("complete" if len(sources)==len(holdings) else "covered_subset"),len(sources),result


def preview_speed(pool, saved_reports, *, now=None):
    """Return independent book charts; never send a provider request or fetch credentials."""
    stamp = now or datetime.now(_IST)
    today = stamp.astimezone(_IST).date()
    books = []
    markets = set()
    for entry in saved_reports[:6]:
        state, holdings, total = saved_book(entry)
        try:
            observed = datetime.fromisoformat(entry.get("observed_at",""))
            if observed.utcoffset() is None or observed > stamp:
                raise ValueError("invalid observation")
            limit = observed.astimezone(_IST).date()
        except (TypeError,ValueError):
            state, holdings, limit = "missing_snapshot_time", {}, None
        markets.update(holdings)
        books.append((entry,state,holdings,total,limit))
    marks = _stored_marks(pool,markets,today)
    output = []
    for entry,state,holdings,total,limit in books:
        covered,speed = 0,None
        if state=="available":
            if marks is None:
                state = "market_unavailable"
            else:
                state,covered,speed = fixed_holdings_speed(holdings,marks,limit)
        output.append(dict(account_id=entry["account_id"],provider=entry["provider"],
                           snapshot_at=entry.get("observed_at"),state=state,held=total,
                           covered=covered,speed=speed))
    return dict(source="stored_yahoo_daily_fixed_broker_holdings",
                accounts=output,live=False,execution_eligible=False,broker_refreshed=False)
