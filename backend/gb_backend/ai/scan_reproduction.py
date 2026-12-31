"""Offline reproduction of a single exact bounded retained Screener page."""
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import platform
import re
import sys

from .advanced_scan import VERSION, evaluate, validate
from .research_evidence import canonical
from .scan_receipts import observation_digest, seal_page
from .workspace_research import weekly_bars

METHOD = "advanced_scan_reproduction_v1"
MAX_EXPORT_BYTES = 4 * 1024 * 1024
IST = ZoneInfo("Asia/Kolkata")
COMPONENTS = (
    "advanced_scan", "instrument_research", "research_risk", "prepared_math",
    "pattern_scan", "workspace_research", "research_evidence", "scan_receipts",
    "scan_reproduction",
)
ROW_FIELDS = {"day", "fetched_at", "open", "high", "low", "close", "volume"}


class ScanReproductionSizeLimit(ValueError):
    """The complete requested page does not fit the explicit byte budget."""


def require_hash(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("exact scan page hash required")
    return value


def components():
    # Configurable indicators reuse the canonical Builder source. No import
    # from a user-selected path, provider or exported executable source.
    paths = {name: getattr(import_module("gb_backend.ai." + name), "__file__", None)
             for name in COMPONENTS}
    builder = str(Path(__file__).resolve().parents[3] / "builder")
    if builder not in sys.path:
        sys.path.insert(0, builder)
    paths["builder_engine"] = getattr(import_module("algo_builder"), "__file__", None)
    try:
        return {name: sha256(Path(path).read_bytes()).hexdigest() for name, path in paths.items()}
    except (OSError, TypeError):
        raise ValueError("exact scan evaluator source unavailable") from None


def runtime_evidence():
    import numpy
    import pandas
    return dict(python=platform.python_version(), numpy=numpy.__version__, pandas=pandas.__version__)


def _bounded(raw):
    if not isinstance(raw, str):
        raise ValueError("expected canonical scan package JSON")
    encoded = raw.encode("utf-8")
    if len(encoded) > MAX_EXPORT_BYTES:
        raise ScanReproductionSizeLimit("scan_reproduction_size_limit: narrow the symbol scope (no rows truncated)")
    return encoded


def _day(raw):
    result = date.fromisoformat(raw)
    if result.isoformat() != raw:
        raise ValueError("invalid scan observation day")
    return result


def _rows(rows, limit, historical, bound):
    if not isinstance(rows, list) or len(rows) > bound:
        raise ValueError("invalid retained scan row bound")
    previous = None
    cutoff = datetime.combine(limit, time.min, tzinfo=IST)
    for row in rows:
        if not isinstance(row, dict) or set(row) != ROW_FIELDS:
            raise ValueError("invalid retained scan row")
        day = _day(row["day"])
        stamp = datetime.fromisoformat(row["fetched_at"])
        if (previous is not None and day <= previous or day >= limit or stamp.utcoffset() is None
                or historical and stamp >= cutoff):
            raise ValueError("retained scan row outside exact cutoff or order")
        previous = day
        try:
            values = [Decimal(row[key]) for key in ("open", "high", "low", "close")]
            volume = None if row["volume"] is None else int(row["volume"])
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("invalid retained scan OHLCV") from None
        if (any(not isinstance(row[key], str) for key in ("open", "high", "low", "close"))
                or any(not x.is_finite() or not 0 < x < Decimal("1e12") for x in values)
                or values[2] > min(values[0], values[3]) or values[1] < max(values[0], values[3])
                or (volume is not None and (not isinstance(row["volume"], str)
                                            or str(volume) != row["volume"] or volume < 0))):
            raise ValueError("invalid retained scan OHLCV")
    return rows


def replay_page(page, captured):
    """Recalculate every ordered page item's condition values and input SHA.

    Catalog selection, cursor and cutoff are retained receipt metadata; this
    proves evaluator arithmetic on the supplied observed rows, not complete
    catalog membership or an independently verified exchange history.
    """
    if (not isinstance(page, dict) or page != seal_page(page)
            or page.get("source") != "stored_yahoo_daily" or page.get("method") != VERSION
            or page.get("live") is not False or page.get("execution_eligible") is not False
            or page.get("calendar_verified") is not False
            or page.get("historical_catalog_verified") is not False
            or page.get("whole_universe_complete") is not False
            or page.get("page_snapshot_atomic") is not True
            or page.get("across_pages_snapshot_atomic") is not False
            or "cutoff_day" in page):
        raise ValueError("exact bounded scan page required")
    criteria = page["criteria"]
    if (canonical(criteria)[1] != page["criteria_sha256"]
            or criteria.get("exchange") not in ("NSE", "BSE")
            or validate(criteria["filters"]) != criteria["filters"]):
        raise ValueError("invalid scan criteria receipt")
    timeframe = criteria.get("timeframe", "daily")
    if timeframe not in ("daily", "weekly") or timeframe != page["timeframe"]:
        raise ValueError("scan timeframe mismatch")
    limit = _day(page["as_of_cutoff_exclusive"])
    historical = criteria["as_of"] is not None
    if historical and (_day(criteria["as_of"]).toordinal() + 1 != limit.toordinal()):
        raise ValueError("scan cutoff mismatch")
    if (not isinstance(captured, list) or not isinstance(page["items"], list)
            or len(captured) != len(page["items"]) or len(captured) > 50
            or page["scanned"] != len(captured)):
        raise ValueError("incomplete scan input page")
    counts = dict(match=0, no_match=0, unknown=0)
    items = []
    seen = set()
    for saved, expected in zip(captured, page["items"]):
        if (not isinstance(saved, dict)
                or set(saved) != {"instrument_id", "symbol", "has_catalog_isin", "retained_rows"}
                or type(saved["has_catalog_isin"]) is not bool
                or not isinstance(saved["instrument_id"], str)
                or saved["instrument_id"] in seen
                or saved["instrument_id"] != expected["instrument_id"]
                or saved["symbol"] != expected["symbol"]):
            raise ValueError("exact catalog page identity mismatch")
        seen.add(saved["instrument_id"])
        raw = _rows(saved["retained_rows"], limit, historical, 700 if timeframe == "weekly" else 131)
        if not saved["has_catalog_isin"] and raw:
            raise ValueError("unidentified catalog input must be empty")
        inputs = weekly_bars(raw, limit, len(raw) == 700)[-131:] if timeframe == "weekly" else raw
        result = dict(evaluate(inputs, criteria["filters"]), instrument_id=saved["instrument_id"],
                      symbol=saved["symbol"], exchange=criteria["exchange"],
                      observation_sha256=observation_digest(inputs))
        if result != expected:
            raise ValueError("independent scan item evidence differs")
        counts[result["state"]] += 1
        items.append(result)
    result = seal_page(dict(page, items=items, counts=counts))
    if result != page:
        raise ValueError("independent scan page evidence differs")
    return result


def prepare(page, captured, after):
    # Reproduce using only captured inputs before exposing a package.
    replay_page(page, captured)
    payload = dict(schema_version=1, method=METHOD, live=False, execution_eligible=False,
                   page_cursor=after, evaluated_page=page, retained_inputs=captured,
                   retained_inputs_sha256=canonical(captured)[1],
                   component_sha256=components(), runtime=runtime_evidence(),
                   point_in_time_verified=False,
                   limitations=[
                       "Exact observed rows supplied to the evaluator; weekly rows are recomputed from retained daily observations.",
                       "Single page receipt only. Catalog selection/cursor, membership, exchange sessions and source completeness are not independently certified.",
                       "Historical cutoffs use stored acquisition timestamps; no provider, whole-universe, actual trade or fill proof."])
    payload["package_sha256"] = canonical(payload)[1]
    raw = canonical(payload)[0]
    encoded = _bounded(raw)
    return dict(method=METHOD, evidence_sha256=page["evidence_sha256"],
                package_sha256=payload["package_sha256"], file_sha256=sha256(encoded).hexdigest(),
                byte_count=len(encoded), export_json=raw, live=False, execution_eligible=False)


def reproduce(raw):
    _bounded(raw)
    package = json.loads(raw)
    keys = {"schema_version", "method", "live", "execution_eligible", "page_cursor", "evaluated_page",
            "retained_inputs", "retained_inputs_sha256", "component_sha256", "runtime",
            "point_in_time_verified", "limitations", "package_sha256"}
    if (not isinstance(package, dict) or set(package) != keys or package["schema_version"] != 1
            or package["method"] != METHOD or package["live"] is not False
            or package["execution_eligible"] is not False or package["point_in_time_verified"] is not False):
        raise ValueError("invalid scan reproduction envelope")
    if canonical({k: v for k, v in package.items() if k != "package_sha256"})[1] != require_hash(package["package_sha256"]):
        raise ValueError("scan reproduction package digest mismatch")
    if package["component_sha256"] != components():
        raise ValueError("exact scan evaluator component revision unavailable")
    inputs = package["retained_inputs"]
    if canonical(inputs)[1] != require_hash(package["retained_inputs_sha256"]):
        raise ValueError("scan reproduction input digest mismatch")
    receipt = replay_page(package["evaluated_page"], inputs)
    return dict(state="reproduced", evidence_sha256=receipt["evidence_sha256"],
                package_sha256=package["package_sha256"], runtime_match=package["runtime"] == runtime_evidence(),
                evaluated_page=receipt, live=False, execution_eligible=False,
                catalog_membership_verified=False, point_in_time_verified=False)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m gb_backend.ai.scan_reproduction exported-page.json")
    path = Path(sys.argv[1])
    if path.stat().st_size > MAX_EXPORT_BYTES:
        raise SystemExit("scan_reproduction_size_limit")
    result = reproduce(path.read_text(encoding="utf-8"))
    print(canonical({k: v for k, v in result.items() if k != "evaluated_page"})[0])
