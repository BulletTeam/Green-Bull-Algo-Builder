"""Import selected scalar evidence from normalize_data's archive into the market DB."""
import json
import re
from decimal import Decimal
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import text

from normalize_data import INFO, STATEMENTS

# Deliberately exclude raw XBRL contexts. Their units and ownership categories
# cannot be aggregated safely. Statement metric names come from the source.
DATASETS = ('info', 'ownership', *STATEMENTS, *('quarterly_' + name for name in STATEMENTS))
METRICS = {
    'income_stmt': ('Total Revenue', 'Net Income', 'Operating Income', 'Basic EPS'),
    'balance_sheet': ('Total Assets', 'Total Debt', 'Stockholders Equity', 'Cash And Cash Equivalents'),
    'cashflow': ('Operating Cash Flow', 'Free Cash Flow', 'Capital Expenditure'),
    'info': tuple(INFO.values()),
    'ownership': ('promoter_pct', 'public_pct'),
}


def read_facts(db, isins, start, end):
    from pg_market import iso_day, stamp
    marks = ','.join('?' for _ in isins)
    datasets = ','.join('?' for _ in DATASETS)
    rows = db.execute(f"""SELECT isin,source,dataset,metric,period,observed_at,published_day,
                                 version,value,unit,rowid FROM facts
        WHERE isin IN ({marks}) AND period BETWEEN ? AND ? AND dataset IN ({datasets}) AND context=''
        ORDER BY isin,dataset,metric,period,observed_at,rowid LIMIT 10001""",
        (*isins, start, end, *DATASETS)).fetchall()
    if not 1 <= len(rows) <= 10000:
        raise ValueError("Select a nonempty financial batch of at most 10000 facts")
    # Older normalizer versions retained duplicate scalar observations when
    # only a filing's XBRL attachment changed. Replay the earliest retained
    # source version for identical evidence, never invent a new version or
    # silently select a value when the same observation has conflicting facts.
    result = {}
    for isin, source, dataset, metric, period, observed, published, version, value, unit, rowid in rows:
        if source != ('nse' if dataset == 'ownership' else 'yahoo'):
            raise ValueError("Unexpected financial source")
        if not isinstance(metric, str) or not 1 <= len(metric) <= 128 or not re.fullmatch('[0-9a-f]{64}', version):
            raise ValueError("Invalid financial identity")
        number = Decimal(str(value))
        if not number.is_finite() or (published and iso_day(published) < iso_day(period)):
            raise ValueError("Invalid financial evidence")
        timestamp = stamp(observed, max(period, published or period))
        fact=dict(isin=isin, source=source, dataset=dataset, metric=metric, period=period,
                  observed_at=timestamp, published_day=published, version=version,
                  value=str(number), unit=unit)
        key=(isin,dataset,metric,period,timestamp)
        prior=result.get(key)
        if prior is not None:
            _,old=prior
            if (old["source"],Decimal(old["value"]),old["unit"],old["published_day"]) != (source,number,unit,published):
                raise ValueError("Conflicting financial observations at the same acquisition time")
            if rowid>=prior[0]:
                continue
        result[key]=(rowid,fact)
    return [fact for _,fact in result.values()]


def insert_facts(c, rows):
    # Resolve existing NSE identities only. A missing catalog item, conflicting
    # revision, or unexpected duplicate aborts the entire receipt transaction.
    for offset in range(0, len(rows), 500):
        chunk = rows[offset:offset+500]
        records = """FROM jsonb_to_recordset(CAST(:batch AS jsonb)) AS b(
            isin text, source text, dataset text, metric text, period date, observed_at timestamptz,
            published_day date, version text, value numeric, unit text)
            JOIN gb_market.instruments i ON i.exchange='NSE' AND i.canonical_key=b.isin AND i.isin=b.isin"""
        params = {'batch': json.dumps(chunk)}
        c.execute(text("""INSERT INTO gb_market.financial_facts
            (instrument_id,source,dataset,metric,period,observed_at,published_day,version,value,unit)
            SELECT i.instrument_id,b.source,b.dataset,b.metric,b.period,b.observed_at,b.published_day,
                   b.version,b.value,b.unit """ + records + " ON CONFLICT DO NOTHING"), params)
        matched = c.execute(text("SELECT count(*) " + records + """
            JOIN gb_market.financial_facts f ON f.instrument_id=i.instrument_id AND f.dataset=b.dataset
             AND f.metric=b.metric AND f.period=b.period AND f.observed_at=b.observed_at
             AND (f.source,f.version,f.value,f.unit,f.published_day) IS NOT DISTINCT FROM
                 (b.source,b.version,b.value,b.unit,b.published_day)"""), params).scalar_one()
        if matched != len(chunk):
            raise ValueError("Missing catalog identity or conflicting financial fact")


IST=ZoneInfo('Asia/Kolkata')


def financial_cutoff(through_day=None):
    """Bound point-in-time facts by a completed IST day, not UTC midnight."""
    if through_day is None:
        return dict(through=None,cutoff=None)
    if isinstance(through_day,str):
        value=date.fromisoformat(through_day)
        if value.isoformat()!=through_day:raise ValueError('invalid financial cutoff')
        through_day=value
    if type(through_day) is not date or through_day>=datetime.now(IST).date():
        raise ValueError('select a completed IST day')
    return dict(through=through_day,cutoff=datetime.combine(through_day+timedelta(days=1),time.min,IST))


# Unpublished statement/ownership rows have no verified filing date. They may
# appear in current retrospective research, but not a filing-qualified as-of.
_FACT_SCOPE="""AND observed_at<=now()
    AND period<=(now() AT TIME ZONE 'Asia/Kolkata')::date
    AND (published_day IS NULL OR published_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date)
    AND (CAST(:through AS date) IS NULL OR
         (period<=:through AND observed_at<:cutoff AND
          (published_day<=:through OR (dataset='info' AND published_day IS NULL))))"""


def latest_facts(c, instrument_id, *, through_day=None):
    # Indexed top-one lookup per reported metric and frequency. Each value
    # retains its own period and acquisition time, including stale statements.
    wanted = [(dataset, metric) for dataset in DATASETS
              for metric in METRICS[dataset.removeprefix('quarterly_')]]
    rows = c.execute(text("""SELECT f.* FROM jsonb_to_recordset(CAST(:wanted AS jsonb))
        AS w(dataset text,metric text) CROSS JOIN LATERAL (
            SELECT source,dataset,metric,period,observed_at,published_day,version,value,unit
            FROM gb_market.financial_facts WHERE instrument_id=:id AND dataset=w.dataset AND metric=w.metric
            """+_FACT_SCOPE+"""
            ORDER BY period DESC,observed_at DESC LIMIT 1
        ) f ORDER BY f.dataset,f.metric"""),
        dict(id=instrument_id, wanted=json.dumps([dict(dataset=d, metric=m) for d,m in wanted]),**financial_cutoff(through_day))).mappings()
    return [{**r, 'period':r['period'].isoformat(), 'observed_at':r['observed_at'].isoformat(),
             'published_day':r['published_day'].isoformat() if r['published_day'] else None,
             'value':str(r['value'])} for r in rows]


def research_history(c,instrument_id,*,through_day=None):
    """Bounded acquisition-day revisions of observed financial metrics.

    Retrospective only: do not infer release dates or combine incompatible units.
    At most sixteen observations per metric. Prioritize the latest retained
    revision of each distinct period before older revisions of those periods,
    so repeated acquisitions of one statement cannot crowd out all other
    financial periods. Return selected observations in acquisition order.
    """
    wanted=[(dataset,metric) for dataset in DATASETS
            for metric in METRICS[dataset.removeprefix('quarterly_')]
            if dataset!='info' or metric in ('pe','pb','eps')]
    rows=c.execute(text("""SELECT f.* FROM jsonb_to_recordset(CAST(:wanted AS jsonb))
        AS w(dataset text,metric text) CROSS JOIN LATERAL (
           SELECT source,dataset,metric,period,observed_at,published_day,version,value,unit,period_revision_rank
           FROM (
             SELECT history.*,row_number() OVER (PARTITION BY period ORDER BY observed_at DESC) AS period_revision_rank
             FROM (
               SELECT DISTINCT ON (period,(observed_at AT TIME ZONE 'Asia/Kolkata')::date)
                source,dataset,metric,period,observed_at,published_day,version,value,unit
                FROM gb_market.financial_facts WHERE instrument_id=:id AND dataset=w.dataset AND metric=w.metric
                """+_FACT_SCOPE+"""
                ORDER BY period,(observed_at AT TIME ZONE 'Asia/Kolkata')::date,observed_at DESC
             ) history
           ) ranked ORDER BY period_revision_rank,period DESC,observed_at DESC LIMIT 17
        ) f ORDER BY f.dataset,f.metric,f.period_revision_rank,f.period DESC,f.observed_at DESC"""),
        dict(id=instrument_id,wanted=json.dumps([dict(dataset=d,metric=m) for d,m in wanted]),**financial_cutoff(through_day))).mappings().all()
    counts={};truncated=[];result=[]
    for r in rows:
        key=(r['dataset'],r['metric']);counts[key]=counts.get(key,0)+1
        if counts[key]>16:
            truncated.append(dict(dataset=key[0],metric=key[1]));continue
        result.append({**{k:v for k,v in r.items() if k!='period_revision_rank'},
                       'period':r['period'].isoformat(),'observed_at':r['observed_at'].isoformat(),
                       'published_day':r['published_day'].isoformat() if r['published_day'] else None,'value':str(r['value'])})
    # Preserve the consumer-facing chronological order after selection.
    result.sort(key=lambda r:(r['dataset'],r['metric'],r['observed_at'],r['period']),reverse=True)
    result.sort(key=lambda r:(r['dataset'],r['metric']))
    return dict(facts=result,truncated=truncated,per_metric_limit=16)
