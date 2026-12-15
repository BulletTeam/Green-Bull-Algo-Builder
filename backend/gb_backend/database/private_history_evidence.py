"""Owner-scoped PostgreSQL evidence adapter for a future continuous replay.

No route or simulation is enabled. The server must first derive an exact
contract schedule from the immutable saved revision (never browser input).
Separate Postgres databases cannot share an MVCC snapshot: both short-lived
read transactions are pinned as a pair, bound by exact reviewed digests.
The issued plan is evidence, not an exported transaction or replay grant.
"""
from datetime import date, datetime, timedelta
from time import monotonic
from uuid import UUID
import json

from sqlalchemy import text

from .continuous_history_plan import (
    EvidencePage, Session, SessionEvidence, MinuteProof, HistoryGap,
    HISTORY_PAGE_DAYS, MAX_REQUIRED_SERIES, _anniversary, seal_continuous_history,
)
from .derivative_plans import IST
from .market_inspector import INDEX_SEGMENTS, calendar_rows
from .private_upstox_archive import minute_batch
from .private_upstox_backtest import stable_contract
from .reference_plans import digest
from ..market_data.chart_sessions import reviewed_calendar_day

# Short verified proof only; subsequent replay must revalidate its input pins.
_MAX_SECONDS=45
_FAMILIES=("private_provider_exact","private_legacy_sqlite_paise")
_BINDING=text("""SELECT r.revision,v.updated_at FROM gb_private.routing_preferences r
    JOIN gb_private.broker_accounts a ON (a.owner_id,a.account_id)=(r.owner_id,r.data_account_id)
    JOIN gb_private.broker_credentials v ON (v.owner_id,v.account_id)=(a.owner_id,a.account_id)
    WHERE r.owner_id=:owner AND r.data_mode='own' AND r.data_account_id=:account
      AND a.provider='upstox'""")
_PAGE=text("""SELECT b.digest,b.payload,b.trade_day,b.kind,b.series_key
    FROM jsonb_to_recordset(CAST(:requested AS jsonb)) AS i(trade_day date,kind text,series_key text)
    JOIN gb_private.upstox_minute_batches b USING(trade_day,kind,series_key)
    WHERE b.owner_id=:owner AND b.account_id=:account AND b.instrument=:instrument
      AND (b.kind='spot' OR b.payload->'identity'->'metadata'->>'selection'=:family)
    ORDER BY b.trade_day,b.kind,b.series_key LIMIT :cap""")


def _selected(c,scope,revision):
    row=c.execute(_BINDING,scope).one_or_none()
    if row is None or row[0]!=revision or row[1] is None:
        raise PermissionError("selected private archive account changed")
    return tuple(row)


def _snapshot(c):
    return c.exec_driver_sql("SELECT pg_current_snapshot()::text").scalar_one()


def _sessions(calendar,segment,first,last,exact_by_day):
    for i in range((last-first).days+1):
        day=first+timedelta(days=i); stamp=day.isoformat()
        eq=reviewed_calendar_day(calendar,segment,stamp)
        fo=reviewed_calendar_day(calendar,segment.replace("_EQ","_FNO"),stamp)
        if (eq["status"],fo["status"]) not in (("open","open"),("closed","closed")):
            raise HistoryGap(day,"unreviewed or conflicting calendar")
        yield Session(day,eq["evidence_digest"],fo["evidence_digest"],eq["status"]=="open",
                      exact_by_day.get(day,()),tuple(map(tuple,eq["spans"])),tuple(map(tuple,fo["spans"])))


def _read_page(c, scope, instrument, family, today, pin, requested):
    if not 1<=len(requested)<=HISTORY_PAGE_DAYS:
        raise ValueError("invalid private evidence page")
    needed={}
    for row in requested:
        needed[(row.day,"spot",instrument)]=(row.equity_digest,row.equity_spans,None)
        if len(row.required_series)>MAX_REQUIRED_SERIES:raise ValueError("private series page budget exceeded")
        for item in row.required_series:
            needed[(row.day,"expired_option",item.identity)]=(row.derivative_digest,row.derivative_spans,item)
    query=[dict(trade_day=d.isoformat(),kind=k,series_key=s) for d,k,s in needed]
    bindings=dict(scope,instrument=instrument,family=family,requested=json.dumps(query),cap=len(needed)+1)
    evidence={}
    # Stream results, never materialize all JSON payloads or price candles.
    for row in c.execution_options(yield_per=8).execute(_PAGE,bindings).mappings():
        key=row["trade_day"],row["kind"],row["series_key"]
        if key not in needed or key in evidence:raise ValueError("unexpected private archive row")
        calendar_digest,spans,contract=needed[key]
        payload=row["payload"]
        if payload["calendar_digest"]!=calendar_digest:
            raise HistoryGap(key[0],"private archive calendar evidence changed")
        canonical=minute_batch(instrument,key[0].isoformat(),calendar_digest,spans,
                               payload["rows"],identity=payload["identity"],today=today)
        if (canonical["series_key"]!=key[2] or canonical["kind"]!=key[1] or
                digest(canonical)!=row["digest"] or digest(payload)!=row["digest"]):
            raise HistoryGap(key[0],"private archive checksum mismatch")
        if contract is not None:
            identity=stable_contract(canonical["identity"],family)
            if (identity["series_id"]!=contract.identity or identity["expiry"]!=contract.expiry.isoformat() or
                    identity["option_type"]!=contract.right):
                raise HistoryGap(key[0],"private option contract identity changed")
        stamps=(datetime.fromtimestamp(bar[0],IST) for bar in canonical["rows"])
        evidence[key]=MinuteProof(tuple(d.hour*60+d.minute for d in stamps),row["digest"])
    sealed=[]
    for item in requested:
        try:
            spot=evidence[(item.day,"spot",instrument)]
            options=tuple((key,evidence[(item.day,"expired_option",key.identity)]) for key in item.required_series)
        except KeyError:
            raise HistoryGap(item.day,"missing owner-private series") from None
        sealed.append(SessionEvidence(item.day,item.equity_digest,item.derivative_digest,spot,options))
    return EvidencePage(pin,tuple(sealed))


def seal_private_archive(reader, workspaces, owner, account, revision, instrument,
                         exact_by_day, first, last, today, *, family="private_provider_exact"):
    """Preflight selected private archive evidence, not engine execution."""
    if (getattr(reader,"service",None)!="reader" or getattr(workspaces,"service",None)!="workspace" or
            not isinstance(owner,UUID) or not isinstance(account,UUID) or type(revision) is not int or
            revision<1 or instrument not in INDEX_SEGMENTS or family not in _FAMILIES):
        raise ValueError("invalid owner-private archive scope")
    if (any(type(d) is not date for d in (first,last,today)) or not date(1990,1,1)<=first<=last<today or
            first.year>9994 or last>=_anniversary(first) or type(exact_by_day) is not dict or
            len(exact_by_day)>(last-first).days+1 or any(type(d) is not date or not first<=d<=last for d in exact_by_day)):
        raise ValueError("invalid exact archive range or strategy schedule")
    # Freeze the server-computed schedule before any access.
    exact_by_day=dict(exact_by_day)
    scope=dict(owner=owner,account=account)
    end=monotonic()+_MAX_SECONDS
    with reader.archive_read_snapshot() as market, workspaces.archive_read_snapshot(owner) as private:
        selected=_selected(private,scope,revision)
        pin=digest(dict(version=1,owner=str(owner),account=str(account),revision=revision,
                        generated=selected[1].isoformat(),market=_snapshot(market),private=_snapshot(private),
                        instrument=instrument,family=family))
        cal=calendar_rows(market,first.isoformat(),last.isoformat())
        sessions=_sessions(cal,INDEX_SEGMENTS[instrument],first,last,exact_by_day)
        def read_page(snapshot, wanted):
            if snapshot!=pin or monotonic()>=end:
                raise HistoryGap(wanted[0].day,"private evidence time or snapshot budget exceeded")
            return _read_page(private,scope,instrument,family,today,pin,wanted)
        plan=seal_continuous_history(first,last,today,pin,sessions,read_page)
        if monotonic()>=end:raise HistoryGap(last,"private evidence time budget exceeded")
    # Fail if the selected route or credential changed during admission.
    with workspaces.archive_read_snapshot(owner) as fresh:
        if _selected(fresh,scope,revision)!=selected:
            raise PermissionError("private archive credential changed")
    return plan
