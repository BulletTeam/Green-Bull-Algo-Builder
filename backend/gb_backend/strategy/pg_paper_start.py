"""Explicit read-only strategy template selection and historical input.
PostgreSQL remains the sole runtime authority. Archived sessions are never resumed.
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from uuid import UUID,uuid5
from sqlalchemy import text
from desk_auth import Denied
from groww_paper_candles import IST
from pg_index_minutes import SOURCE
from .pg_strategy_library import own_items,own_selected

INSTRUMENTS=("N50","BN","SEN")

def archived_templates(c,owner):
    # Bounded metadata only; do not expose private notes, archive sessions or settings.
    rows=c.execute(text("""SELECT source_id,snapshot_hash,s
      FROM gb_private.legacy_history
      CROSS JOIN LATERAL jsonb_array_elements(payload->'records'->'strategies') AS s
      WHERE owner_id=:u AND category='app_history' AND s->>'deleted_at' IS NULL
        AND s->>'inst' IN ('N50','BN','SEN')
      ORDER BY source_id,s->>'strategy_id' LIMIT 101"""),{"u":owner}).mappings().all()
    return {"items":[{"source_id":str(r["source_id"]),"strategy_id":r["s"]["strategy_id"],
        "name":r["s"]["name"],"instrument":r["s"]["inst"],"snapshot_hash":r["snapshot_hash"]}
        for r in rows[:100]],"truncated":len(rows)>100}

def templates(c,owner):
    saved=own_items(c,owner)
    archived=archived_templates(c,owner)
    return {"items":[x for x in saved["items"] if x["instrument"] in INSTRUMENTS],
            "archived_items":archived["items"],"truncated":saved["truncated"] or archived["truncated"]}

def selected_template(c,owner,source_id,strategy_id,snapshot_hash):
    if (not isinstance(strategy_id,str) or not 1<=len(strategy_id)<=128
            or not isinstance(snapshot_hash,str) or len(snapshot_hash)!=64):
        raise Denied("invalid_strategy")
    saved=own_selected(c,owner,source_id,strategy_id,snapshot_hash)
    if saved is None:raise Denied("not_found")
    if saved['instrument'] not in INSTRUMENTS:raise Denied('invalid_instrument')
    return saved

def archive_selected(c,owner,source_id,strategy_id,snapshot_hash):
    if (not isinstance(strategy_id,str) or not 1<=len(strategy_id)<=128
            or not isinstance(snapshot_hash,str) or len(snapshot_hash)!=64):
        raise Denied("invalid_strategy")
    try:source_id=UUID(source_id)
    except (TypeError,ValueError,AttributeError):raise Denied("invalid_id") from None
    rows=c.execute(text("""SELECT s
      FROM gb_private.legacy_history
      CROSS JOIN LATERAL jsonb_array_elements(payload->'records'->'strategies') AS s
      WHERE owner_id=:u AND category='app_history' AND source_id=:source
      AND snapshot_hash=:hash AND s->>'strategy_id'=:sid AND s->>'deleted_at' IS NULL
      AND s->>'inst' IN ('N50','BN','SEN') LIMIT 2"""),
      {"u":owner,"source":source_id,"hash":snapshot_hash,"sid":strategy_id}).scalars().all()
    if len(rows)!=1:raise Denied("not_found")
    row=rows[0]
    raw=row.get("settings_json")
    if not isinstance(raw,str) or len(raw.encode("utf-8"))>128*1024:raise Denied("invalid_strategy")
    def reject(_):raise ValueError("nonfinite settings")
    settings=json.loads(raw,parse_constant=reject)
    # Never silently create a default strategy from an empty archived object.
    if (not isinstance(settings,dict) or not isinstance(settings.get("general"),dict)
            or not isinstance(settings.get("ind"),dict) or not isinstance(settings.get("cases"),list)
            or len(settings["cases"])>32 or not isinstance(row.get("name"),str)
            or not 1<=len(row["name"])<=100):
        raise Denied("invalid_strategy")
    return {"strategy_id":str(uuid5(source_id,strategy_id)),"settings":settings,
            "instrument":row["inst"],"name":row["name"]}

class PostgresWarmup:
    """Read only the explicitly imported historical source from gb_market.
    No fallback to local files, no use of daily bars, no new DB connection role.
    """
    def __init__(self,pool,*,clock=lambda:datetime.now(IST)):
        if pool.service!="reader":raise ValueError("Market reader required")
        self.pool,self.clock=pool,clock

    def __call__(self,instrument):
        if instrument not in INSTRUMENTS:raise Denied("invalid_instrument")
        local=self.clock().astimezone(IST);today=local.date()
        if today.weekday()>=5 or local.hour*60+local.minute>=930:raise Denied("market_session_closed")
        builder=str(Path(__file__).resolve().parents[3]/"builder")
        if builder not in sys.path:sys.path.insert(0,builder)
        import algo_builder as gb
        day=gb.day_int(today.isoformat())
        with self.pool.transaction() as db:
            rows=db.execute(text("""SELECT minute,open,high,low,close,volume FROM gb_market.index_minute_bars
                WHERE instrument=:inst AND source=:source AND minute>=:lo AND minute<:hi
                ORDER BY minute LIMIT 12001"""),
                {"inst":instrument,"source":SOURCE,"lo":(day-30)*1440,"hi":day*1440}).all()
        if not rows or len(rows)>12000 or any(r[5] is None for r in rows):raise Denied("warmup_unavailable")
        np=gb.np
        a=np.array(rows,dtype="float64")
        if not np.isfinite(a).all() or np.any(a[:,0]!=a[:,0].astype("int64")):raise Denied("invalid_warmup")
        t=a[:,0].astype("int64");days=np.unique(t//1440)
        if len(days)<5 or day-int(days[-1])>7 or np.any(np.diff(t)<=0):raise Denied("incomplete_warmup")
        # Every observed session must contain its complete one-minute nominal grid.
        for d in days:
            if not np.array_equal(t[t//1440==d],np.arange(d*1440+555,d*1440+930)):
                raise Denied("incomplete_warmup")
        if np.any(a[:,1:5]<=0) or np.any(a[:,3]>np.minimum(a[:,1],a[:,4])) or np.any(a[:,2]<np.maximum(a[:,1],a[:,4])) or np.any(a[:,5]<0):
            raise Denied("invalid_warmup")
        D=gb.Data();D.t=t
        D.o,D.h,D.l,D.c,D.v=(a[:,k].copy() for k in range(1,6))
        D._bars,D._cache={},{}
        D.opt,D.exp_lot,D.exp_range,D.strikes={},{},{},{}
        D.opt_liq,D.opt_contract_lot={},{}
        D.expiries=[]
        gb._spot_finish(D,lambda *args:None,view=True);D.base=1
        return gb,D
