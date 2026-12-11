"""Short-lived operator grant for one authenticated owner to replace a lost login.

Nothing is active without a root-controlled file on the host. The pairing
reference identifies a browser session; it never substitutes for that session.
"""
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
import json
import logging
import os
from pathlib import Path
import re
import secrets
import stat
from time import time

from sqlalchemy.exc import IntegrityError

from desk_auth import Denied, ITERATIONS, SESSION_TTL, derive, password_bytes, username

GRANT_PATH = Path("/run/greenbull-owner-access/grant.json")
LOG = logging.getLogger("greenbull.owner_access")


@dataclass(frozen=True)
class Grant:
    before: str
    after: str
    expires: int
    ref: str | None


def grant(path=None, clock=None):
    path = GRANT_PATH if path is None else path
    now = int((clock or time)())
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as handle:
            meta = os.fstat(handle.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0 or
                    meta.st_mode & 0o037 or not 1 <= meta.st_size <= 1024):
                return None
            raw = handle.read(1025)
        if len(raw) > 1024:
            return None
        x = json.loads(raw)
        if (not isinstance(x, dict) or set(x) != {"before", "after", "expires", "ref"} or
                type(x["expires"]) is not int or not now < x["expires"] <= now + 1800 or
                x["before"] != username(x["before"]) or x["after"] != username(x["after"]) or
                x["before"] == x["after"] or
                (x["ref"] is not None and (not isinstance(x["ref"], str) or not re.fullmatch(r"[a-f0-9]{16}", x["ref"])))):
            return None
        return Grant(**x)
    except (OSError, ValueError, TypeError, Denied):
        return None


def pairing_ref(token):
    from gb_backend.database.pg_identity import token_digest
    return sha256(b"Green Bull owner pairing v1\0" + token_digest(token)).hexdigest()[:16]


def _authorize(auth, c, token, expected, rule):
    if rule is None:
        raise Denied("not_found")
    row = auth.principal(c, token)
    if row["role"] != "owner" or row["username"] != rule.before or expected != str(row["uid"]):
        raise Denied("not_found")
    return row


def status(auth, token, expected):
    rule = grant()
    if rule is None:
        raise Denied('not_found')
    with auth.identity.transaction() as c:
        _authorize(auth, c, token, expected, rule)
    ref = pairing_ref(token)
    return {"username": rule.after, "reference": ref,
            "ready": rule.ref is not None and compare_digest(rule.ref, ref)}


def replace_login(auth, token, expected, password):
    from gb_backend.database.pg_identity import query, token_digest
    rule = grant()
    if rule is None:
        raise Denied('not_found')
    ref = pairing_ref(token)
    with auth.identity.transaction() as c:
        _authorize(auth, c, token, expected, rule)
    if rule.ref is None or not compare_digest(rule.ref, ref):
        raise Denied("forbidden")
    pw = password_bytes(password, create=True)
    salt = secrets.token_bytes(32)
    hashed = derive(pw, salt)
    new_token = secrets.token_urlsafe(32)
    try:
        with auth.mutate() as c:
            if grant() != rule:
                raise Denied("not_found")
            actor = _authorize(auth, c, token, expected, rule)
            uid = actor["uid"]
            changed = query(c, """UPDATE gb_identity.users SET username=:next, password_hash=:h,
              password_salt=:s, password_iterations=:i
              WHERE uid=:u AND active AND role='owner' AND username=:before""",
              next=rule.after, h=hashed, s=salt, i=ITERATIONS, u=uid, before=rule.before)
            if changed.rowcount != 1:
                raise Denied("not_found")
            query(c, """UPDATE gb_identity.sessions SET revoked_at=clock_timestamp()
              WHERE uid=:u AND revoked_at IS NULL""", u=uid)
            auth.audit(c, uid, "logout_all", rule.before)
            query(c, """INSERT INTO gb_identity.sessions(digest,uid,expires_at)
              VALUES(:d,:u,clock_timestamp()+make_interval(secs=>:ttl))""",
              d=token_digest(new_token), u=uid, ttl=SESSION_TTL)
            auth.audit(c, uid, "login", rule.after)
    except IntegrityError:
        raise Denied("username_unavailable") from None
    LOG.warning("Operator-paired owner login updated; previous web sessions revoked")
    return new_token, {"uid": str(uid), "username": rule.after, "role": "owner"}
