"""analytics.py — Cloudflare Analytics API endpoint."""

import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Query

from app.routers.auth import get_current_user, is_global_admin
from app.services.store import catalog
from app.services.cloudflare_analytics import fetch_analytics, fetch_path_detail

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

_UUID_RE = re.compile(
    r"([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})",
    re.IGNORECASE,
)


@router.get("/analytics")
async def get_analytics(
    days: int = Query(default=30, ge=7, le=90),
    user: dict = Depends(get_current_user),
):
    """Return Cloudflare zone analytics for the requested period.

    Requires global admin. Returns 503 when Cloudflare credentials are not configured.
    Top image paths are enriched with catalog metadata (name, collection, thumbnail).
    """
    if not is_global_admin(user.get("email", "")):
        raise HTTPException(status_code=403, detail="Admin access required")

    data = await fetch_analytics(days)
    if data is None:
        raise HTTPException(
            status_code=503,
            detail="Cloudflare Analytics not configured — set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID",
        )

    # Enrich top image paths with catalog metadata
    for item in data["top_paths"]:
        m = _UUID_RE.search(item["path"])
        if m:
            img = await catalog.get_by_id_any(m.group(1).lower())
            if img:
                item["name"] = img.get("original_name")
                item["collection"] = img.get("collection")
                item["thumbnail_cdn_url"] = img.get("thumbnail_cdn_url")

    logger.info(
        "AUDIT action=view_analytics user=%s days=%d",
        user["username"], days,
    )
    return data


@router.get("/analytics/path-detail")
async def get_path_detail(
    path: str = Query(..., max_length=500, pattern=r"^/[a-zA-Z0-9/_\-.%]+$"),
    user: dict = Depends(get_current_user),
):
    """Return hourly request breakdown for a single CDN path (last 24 h)."""
    if not is_global_admin(user.get("email", "")):
        raise HTTPException(status_code=403, detail="Admin access required")

    return await fetch_path_detail(path)
