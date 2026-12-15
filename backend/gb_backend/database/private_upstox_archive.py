"""Immutable, bounded personal Upstox minute batches. No network or shared writes."""
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import text

from .derivative_identity import INDICES, count, upstox_option_identity
from .derivative_plans import IST, completed_range, epoch_bounds, ohlc
from .reference_plans import canonical, digest, hash_text
from .private_upstox_active import verify_active
from .private_upstox_futures import verify_future, volume_receipt

FAILURES = frozenset(("upstox_token_expired", "upstox_token_rejected", "provider_empty",
                      "provider_unavailable", "archive_conflict"))


def selected_account(c, owner, account):
    """Revalidate an already authenticated worker binding; never returns a credential."""
    if not isinstance(owner, UUID) or not isinstance(account, UUID):
        raise ValueError("trusted owner and account required")
    row = c.execute(text("""SELECT r.revision,v.updated_at FROM gb_private.routing_preferences r
        JOIN gb_private.broker_accounts a ON (a.owner_id,a.account_id)=(r.owner_id,r.data_account_id)
        JOIN gb_private.broker_credentials v ON (v.owner_id,v.account_id)=(a.owner_id,a.account_id)
        WHERE r.owner_id=:owner AND r.data_mode='own' AND r.data_account_id=:account
          AND a.provider='upstox' FOR SHARE OF r,v"""),
        dict(owner=owner, account=account)).one_or_none()
    return tuple(row) if row is not None else None


def exact_option_identity(key, instrument, expiry, strike, side, weekly, lot, symbol):
    """Reuse canonical contract checks without claiming legacy price provenance."""
    if weekly is not None and type(weekly) is not bool:
        raise ValueError("invalid expiry frequency")
    checked = upstox_option_identity(key, instrument, expiry, strike, side, int(weekly) if weekly is not None else None, lot, symbol)
    checked.pop("metadata_digest")
    checked["metadata"] = dict(weekly=weekly, trading_symbol=symbol, price_unit="inr",
        selection="private_provider_exact", identity_certified=False)
    return dict(checked, metadata_digest=digest(checked))


def legacy_option_identity(key, instrument, expiry, strike, side, weekly, lot, symbol, slice_digest):
    """Legacy file evidence is separate from live provider archive identity."""
    hash_text(slice_digest)
    checked = upstox_option_identity(key, instrument, expiry, strike, side, weekly, lot, symbol)
    checked.pop("metadata_digest")
    # A different series namespace makes source mixing impossible, even when the
    # two independent evidence paths contain the same provider contract key.
    checked["series_id"] = digest(["private_legacy_sqlite_paise", key])
    checked["metadata"].update(selection="private_legacy_sqlite_paise",
        source_slice_sha256=slice_digest, zero_volume_and_oi_ambiguous=True)
    return dict(checked, metadata_digest=digest(checked))


def _verified_option(identity):
    if not isinstance(identity, dict) or not isinstance(identity.get("metadata"), dict):
        raise ValueError("invalid private option identity")
    meta = identity["metadata"]
    try:
        params = (identity["source_key"], identity["underlying"], identity["expiry"],
                  identity["strike"], identity["option_type"])
        if meta.get("selection") == "private_legacy_sqlite_paise":
            weekly = meta["weekly"]
            if weekly is not None and type(weekly) is not bool:
                raise ValueError("invalid legacy frequency")
            expected = legacy_option_identity(*params, int(weekly) if weekly is not None else None,
                identity["lot_size"], meta["trading_symbol"], meta["source_slice_sha256"])
        else:
            expected = exact_option_identity(*params, meta["weekly"], identity["lot_size"], meta["trading_symbol"])
    except KeyError:
        raise ValueError("invalid private option identity") from None
    if canonical(expected) != canonical(identity):
        raise ValueError("private option evidence mismatch")
    return expected


def minute_batch(instrument, day, calendar_digest, spans, rows, *, identity=None, today=None):
    """Normalize exact provider timed values; partial minutes are never called complete.

    spans and digest are obtained from the server's reviewed session, not the client.
    Capture uses UTC epoch seconds for both spot and derivatives.
    """
    day_, _ = completed_range(day, day, today)
    hash_text(calendar_digest)
    if instrument not in INDICES or not isinstance(spans, (list, tuple)) or not 1 <= len(spans) <= 8:
        raise ValueError("invalid private archive session")
    expected = set()
    previous = -1
    for span in spans:
        if (not isinstance(span, (list, tuple)) or len(span) != 2 or
                any(type(i) is not int for i in span)):
            raise ValueError("invalid private archive spans")
        a, b = span
        if not previous <= a < b <= 1440 or a < 0:
            raise ValueError("invalid private archive spans")
        expected.update(range(a, b))
        previous = b
    if identity is None:
        kind, key = "spot", instrument
    else:
        kind = identity.get("identity_kind") if isinstance(identity,dict) else None
        if kind in ("active_option","active_future"):
            identity = verify_active(identity)
            if identity["metadata"]["bod_day"] != day:
                raise ValueError("active contract BOD day mismatch")
        elif kind == "expired_future":
            identity = verify_future(identity)
        else:
            identity = _verified_option(identity)
            kind = "expired_option"
        expiry = date.fromisoformat(identity["expiry"])
        clock = today or datetime.now(IST).date()
        if (identity["underlying"] != instrument or not day_ <= expiry or
                (kind.startswith("active_") and not day_ < expiry) or
                (kind.startswith("expired_") and not expiry < clock)):
            raise ValueError("invalid private derivative identity")
        key = identity["series_id"]
    lo, hi = epoch_bounds(day_, day_)
    if not isinstance(rows, (list, tuple)) or len(rows) != len(expected):
        raise ValueError("invalid private archive row count")
    values = []
    previous = -1
    for source in rows:
        if not isinstance(source, (list, tuple)) or len(source) != 7:
            raise ValueError("invalid private archive candle")
        ts, o, h, low, close, volume, oi = source
        if type(ts) is not int or not lo <= ts < hi or ts <= previous or ts % 60 or (ts-lo)//60 not in expected:
            raise ValueError("invalid private archive candle time")
        values.append([ts, *ohlc((o, h, low, close)), count(volume), count(oi)])
        previous = ts
    if kind in ("expired_future","active_future"):
        volume_receipt(values)
    return dict(instrument=instrument, trade_day=day, kind=kind, series_key=key, identity=identity,
                calendar_digest=calendar_digest, spans=[list(s) for s in spans], rows=values)


def _status(c, scope, state):
    c.execute(text("""INSERT INTO gb_private.upstox_intake_status
        (owner_id,account_id,state,attempted_at,last_success_at)
        VALUES(:owner,:account,:state,statement_timestamp(),
            CASE WHEN :state='stored' THEN statement_timestamp() END)
        ON CONFLICT (owner_id,account_id) DO UPDATE SET
        attempted_at=excluded.attempted_at,state=excluded.state,
        last_success_at=COALESCE(excluded.last_success_at,gb_private.upstox_intake_status.last_success_at)
        WHERE gb_private.upstox_intake_status.attempted_at<=excluded.attempted_at"""),
        dict(scope, state=state))


def _scope(pool, owner, account):
    if pool.service != "workspace" or not isinstance(owner, UUID) or not isinstance(account, UUID):
        raise ValueError("trusted private workspace required")
    return dict(owner=owner, account=account)


def _binding(binding):
    if (not isinstance(binding, tuple) or len(binding) != 2 or
            type(binding[0]) is not int or not isinstance(binding[1], datetime) or
            binding[1].utcoffset() is None):
        raise ValueError("trusted account binding required")


def publish(pool, owner, account, binding, batch, *, today=None):
    """Publish only one exact snapshot; conflicting evidence never overwrites it."""
    scope = _scope(pool, owner, account)
    _binding(binding)
    validated = minute_batch(batch["instrument"], batch["trade_day"], batch["calendar_digest"],
                             batch["spans"], batch["rows"], identity=batch["identity"], today=today)
    if canonical(validated) != canonical(batch):
        raise ValueError("invalid private archive batch")
    fields = {key: batch[key] for key in ("instrument", "trade_day", "kind", "series_key")}
    checksum = digest(batch)
    legacy_batch = (validated["identity"] is not None and
                    validated["identity"]["metadata"]["selection"] == "private_legacy_sqlite_paise")
    with pool.workspace(owner) as c:
        if selected_account(c, owner, account) != binding:
            return "account_unavailable"
        keys = dict(scope, **fields)
        inserted = c.execute(text("""INSERT INTO gb_private.upstox_minute_batches
            (owner_id,account_id,instrument,trade_day,kind,series_key,digest,payload)
            VALUES (:owner,:account,:instrument,CAST(:trade_day AS date),:kind,:series_key,:checksum,CAST(:body AS jsonb))
            ON CONFLICT DO NOTHING RETURNING digest"""),
            dict(keys, checksum=checksum, body=canonical(batch))).scalar_one_or_none()
        if inserted is None:
            retained = c.execute(text("""SELECT digest FROM gb_private.upstox_minute_batches
                WHERE owner_id=:owner AND account_id=:account AND instrument=:instrument
                  AND trade_day=CAST(:trade_day AS date) AND kind=:kind AND series_key=:series_key"""),
                keys).scalar_one()
            if retained != checksum:
                if not legacy_batch:
                    _status(c, scope, "archive_conflict")
                return "archive_conflict"
            return "already_stored"
        if not legacy_batch:
            _status(c, scope, "stored")
        return "stored"


def report_failure(pool, owner, account, binding, state):
    scope = _scope(pool, owner, account)
    _binding(binding)
    if state not in FAILURES:
        raise ValueError("unknown private archive failure")
    with pool.workspace(owner) as c:
        if selected_account(c, owner, account) != binding:
            return "account_unavailable"
        _status(c, scope, state)
        return state


def status(pool, owner, account):
    scope = _scope(pool, owner, account)
    absent = dict(last_success_at=None, attempted_at=None, coverage_verified=False)
    with pool.workspace(owner) as c:
        if selected_account(c, owner, account) is None:
            return dict(absent, state="account_unavailable")
        row = c.execute(text("""SELECT state,attempted_at,last_success_at FROM gb_private.upstox_intake_status
            WHERE owner_id=:owner AND account_id=:account"""), scope).mappings().first()
        if row is None:
            return dict(absent, state="not_run")
        return dict(state=row["state"], attempted_at=row["attempted_at"].isoformat(),
                    last_success_at=row["last_success_at"].isoformat() if row["last_success_at"] else None,
                    coverage_verified=False)


def read_batch(pool, owner, account, instrument, day, kind, series_key, calendar_digest, *, today=None):
    """Exact internal read only. Never pass payload to a share or raw API."""
    scope = _scope(pool, owner, account)
    completed_range(day, day, today)
    hash_text(calendar_digest)
    if instrument not in INDICES or kind not in ("spot", "expired_option", "expired_future", "active_option", "active_future"):
        raise ValueError("invalid private archive read")
    if kind == "spot":
        if series_key != instrument:
            raise ValueError("invalid spot series")
    else:
        hash_text(series_key)
    with pool.workspace(owner) as c:
        if selected_account(c, owner, account) is None:
            return None
        row = c.execute(text("""SELECT digest,payload FROM gb_private.upstox_minute_batches
            WHERE owner_id=:owner AND account_id=:account AND instrument=:instrument AND kind=:kind
              AND trade_day=CAST(:day AS date) AND series_key=:series_key"""),
            dict(scope, instrument=instrument, kind=kind, day=day, series_key=series_key)).mappings().first()
        if row is None or row["payload"]["calendar_digest"] != calendar_digest:
            return None
        if row["digest"] != digest(row["payload"]):
            raise ValueError("private archive digest mismatch")
        return row["payload"]
