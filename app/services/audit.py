"""audit.py — Append-only audit log stored as a JSON ring buffer on R2.

Entries are stored in AUDIT_KEY (default: audit.json) as a flat JSON array,
capped at _MAX_ENTRIES (500). Concurrent writes are serialised by _lock.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.config import settings
from app.services.r2 import get_object, put_metadata

logger = logging.getLogger(__name__)

_MAX_ENTRIES = 500
_lock = asyncio.Lock()


async def append(action: str, user: str, details: dict[str, Any] | None = None) -> None:
    """Append one entry to the audit log ring buffer (fire-and-forget safe)."""
    try:
        async with _lock:
            entries = _load()
            entries.append({
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "action": action,
                "user": user,
                **(details or {}),
            })
            if len(entries) > _MAX_ENTRIES:
                entries = entries[-_MAX_ENTRIES:]
            _save(entries)
    except Exception as exc:
        logger.warning("Audit log write failed: %s", exc)


def get_recent(limit: int = 100) -> list[dict]:
    """Return the most recent audit entries, newest first."""
    entries = _load()
    return list(reversed(entries[-limit:]))


def _load() -> list[dict]:
    try:
        data, _ = get_object(settings.audit_key)
        return json.loads(data)
    except Exception:
        return []


def _save(entries: list[dict]) -> None:
    payload = json.dumps(entries, ensure_ascii=False).encode()
    put_metadata(settings.audit_key, payload)
