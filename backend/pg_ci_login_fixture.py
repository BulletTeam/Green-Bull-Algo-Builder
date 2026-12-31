"""Login-budget boundaries between independent disposable PostgreSQL CI suites.

Production authentication and its rate-limiting policy are not modified.
"""
import hashlib
import os
import re

from sqlalchemy import text


def reset_completed_backtest_fixture_quota(identity_pool, origin):
    """Clear exactly the synthetic owner and loopback source attempt counters.

    Called after earlier browser fixtures close and before the independent
    completed-backtest suite. The suite still uses normal HTTP authentication
    for every independent browser context and receives the unchanged limits.
    """
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("GB_PG_DISPOSABLE") != "yes"
            or getattr(identity_pool, "service", None) != "identity"
            or not isinstance(origin, str)
            or not re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", origin)):
        raise RuntimeError("Disposable loopback PostgreSQL browser fixture required")
    keys = {label: hashlib.sha256(raw).hexdigest() for label, raw in (
        ("owner", b"user:owner"), ("source", b"source:127.0.0.1"))}
    with identity_pool.transaction() as connection:
        connection.execute(text("DELETE FROM gb_identity.attempts WHERE key IN (:owner,:source)"), keys)
