"""Translate only the selected owner's reviewed archive into saved replay inputs."""
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from .private_upstox_archive import minute_batch, selected_account
from .reference_plans import digest
from desk_auth import Denied


def route(c, owner):
    row = c.execute(text("""SELECT a.account_id,r.revision FROM gb_private.routing_preferences r
        JOIN gb_private.broker_accounts a ON (a.owner_id,a.account_id)=(r.owner_id,r.data_account_id)
        WHERE r.owner_id=:owner AND r.data_mode='own' AND a.provider='upstox'"""),
        {"owner": owner}).one_or_none()
    return tuple(row) if row is not None else None


def stable_contract(identity, family):
    if identity["metadata"]["selection"] != family:
        raise ValueError("private option family mismatch")
    if family == "private_provider_exact":
        return identity
    # Daily source evidence is bound to the observation, not to the
    # immutable economic contract across dates.
    out={k:v for k,v in identity.items() if k!="metadata_digest"}
    out["metadata"]={k:v for k,v in identity["metadata"].items()
                     if k!="source_slice_sha256"}
    return dict(out,metadata_digest=digest(out))


def load_batches(workspace, owner, binding, instrument, days, calendar, segment, today, *,
                 option_family="private_provider_exact"):
    if option_family not in ("private_provider_exact", "private_legacy_sqlite_paise"):
        raise ValueError("invalid private archive family")
    from ..market_data.chart_sessions import reviewed_calendar_day
    from .builder_history import EPOCH, IST, MAX_CONTRACTS, MAX_OPTION_ROWS
    account, revision = binding
    contracts, ids, spot, options = {}, {}, [], []
    with workspace() as (c, principal):
        if principal != owner or route(c, owner) != binding:
            raise Denied("archive_coverage_changed")
        current = selected_account(c, owner, account)
        if current is None or current[0] != revision:
            return [], [], []
        sql = text("""SELECT digest,payload,trade_day,kind,series_key
          FROM gb_private.upstox_minute_batches
          WHERE owner_id=:owner AND account_id=:account AND instrument=:instrument
            AND trade_day=ANY(CAST(:days AS date[]))
            AND (kind='spot' OR (kind='expired_option' AND payload->'identity'->'metadata'->>'selection'=:family))
          ORDER BY trade_day,kind,series_key LIMIT :cap""")
        cap = len(days) + MAX_OPTION_ROWS // 375
        rows = c.execute(sql, dict(owner=owner, account=account, instrument=instrument, days=sorted(days),
                                   cap=cap+1, family=option_family)).mappings().all()
        if len(rows)>cap:raise ValueError("private option candle budget exceeded")
        for row in rows:
            b=row["payload"]
            day=row["trade_day"]
            kind=row["kind"]
            if kind not in ("spot","expired_option"):raise ValueError("invalid private archive kind")
            review=reviewed_calendar_day(calendar,segment if kind=="spot" else segment.replace("_EQ","_FNO"),day.isoformat())
            if b["calendar_digest"]!=review["evidence_digest"]:continue
            valid=minute_batch(instrument,day.isoformat(),review["evidence_digest"],
                               review["spans"],b["rows"],identity=b["identity"],today=today)
            if (digest(valid)!=row["digest"] or digest(b)!=row["digest"] or valid["kind"]!=kind
                    or valid["series_key"]!=row["series_key"]):
                raise ValueError("private archive evidence mismatch")
            sid=row["series_key"]
            if kind=="expired_option":
                identity=stable_contract(valid["identity"],option_family)
                if not min(days).isoformat()<=identity["expiry"]<=(max(days)+timedelta(days=45)).isoformat():
                    continue
                k=(identity["expiry"],identity["option_type"],Decimal(identity["strike"]))
                if (k in ids and ids[k]!=sid) or (sid in contracts and contracts[sid]!=identity):
                    raise ValueError("ambiguous private option identity")
                contracts[sid]=identity
                ids[k]=sid
                if len(contracts)>MAX_CONTRACTS:raise ValueError("private option contract budget exceeded")
            for ts,o,h,low,close,volume,oi in valid["rows"]:
                data=dict(open=o,high=h,low=low,close=close,volume=volume)
                if kind=="spot":
                    t=datetime.fromtimestamp(ts,IST)
                    spot.append(dict(data,minute=(day-EPOCH).days*1440+t.hour*60+t.minute))
                else:
                    options.append(dict(data,series_id=sid,ts=ts,trade_day=day,oi=oi,
                        volume_zero_ambiguous=False,oi_zero_ambiguous=False,
                        source_batch_sha256=row["digest"]))
    return spot,list(contracts.values()),sorted(options,key=lambda r:(r["series_id"],r["ts"]))
