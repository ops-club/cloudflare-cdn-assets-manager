"""d1_client.py — Thin async/sync wrapper around the Cloudflare D1 REST API.

Cloudflare D1 is a managed SQLite database. Queries are sent over HTTPS to
the account-scoped REST endpoint. Both async (catalog) and sync (audit
get_recent) variants are provided.

Required settings: cloudflare_account_id, cloudflare_api_token, d1_database_id.
"""

import json
import logging
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def _url() -> str:
    return (
        f"https://api.cloudflare.com/client/v4/accounts"
        f"/{settings.cloudflare_account_id}/d1/database"
        f"/{settings.d1_database_id}/query"
    )


def _headers() -> dict:
    token = settings.d1_api_token or settings.cloudflare_api_token
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def _parse(body: dict, sql: str) -> list[dict]:
    if not body.get("success"):
        errors = body.get("errors", [])
        raise RuntimeError(f"D1 query failed [{sql!r}]: {errors}")
    result = body.get("result", [{}])[0]
    if not result.get("success"):
        raise RuntimeError(f"D1 statement failed [{sql!r}]: {result}")
    return result.get("results") or []


# ── Async helpers (used by catalog_d1) ────────────────────────────────────────

async def query(sql: str, params: list[Any] | None = None) -> list[dict]:
    """Execute a SELECT and return rows as a list of dicts."""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            _url(),
            headers=_headers(),
            json={"sql": sql, "params": params or []},
            timeout=30,
        )
        resp.raise_for_status()
    return _parse(resp.json(), sql)


async def execute(sql: str, params: list[Any] | None = None) -> int:
    """Execute an INSERT / UPDATE / DELETE and return rows_written."""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            _url(),
            headers=_headers(),
            json={"sql": sql, "params": params or []},
            timeout=30,
        )
        resp.raise_for_status()
    body = resp.json()
    if not body.get("success"):
        errors = body.get("errors", [])
        raise RuntimeError(f"D1 execute failed [{sql!r}]: {errors}")
    result = body.get("result", [{}])[0]
    return (result.get("meta") or {}).get("rows_written", 0)


# ── Sync helpers (used by audit_d1.get_recent) ────────────────────────────────

def query_sync(sql: str, params: list[Any] | None = None) -> list[dict]:
    """Synchronous SELECT — use only in non-async call sites."""
    with httpx.Client() as client:
        resp = client.post(
            _url(),
            headers=_headers(),
            json={"sql": sql, "params": params or []},
            timeout=30,
        )
        resp.raise_for_status()
    return _parse(resp.json(), sql)
