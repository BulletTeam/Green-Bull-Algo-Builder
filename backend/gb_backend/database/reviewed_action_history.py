"""Bounded reviewed action read in caller's existing repeatable-read transaction."""
from sqlalchemy import text

LIMIT=50


def read_reviewed_actions(c,exchange,symbol,first,last,cutoff):
    if exchange!='NSE':return dict(status='exchange_source_unavailable')
    if first is None or last is None:return dict(status='no_stored_price_window')
    result=dict(window_first=first.isoformat(),window_last=last.isoformat(),cutoff=cutoff.isoformat())
    rows=c.execute(text("""SELECT o.report_digest,o.event_digest,o.source_url,o.observed_at,o.symbol,o.series,
          o.ex_day,o.record_day,o.purpose,o.categories,o.batch_digest,b.imported_at
          FROM gb_market.action_report_observations o JOIN gb_market.reference_batches b ON b.digest=o.batch_digest
          WHERE o.symbol=:symbol AND o.series='EQ' AND b.kind='actions' AND b.source='reviewed_sqlite_actions'
            AND (o.ex_day BETWEEN :first AND :last OR o.ex_day IS NULL)
            AND o.observed_at<:cutoff AND b.imported_at<:cutoff
          ORDER BY o.ex_day DESC NULLS LAST,o.observed_at DESC,o.report_digest,o.event_digest LIMIT :limit"""),
          dict(symbol=symbol,first=first,last=last,cutoff=cutoff,limit=LIMIT+1)).mappings().all()
    if not rows:return dict(result,status='no_retained_actions')
    observations=[]
    for row in rows[:LIMIT]:
        v=dict(row)
        for k in ('observed_at','imported_at','ex_day','record_day'):
            v[k]=v[k].isoformat() if v[k] is not None else None
        observations.append(v)
    return dict(result,status='available',observations=observations,truncated=len(rows)>LIMIT)
