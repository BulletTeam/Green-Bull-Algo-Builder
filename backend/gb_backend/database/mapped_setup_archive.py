"""Read exactly the centrally retained Dhan identity bound to a saved revision.

Owner ACL lives at the existing admin market-reader boundary; this helper
requires the reader service. No provider/local file, nearest series, rolling
selector, acquisition-time simulation or execution side effects.
"""
from datetime import date,datetime,timedelta
from .derivative_reader import require_reader,series_row,q,_rows,IST
from .derivative_identity import verify_identity
from .reference_plans import digest
from .market_inspector import calendar_rows
from ..market_data.chart_sessions import reviewed_calendar_day
from ..strategy.mapped_session import validate_binding

MAPPED_KINDS=("EQUITY","FUTIDX","FUTSTK")


def read_mapped_setup_archive(pool,binding,first,last):
    require_reader(pool);validate_binding(binding)
    if (binding["instrument"] not in MAPPED_KINDS or type(first) is not date or type(last) is not date or
        not 0<=(last-first).days<7 or last>=datetime.now(IST).date()):
        raise ValueError("mapped setup requires exact equity/future and completed bounded dates")
    sid=digest(["dhan",binding["series_id"]]);identity=None;rows=[]
    scope=dict(series_id=sid,first=first.isoformat(),last=last.isoformat(),as_of=None)
    with pool.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        row=q(c,"SELECT * FROM gb_market.derivative_series WHERE series_id=:sid AND archive='dhan' AND source_key=:source",
              sid=sid,source=binding["series_id"]).mappings().one_or_none()
        if row is not None:
            identity=verify_identity(series_row(row))
            if (identity["source_key"]!=binding["series_id"] or identity["identity_kind"]!="provider_security" or
                identity["segment"]!=binding["segment"] or identity["instrument_kind"]!=binding["instrument"] or
                identity["interval_minutes"]!=binding["interval"] or identity["metadata"]["endpoint"]!="intraday" or
                identity["metadata"]["security_id"]!=binding["security_id"]):
                raise ValueError("mapped saved binding differs from central archive identity")
            cap=((last-first).days+1)*1440
            rows=_rows(c,identity,scope,cap+1)
            if len(rows)>cap:raise ValueError("mapped source exceeds bounded minute observations")
        calendar=calendar_rows(c,first.isoformat(),last.isoformat())
        reviewed={}
        for i in range((last-first).days+1):
            day=(first+timedelta(days=i)).isoformat()
            reviewed[day]=reviewed_calendar_day(calendar,binding["segment"],day)
    return dict(scope=scope,binding=binding,identity=identity,rows=rows,calendar=reviewed)
