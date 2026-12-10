"""PostgreSQL memory for the existing GB AI; never a provider or an order path.

Construct only inside the authenticated Workspace transaction. The owner argument
comes from the verified principal, not a request body. Reads add an owner filter
in addition to database RLS. Only explicit, scoped writes persist text.
"""
from datetime import date, datetime
import re
from uuid import UUID

from sqlalchemy import text


class MemoryError(ValueError):
    """Machine-readable validation/scope error; never includes private input."""


_KEY = re.compile(r"[a-z][a-z0-9_]{0,39}", re.ASCII)
_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9._&-]{0,39}", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)
_SENSITIVE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bBearer\s+\S{8,}|"
    r"\b(?:access[_ -]?token|api[_ -]?key|password|secret|totp|otp)\s*[:=]\s*\S+",
    re.IGNORECASE,
)


def _uuid(value):
    if isinstance(value, UUID):
        return value
    if type(value) is str and len(value) == 36:
        try:
            parsed = UUID(value)
            if str(parsed) == value:
                return parsed
        except ValueError:
            pass
    raise MemoryError("invalid_memory_id")


def _value(value, limit):
    if type(value) is not str or len(value) > limit:
        raise MemoryError("invalid_memory_text")
    value = value.strip()
    if not value or any(ord(ch) < 32 and ch not in "\n\t\r" or 127 <= ord(ch) <= 159
                        or 0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise MemoryError("invalid_memory_text")
    if _SENSITIVE.search(value):
        raise MemoryError("credential_like_text_not_stored")
    return value


def _key(value):
    if type(value) is not str or not _KEY.fullmatch(value):
        raise MemoryError("invalid_preference_key")
    return value


def _page(limit):
    if type(limit) is not int or not 1 <= limit <= 50:
        raise MemoryError("invalid_memory_limit")
    return limit


def _when(value):
    if type(value) is not str or len(value) > 40:
        raise MemoryError("invalid_memory_cursor")
    try:
        value = datetime.fromisoformat(value)
    except ValueError:
        raise MemoryError("invalid_memory_cursor") from None
    if value.utcoffset() is None:
        raise MemoryError("invalid_memory_cursor")
    return value


def _consent(value):
    if value is not True:
        raise MemoryError("explicit_memory_opt_in_required")


def _public(row):
    return {
        key: str(val) if isinstance(val, UUID)
        else val.isoformat() if isinstance(val, (date, datetime)) else val
        for key, val in row.items()
    }


class AIMemory:
    """An explicit, owner-scoped adapter over one already-open transaction."""

    def __init__(self, connection, owner: UUID):
        if not isinstance(owner, UUID):
            raise MemoryError("authenticated_owner_required")
        self._db, self._owner = connection, owner

    def _run(self, statement, **args):
        self._assert_scope()
        return self._db.execute(text(statement), {"owner": self._owner, **args})

    def _assert_scope(self):
        scoped = self._db.execute(text("SELECT current_setting('gb.user_id', true)")).scalar_one()
        if scoped != str(self._owner):
            raise MemoryError("authenticated_owner_required")

    def save_context(self, context_id, *, exchange, symbol, as_of, evidence_sha256, remember=False):
        """Save a reference from verified server evidence, not bars or attachments."""
        _consent(remember)
        context_id = _uuid(context_id)
        if (exchange not in ("NSE", "BSE", "INDEX") or type(symbol) is not str
                or not _SYMBOL.fullmatch(symbol) or type(as_of) is not date
                or type(evidence_sha256) is not str or not _DIGEST.fullmatch(evidence_sha256)):
            raise MemoryError("invalid_research_context")
        fields = {
            "id": context_id, "exchange": exchange, "symbol": symbol, "as_of": as_of,
            "digest": evidence_sha256,
        }
        created = self._run(
            """INSERT INTO gb_private.ai_research_contexts
                  (owner_id,context_id,exchange,symbol,as_of,evidence_sha256)
               VALUES (:owner,:id,:exchange,:symbol,:as_of,:digest)
               ON CONFLICT(owner_id,context_id) DO NOTHING RETURNING context_id""", **fields,
        ).scalar_one_or_none() is not None
        stored = self.read_context(context_id)
        if not stored or (stored["exchange"], stored["symbol"], stored["as_of"], stored["evidence_sha256"]) != (
                exchange, symbol, as_of.isoformat(), evidence_sha256):
            raise MemoryError("memory_conflict")
        return {**stored, "created": created}

    def read_context(self, context_id):
        found = self._run(
            """SELECT context_id,exchange,symbol,as_of,evidence_sha256,created_at
               FROM gb_private.ai_research_contexts WHERE owner_id=:owner AND context_id=:id""",
            id=_uuid(context_id),
        ).mappings().one_or_none()
        return _public(found) if found is not None else None

    def list_contexts(self, *, limit=25):
        rows = self._run(
            """SELECT context_id,exchange,symbol,as_of,evidence_sha256,created_at
               FROM gb_private.ai_research_contexts WHERE owner_id=:owner
               ORDER BY created_at DESC,context_id DESC LIMIT :limit""", limit=_page(limit),
        ).mappings()
        return [_public(row) for row in rows]

    def record_turn(self, chat_id, turn_id, *, question, answer, source, context_id=None, remember=False):
        """Store one complete turn. Retries cannot replace the original answer."""
        _consent(remember)
        if source not in ("deterministic", "configured_model"):
            raise MemoryError("invalid_memory_source")
        chat, turn = _uuid(chat_id), _uuid(turn_id)
        ctx = _uuid(context_id) if context_id is not None else None
        fields = dict(chat=chat, turn=turn, question=_value(question, 4000),
                      answer=_value(answer, 12000), source=source, ctx=ctx)
        if ctx is not None and self.read_context(ctx) is None:
            raise MemoryError("research_context_unavailable")
        columns = "chat_id,turn_id,question,answer,source,context_id,created_at"
        row = self._run(
            f"""INSERT INTO gb_private.ai_chat_turns
                    (owner_id,chat_id,turn_id,question,answer,source,context_id)
                VALUES (:owner,:chat,:turn,:question,:answer,:source,:ctx)
                ON CONFLICT(owner_id,chat_id,turn_id) DO NOTHING RETURNING {columns}""", **fields,
        ).mappings().one_or_none()
        created = row is not None
        if not created:
            row = self._run(
                f"""SELECT {columns} FROM gb_private.ai_chat_turns
                    WHERE owner_id=:owner AND chat_id=:chat AND turn_id=:turn""",
                chat=chat, turn=turn,
            ).mappings().one_or_none()
            if row is None or (row["question"], row["answer"], row["source"], row["context_id"]) != (
                    fields["question"], fields["answer"], source, ctx):
                raise MemoryError("memory_conflict")
        return {**_public(row), "created": created}

    def read_chat(self, chat_id, *, limit=25, before=None):
        """Return bounded, newest-first turns plus an opaque-to-the-UI position."""
        limit = _page(limit)
        args = dict(chat=_uuid(chat_id), limit=limit+1)
        where = ""
        if before is not None:
            if type(before) is not dict or set(before) != {"created_at", "turn_id"}:
                raise MemoryError("invalid_memory_cursor")
            args.update(when=_when(before["created_at"]), turn=_uuid(before["turn_id"]))
            where = "AND (created_at,turn_id)<(:when,:turn)"
        rows = self._run(
            f"""SELECT chat_id,turn_id,question,answer,source,context_id,created_at
                FROM gb_private.ai_chat_turns WHERE owner_id=:owner AND chat_id=:chat {where}
                ORDER BY created_at DESC,turn_id DESC LIMIT :limit""", **args,
        ).mappings().all()
        items = [_public(row) for row in rows[:limit]]
        more = {key: items[-1][key] for key in ("created_at", "turn_id")} if len(rows) > limit else None
        return {"items": items, "next": more}

    def save_preference(self, key, value, *, remember=False):
        _consent(remember)
        row = self._run(
            """INSERT INTO gb_private.ai_preferences(owner_id,preference_key,value)
               VALUES(:owner,:key,:value) ON CONFLICT(owner_id,preference_key)
               DO UPDATE SET value=excluded.value,updated_at=clock_timestamp()
               RETURNING preference_key,value,updated_at""", key=_key(key), value=_value(value, 500),
        ).mappings().one()
        return _public(row)

    def list_preferences(self, *, limit=25):
        rows = self._run(
            """SELECT preference_key,value,updated_at FROM gb_private.ai_preferences WHERE owner_id=:owner
               ORDER BY updated_at DESC,preference_key ASC LIMIT :limit""", limit=_page(limit),
        ).mappings()
        return [_public(row) for row in rows]

    def delete_context(self, context_id):
        return self._run(
            "DELETE FROM gb_private.ai_research_contexts WHERE owner_id=:owner AND context_id=:id",
            id=_uuid(context_id),
        ).rowcount == 1

    def delete_chat(self, chat_id):
        return self._run(
            "DELETE FROM gb_private.ai_chat_turns WHERE owner_id=:owner AND chat_id=:chat",
            chat=_uuid(chat_id),
        ).rowcount

    def delete_preference(self, key):
        return self._run(
            "DELETE FROM gb_private.ai_preferences WHERE owner_id=:owner AND preference_key=:key",
            key=_key(key),
        ).rowcount == 1
