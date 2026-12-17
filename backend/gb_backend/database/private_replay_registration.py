"""Owner-scoped registration of a separately reviewed historical archive.

The deployed server pins an evidence artifact; an HTTP request cannot supply
a file, hash, contract, calendar, owner or archive account. The artifact is
not candle storage. The replay still rechecks canonical calendars, scoped
PostgreSQL batch pins and their exact contents before producing a result.
"""
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from threading import Lock
from uuid import UUID

from desk_auth import Denied
from .continuous_replay_input import Contract, MAX_CONTRACTS
from .private_replay_batch_pins import workspace_pin_resolver
from .private_saved_replay import Attestation, AttestedDay, ContractWindow, OPTION_FAMILIES, run_private_saved_replay

_LIMIT = 16 * 1024 * 1024
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_BUSY = Lock()


def _fields(value, names):
    if type(value) is not dict or set(value) != set(names.split()):
        raise ValueError("invalid reviewed archive registration")
    return value


def _sha(value):
    if type(value) is not str or not _SHA.fullmatch(value):
        raise ValueError("invalid reviewed archive fingerprint")
    return value


def _date(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("invalid archive date")
    return day


def _scope_uuid(value):
    uid = UUID(value)
    if str(uid) != value:
        raise ValueError("invalid archive scope")
    return uid


def _list(value, limit):
    if type(value) is not list or len(value) > limit:
        raise ValueError("reviewed archive exceeds its input limit")
    return value


def _spans(raw):
    out = []
    end = -1
    for span in _list(raw, 8):
        a, b = _list(span, 2)
        if type(a) is not int or type(b) is not int or not 0 <= a < b <= 1440 or a < end:
            raise ValueError("invalid reviewed minute span")
        end = b
        out.append((a, b))
    return tuple(out)


def _option(x):
    _fields(x, "series_id spans clock_sha256")
    return ContractWindow(_sha(x["series_id"]), _spans(x["spans"]), _sha(x["clock_sha256"]), None)


def _contract(x):
    _fields(x, "series_id expiry right strike lot")
    v = x["strike"]
    if (type(v) is not str or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,4})?", v)
            or Decimal(v) <= 0 or type(x["lot"]) is not int or not 1 <= x["lot"] <= 100000
            or x["right"] not in ("CE", "PE")):
        raise ValueError("invalid reviewed contract")
    return Contract(_sha(x["series_id"]), _date(x["expiry"]), x["right"], Decimal(v), x["lot"])


def _day(x):
    _fields(x, "day spot_calendar_sha256 option_segment_sha256 spot_spans options listed_expiries listing_sha256")
    digest = x["listing_sha256"]
    return AttestedDay(_date(x["day"]), _sha(x["spot_calendar_sha256"]), _sha(x["option_segment_sha256"]),
                       _spans(x["spot_spans"]), None, tuple(map(_option, _list(x["options"], 32))),
                       tuple(map(_date, _list(x["listed_expiries"], 128))),
                       None if digest is None else _sha(digest))


def _unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("duplicate key in reviewed archive")
    return d


def from_pinned_artifact(path, expected_sha256):
    """Load once at process start; exact SHA is configured by the deployer."""
    _sha(expected_sha256)
    with Path(path).open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if not raw or len(raw) > _LIMIT or sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("reviewed archive artifact is missing or changed")
    v = json.loads(raw, object_pairs_hook=_unique)
    base = "version owner account route_revision strategy_id revision_hash instrument first last catalog_sha256 contracts days"
    if type(v) is not dict or type(v.get("version")) is not int or v["version"] not in (1, 2):
        raise ValueError("invalid reviewed archive registration")
    _fields(v, base if v["version"] == 1 else base + " option_family")
    family = v.get("option_family", "private_provider_exact")
    if type(family) is not str or family not in OPTION_FAMILIES:
        raise ValueError("invalid reviewed archive option family")
    first, last = _date(v["first"]), _date(v["last"])
    revision = v["route_revision"]
    if (type(revision) is not int or revision < 0
            or not date(1990, 1, 1) <= first <= last or (last-first).days >= 1827
            or v["instrument"] not in ("BN", "N50", "FIN", "SEN")):
        raise ValueError("invalid reviewed archive range")
    days = tuple(map(_day, _list(v["days"], 1827)))
    contracts = tuple(map(_contract, _list(v["contracts"], MAX_CONTRACTS)))
    if len(days) != (last-first).days + 1 or any((d.day-first).days != i for i, d in enumerate(days)):
        raise ValueError("reviewed archive dates are not continuous")
    return RegisteredReplay(Attestation(_scope_uuid(v["owner"]), _scope_uuid(v["account"]), revision,
                            str(_scope_uuid(v["strategy_id"])), _sha(v["revision_hash"]), v["instrument"],
                            first, last, _sha(v["catalog_sha256"]), contracts, days, family))


class RegisteredReplay:
    def __init__(self, reviewed):
        if type(reviewed) is not Attestation:
            raise ValueError("reviewed archive attestation required")
        self.reviewed = reviewed

    def run(self, service, token, owner, saved, normal_from, normal_to, *, engine=None):
        a = self.reviewed
        # Do not expose (or read) another owner's registration, or select an
        # unreviewed subrange. Blank controls mean this entire registered range.
        if ((owner, saved["strategy_id"], saved["snapshot_hash"], saved["instrument"])
                != (a.owner, a.strategy_id, a.revision_hash, a.instrument)
                or (normal_from and normal_from != a.first.isoformat())
                or (normal_to and normal_to != a.last.isoformat())):
            return None

        def trusted(review_owner, account, route_revision, revision, first, last):
            if (review_owner, account, route_revision, revision["strategy_id"], revision["snapshot_hash"],
                    revision["instrument"], first, last) != (a.owner, a.account, a.route_revision, a.strategy_id,
                    a.revision_hash, a.instrument, a.first, a.last):
                raise Denied("archive_coverage_changed")
            return a

        if not _BUSY.acquire(blocking=False):
            raise Denied("rate_limited")
        try:
            if engine is None:
                import sys
                builder = str(Path(__file__).resolve().parents[3] / "builder")
                if builder not in sys.path:
                    sys.path.insert(0, builder)
                import algo_builder as engine
            result = run_private_saved_replay(service, token, a.strategy_id, a.revision_hash, a.first, a.last,
                       resolve_attestation=workspace_pin_resolver(service, token, trusted), engine=engine)
            return dict(result, normal_dates=dict(first=normal_from, last=normal_to))
        finally:
            _BUSY.release()
