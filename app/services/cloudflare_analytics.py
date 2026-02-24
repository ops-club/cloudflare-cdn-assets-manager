"""cloudflare_analytics.py — Fetch zone analytics from Cloudflare GraphQL API."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

GRAPHQL_URL = "https://api.cloudflare.com/client/v4/graphql"

# httpRequests1dGroups: available on all plans (zone-level daily totals)
_DAILY_QUERY = """
query Daily($zoneTag: String!, $since: Date!, $until: Date!) {
  viewer {
    zones(filter: {zoneTag: $zoneTag}) {
      data: httpRequests1dGroups(
        filter: {date_geq: $since, date_leq: $until}
        limit: 91
        orderBy: [date_ASC]
      ) {
        dimensions { date }
        sum { requests bytes cachedRequests cachedBytes }
      }
    }
  }
}
"""

# httpRequestsAdaptiveGroups: Pro plan and above — per-URL + per-country breakdown
_ADAPTIVE_QUERY = """
query Adaptive($zoneTag: String!, $sinceTs: Time!, $untilTs: Time!) {
  viewer {
    zones(filter: {zoneTag: $zoneTag}) {
      topPaths: httpRequestsAdaptiveGroups(
        filter: {
          datetime_geq: $sinceTs
          datetime_leq: $untilTs
          clientRequestPath_like: "/images/%"
        }
        limit: 10
        orderBy: [count_DESC]
      ) {
        count
        dimensions { clientRequestPath }
      }
      countries: httpRequestsAdaptiveGroups(
        filter: {
          datetime_geq: $sinceTs
          datetime_leq: $untilTs
        }
        limit: 10
        orderBy: [count_DESC]
      ) {
        count
        dimensions { clientCountryName }
      }
    }
  }
}
"""

# Per-path hourly breakdown + per-country breakdown (24 h window, Pro plan required)
_PATH_HOURLY_QUERY = """
query PathHourly($zoneTag: String!, $sinceTs: Time!, $untilTs: Time!, $path: String!) {
  viewer {
    zones(filter: {zoneTag: $zoneTag}) {
      data: httpRequestsAdaptiveGroups(
        filter: {
          datetime_geq: $sinceTs
          datetime_leq: $untilTs
          clientRequestPath_like: $path
        }
        limit: 25
        orderBy: [datetimeHour_ASC]
      ) {
        count
        dimensions { datetimeHour }
      }
      countries: httpRequestsAdaptiveGroups(
        filter: {
          datetime_geq: $sinceTs
          datetime_leq: $untilTs
          clientRequestPath_like: $path
        }
        limit: 10
        orderBy: [count_DESC]
      ) {
        count
        dimensions { clientCountryName }
      }
    }
  }
}
"""


def is_configured() -> bool:
    return bool(settings.cloudflare_api_token and settings.cloudflare_zone_id)


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {settings.cloudflare_api_token}",
        "Content-Type": "application/json",
    }


def _date_range(days: int) -> tuple[str, str, str, str]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    return (
        since.strftime("%Y-%m-%d"),
        now.strftime("%Y-%m-%d"),
        since.strftime("%Y-%m-%dT00:00:00Z"),
        now.strftime("%Y-%m-%dT23:59:59Z"),
    )


async def _gql(client: httpx.AsyncClient, query: str, variables: dict) -> dict:
    resp = await client.post(
        GRAPHQL_URL,
        json={"query": query, "variables": variables},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    body = resp.json()
    if not isinstance(body, dict):
        raise ValueError(f"Unexpected Cloudflare API response (HTTP {resp.status_code}): {body!r}")
    return body


async def fetch_analytics(days: int = 30) -> dict | None:
    """Fetch Cloudflare Analytics for the configured zone.

    Returns None if CLOUDFLARE_API_TOKEN / CLOUDFLARE_ZONE_ID are not set.
    Gracefully handles unavailable adaptive dataset (Pro plan required).
    """
    if not is_configured():
        return None

    since_date, until_date, since_ts, until_ts = _date_range(days)
    zone = settings.cloudflare_zone_id

    # httpRequestsAdaptiveGroups is capped at 86 400 s (24 h) — use a fixed 24 h window
    now = datetime.now(timezone.utc)
    adaptive_since_ts = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    adaptive_until_ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    async with httpx.AsyncClient() as client:
        daily_r, adaptive_r = await asyncio.gather(
            _gql(client, _DAILY_QUERY, {
                "zoneTag": zone, "since": since_date, "until": until_date,
            }),
            _gql(client, _ADAPTIVE_QUERY, {
                "zoneTag": zone, "sinceTs": adaptive_since_ts, "untilTs": adaptive_until_ts,
            }),
            return_exceptions=True,
        )

    # Raw responses logged at DEBUG only — enable with log level DEBUG to inspect
    logger.debug("Cloudflare daily_r: %s", daily_r)
    logger.debug("Cloudflare adaptive_r: %s", adaptive_r)

    # ── Daily totals ──────────────────────────────────────────────────────────
    daily: list[dict] = []
    if not isinstance(daily_r, Exception) and isinstance(daily_r, dict):
        if daily_r.get("errors"):
            logger.warning("Cloudflare daily query returned errors: %s", daily_r["errors"])
        zones = ((daily_r.get("data") or {}).get("viewer") or {}).get("zones", [])
        if zones:
            daily = [
                {
                    "date": row["dimensions"]["date"],
                    "requests": row["sum"]["requests"],
                    "bytes": row["sum"]["bytes"],
                    "cached_requests": row["sum"]["cachedRequests"],
                    "cached_bytes": row["sum"]["cachedBytes"],
                }
                for row in zones[0].get("data", [])
            ]
    else:
        logger.warning("Cloudflare daily query failed: %s", daily_r)

    # ── Adaptive (per-path + per-country) ────────────────────────────────────
    top_paths: list[dict] = []
    countries: list[dict] = []
    if not isinstance(adaptive_r, Exception) and isinstance(adaptive_r, dict):
        if adaptive_r.get("errors"):
            logger.warning("Cloudflare adaptive query returned errors: %s", adaptive_r["errors"])
        zones = ((adaptive_r.get("data") or {}).get("viewer") or {}).get("zones", [])
        if zones:
            z = zones[0]
            top_paths = [
                {"path": p["dimensions"]["clientRequestPath"], "requests": p["count"]}
                for p in z.get("topPaths", [])
            ]
            countries = [
                {
                    "country": c["dimensions"]["clientCountryName"] or "Unknown",
                    "requests": c["count"],
                }
                for c in z.get("countries", [])
            ]
    else:
        logger.info("Cloudflare adaptive query unavailable (Pro plan required): %s", adaptive_r)

    # ── Summary ───────────────────────────────────────────────────────────────
    total_req = sum(d["requests"] for d in daily)
    cached_req = sum(d["cached_requests"] for d in daily)
    total_bytes = sum(d["bytes"] for d in daily)

    return {
        "days": days,
        "daily": daily,
        "top_paths": top_paths,
        "countries": countries,
        "summary": {
            "total_requests": total_req,
            "cached_requests": cached_req,
            "total_bytes": total_bytes,
            "cache_hit_rate": round(cached_req / total_req * 100, 1) if total_req else 0,
        },
    }


async def fetch_path_detail(path: str) -> dict:
    """Fetch hourly request breakdown for a single CDN path (last 24 h).

    Uses httpRequestsAdaptiveGroups filtered by exact path — Pro plan required.
    Returns empty hourly list if analytics are not configured or query fails.
    """
    if not is_configured():
        return {"path": path, "hourly": [], "total": 0}

    now = datetime.now(timezone.utc)
    since_ts = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    until_ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    async with httpx.AsyncClient() as client:
        try:
            result = await _gql(client, _PATH_HOURLY_QUERY, {
                "zoneTag": settings.cloudflare_zone_id,
                "sinceTs": since_ts,
                "untilTs": until_ts,
                "path": path,
            })
        except Exception as exc:
            logger.warning("Path detail query failed for %s: %s", path, exc)
            return {"path": path, "hourly": [], "total": 0}

    if result.get("errors"):
        logger.warning("Path detail query errors for %s: %s", path, result["errors"])

    zones = ((result.get("data") or {}).get("viewer") or {}).get("zones", [])
    zone = zones[0] if zones else {}

    hourly = [
        {"hour": row["dimensions"]["datetimeHour"], "requests": row["count"]}
        for row in zone.get("data", [])
    ]
    countries = [
        {
            "country": row["dimensions"]["clientCountryName"] or "Unknown",
            "requests": row["count"],
        }
        for row in zone.get("countries", [])
    ]
    return {
        "path": path,
        "hourly": hourly,
        "countries": countries,
        "total": sum(r["requests"] for r in hourly),
    }
