"""Audit verified exchange sessions; queue bounded repairs, never invent bars."""
import argparse
import csv
import datetime as dt
import json
import os
import sqlite3
import time
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))


def connect(path):
    c = sqlite3.connect(path, timeout=60)
    c.executescript('''CREATE TABLE IF NOT EXISTS sessions (
        segment TEXT, day TEXT, start TEXT, end TEXT, source TEXT NOT NULL,
        PRIMARY KEY(segment,day,start));
    CREATE TABLE IF NOT EXISTS index_map (security_id TEXT PRIMARY KEY, segment TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS gaps (
        provider TEXT, identity TEXT, day TEXT, missing INTEGER NOT NULL,
        expected INTEGER NOT NULL, status TEXT NOT NULL, checked INTEGER NOT NULL,
        PRIMARY KEY(provider,identity,day));''')
    return c


def import_calendar(c, rows):
    prepared = []
    for r in rows:
        segment, day, start, end, source = (r[k].strip() for k in ('segment','day','start','end','source'))
        if dt.date.fromisoformat(day).isoformat()!=day:raise ValueError('invalid session date')
        a,b = dt.time.fromisoformat(start),dt.time.fromisoformat(end)
        if segment not in ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO') or not source or a>=b or a.second or b.second or a.microsecond or b.microsecond or a.tzinfo or b.tzinfo:
            raise ValueError('invalid session')
        prepared.append((segment,day,a.isoformat(),b.isoformat(),source))
    grouped = {}
    for segment,day,start,end,source in prepared:
        grouped.setdefault((segment,day),[]).append((start,end))
    for spans in grouped.values():
        spans.sort()
        if len(spans)>12 or any(a[1]>b[0] for a,b in zip(spans,spans[1:])): raise ValueError('overlapping or excessive sessions')
    with c:
        reviewed=c.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='reviewed_days'").fetchone()
        if reviewed and any(c.execute("SELECT 1 FROM reviewed_days WHERE segment=? AND day=?",key).fetchone() for key in grouped):
            raise ValueError('legacy calendar cannot replace reviewed evidence')
        for segment,day in grouped: c.execute('DELETE FROM sessions WHERE segment=? AND day=?',(segment,day))
        c.executemany('INSERT INTO sessions VALUES (?,?,?,?,?)',prepared)
    return len(prepared)


def import_index_map(c, rows):
    prepared = []
    for r in rows:
        sid, segment = r['security_id'].strip(), r['segment'].strip()
        if not sid.isdigit() or segment not in ('NSE_EQ','BSE_EQ'): raise ValueError('invalid index mapping')
        prepared.append((sid,segment))
    if len({r[0] for r in prepared}) != len(prepared): raise ValueError('duplicate index mapping')
    with c: c.executemany('INSERT OR REPLACE INTO index_map VALUES (?,?)',prepared)
    return len(prepared)


def minute_grid(spans, interval=1):
    """Canonical IST session grid. Each reviewed split session anchors separately."""
    if type(interval) is not int or interval not in (1,3,5,15,25,30,60):
        raise ValueError('unsupported interval')
    if not isinstance(spans,(list,tuple)) or len(spans)>12:raise ValueError('invalid session spans')
    normalized=[]
    for start,end in spans:
        def boundary(value):
            if type(value) is int:return value
            t=dt.time.fromisoformat(value)
            if t.second or t.microsecond or t.tzinfo is not None:
                raise ValueError('invalid session boundary')
            return t.hour*60+t.minute
        a,b=boundary(start),boundary(end)
        if not 0<=a<b<=1440:raise ValueError('invalid session bounds')
        normalized.append((a,b))
    normalized.sort()
    if any(a[1]>b[0] for a,b in zip(normalized,normalized[1:])):
        raise ValueError('overlapping sessions')
    return {m for a,b in normalized for m in range(a,b,interval)}


def compare_grid(spans,observed,interval=1):
    expected=minute_grid(spans,interval)
    observed=set(observed)
    return dict(expected=expected,covered=expected&observed,
                missing=expected-observed,extra=observed-expected)


def expected(day, spans, interval):
    base=int(dt.datetime.combine(dt.date.fromisoformat(day),dt.time.min,IST).timestamp())
    return {base+m*60 for m in minute_grid(spans,interval)}


def reviewed_spans(c,segment,lo,hi):
    """Only reviewed, matching-source calendar rows can queue automatic repairs."""
    first,last=dt.date.fromisoformat(lo),dt.date.fromisoformat(hi)
    if (segment not in ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO') or first.isoformat()!=lo or last.isoformat()!=hi
            or not 0<(last-first).days<=366):raise ValueError('invalid reviewed calendar scope')
    if not c.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='reviewed_days'").fetchone():
        return {}
    rows=c.execute("""SELECT d.day,d.status,d.source,s.start,s.end,s.source
        FROM reviewed_days d LEFT JOIN sessions s ON s.segment=d.segment AND s.day=d.day
        WHERE d.segment=? AND d.day>=? AND d.day<? ORDER BY d.day,s.start""",(segment,lo,hi)).fetchall()
    groups={}
    from reference_ingest import source_url
    for day,status,url,start,end,span_url in rows:
        if status not in ('open','closed'):raise ValueError('invalid reviewed status')
        source_url(url,segment.split('_')[0])
        group=groups.setdefault(day,dict(status=status,spans=[]))
        if start is not None:
            if status!='open' or span_url!=url:raise ValueError('reviewed calendar mismatch')
            group['spans'].append((start,end))
    for day,group in groups.items():
        if group['status']=='open' and not group['spans']:raise ValueError('reviewed session missing')
        minute_grid(group['spans'])
    return groups


def record(c, provider, identity, day, missing, total):
    if (provider not in ('yahoo','dhan') or not isinstance(identity,str) or not 1<=len(identity)<=128
            or dt.date.fromisoformat(day).isoformat()!=day or type(missing) is not int
            or type(total) is not int or not 0<=missing<=total<=1440 or total==0):
        raise ValueError('invalid gap evidence')
    c.execute('INSERT OR REPLACE INTO gaps VALUES (?,?,?,?,?,?,?)',
              (provider,identity,day,missing,total,'candidate' if missing else 'covered',int(time.time())))


def audit_equity(c, equity, lo, hi):
    reviewed=reviewed_spans(c,'NSE_EQ',lo,hi)
    # Historical membership must be recorded on that date. Current active
    # membership is not evidence of the historical universe.
    if not equity.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='universe_history'").fetchone():
        # Remove obsolete candidates when historical membership evidence has
        # disappeared; current universe is not a substitute.
        with c:c.execute("DELETE FROM gaps WHERE provider='yahoo' AND day>=? AND day<?",(lo,hi))
        return
    with c:
        c.execute("DELETE FROM gaps WHERE provider='yahoo' AND day>=? AND day<?",(lo,hi))
        for isin,day in equity.execute("SELECT isin,observed_on FROM universe_history WHERE active=1 AND observed_on>=? AND observed_on<?",(lo,hi)):
            if reviewed.get(day,{}).get('status')!='open':continue
            present=equity.execute("SELECT 1 FROM daily_bars WHERE isin=? AND source='yahoo' AND day=?",(isin,day)).fetchone()
            record(c,'yahoo',isin,day,int(present is None),1)


def audit_dhan(c, dhan, lo, hi):
    # Index intraday only: option/future inception and illiquidity need contract calendars.
    with c:
        c.execute("DELETE FROM gaps WHERE provider='dhan' AND day>=? AND day<?",(lo,hi))
        for identity,raw in dhan.execute("SELECT id,spec FROM series WHERE endpoint='intraday'"):
            spec=json.loads(raw)
            if spec.get('instrument')!='INDEX' or spec.get('exchangeSegment')!='IDX_I': continue
            # Do not infer BSE/NSE from a numeric ID. Only an explicit mapped segment is accepted.
            mapped=c.execute('SELECT segment FROM index_map WHERE security_id=?',(str(spec.get('securityId')),)).fetchone()
            if not mapped: continue
            segment=mapped[0]
            interval=int(spec['interval'])
            grouped=reviewed_spans(c,segment,lo,hi)
            for day,group in grouped.items():
                if group['status']!='open':continue
                spans=group['spans']
                if not dhan.execute("SELECT 1 FROM jobs WHERE series_id=? AND start<=? AND end>? AND status='received'",(identity,day,day)).fetchone(): continue
                want=expected(day,spans,interval)
                if not want: continue
                got={r[0] for r in dhan.execute('SELECT ts FROM bars WHERE series_id=? AND ts BETWEEN ? AND ?',(identity,min(want),max(want)))}
                record(c,'dhan',identity,day,len(want-got),len(want))


def queue_dhan(c, dhan, limit=20):
    # Existing successful windows can be retried as one-day jobs; no candle is fabricated.
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('invalid repair limit')
    rows=c.execute("SELECT identity,day FROM gaps WHERE provider='dhan' AND status='candidate' ORDER BY checked,day DESC LIMIT ?",(limit*20,)).fetchall()
    count=0
    with dhan:
        for identity,day in rows:
            # Old candidates are not authority: revalidate current reviewed
            # mapping and actual source window before creating a retry.
            raw=dhan.execute("SELECT spec FROM series WHERE id=? AND endpoint='intraday'",(identity,)).fetchone()
            if raw is None:continue
            spec=json.loads(raw[0])
            if spec.get('instrument')!='INDEX' or spec.get('exchangeSegment')!='IDX_I':continue
            mapping=c.execute("SELECT segment FROM index_map WHERE security_id=?",(str(spec.get('securityId')),)).fetchone()
            if mapping is None:continue
            end=(dt.date.fromisoformat(day)+dt.timedelta(days=1)).isoformat()
            evidence=reviewed_spans(c,mapping[0],day,end).get(day)
            if not evidence or evidence['status']!='open':continue
            if not dhan.execute("SELECT 1 FROM jobs WHERE series_id=? AND start<=? AND end>? AND status='received'",(identity,day,day)).fetchone():continue
            want=expected(day,evidence['spans'],int(spec['interval']))
            if not want:continue
            got={r[0] for r in dhan.execute("SELECT ts FROM bars WHERE series_id=? AND ts BETWEEN ? AND ?",(identity,min(want),max(want)))}
            if not want-got:continue
            result=dhan.execute('INSERT OR IGNORE INTO jobs(series_id,start,end) VALUES (?,?,?)',(identity,day,end))
            count+=result.rowcount
            if count>=limit: break
            # An existing job is left intact; a persistent gap remains a candidate.
            # Existing one-day received jobs are not reset endlessly; manual review required.
    return count


# Canonical minute recovery. These functions are server-only and assume the
# upstream mapping was verified for the licensed, shared-market data scope.
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4
import hashlib


def _aware_minute(value):
    stamp = dt.datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(stamp, dt.datetime) or stamp.utcoffset() is None or stamp.second or stamp.microsecond:
        raise ValueError('invalid closed minute')
    return stamp.astimezone(dt.timezone.utc)


def _db(c, sql, **params):
    from sqlalchemy import text
    return c.execute(text(sql), params)


def enqueue_live_gaps(pool, instrument_id, segment, trade_day, minutes, detection_digest,
                      *, priority=10, now=None):
    """Enqueue only independently evidenced missing completed minutes.

    An empty quote stream is not sufficient evidence: the caller must classify
    no-trade/unknown separately. The DB enforces reviewed session membership.
    """
    iid = str(UUID(str(instrument_id)))
    day = dt.date.fromisoformat(trade_day) if isinstance(trade_day, str) else trade_day
    now = now or dt.datetime.now(dt.timezone.utc)
    if not isinstance(now, dt.datetime) or now.utcoffset() is None:
        raise ValueError('invalid detection time')
    if segment not in ('NSE_EQ','NSE_FNO','BSE_EQ','BSE_FNO') or type(day) is not dt.date:
        raise ValueError('invalid gap scope')
    if type(priority) is not int or not 0 <= priority <= 100:
        raise ValueError('invalid priority')
    if not isinstance(detection_digest, str) or len(detection_digest) != 64 or any(ch not in '0123456789abcdef' for ch in detection_digest):
        raise ValueError('invalid detection evidence')
    if not isinstance(minutes, (list, tuple)) or not 1 <= len(minutes) <= 1440:
        raise ValueError('invalid gap batch')
    slots = [_aware_minute(m) for m in minutes]
    if len(set(slots)) != len(slots) or any(s.astimezone(IST).date() != day or s+dt.timedelta(seconds=65) > now for s in slots):
        raise ValueError('gap outside completed scope')
    inserted = 0
    with pool.transaction() as c:
        for slot in slots:
            inserted += _db(c, """INSERT INTO gb_market.minute_gap_queue
                (instrument_id,segment,trade_day,minute_start,detection_digest,priority)
                SELECT CAST(:iid AS uuid),:segment,:day,:slot,:digest,:priority
                WHERE NOT EXISTS (SELECT 1 FROM gb_market.minute_observations
                  WHERE instrument_id=CAST(:iid AS uuid) AND minute_start=:slot AND finality='provider_final')
                ON CONFLICT(instrument_id,minute_start) DO NOTHING""",
                iid=iid,segment=segment,day=day,slot=slot,digest=detection_digest,priority=priority).rowcount
    return inserted


def claim_live_gaps(pool, provider, trade_day, *, limit=375):
    """Lease one instrument/day at a time; old lease results cannot settle it."""
    if provider not in ('upstox','dhan','groww','kotak') or type(trade_day) is not dt.date:
        raise ValueError('invalid recovery scope')
    if type(limit) is not int or not 1 <= limit <= 1440:
        raise ValueError('invalid repair limit')
    token = str(uuid4())
    with pool.transaction() as c:
        # Ageing priority prevents old gaps from being permanently starved.
        first = _db(c, """SELECT g.instrument_id,m.source_key,t.kind FROM gb_market.minute_gap_queue g
            JOIN gb_market.minute_source_mapping m USING(instrument_id,segment,trade_day)
            JOIN gb_market.minute_instrument_terms t USING(instrument_id,segment)
            WHERE m.provider=:provider AND g.trade_day=:day
            AND ((g.state IN ('pending','unavailable') AND g.next_at<=now())
                OR (g.state='leased' AND g.lease_until<=now()))
            ORDER BY greatest(0,g.priority-floor(extract(epoch FROM now()-g.detected_at)/60)),
                g.next_at,g.minute_start,g.instrument_id
            LIMIT 1 FOR UPDATE OF g SKIP LOCKED""",provider=provider,day=trade_day).mappings().first()
        if first is None:
            return None
        iid = str(first['instrument_id'])
        rows = _db(c, """WITH due AS (SELECT minute_start FROM gb_market.minute_gap_queue
                WHERE instrument_id=CAST(:iid AS uuid) AND trade_day=:day
                  AND ((state IN ('pending','unavailable') AND next_at<=now())
                       OR (state='leased' AND lease_until<=now()))
                ORDER BY minute_start LIMIT :limit FOR UPDATE SKIP LOCKED)
            UPDATE gb_market.minute_gap_queue g SET state='leased',attempts=g.attempts+1,
                lease_token=CAST(:token AS uuid),lease_until=now()+interval '120 seconds'
            FROM due WHERE g.instrument_id=CAST(:iid AS uuid) AND g.minute_start=due.minute_start
            RETURNING g.minute_start,g.attempts,g.segment""",iid=iid,day=trade_day,limit=limit,token=token).mappings().all()
        if not rows:
            return None
        return dict(instrument_id=iid,provider=provider,source_key=first['source_key'],kind=first['kind'],
                    trade_day=trade_day,segment=rows[0]['segment'],lease_token=token,
                    slots={_aware_minute(r['minute_start']):r['attempts'] for r in rows})


def _repair_price(value):
    try:
        d = Decimal(str(value))
        if not d.is_finite() or not 0 < d < Decimal('1000000000000') or d != d.quantize(Decimal('0.00000001')):
            raise ValueError('invalid repair price')
        return format(d.quantize(Decimal('0.00000001')), 'f')
    except InvalidOperation:
        raise ValueError('invalid repair price') from None


def _repair_count(value):
    if value is None:
        return None
    try:
        d = Decimal(str(value))
        if not d.is_finite() or not 0 <= d <= 9223372036854775807 or d != d.to_integral_value():
            raise ValueError('invalid repair count')
        return int(d)
    except InvalidOperation:
        raise ValueError('invalid repair count') from None


def validate_live_repair(claim, rows, requested_at):
    """Normalize only requested, closed provider candles, never the open bar.

    Provider-reported completed bars are revisionable; final EOD reconciliation
    is a separate operation. Empty responses do not prove no trading.
    """
    if not isinstance(requested_at, dt.datetime) or requested_at.utcoffset() is None:
        raise ValueError('invalid request time')
    if not isinstance(rows, list) or len(rows) > 1440:
        raise ValueError('invalid minute response')
    seen = set()
    result = {}
    for raw in rows:
        if not isinstance(raw, (list, tuple)) or len(raw) not in (6, 7):
            raise ValueError('invalid minute response row')
        stamp = _aware_minute(raw[0])
        if stamp.astimezone(IST).date() != claim['trade_day'] or stamp in seen:
            raise ValueError('out-of-scope or duplicate provider minute')
        seen.add(stamp)
        if stamp not in claim['slots']:
            continue
        if stamp+dt.timedelta(minutes=1) > requested_at:
            raise ValueError('unclosed requested minute')
        o,h,l,cl = map(_repair_price, raw[1:5])
        if Decimal(l)>min(Decimal(o),Decimal(cl)) or Decimal(h)<max(Decimal(o),Decimal(cl)):
            raise ValueError('invalid repair OHLC')
        volume = _repair_count(raw[5])
        oi = _repair_count(raw[6]) if len(raw)==7 else None
        item = dict(open=o,high=h,low=l,close=cl,volume=volume if claim['kind']!='index' else None,
                    oi=oi if claim['kind'] in ('future','option') else None)
        evidence = dict(provider=claim['provider'],source_key=claim['source_key'],
                        instrument_id=claim['instrument_id'],minute=stamp.isoformat(),**item)
        item['source_digest'] = hashlib.sha256(json.dumps(evidence,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        result[stamp] = item
    return result


def settle_live_repair(pool, claim, rows, requested_at, *, outcome='empty'):
    """Write immutable observations, attempts and queue resolution atomically."""
    if outcome not in ('empty','failed','unavailable','rate_limited','paused','low_storage'):
        raise ValueError('invalid repair outcome')
    if outcome != 'empty' and rows:
        raise ValueError('failed repair cannot carry candles')
    normalized = validate_live_repair(claim, rows, requested_at)
    iid = claim['instrument_id']; token = claim['lease_token']; provider = claim['provider']
    recovered = 0
    with pool.transaction() as c:
        active = _db(c, """SELECT g.minute_start,g.attempts FROM gb_market.minute_gap_queue g
            JOIN gb_market.minute_source_mapping m USING(instrument_id,segment,trade_day)
            WHERE g.instrument_id=CAST(:iid AS uuid) AND g.state='leased'
                AND g.lease_token=CAST(:token AS uuid) AND g.lease_until>now()
                AND m.provider=:provider AND m.source_key=:source_key
            FOR UPDATE OF g""",iid=iid,token=token,provider=provider,source_key=claim['source_key']).mappings().all()
        if {_aware_minute(r['minute_start']):r['attempts'] for r in active} != claim['slots']:
            raise ValueError('stale or incomplete recovery lease')
        for slot,attempt in sorted(claim['slots'].items()):
            item = normalized.get(slot)
            args = dict(iid=iid,segment=claim['segment'],day=claim['trade_day'],slot=slot,provider=provider,
                        source_key=claim['source_key'],token=token,attempt=attempt,started=requested_at)
            if item is not None:
                _db(c,"""INSERT INTO gb_market.minute_observations
                    (instrument_id,segment,trade_day,minute_start,provider,source_key,observed_at,source_digest,finality,open,high,low,close,volume,oi)
                    VALUES(CAST(:iid AS uuid),:segment,:day,:slot,:provider,:source_key,now(),:source_digest,'provider_final',:open,:high,:low,:close,:volume,:oi)
                    ON CONFLICT(instrument_id,minute_start,provider,source_digest) DO NOTHING""",**args,**item)
                state='recovered'; result='recovered'; digest=item['source_digest']; delay=0; recovered+=1
            else:
                state='pending' if outcome in ('paused','low_storage') else 'unavailable'
                result=outcome; digest=None
                delay=max(60 if outcome in ('rate_limited','low_storage') else 5,min(900,15*2**min(attempt-1,6)))
            _db(c,"""INSERT INTO gb_market.minute_gap_attempts(instrument_id,minute_start,attempt_no,lease_token,provider,started_at,finished_at,outcome,evidence_digest)
                VALUES(CAST(:iid AS uuid),:slot,:attempt,CAST(:token AS uuid),:provider,:started,now(),:outcome,:digest)""",**args,outcome=result,digest=digest)
            changed=_db(c,"""UPDATE gb_market.minute_gap_queue SET state=:state,lease_token=NULL,lease_until=NULL,
                next_at=now()+make_interval(secs=>:delay),resolved_provider=:resolved_provider,
                resolved_digest=:digest,resolved_finality=:finality
                WHERE instrument_id=CAST(:iid AS uuid) AND minute_start=:slot AND lease_token=CAST(:token AS uuid)""",
                **args,state=state,delay=delay,resolved_provider=provider if item is not None else None,
                digest=digest,finality='provider_final' if item is not None else None).rowcount
            if changed!=1:
                raise ValueError('repair lease lost')
    return dict(requested=len(claim['slots']),recovered=recovered,pending=len(claim['slots'])-recovered)


def capture_current_once(pool, provider, fetch, *, cursor=None, guard=lambda:None,
                         clock=lambda:dt.datetime.now(dt.timezone.utc)):
    """Capture provider-confirmed closed minutes for one reviewed mapped instrument.

    Round-robin cursor is only a scheduling hint. Repeated requests are safe:
    the same immutable observation digest is reused by the repair path.
    Empty responses never imply no-trade or complete coverage.
    """
    if provider not in ('upstox','dhan','groww','kotak'):
        raise ValueError('invalid capture provider')
    if cursor is not None:
        cursor=str(UUID(str(cursor)))
    def receipt(state,observed=0,stored=0):
        return dict(state=state,observed=observed,stored=stored)
    blocked=guard()
    if blocked:return cursor,receipt(blocked)
    now=clock()
    if not isinstance(now,dt.datetime) or now.utcoffset() is None:
        raise ValueError('invalid capture clock')
    day=now.astimezone(IST).date()
    with pool.transaction() as c:
        row=_db(c,"""SELECT m.instrument_id,m.segment,m.source_key,t.kind,s.spans
            FROM gb_market.minute_source_mapping m
            JOIN gb_market.minute_instrument_terms t USING(instrument_id,segment)
            JOIN gb_market.reviewed_session_days s USING(segment,trade_day)
            WHERE m.provider=:provider AND m.trade_day=:day AND s.status='open'
              AND (t.expiry IS NULL OR t.expiry>=:day)
            ORDER BY CASE WHEN m.instrument_id>CAST(:cursor AS uuid) THEN 0 ELSE 1 END,
                     m.instrument_id LIMIT 1""",
            provider=provider,day=day,cursor=cursor or '00000000-0000-0000-0000-000000000000').mappings().first()
    if row is None:return None,receipt('unmapped')
    iid=str(row['instrument_id'])
    base=dt.datetime.combine(day,dt.time.min,IST)
    grid=minute_grid(row['spans'])
    expected={(base+dt.timedelta(minutes=m)).astimezone(dt.timezone.utc) for m in grid}
    slots={slot:1 for slot in expected
           if slot+dt.timedelta(minutes=1,seconds=5)<=now}
    if not slots:return iid,receipt('idle')
    # Once the entire reviewed session is closed, avoid repeatedly requesting
    # a complete day (including every overnight cycle). This is a scheduling
    # optimization, not EOD certification: missing provider-final minutes, or
    # a different exact provider mapping, still require a real capture.
    # During the session we retain the original capture/revision behavior.
    if len(slots)==len(expected):
        blocked=guard()
        if blocked:return cursor,receipt(blocked)
        with pool.transaction() as c:
            present=_db(c,"""SELECT DISTINCT minute_start FROM gb_market.minute_observations
                WHERE instrument_id=CAST(:iid AS uuid) AND segment=:segment AND trade_day=:day
                  AND provider=:provider AND source_key=:source_key AND finality='provider_final'
                  AND minute_start>=:first AND minute_start<=:last""",
                iid=iid,segment=row['segment'],day=day,provider=provider,source_key=row['source_key'],
                first=min(expected),last=max(expected)).scalars().all()
        if expected.issubset({_aware_minute(stamp) for stamp in present}):
            return iid,receipt('idle')
    claim=dict(instrument_id=iid,segment=row['segment'],trade_day=day,provider=provider,
               source_key=row['source_key'],kind=row['kind'],slots=slots)
    blocked=guard()
    if blocked:return cursor,receipt(blocked)
    try:
        rows=fetch(claim['source_key'],day)
        normalized=validate_live_repair(claim,rows,now)
    except Exception as exc:
        state=('rate_limited' if getattr(exc,'rate_limited',False) else
               'unavailable' if getattr(exc,'source_unavailable',False) else 'failed')
        return (cursor if state in ('rate_limited','unavailable') else iid),receipt(state)
    blocked=guard()
    if blocked:return cursor,receipt(blocked)
    if not normalized:return iid,receipt('empty')
    stored=0
    try:
        with pool.transaction() as c:
            for slot,item in sorted(normalized.items()):
                blocked=guard()
                if blocked:raise InterruptedError(blocked)
                stored+=_db(c,"""INSERT INTO gb_market.minute_observations
                    (instrument_id,segment,trade_day,minute_start,provider,source_key,
                     observed_at,source_digest,finality,open,high,low,close,volume,oi)
                    VALUES(CAST(:iid AS uuid),:segment,:day,:slot,:provider,:source_key,
                           now(),:source_digest,'provider_final',:open,:high,:low,:close,:volume,:oi)
                    ON CONFLICT(instrument_id,minute_start,provider,source_digest) DO NOTHING""",
                    iid=iid,segment=claim['segment'],day=day,slot=slot,provider=provider,
                    source_key=claim['source_key'],**item).rowcount
            blocked=guard()
            if blocked:raise InterruptedError(blocked)
    except InterruptedError:
        if blocked:return cursor,receipt(blocked)
        raise
    return iid,receipt('captured',len(normalized),stored)


def recover_live_once(pool, provider, fetch, *, option_fetch=None, guard=lambda:None,
                      clock=lambda:dt.datetime.now(dt.timezone.utc), permission=None):
    """Single bounded recovery operation, reusable by the central supervisor.

    Optional operator playbook permission pins the persisted approval during
    lease acquisition and data settlement. Never keep the permission transaction
    open across provider I/O; recheck before it and discard any response if
    approval was withdrawn while a read was in flight. Ordinary acquisition
    uses the existing configured guard, unaffected by the operator playbook.
    """
    from contextlib import nullcontext
    if permission is not None and not callable(permission):raise ValueError("invalid recovery permission")
    authorize=permission if permission is not None else (lambda:nullcontext(True))
    reason=guard()
    if reason:
        return dict(state=reason,requested=0,recovered=0,pending=0)
    with authorize() as allowed:
        if allowed is not True:return dict(state='paused',requested=0,recovered=0,pending=0)
        claim=claim_live_gaps(pool,provider,clock().astimezone(IST).date())
    if claim is None:
        return dict(state='idle',requested=0,recovered=0,pending=0)
    started=clock()
    reason=guard()
    with authorize() as allowed:
        if allowed is not True:reason='paused'
    outcome='empty'; rows=[]
    if reason:
        outcome=reason
    else:
        try:
            selected=option_fetch if claim['kind']=='option' and option_fetch is not None else fetch
            rows=selected(claim['source_key'],claim['trade_day'])
            validate_live_repair(claim,rows,started)
        except Exception as exc:
            rows=[]
            outcome='rate_limited' if getattr(exc,'rate_limited',False) else 'unavailable' if getattr(exc,'source_unavailable',False) else 'failed'
        reason=guard()
        if reason:
            rows=[];outcome=reason
    with authorize() as allowed:
        if allowed is not True:rows=[];outcome='paused'
        # Denial can only return the already-held lease to pending; no new
        # market observation is published without the persisted permission.
        result=settle_live_repair(pool,claim,rows,started,outcome=outcome)
    return dict(state='recovered' if result['recovered']==result['requested'] else outcome if outcome!='empty' else 'partial',**result)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['calendar','index-map','audit','queue','status'])
    p.add_argument('--csv',type=Path)
    p.add_argument('--from',dest='lo',default='2026-01-01')
    p.add_argument('--to',dest='hi',default=dt.datetime.now(IST).date().isoformat())
    a=p.parse_args()
    lo,hi=map(dt.date.fromisoformat,(a.lo,a.hi))
    if lo>=hi or hi>dt.datetime.now(IST).date(): p.error('use a completed, exclusive end date')
    HOME.mkdir(parents=True,exist_ok=True)
    c=connect(HOME/'gb_gaps.db')
    try:
        if a.command in ('calendar','index-map'):
            if not a.csv: p.error('--csv required')
            with a.csv.open(newline='',encoding='utf-8-sig') as f:
                fn=import_calendar if a.command=='calendar' else import_index_map
                print(fn(c,csv.DictReader(f)))
        elif a.command=='audit':
            for name,fn in [('gb_equity.db',audit_equity),('gb_dhan.db',audit_dhan)]:
                path=HOME/name
                if path.is_file():
                    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as src: fn(c,src,a.lo,a.hi)
        elif a.command=='queue':
            path=HOME/'gb_dhan.db'
            if path.is_file():
                with sqlite3.connect(path,timeout=60) as src: print('queued',queue_dhan(c,src))
        print(c.execute('SELECT provider,status,count(*),sum(missing),sum(expected) FROM gaps GROUP BY provider,status').fetchall())
    finally: c.close()

if __name__=='__main__': main()
