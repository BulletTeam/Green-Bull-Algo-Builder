"""Explicit read-only strategy template selection and historical input.
PostgreSQL remains the sole runtime authority. Archived sessions are never resumed.
"""
import json
from copy import deepcopy
from datetime import datetime
from uuid import UUID,uuid5
from sqlalchemy import text
from desk_auth import Denied
from groww_paper_candles import IST
from pg_index_minutes import SOURCE
from .pg_strategy_library import own_items,own_selected,revision_hash_valid,verify_saved_revision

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
    return {"items":[x for x in saved["items"] if x["instrument"] in INSTRUMENTS and not x.get("research_only")],
            "archived_items":archived["items"],"truncated":saved["truncated"] or archived["truncated"]}

def selected_template(c,owner,source_id,strategy_id,snapshot_hash):
    """Resolve only a canonical owner-owned immutable Library revision.

    Route selection and account authorization remain in the authenticated
    trading service; this function never chooses or changes any account.
    """
    if (not isinstance(owner,UUID) or not isinstance(strategy_id,str)
            or not 1<=len(strategy_id)<=128 or not isinstance(snapshot_hash,str)
            or len(snapshot_hash)!=64):
        raise Denied("invalid_strategy")
    # Preserve the existing indistinguishable not-found response for archive,
    # unknown and mismatched IDs/revisions; never reveal resource existence.
    if not isinstance(source_id,str) or source_id!=strategy_id or not revision_hash_valid(snapshot_hash):
        raise Denied("not_found")
    try:
        if str(UUID(strategy_id))!=strategy_id:raise ValueError("noncanonical ID")
    except (TypeError,ValueError,AttributeError):
        raise Denied("not_found") from None
    saved=own_selected(c,owner,source_id,strategy_id,snapshot_hash)
    if (not isinstance(saved,dict) or saved.get("strategy_id")!=strategy_id
            or ("revision_hash" in saved and saved["revision_hash"]!=snapshot_hash)):
        raise Denied("not_found")
    if saved.get("instrument") not in INSTRUMENTS:raise Denied("invalid_instrument")
    # The immutable content is checked again at this start boundary, then copied
    # so a mutable caller cannot modify the selected settings by aliasing them.
    verify_saved_revision(dict(saved,revision_hash=snapshot_hash))
    if saved["settings"]["general"].get("secondary_index"):
        raise Denied("secondary_index_research_only")
    return deepcopy(saved)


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
        now=self.clock()
        if not isinstance(now,datetime) or now.utcoffset() is None:raise Denied("invalid_warmup_clock")
        local=now.astimezone(IST);today=local.date()
        if today.weekday()>=5 or local.hour*60+local.minute>=930:raise Denied("market_session_closed")
        from datetime import timedelta
        from gb_backend.database.builder_history import load_builder_dataset
        scope=dict(instrument=instrument,first=(today-timedelta(days=30)).isoformat(),
                   last=(today-timedelta(days=1)).isoformat(),spot_source=SOURCE,option_archive=None)
        try:gb,D,receipt=load_builder_dataset(self.pool,scope,today=today)
        except ValueError:raise Denied("warmup_unavailable") from None
        if (receipt.get("state")!="stored_history" or receipt.get("scope")!=scope
                or receipt.get("spot_rows")!=len(D.t) or receipt.get("option_rows")!=0
                or receipt.get("live") is not False or receipt.get("execution_eligible") is not False):
            raise Denied("invalid_warmup")
        validate_warmup(gb,D,today,scope["first"])
        return gb,D


def validate_warmup(gb,D,today,first):
    """Require exact complete observed past sessions, not a live-data certificate."""
    np=gb.np
    day=gb.day_int(today.isoformat())
    minimum=gb.day_int(first)
    t=np.asarray(D.t)
    if (D.base!=1 or t.ndim!=1 or not np.issubdtype(t.dtype,np.integer)
            or not len(t) or np.any(np.diff(t)<=0)):
        raise Denied("incomplete_warmup")
    days=np.unique(t//1440)
    if len(days)<5 or int(days[0])<minimum or not 1<=day-int(days[-1])<=7:
        raise Denied("incomplete_warmup")
    # A missing observed minute or a future/current-day bar must never
    # silently become a complete warm-up. Holiday coverage remains unverified.
    for d in days:
        if not np.array_equal(t[t//1440==d],np.arange(d*1440+555,d*1440+930)):
            raise Denied("incomplete_warmup")
    arrays=[np.asarray(getattr(D,k)) for k in ("o","h","l","c","v")]
    if any(a.shape!=t.shape or not np.isfinite(a).all() for a in arrays):
        raise Denied("invalid_warmup")
    o,h,l,c,v=arrays
    if (np.any(o<=0) or np.any(h<=0) or np.any(l<=0) or np.any(c<=0)
            or np.any(l>np.minimum(o,c)) or np.any(h<np.maximum(o,c)) or np.any(v<0)):
        raise Denied("invalid_warmup")
