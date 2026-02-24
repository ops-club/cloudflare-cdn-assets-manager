"""audit_d1.py — Cloudflare D1-backed audit log.

Drop-in module replacement for audit.py. The public interface is identical:
  - append(action, user, details)  — async
  - get_recent(limit)              — sync (uses httpx.Client to avoid
                                     event-loop nesting in FastAPI endpoints)

The audit_log table is created by catalog_d1._init_schema().
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.services import d1_client as d1

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,
    action  TEXT NOT NULL,
    actor   TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
"""


async def init_schema() -> None:
    """Create audit_log table and index. Called from D1Catalog._init_schema()."""
    for stmt in _SCHEMA.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            await d1.execute(stmt)


async def append(action: str, user: str, details: dict[str, Any] | None = None) -> None:
    """Append one entry to the audit log (fire-and-forget safe)."""
    try:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        await d1.execute(
            "INSERT INTO audit_log (ts, action, actor, details) VALUES (?, ?, ?, ?)",
            [ts, action, user, json.dumps(details or {}, default=str)],
        )
    except Exception as exc:
        logger.warning("Audit log write failed: %s", exc)


def get_recent(limit: int = 100) -> list[dict]:
    """Return the most recent audit entries, newest first (synchronous)."""
    try:
        rows = d1.query_sync(
            "SELECT ts, action, actor, details FROM audit_log ORDER BY ts DESC LIMIT ?",
            [limit],
        )
    except Exception as exc:
        logger.warning("Audit log read failed: %s", exc)
        return []

    result = []
    for row in rows:
        entry = {
            "ts": row["ts"],
            "action": row["action"],
            "user": row["actor"],
        }
        try:
            extra = json.loads(row.get("details") or "{}")
            entry.update(extra)
        except Exception:
            pass
        result.append(entry)
    return result
